"""Tests for sina_compare (mocked fetchers, no network)."""
import json
import os
import tempfile
import unittest
from datetime import date, datetime

from scanner import Bar
from sina_compare import (ET, compare_session, connect, cumulative_sessions,
                          error_record, parse_sina_jsonp, run_comparison,
                          sina_rows_to_bars, store_record)

DAY = date(2026, 12, 24)  # early close 13:00 ET, 42 expected bars
CLOSE = 13 * 60


def bar(minute, close=100.0, volume=1000.0, day=DAY):
    return Bar(ts=datetime(day.year, day.month, day.day,
                           minute // 60, minute % 60, tzinfo=ET),
               open=close, high=close + 1, low=close - 1, close=close,
               volume=volume)


def grid_bars(skip=(), **kw):
    return [bar(m, **kw) for m in range(9 * 60 + 30, CLOSE, 5)
            if m not in skip]


class TestParse(unittest.TestCase):
    def test_jsonp_with_junk_prefix(self):
        payload = ('/*<script>location.href=\'//sina.com\';</script>*/\n'
                   'var _x=([{"d":"2026-12-24 09:35:00","o":"737.0",'
                   '"h":"738.0","l":"736.0","c":"737.38","v":"123",'
                   '"a":"456"}]);')
        rows = parse_sina_jsonp(payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["c"], "737.38")

    def test_jsonp_garbage_raises(self):
        with self.assertRaises(ValueError):
            parse_sina_jsonp("<html>blocked</html>")

    def test_end_stamp_becomes_open(self):
        rows = [{"d": "2026-12-24 09:35:00", "o": "1", "h": "2",
                 "l": "0.5", "c": "1.5", "v": "10"}]
        bars = sina_rows_to_bars(rows)
        self.assertEqual(len(bars), 1)
        self.assertEqual((bars[0].ts.hour, bars[0].ts.minute), (9, 30))
        self.assertEqual(bars[0].ts.tzinfo, ET)

    def test_last_regular_bar_and_early_close_extra(self):
        rows = [
            {"d": "2026-12-24 13:00:00", "o": "1", "h": "2", "l": "0.5",
             "c": "1.5", "v": "10"},   # open 12:55, last regular bar
            {"d": "2026-12-24 13:05:00", "o": "1", "h": "2", "l": "0.5",
             "c": "1.5", "v": "10"},   # open 13:00, early-close extra
            {"d": "2026-12-24 09:30:00", "o": "1", "h": "2", "l": "0.5",
             "c": "1.5", "v": "10"},   # open 09:25, premarket: dropped
            {"d": "2026-12-24 16:05:00", "o": "1", "h": "2", "l": "0.5",
             "c": "1.5", "v": "10"},   # open 16:00: dropped
        ]
        bars = sina_rows_to_bars(rows)
        opens = [(b.ts.hour, b.ts.minute) for b in bars]
        self.assertEqual(opens, [(12, 55), (13, 0)])

    def test_malformed_rows_skipped(self):
        rows = [{"d": "nope"}, {"o": "1"},
                {"d": "2026-12-24 09:35:00", "o": "-1", "h": "2",
                 "l": "0.5", "c": "1.5", "v": "10"},
                {"d": "2026-12-24 09:40:00", "o": "1", "h": "2",
                 "l": "0.5", "c": "1.5", "v": ""}]
        bars = sina_rows_to_bars(rows)
        self.assertEqual(len(bars), 1)
        self.assertEqual(bars[0].volume, 0.0)


class TestCompare(unittest.TestCase):
    def test_identical_series(self):
        rec = compare_session("SPY", DAY, grid_bars(), grid_bars(),
                              close_minutes=CLOSE)
        self.assertEqual(rec["expected_bars"], 42)
        self.assertEqual(rec["matched_bars"], 42)
        self.assertEqual(rec["max_abs_diff_close"], 0.0)
        self.assertEqual(rec["vol_ratio_median"], 1.0)
        self.assertEqual(rec["tail_lag_minutes"], 0)
        self.assertEqual((rec["yahoo_last"], rec["sina_last"]),
                         ("12:55", "12:55"))

    def test_diffs_and_volume_ratio(self):
        yahoo = grid_bars(close=100.0, volume=1000.0)
        sina = grid_bars(close=100.10, volume=500.0)
        rec = compare_session("SPY", DAY, yahoo, sina,
                              close_minutes=CLOSE)
        self.assertAlmostEqual(rec["max_abs_diff_close"], 0.10)
        self.assertAlmostEqual(rec["med_abs_diff_close"], 0.10)
        self.assertAlmostEqual(rec["max_rel_diff_close"], 0.001)
        self.assertAlmostEqual(rec["vol_ratio_median"], 0.5)
        self.assertAlmostEqual(rec["vol_ratio_total"], 0.5)

    def test_missing_bars_each_side_and_gaps(self):
        yahoo = grid_bars(skip=(600, 605))          # Yahoo missing 2
        sina = grid_bars(skip=(570,))               # Sina missing open
        sina.append(bar(13 * 60))                   # early-close extra
        yahoo.append(bar(13 * 60, volume=0))        # closing print
        rec = compare_session("SPY", DAY, yahoo, sina,
                              close_minutes=CLOSE)
        self.assertEqual(rec["yahoo_bars"], 40)
        self.assertEqual(rec["sina_bars"], 41)
        self.assertEqual(rec["matched_bars"], 39)
        self.assertEqual(rec["yahoo_only_bars"], 1)   # 09:30
        self.assertEqual(rec["sina_only_bars"], 2)    # 10:00, 10:05
        self.assertEqual(rec["yahoo_gaps"], 2)
        self.assertEqual(rec["sina_gaps"], 1)
        self.assertEqual(rec["yahoo_off_grid"], 1)
        self.assertEqual(rec["sina_off_grid"], 1)
        self.assertEqual(rec["detail"]["sina_gap_minutes"], [570])

    def test_duplicates_counted_first_wins(self):
        sina = grid_bars() + [bar(570, close=999.0)]
        rec = compare_session("SPY", DAY, grid_bars(), sina,
                              close_minutes=CLOSE)
        self.assertEqual(rec["sina_duplicates"], 1)
        self.assertEqual(rec["max_abs_diff_close"], 0.0)

    def test_tail_lag(self):
        sina = [b for b in grid_bars()
                if b.ts.hour * 60 + b.ts.minute <= 12 * 60 + 40]
        rec = compare_session("SPY", DAY, grid_bars(), sina,
                              close_minutes=CLOSE)
        self.assertEqual(rec["tail_lag_minutes"], 15)
        self.assertEqual(rec["sina_last"], "12:40")

    def test_depth_counts_distinct_sessions(self):
        sina = grid_bars() + grid_bars()
        sina += [bar(570, day=date(2026, 12, 23)),
                 bar(570, day=date(2026, 12, 22))]
        rec = compare_session("SPY", DAY, grid_bars(), sina,
                              close_minutes=CLOSE)
        self.assertEqual(rec["sina_depth_sessions"], 3)
        self.assertEqual(rec["sina_first_date"], "2026-12-22")
        self.assertEqual(rec["sina_last_date"], "2026-12-24")

    def test_no_matched_bars_gives_none_diffs(self):
        rec = compare_session("SPY", DAY, [], grid_bars(),
                              close_minutes=CLOSE)
        self.assertEqual(rec["matched_bars"], 0)
        self.assertIsNone(rec["max_abs_diff_close"])
        self.assertIsNone(rec["vol_ratio_median"])
        self.assertIsNone(rec["tail_lag_minutes"])


class TestStorageAndRun(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        os.unlink(self.db)

    def tearDown(self):
        if os.path.exists(self.db):
            os.unlink(self.db)

    def test_store_idempotent_per_session_symbol(self):
        conn = connect(self.db)
        rec = compare_session("SPY", DAY, grid_bars(), grid_bars(),
                              close_minutes=CLOSE)
        store_record(conn, rec, run_at_utc="2026-12-26T00:00:00+00:00")
        rec2 = dict(rec, matched_bars=41)
        store_record(conn, rec2, run_at_utc="2026-12-26T01:00:00+00:00")
        rows = conn.execute(
            "SELECT matched_bars, run_at_utc, detail_json "
            "FROM comparisons").fetchall()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], 41)
        self.assertEqual(rows[0][1], "2026-12-26T01:00:00+00:00")
        self.assertIn("yahoo_gap_minutes", json.loads(rows[0][2]))
        self.assertEqual(cumulative_sessions(conn), (1, 1))
        conn.close()

    def test_error_record_stored(self):
        conn = connect(self.db)
        store_record(conn, error_record("SPY", DAY, "boom"))
        row = conn.execute("SELECT status, error FROM comparisons"
                           ).fetchone()
        self.assertEqual(row, ("error", "boom"))
        conn.close()

    def test_run_error_isolation(self):
        def sina(symbol):
            if symbol == "BAD":
                raise RuntimeError("sina down")
            return grid_bars()

        def yahoo(symbol):
            if symbol == "ALSOBAD":
                raise ValueError("yahoo down")
            return grid_bars()

        # compare_session would use live session_close_minutes for DAY;
        # 2026-12-24 is a real early close, so the grid is 42.
        records, sessions, rows = run_comparison(
            ["SPY", "BAD", "ALSOBAD", "QQQ"], DAY, db_path=self.db,
            sina_fetcher=sina, yahoo_fetcher=yahoo, delay_seconds=0)
        statuses = {r["symbol"]: r["status"] for r in records}
        self.assertEqual(statuses, {"SPY": "ok", "BAD": "error",
                                    "ALSOBAD": "error", "QQQ": "ok"})
        errors = {r["symbol"]: r["error"] for r in records
                  if r["status"] == "error"}
        self.assertIn("sina down", errors["BAD"])
        self.assertIn("yahoo down", errors["ALSOBAD"])
        self.assertEqual((sessions, rows), (1, 4))
        ok = next(r for r in records if r["symbol"] == "SPY")
        self.assertEqual(ok["matched_bars"], 42)


if __name__ == "__main__":
    unittest.main()
