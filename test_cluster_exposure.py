import os
import tempfile
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import cluster_exposure as ce
import live_forward as lf
from scanner import Signal

ET = ZoneInfo("America/New_York")


def ts(day=28, hour=10, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=ET)


def row(symbol, when, direction="CALL", status="open", outcome=None):
    return {"symbol": symbol, "direction": direction,
            "signal_ts": when.isoformat(), "status": status,
            "outcome_ts": outcome.isoformat() if outcome else None}


def sig(when, direction="CALL"):
    return Signal(index=0, ts=when, direction=direction, score=9.5,
                  components={}, entry=100.0, stop=99.0, tp1=101.0,
                  tp2=102.0, tp3=103.0, atr=1.0)


class TestClusters(unittest.TestCase):
    def test_clusters_cover_watchlist_exactly_once(self):
        members = [s for _, group in ce.CLUSTERS for s in group]
        self.assertEqual(sorted(members), sorted(lf.DEFAULT_SYMBOLS))
        self.assertEqual(len(members), len(set(members)))


class TestAnnotation(unittest.TestCase):
    def test_third_concurrent_exposure_flags(self):
        priors = [row("SPY", ts(minute=0)), row("QQQ", ts(minute=5))]
        ann = ce.cluster_exposure_annotation("NVDA", "CALL", ts(minute=10),
                                             priors)
        self.assertTrue(ann["qualifies"])
        self.assertEqual(ann["prior_open_count"], 2)
        self.assertEqual(ann["known_concurrent_incl_current"], 3)
        self.assertEqual(ann["cluster_id"], "index_semis")

    def test_closed_prior_does_not_count(self):
        priors = [
            row("SPY", ts(minute=0), status="TP1", outcome=ts(minute=10)),
            row("QQQ", ts(minute=5), status="SL", outcome=ts(minute=15)),
        ]
        ann = ce.cluster_exposure_annotation("NVDA", "CALL", ts(minute=10),
                                             priors)
        # SPY outcome on the signal bar itself: not open (audit rule).
        # QQQ outcome after the signal bar: open at the signal.
        self.assertFalse(ann["qualifies"])
        self.assertEqual(ann["prior_open_count"], 1)

    def test_same_timestamp_is_not_prior(self):
        priors = [row("SPY", ts(minute=10)), row("QQQ", ts(minute=10))]
        ann = ce.cluster_exposure_annotation("NVDA", "CALL", ts(minute=10),
                                             priors)
        self.assertFalse(ann["qualifies"])
        self.assertEqual(ann["same_timestamp_count"], 2)
        self.assertEqual(ann["prior_open_count"], 0)

    def test_other_direction_cluster_and_day_ignored(self):
        priors = [
            row("SPY", ts(minute=0), direction="PUT"),
            row("MSFT", ts(minute=0)),
            row("QQQ", ts(day=29, minute=0)),
            row("AMD", datetime(2026, 12, 24, 10, 0, tzinfo=ET)),
        ]
        ann = ce.cluster_exposure_annotation("NVDA", "CALL", ts(minute=10),
                                             priors)
        self.assertFalse(ann["qualifies"])
        self.assertEqual(ann["prior_open_count"], 0)

    def test_incomplete_data_is_unknown_not_false(self):
        priors = [row("SPY", ts(minute=0))]
        ann = ce.cluster_exposure_annotation(
            "NVDA", "CALL", ts(minute=10), priors, data_complete=False)
        self.assertIsNone(ann["qualifies"])

    def test_flag_survives_incomplete_data(self):
        priors = [
            row("SPY", ts(minute=0), status="TP1", outcome=ts(minute=20)),
            row("QQQ", ts(minute=5), status="SL", outcome=ts(minute=25)),
        ]
        ann = ce.cluster_exposure_annotation(
            "NVDA", "CALL", ts(minute=10), priors, data_complete=False)
        self.assertTrue(ann["qualifies"])

    def test_unresolved_priors_with_incomplete_data_are_unknown(self):
        priors = [row("SPY", ts(minute=0)), row("QQQ", ts(minute=5))]
        ann = ce.cluster_exposure_annotation(
            "NVDA", "CALL", ts(minute=10), priors, data_complete=False)
        self.assertIsNone(ann["qualifies"])
        self.assertEqual(ann["unresolved_prior_count"], 2)

    def test_before_start_and_unknown_symbol_are_unknown(self):
        ann = ce.cluster_exposure_annotation(
            "NVDA", "CALL", datetime(2026, 12, 24, 10, 0, tzinfo=ET), [])
        self.assertIsNone(ann["qualifies"])
        ann = ce.cluster_exposure_annotation("GLD", "CALL", ts(), [])
        self.assertIsNone(ann["qualifies"])


class TestLiveWiring(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = lf.connect(self.db)
        self.fwd_start = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.db)

    def test_record_and_refresh_shadow_h(self):
        # NVDA recorded first: no priors in the ledger yet.
        new = lf.record_signals(self.conn, "NVDA", [sig(ts(minute=10))],
                                "forward", self.fwd_start)
        self.assertFalse(new[0]["shadow_h_cluster_exposure"]["qualifies"])
        # Earlier SPY/QQQ signals arrive late in the same session.
        lf.record_signals(self.conn, "SPY", [sig(ts(minute=0))],
                          "forward", self.fwd_start)
        lf.record_signals(self.conn, "QQQ", [sig(ts(minute=5))],
                          "forward", self.fwd_start)
        # Refresh after the full pass: NVDA is now the third
        # concurrent index_semis CALL exposure.
        lf.refresh_shadow_h(self.conn, {ts().date()},
                            set(lf.DEFAULT_SYMBOLS))
        stored = self.conn.execute(
            "SELECT shadow_h FROM signals WHERE symbol='NVDA'").fetchone()
        self.assertEqual(stored["shadow_h"], 1)
        stats = lf.shadow_stats(self.conn)["H_cluster_exposure_from_2026-12-28"]
        self.assertEqual(stats["signals"], 1)
        self.assertEqual(stats["evaluated"], 3)
        self.assertEqual(stats["not_flagged"], 2)
        self.assertEqual(stats["unknown"], 0)
        self.assertEqual(stats["sessions"], 1)

    def test_pre_start_signal_not_annotated(self):
        when = datetime(2026, 12, 24, 10, 0, tzinfo=ET)
        new = lf.record_signals(self.conn, "SPY", [sig(when)],
                                "forward", self.fwd_start)
        self.assertIsNone(new[0]["shadow_h_cluster_exposure"])
        stored = self.conn.execute(
            "SELECT shadow_h FROM signals WHERE symbol='SPY'").fetchone()
        self.assertIsNone(stored["shadow_h"])


if __name__ == "__main__":
    unittest.main()
