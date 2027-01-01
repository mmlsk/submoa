"""Tests for the pre-registered index ETF test."""
import hashlib
import json
import math
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest import mock

import index_test as it
import live_forward as lf
import premium_r as pr

DAY = date(2027, 1, 4)


def make_row(n=1, symbol="SPY", day=DAY, hour=11, minute=0, lag=1.0,
             quote_lag=1.0, direction="CALL", entry=690.0, risk=1.0,
             spot=None, status="TP1", r=1.0, held=3, score=9.0, iv=0.15,
             spread=0.02, **snap_changes):
    """A ledger row whose delayed quote was priced at a known IV."""
    ts = datetime(day.year, day.month, day.day, hour, minute, tzinfo=it.ET)
    closed = ts + timedelta(minutes=5)
    at = closed + timedelta(minutes=quote_lag)
    sign = 1 if direction == "CALL" else -1
    spot = entry if spot is None else spot
    then, rate = entry - 0.4, 0.04           # ETF price 15 min earlier
    years = it._years(at - timedelta(minutes=15), day)
    mid = pr.bs_price(direction, then, round(entry), years, iv, rate)
    snap = {"status": "ok",
            "fetched_at_utc": at.astimezone(timezone.utc).isoformat(),
            "spot": spot, "strike": float(round(entry)),
            "bid": mid - spread / 2, "ask": mid + spread / 2,
            "iv": 0.05, "risk_free_rate": rate,
            "implied_forward": then * math.exp(rate * years),
            "expiry_date": day.isoformat()}
    snap.update(snap_changes)
    done = status != "open"
    return {"id": n, "symbol": symbol, "signal_ts": ts.isoformat(),
            "direction": direction, "score": score, "entry": entry,
            "stop": entry - sign * risk, "tp1": entry + sign * risk,
            "status": status, "r_multiple": r if done else None,
            "outcome_ts": (ts + timedelta(minutes=5 * held)).isoformat()
            if done else None,
            "recorded_at": (closed + timedelta(minutes=lag))
            .astimezone(timezone.utc).isoformat(),
            "premium_detail": json.dumps(snap)}


def sessions(n):
    out, day = [], it.START_DATE
    while len(out) < n:
        if lf._is_session_day(day):
            out.append(day)
        day += timedelta(days=1)
    return out


def run(day_r, coverage=None, **row_kwargs):
    """evaluate() on one trade per session with the given R results."""
    days = sessions(len(day_r))
    rows = [make_row(i, day=d, r=r, status="TP1" if r > 0 else "SL",
                     **row_kwargs)
            for i, (d, r) in enumerate(zip(days, day_r))]
    return it.evaluate(rows, coverage or {d: 1.0 for d in days},
                       days[-1] + timedelta(days=1))


class PricingTests(unittest.TestCase):
    def test_iv_is_recovered_from_a_delayed_quote_not_yahoo_iv(self):
        for direction in ("CALL", "PUT"):
            trade, reason = it.candidate(make_row(direction=direction))
            self.assertIsNone(reason)
            self.assertAlmostEqual(trade["iv"], 0.15, places=3)

    def test_unexplainable_price_gives_no_iv(self):
        self.assertIsNone(it.implied_vol(0.5, "CALL", 700, 690, 0.001, 0.04))
        self.assertIsNone(it.implied_vol(1.0, "CALL", 690, 690, 0.0, 0.04))

    def test_early_close_expires_at_1300(self):
        day = date(2027, 11, 26)
        at = datetime(2027, 11, 26, 12, 0, tzinfo=it.ET)
        self.assertAlmostEqual(it._years(at, day) * 365 * 24, 1.0)
        self.assertEqual(it._years(at + timedelta(hours=2), day), 0.0)

    def test_option_costs_and_worthless_exit(self):
        trade, _ = it.candidate(make_row())
        close = it._close_dt(DAY)
        flat, _ = it.option_result(trade, trade["spot"], trade["entry_at"])
        cost = trade["spread"] + 2 * it.COMMISSION
        self.assertAlmostEqual(
            flat, -cost / (abs(trade["delta"]) * trade["risk"]), places=6)
        _, lost = it.option_result(trade, 600.0, close)
        self.assertAlmostEqual(lost, -1.0)

    def test_move_cost_and_double_cost(self):
        (trade,), _ = it.select_trades([make_row(spot=690.2)])
        cost = it.MOVE_COST * 690.2
        self.assertAlmostEqual(trade["gross_r"], 0.8)
        self.assertAlmostEqual(trade["move_r"], 0.8 - cost)
        self.assertAlmostEqual(trade["move_stress_r"], 0.8 - 2 * cost)
        self.assertLess(trade["option_stress_r"], trade["option_r"])

    def test_put_profits_from_a_fall(self):
        (trade,), _ = it.select_trades([make_row(direction="PUT", r=1.0)])
        self.assertAlmostEqual(trade["gross_r"], 1.0)
        self.assertGreater(trade["option_r"], 0)


class SelectionTests(unittest.TestCase):
    def reason(self, **kwargs):
        return it.candidate(make_row(**kwargs))[1]

    def test_late_record_or_late_quote_is_excluded(self):
        self.assertIsNone(self.reason(lag=5.0, quote_lag=5.0))
        self.assertEqual(self.reason(lag=5.1), "late")
        self.assertEqual(self.reason(quote_lag=5.1), "late")

    def test_below_threshold(self):
        self.assertEqual(self.reason(score=8.5), "below_threshold")

    def test_already_through_stop_or_target(self):
        for direction in ("CALL", "PUT"):
            for spot in (689.0, 691.0):
                self.assertEqual(self.reason(direction=direction, spot=spot),
                                 "already_resolved")

    def test_missing_price_is_unknown_not_a_trade(self):
        self.assertEqual(self.reason(spot=0), "no_price")
        row = make_row()
        row["premium_detail"] = None
        self.assertEqual(it.candidate(row), (None, "no_price"))

    def test_unusable_option_quote_keeps_the_etf_trade(self):
        for bad in ({"implied_forward": None}, {"bid": None}, {"bid": 0.0},
                    {"bid": 9.0, "ask": 1.0},
                    {"expiry_date": "2027-01-05"}):
            (trade,), _ = it.select_trades([make_row(**bad)])
            self.assertFalse(trade["priced"])
            self.assertIn("move_r", trade)
            self.assertNotIn("option_r", trade)

    def test_one_position_at_a_time(self):
        rows = [make_row(1, held=3), make_row(2, "QQQ", minute=10),
                make_row(3, "IWM", minute=20)]
        trades, reasons = it.select_trades(rows)
        self.assertEqual([t["id"] for t in trades], [1, 3])
        self.assertEqual(reasons, {"trade": 2, "position_open": 1})

    def test_same_bar_priority_does_not_depend_on_row_order(self):
        rows = [make_row(1, "IWM"), make_row(2, "QQQ"), make_row(3, "SPY")]
        for order in (rows, rows[::-1]):
            self.assertEqual([t["symbol"] for t in it.select_trades(order)[0]],
                             ["SPY"])

    def test_open_signal_blocks_the_rest_of_the_day(self):
        trades, _ = it.select_trades([make_row(1, status="open"),
                                      make_row(2, hour=14)])
        self.assertEqual([t["status"] for t in trades], ["open"])

    def test_other_symbols_are_ignored(self):
        self.assertEqual(it.select_trades([make_row(symbol="NVDA")]),
                         ([], {}))


class DecisionTests(unittest.TestCase):
    GOOD = [1.0, 1.0, 1.0, -1.0]             # +0.5R a day, clear edge
    WEAK = [1.0, -0.8, 1.0, -0.8]            # positive but not clear
    BAD = [1.0, -1.0, -1.0, -1.0]

    def test_no_verdict_before_the_first_look(self):
        report = run(self.GOOD * 19 + [1.0] * 3)
        self.assertEqual((report["move"], report["looks"],
                          report["next_look"]), ("COLLECTING", [], 80))
        self.assertNotIn("running_not_a_verdict", report)

    def test_not_started(self):
        report = it.evaluate([], {}, it.START_DATE)
        self.assertEqual(report["move"], "NOT_STARTED")

    def test_clear_edge_passes_both(self):
        report = run(self.GOOD * 20)
        self.assertEqual((report["move"], report["option"]),
                         ("PASS", "PASS"))

    def test_losing_test_stops_and_option_is_not_judged(self):
        report = run(self.BAD * 20)
        self.assertEqual((report["move"], report["option"]),
                         ("STOP", "NOT_JUDGED"))

    def test_weak_edge_continues_then_is_inconclusive(self):
        self.assertEqual(run(self.WEAK * 20)["move"], "CONTINUE")
        report = run(self.WEAK * 20 + [0.7, -0.5] * 80)
        self.assertEqual(report["move"], "INCONCLUSIVE")
        self.assertEqual(report["option"], "NOT_JUDGED")

    def test_option_cannot_pass_on_its_costs_when_move_passes(self):
        report = run(self.GOOD * 60, spread=1.5)
        self.assertEqual((report["move"], report["option"]),
                         ("PASS", "NOT_SHOWN"))

    def test_unpriced_options_invalidate_only_the_option(self):
        report = run(self.GOOD * 20, implied_forward=None)
        self.assertEqual((report["move"], report["option"]),
                         ("PASS", "INVALID"))

    def test_missing_etf_prices_invalidate_the_move(self):
        self.assertEqual(run(self.GOOD * 20, spot=0)["move"], "INVALID")

    def test_later_sessions_cannot_change_an_earlier_look(self):
        first = run(self.GOOD * 20)
        later = run(self.GOOD * 20 + [-1.0] * 60)
        self.assertEqual(first["looks"], later["looks"])
        self.assertEqual(later["move"], "PASS")
        self.assertEqual(run(self.BAD * 20 + [1.0] * 160)["move"], "STOP")

    def test_two_days_cannot_carry_a_pass(self):
        daily = [0.01, -0.012] * 39 + [9.0, 9.0]
        self.assertFalse(it.look_result(daily, daily)["clears"])

    def test_open_signal_blocks_the_look(self):
        days = sessions(80)
        rows = [make_row(i, day=d) for i, d in enumerate(days[:-1])]
        rows.append(make_row(99, day=days[-1], status="open"))
        report = it.evaluate(rows, {d: 1.0 for d in days},
                             days[-1] + timedelta(days=1))
        self.assertTrue(report["blocked_by_open_signals"])
        self.assertEqual(report["looks"], [])

    def test_low_coverage_and_todays_session_do_not_count(self):
        days = sessions(3)
        report = it.evaluate([], dict(zip(days, (0.79, 0.8, 1.0))), days[2])
        self.assertEqual(report["sessions_counted"], 1)
        self.assertEqual(report["sessions_excluded_low_coverage"],
                         [days[0].isoformat()])


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.db = os.path.join(self.dir.name, "ledger.db")

    def test_reads_forward_etf_rows_and_leaves_the_ledger_alone(self):
        conn = lf.connect(self.db)
        for mode, row in (("forward", make_row(1)),
                          ("backfill", make_row(2, minute=30)),
                          ("forward", make_row(3, "NVDA")),
                          ("forward", make_row(4, day=date(2026, 12, 30)))):
            row = {**row, "mode": mode, "tp2": 0.0, "tp3": 0.0}
            conn.execute(
                f"INSERT INTO signals ({','.join(row)}) VALUES "
                f"({','.join('?' * len(row))})", list(row.values()))
        conn.commit()
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.close()

        def digest():
            with open(self.db, "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()
        before = digest()
        rows, _ = it.load(self.db)
        self.assertEqual([r["id"] for r in rows], [1])
        self.assertEqual(it.main(["--db", self.db, "--json"]), 0)
        self.assertEqual(digest(), before)

    def test_missing_ledger_is_an_error_and_creates_nothing(self):
        with self.assertRaises(FileNotFoundError):
            it.load(self.db)
        self.assertFalse(os.path.exists(self.db))

    def test_coverage_counts_distinct_slots_until_30_min_before_close(self):
        start = datetime(2027, 1, 4, 9, 50, tzinfo=it.ET)
        stamps = [(start + timedelta(minutes=5 * i)).astimezone(timezone.utc)
                  .isoformat() for i in range(68)]
        self.assertEqual(it.session_coverage(DAY, stamps), 1.0)
        self.assertEqual(it.session_coverage(DAY, stamps[:34] * 2), 0.5)
        self.assertEqual(it.session_coverage(DAY, []), 0.0)

    def test_a_pass_counts_only_with_all_three_etfs(self):
        conn = lf.connect(self.db)
        for day, symbols in ((28, it.SYMBOLS), (29, it.SYMBOLS[:2])):
            start = datetime(2026, 12, day, 9, 50, tzinfo=it.ET)
            for i in range(68):
                stamp = (start + timedelta(minutes=5 * i)).astimezone(
                    timezone.utc).isoformat()
                for symbol in symbols:
                    lf.record_data_quality(
                        conn, {"symbol": symbol, "status": "ok"}, stamp)
        conn.commit()
        conn.close()
        with mock.patch.object(it, "START_DATE", date(2026, 12, 28)):
            _, coverage = it.load(self.db)
        self.assertEqual(coverage[date(2026, 12, 28)], 1.0)
        self.assertEqual(coverage[date(2026, 12, 29)], 0.0)

    def test_scan_pass_does_not_import_this_module(self):
        with open(lf.__file__) as fh:
            self.assertNotIn("index_test", fh.read())


if __name__ == "__main__":
    unittest.main()
