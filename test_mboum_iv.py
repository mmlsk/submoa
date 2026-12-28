import os
import tempfile
import unittest
from datetime import date

import mboum_iv as mb


def fake_fetcher(asset_type, symbols):
    return {"weighted_requests": 2, "missing": [],
            "found": {s: {"optionsWeightedImpliedVolatility": "20.00%",
                          "optionsImpliedVolatilityRank1y": "85.00%",
                          "optionsImpliedVolatilityPercentile1y": "90%"}
                      for s in symbols}}


class TestMboumIv(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)

    def tearDown(self):
        os.unlink(self.db)

    def test_pct_parsing(self):
        self.assertEqual(mb.pct("17.56%"), 17.56)
        self.assertEqual(mb.pct(43), 43.0)
        self.assertIsNone(mb.pct("N/A"))
        self.assertIsNone(mb.pct(None))

    def test_snapshot_then_prior_day_only(self):
        out = mb.record_snapshot(date(2026, 12, 22), self.db,
                                 fetcher=fake_fetcher)
        self.assertEqual(len(out["recorded"]), 12)
        self.assertEqual(out["weighted_requests"], 4)
        # Same-day signal must not see today's snapshot (no lookahead).
        self.assertEqual(mb.mboum_iv_rank_asof("SPY", date(2026, 12, 22),
                                               self.db), (None, None))
        rank, snap = mb.mboum_iv_rank_asof("SPY", date(2026, 12, 23),
                                           self.db)
        self.assertEqual((rank, snap), (85.0, "2026-12-22"))

    def test_stale_snapshot_is_unknown(self):
        mb.record_snapshot(date(2026, 12, 22), self.db,
                           fetcher=fake_fetcher)
        self.assertEqual(mb.mboum_iv_rank_asof("MU", date(2027, 1, 5),
                                               self.db), (None, None))


if __name__ == "__main__":
    unittest.main()
