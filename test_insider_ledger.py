"""Offline day-by-day replay. The forward clock is moved into development."""
import json
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

import insider_ledger as book
import insider_rule as rule
from test_insider_rule import D, bar, filing, window


def evening(day):
    return rule.at_close(day).replace(hour=22, minute=20)


def sessions(start, count):
    days = []
    for _ in range(count):
        start = rule.entry_day(start)
        days.append(start)
    return days


DAYS = sessions(D, 80)
ENTRY = DAYS[0]
END = DAYS[59]
SNAP = dict(as_of=D, members={"TEST": dict(group="IJH_IJR", cik="10")})


def bars(n, source="yahoo", stock=None, errors=None):
    series = window() + [bar(day) for day in DAYS[:n]]
    return dict(source=source, errors=errors or {},
                bars=dict(IWM=series, IJR=series,
                          TEST=series if stock is None else stock))


class Ledger(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "paper book.db"
        self.conn = book.connect(self.path)
        self.addCleanup(self.conn.close)
        self.start = patch.object(rule, "START", D)
        self.start.start()
        self.addCleanup(self.start.stop)

    def record(self, found=None, snap=SNAP, data=None, now=None,
               mode="forward"):
        return book.record(self.conn, found or [filing()], snap,
                           data or bars(0), now or evening(D), mode)

    def run_day(self, n, data=None):
        today = DAYS[n - 1]
        now = evening(today)
        data = data or bars(n)
        book.enter(self.conn, data, today, now)
        book.close(self.conn, data, today, now)
        return book.benchmark(self.conn, data, now=now)

    def read(self):
        return book.read(self.path)

    def one(self):
        row, = self.read()["signals"]
        return row

    def test_listing_and_late_information(self):
        c, t = self.conn, evening(D)
        a, b = filing(usd=48_000), filing(accession="b", usd=52_000)
        book.listed(c, D, "latest_feed", [a], t, complete=False)
        book.fetched(c, D, a, a, None, t)
        self.assertEqual(book.form(c, D, SNAP, bars(0), t), [])
        book.listed(c, D, "daily_index", [a, b], t)
        self.assertEqual(book.form(c, D, SNAP, bars(0), t), [])
        self.assertEqual(book.sightings(c, D), {
            "latest_feed": ["a"], "daily_index": ["a", "b"]})
        row, = book.waiting(c, D)
        self.assertEqual(row["accession"], "b")
        book.fetched(c, D, row, b, None, t)
        signal, = book.form(c, D, SNAP, bars(0), t)
        self.assertEqual(signal["usd"], 100_000)
        self.assertEqual(book.last_complete(c, "daily_index"), D)
        other = filing(symbol="NEW", issuer="3", accession="c")
        t = rule.at_open(ENTRY) + timedelta(minutes=1)
        book.listed(c, D, "full_text", [other], t)
        self.assertEqual(book.fetched(c, D, other, other, None, t), [])
        self.assertEqual(book.form(c, D, SNAP, bars(0), t), [])
        self.assertEqual(len(book.progress(c, D)["purchases"]), 3)
        self.assertEqual(self.one()["usd"], 100_000)
        row = c.execute("""
            SELECT comparison FROM source_checks WHERE source='late_signal'
            """).fetchone()
        self.assertEqual(json.loads(row[0])["symbol"], "NEW")
        check = self.read()["source_checks"][-1]
        self.assertEqual(check["source"], "late_signal")
        self.assertFalse(check["comparison"]["in_universe"])
        self.assertNotIn("source_checks", book.page(self.path, t))

    def test_morning_filing_is_timely_and_screened_after_prices(self):
        c = self.conn
        night = evening(D)
        morning = rule.at_open(ENTRY) - timedelta(hours=3)
        a = filing(usd=45_000)
        b = filing(usd=55_000, accession="b")
        book.listed(c, D, "full_text", [a], night)
        self.assertEqual(book.fetched(c, D, a, a, None, night), [])
        self.assertEqual(book.form(c, D, SNAP, {}, night), [])
        book.listed(c, D, "daily_index", [a, b], morning)
        row, = book.fetched(c, D, b, b, None, morning)
        self.assertFalse(row["late"])
        self.assertEqual(row["entry_day"], str(ENTRY))
        self.assertEqual(row["added_after_first_listing"], morning.isoformat())
        self.assertEqual(row["recorded_at"], morning.isoformat())
        self.assertEqual(row["usd"], 100_000)
        self.assertIsNone(row["eligible"])
        self.assertTrue(row["in_universe"])
        self.assertEqual(book.fetched(c, D, b, b, None, morning), [])
        self.assertEqual(book.form(c, D, SNAP, bars(0), morning), [])
        self.assertTrue(book.progress(c, D)["signals"][0]["eligible"])
        self.assertFalse(self.read()["source_checks"])
        self.run_day(1)
        self.assertTrue(self.one()["counted"])

    def test_morning_update_is_annotation_only(self):
        self.record()
        c = self.conn
        morning = rule.at_open(ENTRY) - timedelta(hours=3)

        def dump_signal():
            return repr(tuple(c.execute("SELECT * FROM signals").fetchone()))

        before = dump_signal()
        b = filing(accession="b", usd=80_000)
        book.listed(c, D, "daily_index", [b], morning)
        self.assertEqual(book.fetched(c, D, b, b, None, morning), [])
        self.assertEqual(dump_signal(), before)
        note = self.one()["later_filing:b"]
        self.assertEqual(note["accession"], "b")
        self.assertEqual(note["usd"], 180_000)
        self.assertEqual(note["buyer"], "Owner")
        self.assertFalse(self.read()["source_checks"])
        self.assertEqual(self.one()["usd"], 100_000)

    def test_night_and_morning_produce_the_same_positions(self):
        first = filing()
        more = filing(accession="b", issuer="11", symbol="NEW")
        morning = rule.at_open(ENTRY) - timedelta(hours=3)
        self.record([first])
        fresh, = self.record([more], now=morning)
        self.assertFalse(fresh["late"])

        def keys(rows):
            return {(r["filed"], r["issuer_cik"], r["entry_day"], r["late"])
                    for r in rows}

        split = keys(self.read()["signals"])
        self.assertEqual(len(split), 2)
        self.conn = book.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.assertEqual(keys(self.record([first, more])), split)

    def test_extra_at_the_open_is_late(self):
        self.record()
        other = filing(accession="b", issuer="11", symbol="NEW")
        self.assertEqual(self.record([other], now=rule.at_open(ENTRY)), [])
        self.assertEqual(len(self.read()["signals"]), 1)
        self.assertEqual(self.read()["source_checks"][0]["source"],
                         "late_signal")

    def test_failed_and_non_form_rows_do_not_drop_other_purchases(self):
        c, t = self.conn, evening(D)
        a, b, other = filing(), filing(accession="b"), filing(accession="c")
        book.listed(c, D, "full_text", [a, b, other], t)
        book.fetched(c, D, a, a, None, t)
        book.fetched(c, D, other, None, None, t)
        for attempt in range(3):
            row, = book.waiting(c, D)
            self.assertEqual(row["attempts"], attempt)
            book.fetched(c, D, b, None, "timeout", t)
        self.assertEqual(book.waiting(c, D), [])
        self.assertEqual(book.progress(c, D)["failed"], 1)
        self.assertEqual(len(book.form(c, D, SNAP, bars(0), t)), 1)
        self.assertIn("timeout", self.read()["problems"][0])

    def test_two_buyers_then_repeat_while_open(self):
        second = filing(owner="25", accession="b", usd=130_000)
        row, = self.record([filing(), second])
        self.assertEqual(row["buyers_30d"], 2)
        self.assertEqual(row["owner_cik"], "0000000025")
        self.assertEqual(row["title"], "CFO")
        self.assertTrue(row["indirect"] and row["plan"])
        self.assertEqual(row["hours_to_open"], 40.5)
        self.run_day(1)
        self.record([filing(ENTRY, accession="c")],
                    dict(SNAP, as_of=ENTRY), bars(1), evening(ENTRY))
        self.run_day(2)
        view = self.read()
        self.assertEqual(view["counts"]["counted"], 2)
        month, = view["monthly"]
        self.assertEqual(month["active_days"], 2)
        self.assertAlmostEqual(month["excess_bp"], -5)

    def test_snapshot_and_screen_retry_but_no_future_information(self):
        now = rule.at_close(D) - timedelta(minutes=1)
        before = dict(filing(), accepted=str(now))
        row, = self.record([before], SNAP, bars(70), now)
        self.assertIsNone(row["eligible"])
        self.assertIsNone(row["in_universe"])
        last = self.conn.execute("SELECT max(day) FROM prices").fetchone()[0]
        self.assertLess(last, str(D))
        self.record(data=bars(70))
        row = self.one()
        self.assertTrue(row["eligible"])
        self.assertTrue(row["in_universe"])
        self.assertEqual(row["screened_at"], evening(D).isoformat())
        self.assertEqual(row["recorded_at"], now.isoformat())
        self.assertEqual(row["entry_day"], "2023-07-05")
        self.assertIsNone(row["entry_price"])

    def test_acceptance_and_late_cutoff(self):
        self.assertEqual(self.record(now=rule.at_close(D)), [])
        t = rule.at_open(ENTRY)
        row, = self.record(now=t)
        self.assertTrue(row["late"])
        self.run_day(1)
        self.assertFalse(self.one()["counted"])

    def test_unknown_before_listing_and_day_specific_eligibility(self):
        self.record()
        c = self.conn
        self.assertIsNone(book.eligibility(c, "TEST", D, rule.at_open(D)))
        self.assertTrue(book.eligibility(c, "TEST", D, evening(D)))
        self.assertIsNone(book.eligibility(c, "UNKNOWN", D, evening(D)))
        self.run_day(1)
        with self.assertRaises(sqlite3.IntegrityError):
            c.execute("UPDATE signals SET entry_price=1")

    def test_non_session_and_unknown_universe(self):
        holiday = date(2023, 7, 4)
        row, = self.record([filing(holiday)], None, now=evening(holiday))
        self.assertEqual(row["entry_day"], str(ENTRY))
        self.assertIsNone(row["in_universe"])
        self.run_day(6)
        self.assertIn("unknown_universe", self.one())
        self.assertIn("universe membership unknown: no dated holdings",
                      book.text(self.read()))
        book.store(self.conn, {}, SNAP, evening(DAYS[7]))
        self.run_day(8)
        self.assertIsNone(self.one()["in_universe"])

    def test_raw_exchange_prefix_uses_normalised_symbol(self):
        data = bars(0)
        data["bars"]["SVC"] = data["bars"].pop("TEST")
        snap = dict(SNAP, members={"SVC": dict(group="IWM_EXCL", cik="10")})
        parsed = dict(filing(symbol="SVC"), symbol_raw="NASDAQ:SVC")
        row, = self.record([parsed], snap=snap, data=data)
        self.assertEqual(row["symbol"], "SVC")
        self.assertEqual(row["filing_symbol"], "NASDAQ:SVC")
        self.assertTrue(row["eligible"])
        self.assertTrue(row["in_universe"])
        data = bars(1)
        data["bars"]["SVC"] = data["bars"].pop("TEST")
        self.run_day(1, data)
        self.assertTrue(self.one()["counted"])
        self.assertEqual(self.one()["entry_price"], 10)

    def test_missing_symbol_match_and_multiple_classes(self):
        member = dict(group="IJH_IJR", cik="0000000010")
        snap = dict(SNAP, members={"TEST-B": member, "TEST": member})
        self.assertEqual(book.resolve(snap, "TEST-B", "10"),
                         ("TEST-B", True, "symbol"))
        self.assertEqual(book.resolve(snap, None, "10"),
                         ("TEST", True, "cik"))
        row, = self.record([filing(symbol=None)], snap=snap)
        self.assertEqual(row["symbol"], "TEST")
        self.assertEqual(row["resolved_by"], "cik")
        self.assertTrue(row["in_universe"])
        self.run_day(1)
        self.assertTrue(self.one()["counted"])

    def test_missing_and_nonmember_tickers_are_recorded(self):
        blank = dict(filing(symbol=None, issuer="23"), symbol_raw="NONE")
        outside = filing(symbol="XYZ", issuer="24", accession="b")
        one, two = self.record([blank, outside])
        self.assertEqual(one["filing_symbol"], "NONE")
        self.assertIsNone(one["symbol"])
        self.assertFalse(one["in_universe"])
        self.assertEqual(two["symbol"], "XYZ")
        self.assertFalse(two["in_universe"])
        self.run_day(6)
        self.assertFalse(self.read()["signals"][0]["priced"])

    def test_cik_wins_when_ticker_identifies_a_different_member(self):
        members = dict(SNAP["members"], OLD=dict(group="IWM_EXCL", cik="9"))
        snap = dict(SNAP, members=members)
        row, = self.record([filing(symbol="OLD")], snap=snap)
        self.assertEqual(row["symbol"], "TEST")
        self.assertEqual(row["filing_symbol"], "OLD")
        self.assertEqual(row["resolved_by"], "cik")
        self.assertEqual(row["group_name"], "IJH_IJR")
        self.run_day(1)
        self.assertTrue(self.one()["counted"])

    def test_keep_member_ticker_if_no_cik_match_exists(self):
        row, = self.record([filing(issuer="99")])
        self.assertEqual(row["symbol"], "TEST")
        self.assertTrue(row["in_universe"])
        self.assertEqual(row["cik_mismatch"],
                         {"issuer_cik": "99", "member_cik": "10"})
        self.run_day(1)
        self.assertTrue(self.one()["counted"])

    def test_late_cik_before_entry_supplies_prices_not_a_new_symbol(self):
        row, = self.record([filing(symbol="OLD")], snap=None)
        self.assertEqual(row["symbol"], "OLD")
        book.store(self.conn, {}, SNAP, rule.at_open(ENTRY))
        pending, = book.pending(self.conn)
        self.assertEqual(pending["pricing_symbol"], "TEST")
        self.assertEqual(pending["symbol"], "OLD")
        self.run_day(1)
        self.assertTrue(self.one()["counted"])
        self.run_day(65)
        closed = self.one()
        self.assertEqual(closed["symbol"], "OLD")
        self.assertEqual(closed["entry_price"], 10)
        self.assertEqual(closed["reason"], "hold")
        self.assertEqual(closed["delay_5"]["net_bp"], -10)

    def test_late_cik_does_not_switch_an_entered_position(self):
        self.record(snap=None)
        self.run_day(1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conn.execute("""
                INSERT INTO annotations VALUES (1,'pricing_symbol','"NEW"',?)
                """, (evening(ENTRY).isoformat(),))
        new = dict(SNAP, members={"NEW": dict(group="IWM_EXCL", cik="10")})
        book.store(self.conn, {}, new, evening(DAYS[1]))
        self.run_day(60)
        closed = self.one()
        self.assertEqual(closed["ticker_mismatch"], "NEW")
        self.assertNotIn("pricing_symbol", closed)
        self.assertEqual(closed["reason"], "hold")
        self.assertFalse(closed["counted"])

    def test_late_cik_cannot_reopen_no_entry(self):
        self.record([filing(symbol=None)], snap=None)
        self.run_day(6)
        book.store(self.conn, {}, SNAP, evening(DAYS[7]))
        row = self.one()
        self.assertEqual(row["ticker_mismatch"], "TEST")
        self.assertNotIn("pricing_symbol", row)
        self.assertEqual(row["status"], "no_entry")

    def test_api_failure_retries_then_times_out(self):
        self.record()
        self.run_day(1, bars(1, errors={"TEST": "timeout"}))
        self.assertEqual(self.one()["status"], "open")
        self.run_day(5, bars(5, errors={"TEST": "timeout"}))
        self.assertEqual(self.one()["status"], "open")
        self.run_day(6, bars(6, errors={"TEST": "timeout"}))
        row = self.one()
        self.assertEqual(row["status"], "no_entry")
        self.assertEqual(row["reason"], "no_price")
        self.assertFalse(row["priced"])
        self.assertFalse(row["counted"])
        self.run_day(7)
        self.assertEqual(self.one(), row)

    def test_missing_entry_and_no_bars(self):
        self.record(data=bars(0, stock=[]))
        self.assertIsNone(self.one()["eligible"])
        self.run_day(1, bars(1, stock=[]))
        self.assertEqual(self.one()["status"], "open")
        self.run_day(6, bars(6, stock=[]))
        self.assertEqual(self.one()["status"], "no_entry")
        self.assertIn("screen unknown: need 20 complete sessions",
                      book.text(self.read()))

    def test_lagging_entry_recovers_original_open(self):
        self.record()
        self.run_day(1, bars(1, stock=window()))
        self.assertEqual(self.one()["status"], "open")
        self.run_day(2, bars(2, stock=[], errors={"TEST": "no bars"}))
        self.assertEqual(self.one()["status"], "open")
        self.run_day(3, bars(3, stock=[bar(ENTRY, 12), bar(DAYS[2], 20)]))
        self.assertEqual(self.one()["entry_price"], 12)

    def test_batch_price_storage_and_early_close(self):
        self.record(data=bars(0), now=evening(D))
        c, now = self.conn, evening(ENTRY)
        book.store(c, bars(1), now=now)
        result, = book.enter(c, {}, ENTRY, now)
        self.assertEqual(result["shares"], 100)
        self.assertEqual(result["entry_source"], "yahoo")
        self.assertEqual(self.one()["mark_day"], str(ENTRY))

    def test_no_entry_close_guard_or_backdated_exit(self):
        self.record()
        stock = [bar(d, 10 if i < 30 else 16)
                 for i, d in enumerate(DAYS[:60])]
        stock[0] = bar(ENTRY, close=100)
        stock[15] = bar(DAYS[15], close=0)
        del stock[19]
        self.run_day(1, bars(1, stock=stock))
        self.assertEqual(self.one()["status"], "entered")
        self.run_day(59, bars(59, stock=stock))
        self.assertEqual(self.one()["status"], "entered")
        self.run_day(60, bars(60, stock=stock))
        row = self.one()
        self.assertEqual(row["exit_day"], str(END))
        self.assertEqual(row["exit_price"], 16)
        self.assertAlmostEqual(row["net_bp"], 5990)
        self.assertIn("large_move", row)
        self.assertIn("missing_or_bad_bar", row)
        note = (f"TEST (filed {D}): no usable price on "
                f"{row['missing_or_bad_bar']}")
        self.assertIn(note, book.page(self.path, evening(END))["problems"])
        self.assertIn(note, book.text(self.read()))

    def test_takeover_waits_until_five_sessions_after_due(self):
        self.record()
        self.run_day(1)
        stock = [bar(d) for d in DAYS[:10]]
        stock[-1] = bar(DAYS[9], 12)
        self.run_day(14, bars(14, stock=stock))
        self.assertEqual(self.one()["status"], "entered")
        self.run_day(15, bars(15, stock=stock, errors={"TEST": "timeout"}))
        self.assertEqual(self.one()["status"], "entered")
        self.run_day(64, bars(64, stock=stock))
        self.assertEqual(self.one()["status"], "entered")
        data = bars(65, stock=stock)
        data["bars"]["IWM"][-1] = bar(DAYS[64], 30)
        self.run_day(65, data)
        row = self.one()
        self.assertEqual(row["reason"], "bars_stopped")
        self.assertEqual(row["missing_sessions"], 50)
        self.assertEqual(row["exit_day"], str(DAYS[9]))
        self.assertAlmostEqual(row["net_bp"], 1990)
        self.assertEqual(row["iwm_bp"], 0)
        july, august, sept = self.read()["monthly"][:3]
        self.assertEqual(july["active_days"], 10)
        self.assertEqual(august["mean_positions"], 0)
        self.assertAlmostEqual(august["excess_bp"], 0)
        self.assertAlmostEqual(sept["excess_bp"], -5)
        self.assertTrue(sept["complete"])

    def test_catch_up_and_daily_both_hold_through_a_seven_day_halt(self):
        self.record()
        stock = [bar(d, 10 if i < 10 else 20)
                 for i, d in enumerate(DAYS) if not 10 <= i < 17]
        self.run_day(74, bars(74, stock=stock))
        expected = self.one()
        self.assertEqual(expected["exit_day"], str(END))
        self.assertEqual(expected["reason"], "hold")
        self.assertAlmostEqual(expected["net_bp"], 9990)
        self.path = self.path.with_name("daily.db")
        self.conn = book.connect(self.path)
        self.addCleanup(self.conn.close)
        self.record()
        for day in range(1, 75):
            self.run_day(day, bars(day, stock=stock))
        for field in ("exit_day", "reason", "net_bp", "iwm_bp"):
            self.assertEqual(expected[field], self.one()[field])

    def test_invalid_final_bar_not_an_exit(self):
        self.record()
        stock = [bar(d) for d in DAYS]
        stock[59] = bar(DAYS[59], close=0)
        self.run_day(60, bars(60, stock=stock))
        self.assertEqual(self.one()["status"], "entered")
        self.run_day(64, bars(64, stock=stock))
        self.assertEqual(self.one()["status"], "entered")
        self.assertFalse(self.read()["monthly"][2]["complete"])
        self.run_day(65, bars(65, stock=stock))
        self.assertEqual(self.one()["exit_day"], str(DAYS[58]))
        self.assertEqual(self.one()["reason"], "bad_price")

    def test_late_correction_on_day_64_is_used(self):
        self.record()
        self.run_day(60, bars(60, stock=[bar(d) for d in DAYS[:59]]))
        self.assertEqual(self.one()["status"], "entered")
        self.run_day(64)
        self.assertEqual(self.one()["exit_day"], str(END))
        self.assertEqual(self.one()["reason"], "hold")

    def test_stale_delayed_window_is_not_a_halt(self):
        self.record()
        self.run_day(60)
        data = bars(75)
        del data["bars"]["TEST"]
        self.run_day(75, data)
        self.assertNotIn("delay_1", self.one())
        self.assertNotIn("delay_5", self.one())

    def test_short_detector_window_does_not_hide_a_valid_entry_bar(self):
        self.record()
        self.run_day(45)
        now = evening(DAYS[44]) + timedelta(minutes=5)
        narrow = bars(45, stock=[bar(d) for d in DAYS[25:45]])
        book.store(self.conn, narrow, now=now)
        retry = dict(bars={}, errors={"TEST": "no bars"}, source="yahoo")
        book.close(self.conn, retry, DAYS[44], now)
        self.assertNotIn("missing_or_bad_bar", self.one())
        self.run_day(60)
        self.assertEqual(self.one()["reason"], "hold")

    def test_split_factors_costs_and_all_three_benchmarks(self):
        self.record(data=bars(0, "alpaca"))
        self.run_day(1, bars(1, "alpaca"))
        stock = window() + [bar(d) for d in DAYS[:60]]
        stock = [b._replace(factor=.5) if b.day < DAYS[9] else
                 bar(b.day, 5) for b in stock]
        self.assertEqual(self.run_day(60, bars(60, "alpaca", stock)), 3)
        row = self.one()
        self.assertEqual(row["gross_bp"], 0)
        self.assertEqual(row["net_bp"], -10)
        self.assertEqual(row["entry_factor"], .5)
        self.assertEqual(row["exit_factor"], 1)
        self.assertEqual(row["pnl_usd"], -1)
        self.assertEqual(row["ew_bp"], 0)
        self.assertEqual(row["ijr_bp"], 0)
        self.assertEqual(row["excess_bp"], -10)
        self.assertNotIn("delay_1", row)
        self.run_day(61)
        self.assertEqual(self.one()["delay_1"]["exit_day"], str(DAYS[60]))
        self.assertNotIn("delay_5", self.one())
        self.run_day(65)
        self.assertEqual(self.one()["delay_5"]["exit_day"], str(DAYS[64]))
        self.assertEqual(self.one()["delay_5"]["iwm_bp"], 0)
        self.assertEqual(self.one()["gross_bp"], 0)

    def test_backfill_never_in_forward(self):
        self.record(mode="backfill")
        self.run_day(60)
        data = self.read()
        self.assertEqual(data["counts"]["backfill"], 1)
        self.assertEqual(data["counts"]["counted"], 0)
        self.assertEqual(data["closed"], [])
        self.assertFalse(any(m["active_days"] for m in data["monthly"]))
        self.assertIsNone(self.one()["ew_bp"])
        self.assertIn("Backfill: 1", book.text(data))

    def test_automatic_backfill(self):
        with patch.object(rule, "START", date(2023, 8, 1)):
            row, = self.record()
            self.assertEqual(row["mode"], "backfill")

    def test_monthly_first_day_and_last_day_costs(self):
        self.record()
        data = bars(60)
        data["bars"]["IWM"][19] = bar(D, 8)
        data["bars"]["TEST"][20] = bar(ENTRY, 10, open=8)
        self.run_day(60, data)
        view = self.read()
        july, august, sept = view["monthly"]
        self.assertAlmostEqual(july["port_bp"], 2495)
        self.assertAlmostEqual(july["iwm_bp"], 2500)
        self.assertAlmostEqual(july["excess_bp"], -5)
        self.assertAlmostEqual(july["double_bp"], -10)
        self.assertAlmostEqual(august["excess_bp"], 0)
        self.assertAlmostEqual(sept["excess_bp"], -5)
        self.assertFalse(sept["complete"])
        self.assertTrue(july["warmup"])
        self.assertEqual(view["months"], 0)
        self.assertIsNone(view["mean_excess_bp"])

    def test_completed_month_never_changes_when_prices_are_revised(self):
        self.record()
        with patch.object(book, "FIRST_MONTH", "2023-07"), \
                patch.object(book, "MIN_POSITIONS", 1):
            self.run_day(45)
            view = self.read()
            self.assertEqual(view["months"], 1)
            self.assertEqual(view["monthly"][1]["mean_positions"], 1)
            self.assertEqual(view["mean_excess_bp"], 0)
            revised = [bar(day, 10 if i < 27 else 20)
                       for i, day in enumerate(DAYS)]
            self.run_day(60, bars(60, stock=revised))
            self.assertEqual(self.read()["monthly"][1], view["monthly"][1])
            with self.assertRaises(sqlite3.IntegrityError):
                self.conn.execute("UPDATE months SET figures='{}'")

    def test_bulk_coverage_and_last_available_close(self):
        extra = [f"X{i}" for i in range(19)]
        members = dict(SNAP["members"], **dict.fromkeys(extra, "IJH_IJR"))
        self.record(snap=dict(SNAP, members=members))
        data = bars(60, source="alpaca")
        for symbol in extra:
            data["bars"][symbol] = data["bars"]["TEST"]
        data["bars"]["X1"] = window() + [bar(ENTRY), bar(DAYS[3], 11)]
        data["bars"]["X2"] = window()
        self.run_day(60, data)
        row = self.one()
        self.assertEqual(row["ew_members"], 19)
        self.assertEqual(row["ew_coverage"], .95)
        self.assertEqual(row["ew_screened"], 1)
        self.assertAlmostEqual(row["ew_bp"], 1000 / 19)

    def test_incomplete_coverage_is_unknown(self):
        snap = dict(SNAP, members={"TEST": "IJH_IJR", "XYZ": "IWM_EXCL"})
        self.record(snap=snap)
        self.run_day(60, bars(60, source="alpaca"))
        row = self.one()
        self.assertIsNone(row["ew_bp"])
        self.assertEqual(row["ew_incomplete"]["ew_screened"], .5)

    def test_replay_dump_and_sql_immutability(self):
        c, t = self.conn, evening(D)

        def replay():
            found = filing()
            book.record_scan(c, D, "daily_index", [found], [], t)
            book.listed(c, D, "daily_index", [found], t)
            book.fetched(c, D, found, found, None, t)
            book.check(c, D, "full_text", {"agree": 1}, t)
            book.form(c, D, SNAP, bars(0), t)
            self.record()
            for n in range(1, 66):
                self.run_day(n)
            return "\n".join(c.iterdump()).encode()

        before = replay()
        self.assertEqual(before, replay())
        self.assertEqual(before, replay())
        self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0],
                         "ok")
        for statement in ("UPDATE signals SET gross_bp=1",
                          "DELETE FROM signals",
                          "UPDATE annotations SET value='0'",
                          "DELETE FROM prices"):
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute(statement)
        self.assertEqual(before, "\n".join(c.iterdump()).encode())
        json.dumps(book.page(self.path, evening(END)), allow_nan=False)

    def test_empty_read_and_pass_state(self):
        path = self.path.with_name("new.db")
        self.assertFalse(book.read(path)["signals"])
        self.assertFalse(path.exists())
        self.assertEqual(book.state(self.conn, "queue"), {})
        book.save(self.conn, "queue", {"job": str(D)})
        self.assertEqual(book.state(self.conn, "queue")["job"], str(D))
