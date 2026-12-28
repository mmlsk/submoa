"""Regression tests for the 2026-12-28 pre-session audit fixes.

All fixes are infrastructure/annotation-only: none changes score,
threshold, or which signals are generated (freeze for the first
F/G/H/J + premium-R session).
"""
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

import live_forward as lf
from cluster_exposure import cluster_exposure_annotation
from scanner import Bar

ET = ZoneInfo("America/New_York")


def bar(day, hh, mm):
    return Bar(ts=datetime(2026, 12, day, hh, mm, tzinfo=ET),
               open=100, high=101, low=99, close=100, volume=1000)


class TestEarlyCloseCap(unittest.TestCase):
    def test_after_hours_bar_on_early_close_not_regular(self):
        # 2026-12-24 early close 13:00 ET: 13:05 print is not regular.
        self.assertFalse(lf._is_regular(bar(24, 13, 5)))
        self.assertTrue(lf._is_regular(bar(24, 12, 55)))

    def test_normal_day_afternoon_regular(self):
        self.assertTrue(lf._is_regular(bar(28, 15, 55)))
        self.assertFalse(lf._is_regular(bar(28, 16, 0)))


class TestSafeAnnotation(unittest.TestCase):
    def test_failure_becomes_unknown(self):
        ann = lf._safe_annotation(lambda: (_ for _ in ()).throw(
            RuntimeError("boom")))
        self.assertIsNone(ann["qualifies"])
        self.assertIn("boom", ann["reason"])

    def test_success_passes_through(self):
        self.assertEqual(lf._safe_annotation(lambda: {"qualifies": True}),
                         {"qualifies": True})


class TestWalConnect(unittest.TestCase):
    def test_wal_and_busy_timeout(self):
        with tempfile.TemporaryDirectory() as td:
            conn = lf.connect(os.path.join(td, "t.db"))
            mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
            busy = conn.execute("PRAGMA busy_timeout").fetchone()[0]
            conn.close()
            self.assertEqual(mode.lower(), "wal")
            self.assertEqual(busy, 30000)


class TestAtomicExport(unittest.TestCase):
    def test_no_tmp_left_and_valid_json(self):
        import json
        with tempfile.TemporaryDirectory() as td:
            db = os.path.join(td, "t.db")
            out = os.path.join(td, "state.json")
            conn = lf.connect(db)
            lf.export_state_json(conn, path=out)
            conn.close()
            self.assertFalse(os.path.exists(out + ".tmp"))
            with open(out) as fh:
                data = json.load(fh)
            self.assertIn("forward_stats", data)


class TestShadowHSelfExclusion(unittest.TestCase):
    def test_lone_signal_same_timestamp_zero(self):
        ts = datetime(2026, 12, 28, 10, 0, tzinfo=ET)
        rows = [{"symbol": "SPY", "direction": "CALL",
                 "signal_ts": ts.isoformat(), "status": "open",
                 "outcome_ts": None}]
        ann = cluster_exposure_annotation("SPY", "CALL", ts, rows,
                                          data_complete=True)
        self.assertEqual(ann["same_timestamp_count"], 0)


class TestSinaOverwriteGuard(unittest.TestCase):
    def test_error_rerun_keeps_ok_record(self):
        import sina_compare as sc
        with tempfile.TemporaryDirectory() as td:
            conn = sc.connect(os.path.join(td, "s.db"))
            base = {c: None for c in sc.COLUMNS}
            base.update(session_date="2026-12-24", symbol="SPY",
                        status="ok")
            sc.store_record(conn, dict(base))
            base["status"] = "error"
            sc.store_record(conn, dict(base))
            status = conn.execute(
                "SELECT status FROM comparisons WHERE symbol='SPY'"
            ).fetchone()[0]
            conn.close()
            self.assertEqual(status, "ok")


class TestMboumBudgetGuard(unittest.TestCase):
    def test_already_recorded_session_skips_fetch(self):
        import mboum_iv
        from datetime import date
        with tempfile.TemporaryDirectory() as td:
            db = os.path.join(td, "iv.db")
            conn = mboum_iv.connect(db)
            for sym in mboum_iv.STOCKS + mboum_iv.ETFS:
                conn.execute(
                    "INSERT INTO mboum_iv_rank VALUES "
                    "('2026-12-28',?,NULL,NULL,NULL,'now')", (sym,))
            conn.commit()
            conn.close()

            def boom(*a):
                raise AssertionError("fetcher must not be called")

            out = mboum_iv.record_snapshot(date(2026, 12, 28),
                                           db_path=db, fetcher=boom)
            self.assertEqual(out["weighted_requests"], 0)
            self.assertIn("skipped", out)


if __name__ == "__main__":
    unittest.main()
