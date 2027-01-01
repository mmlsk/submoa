"""Tests for insider_verdict.py (stdlib only, no network)."""
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

import insider_ledger as ledger
import insider_rule as rule
import insider_verdict as iv
from insider_prices import Bar


def _months(values, start="2027-04", positions=50.0, cost_drag=20.0):
    rows = []
    ym = start
    for val in values:
        rows.append({
            "month": ym,
            "complete": True,
            "missing": False,
            "mean_positions": positions,
            "excess_bp": float(val),
            "double_bp": float(val - cost_drag),
        })
        ym = iv._add_months(ym, 1)
    return rows


def _counted_signals(n, start_day="2027-04-05"):
    rows = []
    for i in range(n):
        rows.append({
            "mode": "forward",
            "definition": iv.LEDGER_DEFINITION,
            "filed": start_day,
            "issuer_cik": f"{i + 1:010d}",
            "in_universe": True,
            "eligible": True,
            "status": "closed",
            "counted": True,
        })
    return rows


def _snap(monthly, signals=None, checks=None):
    return {
        "monthly": monthly,
        "signals": [] if signals is None else signals,
        "source_checks": [] if checks is None else checks,
    }


class TestInsiderVerdict(unittest.TestCase):

    def test_missing_db_collecting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "missing.db"
            out = iv.evaluate(path, today=date(2027, 1, 5))
        self.assertEqual(out["verdict"], "COLLECTING")
        self.assertEqual(out["counted_months"], 0)
        self.assertEqual(out["next_look"], 12)
        self.assertEqual(out["next_look_month"], "2028-03")
        rendered = iv.text(out)
        self.assertIn("COLLECTING:", rendered)
        self.assertIn("decide nothing", rendered)

    def test_warmup_months_ignored(self):
        warm = _months([500.0, 500.0, 500.0], start="2027-01", positions=80.0)
        counted = _months([100.0, 120.0, 80.0], start="2027-04",
                          positions=40.0)
        out = iv.evaluate_data(_snap(warm + counted), today=date(2027, 7, 2))
        self.assertEqual(out["warmup_months"],
                         ["2027-01", "2027-02", "2027-03"])
        self.assertEqual(out["counted_months"], 3)
        self.assertEqual(out["verdict"], "COLLECTING")
        self.assertEqual(out["looks"], [])

    def test_nothing_judged_before_12_counted_months(self):
        # 11 counted months with extreme positive or negative returns
        hi = _months([300.0, 310.0] * 5 + [305.0], start="2027-04")
        out_hi = iv.evaluate_data(_snap(hi), today=date(2028, 3, 5))
        self.assertEqual(out_hi["counted_months"], 11)
        self.assertEqual(out_hi["verdict"], "COLLECTING")
        self.assertEqual(out_hi["looks"], [])
        self.assertEqual(out_hi["next_look"], 12)
        self.assertEqual(out_hi["next_look_month"], "2028-03")

        lo = _months([-400.0, -390.0] * 5 + [-410.0], start="2027-04")
        out_lo = iv.evaluate_data(_snap(lo), today=date(2028, 3, 5))
        self.assertEqual(out_lo["verdict"], "COLLECTING")
        self.assertEqual(out_lo["looks"], [])

    def test_thin_month_skipped(self):
        rows = _months([100.0, 120.0] * 6, start="2027-04", positions=35.0)
        rows[2]["mean_positions"] = 19.9  # 2027-06 is thin -> skipped
        out = iv.evaluate_data(_snap(rows), today=date(2028, 4, 2))
        self.assertEqual(out["skipped_months"], ["2027-06"])
        self.assertEqual(out["counted_months"], 11)
        self.assertEqual(out["verdict"], "COLLECTING")
        self.assertEqual(out["next_look"], 12)
        self.assertEqual(out["next_look_month"], "2028-04")

    def test_unfrozen_pending_month_waits_for_settlement(self):
        # 13 months: month 3 (2027-06) still unfrozen (complete=False)
        rows = _months([100.0, 120.0] * 6 + [110.0], start="2027-04")
        rows[2]["complete"] = False
        out = iv.evaluate_data(_snap(rows), today=date(2028, 5, 2))
        self.assertEqual(out["pending_months"], ["2027-06"])
        self.assertEqual(out["skipped_months"], [])
        self.assertEqual(out["verdict"], "COLLECTING")
        self.assertEqual(out["looks"], [])
        self.assertIn("Pending months:", iv.text(out))

    def test_look_12_exact_pass_and_double_cost_gate(self):
        # 12 months with mean=100 bp, sd~10 bp -> t ~ 34.6 >= 4.56
        vals = [90.0, 110.0] * 6
        rows_ok = _months(vals, start="2027-04", cost_drag=20.0)
        out_ok = iv.evaluate_data(_snap(rows_ok, _counted_signals(10)),
                                  today=date(2028, 4, 1))
        self.assertEqual(out_ok["verdict"], "PASS")
        self.assertEqual(len(out_ok["looks"]), 1)
        self.assertEqual(out_ok["looks"][0]["months"], 12)
        self.assertEqual(out_ok["looks"][0]["last_month"], "2028-03")
        self.assertIsNone(out_ok["next_look"])

        # Same excess, but double costs push 2x-cost mean to <= 0 -> CONTINUE
        rows_bad = _months(vals, start="2027-04", cost_drag=105.0)
        out_bad = iv.evaluate_data(_snap(rows_bad, _counted_signals(10)),
                                   today=date(2028, 4, 1))
        self.assertEqual(out_bad["verdict"], "CONTINUE")
        self.assertEqual(out_bad["looks"][0]["result"], "CONTINUE")
        self.assertEqual(out_bad["next_look"], 24)
        self.assertEqual(out_bad["next_look_month"], "2029-03")

    def test_no_stop_at_12_and_never_judges_between_looks(self):
        # 18 counted months: first 12 negative (must CONTINUE, not STOP),
        # next 6 huge positive (must NOT trigger PASS before 24)
        vals = [-100.0, -80.0] * 6 + [500.0, 520.0] * 3
        rows = _months(vals, start="2027-04")
        out = iv.evaluate_data(_snap(rows), today=date(2028, 10, 5))
        self.assertEqual(out["counted_months"], 18)
        self.assertEqual(len(out["looks"]), 1)
        self.assertEqual(out["looks"][0]["months"], 12)
        self.assertEqual(out["verdict"], "CONTINUE")
        self.assertEqual(out["next_look"], 24)
        self.assertEqual(out["running"]["counted_months"], 18)

    def test_stop_at_24_halts_further_looks(self):
        # First 12 mildly positive (low t -> CONTINUE); months 13..24 negative
        # -> STOP at 24. Even with 12 great months afterward, stays STOP.
        vals = ([220.0, -160.0] * 6
                + [-200.0, -100.0] * 6
                + [400.0, 420.0] * 6)
        rows = _months(vals, start="2027-04")
        out = iv.evaluate_data(_snap(rows), today=date(2030, 5, 1))
        self.assertEqual(out["verdict"], "STOP")
        self.assertEqual([lk["months"] for lk in out["looks"]], [12, 24])
        self.assertEqual(out["looks"][-1]["result"], "STOP")
        self.assertIsNone(out["next_look"])

    def test_pass_at_60_and_inconclusive_at_60(self):
        # Moderate positive mean with sd such that t < early bars, t >= 2.04
        # at 60: mean=80, sd~295 -> t_60 ~ 2.10 >= 2.04, t_48 ~ 1.88 < 2.28
        pair = [370.0, -210.0]  # mean=80, half-spread=290
        rows_pass = _months(pair * 30, start="2027-04", cost_drag=15.0)
        out_p = iv.evaluate_data(_snap(rows_pass), today=date(2032, 4, 2))
        self.assertEqual(out_p["verdict"], "PASS")
        self.assertEqual(out_p["looks"][-1]["months"], 60)

        # Positive with low t at 12/24/36/48 (CONTINUE), then dips <= 0 at 60
        # -> INCONCLUSIVE (not STOP at 60)
        vals_inc = [220.0, -160.0] * 24 + [-300.0, -200.0] * 6
        rows_inc = _months(vals_inc, start="2027-04", cost_drag=15.0)
        out_i = iv.evaluate_data(_snap(rows_inc), today=date(2032, 4, 2))
        self.assertEqual(out_i["verdict"], "INCONCLUSIVE")
        self.assertEqual(out_i["looks"][-1]["months"], 60)
        self.assertIsNone(out_i["next_look"])

    def test_invalid_below_90pct_coverage_and_dedup(self):
        # Strong PASS returns, but coverage < 90% must return INVALID
        rows = _months([100.0, 110.0] * 6, start="2027-04", cost_drag=10.0)
        sigs = _counted_signals(8, start_day="2027-05-03")
        # Add 1 late eligible signal in signals table
        sigs.append({
            "mode": "forward", "definition": iv.LEDGER_DEFINITION,
            "filed": "2027-06-01", "issuer_cik": "9999999901",
            "in_universe": True, "eligible": True,
            "status": "no_entry", "counted": False,
        })
        # Same missed signal also in quarterly_audit (dedup -> still 1 miss)
        # Plus 1 distinct unknown miss in quarterly_audit -> 8 / 10 = 80% < 90%
        checks = [{
            "day": "2027-04-01",
            "source": "quarterly_audit",
            "comparison": {
                "quarter": "2027 Q2",
                "would_count": [
                    {"filed": "2027-06-01", "issuer_cik": "9999999901",
                     "symbol": "DUP"},
                ],
                "unknown": [
                    {"filed": "2027-06-02", "issuer_cik": "9999999902",
                     "symbol": "UNK"},
                ],
            },
        }]
        out = iv.evaluate_data(_snap(rows, sigs, checks),
                               today=date(2028, 4, 2))
        self.assertEqual(out["verdict"], "INVALID")
        self.assertEqual(out["looks"][0]["coverage_counted"], 8)
        self.assertEqual(out["looks"][0]["coverage_expected"], 10)
        self.assertAlmostEqual(out["looks"][0]["coverage"], 0.8)

        # With 9 counted and 1 miss (90.0% >= 90%) -> PASS
        sigs.append({
            "mode": "forward", "definition": iv.LEDGER_DEFINITION,
            "filed": "2027-05-04", "issuer_cik": "0000000099",
            "in_universe": True, "eligible": True,
            "status": "closed", "counted": True,
        })
        checks[0]["comparison"]["unknown"] = []
        out_ok = iv.evaluate_data(_snap(rows, sigs, checks),
                                  today=date(2028, 4, 2))
        self.assertEqual(out_ok["verdict"], "PASS")
        self.assertAlmostEqual(out_ok["looks"][0]["coverage"], 0.9)

    def test_real_sqlite_readonly_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "insider.db"
            conn = ledger.connect(str(db))
            conn.close()
            out = iv.evaluate(db, today=date(2027, 4, 15))
        self.assertEqual(out["verdict"], "COLLECTING")
        rendered = iv.text(out)
        self.assertIn(iv.RULE_VERSION, rendered)
        self.assertIn("Running figures (decide nothing):", rendered)

    def test_real_ledger_13_counted_months_frozen(self):
        """Build 16 months (3 warm-up + 13 counted) via real ledger calls."""
        syms = [f"S{i:02d}" for i in range(1, 21)]
        sessions = []
        d = date(2026, 12, 1)
        while d <= date(2028, 7, 31):
            if rule.is_session(d):
                sessions.append(d)
            d += timedelta(days=1)

        bars = {}
        for sym in ("IWM", "IJR"):
            bars[sym] = [Bar(day, 100.0, 101.0, 99.0, 100.0, 1e7, 1.0)
                         for day in sessions]
        for sym in syms:
            px, series = 20.0, []
            for day in sessions:
                # Alternating small monthly drift so t_12 < 4.56 -> CONTINUE
                step = 1.0006 if day.month % 2 else 0.9997
                op = px
                px = round(px * step, 6)
                series.append(Bar(day, op, max(op, px), min(op, px),
                                  px, 1e6, 1.0))
            bars[sym] = series

        env_bars = {"source": "yahoo", "bars": bars, "errors": {}}
        members = {s: {"group": "IWM_EXCL", "cik": f"{i + 1:010d}"}
                   for i, s in enumerate(syms)}
        # File every 50 sessions starting 2027-01-04 so all 20 stay open
        # through 2028-04 while all trades close cleanly by mid-2028.
        idx0 = sessions.index(date(2027, 1, 4))
        file_days = [sessions[idx0 + k] for k in range(0, 340, 50)]

        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "insider.db"
            conn = ledger.connect(str(db))
            try:
                for fday in file_days:
                    snap = {"as_of": fday, "members": members, "problems": []}
                    found = []
                    for i, sym in enumerate(syms):
                        acc = f"0000000000-{fday.strftime('%y%m%d')}-{i:04d}"
                        found.append({
                            "form": "4", "accession": acc, "filed": fday,
                            "accepted": f"{fday.isoformat()}T18:00:00-05:00",
                            "issuer_cik": f"{i + 1:010d}", "symbol": sym,
                            "owners": [{"cik": "0000009999", "name": "CEO",
                                        "officer": True, "director": False}],
                            "trades": [{"code": "P", "acquired": "A",
                                        "shares": 10000, "price": 20.0}],
                        })
                    now = datetime(fday.year, fday.month, fday.day,
                                   22, 30, tzinfo=rule.ET)
                    ledger.record(conn, found, snap, env_bars, now)
                end_day = date(2028, 7, 31)
                end_now = datetime(2028, 7, 31, 17, 0, tzinfo=rule.ET)
                ledger.enter(conn, env_bars, end_day, end_now)
                ledger.close(conn, env_bars, end_day, end_now)
                ledger.benchmark(conn, env_bars, end_now)
            finally:
                conn.close()

            out = iv.evaluate(db, today=date(2028, 5, 5))

        self.assertEqual(out["warmup_months"],
                         ["2027-01", "2027-02", "2027-03"])
        self.assertEqual(out["counted_months"], 13)
        self.assertEqual(out["pending_months"], [])
        self.assertEqual(len(out["looks"]), 1)
        self.assertEqual(out["looks"][0]["months"], 12)
        self.assertEqual(out["looks"][0]["last_month"], "2028-03")
        self.assertEqual(out["verdict"], "CONTINUE")
        self.assertEqual(out["running"]["counted_months"], 13)


if __name__ == "__main__":
    unittest.main()
