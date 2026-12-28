import os
import tempfile
import unittest
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import gex_shadow as gf
import live_forward as lf
from scanner import Signal

ET = ZoneInfo("America/New_York")
SESSION = date(2026, 12, 28)


def ts(day=28, hour=10, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=ET)


def expiry_ts(d):
    return int(datetime(d.year, d.month, d.day, 21, 0,
                        tzinfo=timezone.utc).timestamp())


class FakeClient:
    """YahooOptions double: heavy call OI above spot, light puts."""

    def __init__(self, spot=100.0):
        self.spot = spot
        self.calls_made = 0
        self.expiries = [date(2026, 12, 28), date(2027, 1, 4),
                         date(2027, 1, 15)]  # last is outside 0-7d

    def chain(self, symbol, expiry_ts_=None):
        self.calls_made += 1
        if expiry_ts_ is None:
            return {"quote": {"regularMarketPreviousClose": self.spot,
                              "regularMarketPrice": self.spot + 1},
                    "expirationDates": [expiry_ts(d) for d in self.expiries],
                    "options": [{}]}
        calls = [{"strike": k, "openInterest": oi,
                  "impliedVolatility": 0.20}
                 for k, oi in ((98, 500), (100, 2000), (102, 9000),
                               (105, 100))]
        puts = [{"strike": k, "openInterest": oi,
                 "impliedVolatility": 0.20}
                for k, oi in ((95, 300), (98, 800), (100, 1000))]
        return {"quote": {"regularMarketPreviousClose": self.spot},
                "options": [{"calls": calls, "puts": puts}]}


class TestCompute(unittest.TestCase):
    def test_snapshot_positive_gamma_and_walls(self):
        snap = gf.compute_snapshot("QQQ", SESSION, FakeClient())
        self.assertEqual(snap["spot"], 100.0)  # prior close, not price
        self.assertGreater(snap["net_gex"], 0)
        self.assertEqual(snap["expiries"],
                         ["2026-12-28", "2027-01-04"])  # 0-7d only
        self.assertIn(snap["call_wall"], (100.0, 102.0))
        self.assertIn(snap["put_wall"], (98.0, 100.0))
        self.assertEqual(snap["contracts_used"], 14)

    def test_no_usable_contracts_raises(self):
        class Empty(FakeClient):
            def chain(self, symbol, expiry_ts_=None):
                if expiry_ts_ is None:
                    return super().chain(symbol)
                return {"options": [{"calls": [], "puts": []}]}
        with self.assertRaises(ValueError):
            gf.compute_snapshot("SPY", SESSION, Empty())

    def test_gamma_peaks_atm_and_decays(self):
        atm = gf.bs_gamma(100, 100, 7 / 365, 0.2)
        far = gf.bs_gamma(100, 120, 7 / 365, 0.2)
        self.assertGreater(atm, far)
        self.assertEqual(gf.bs_gamma(100, 100, 0, 0.2), 0.0)


def snap(net=1.0e9, call_wall=101.0, put_wall=99.0, flip=97.0):
    return {"net_gex": net, "net_gex_bn_per_1pct": net / 1e9,
            "spot": 100.0, "call_wall": call_wall, "put_wall": put_wall,
            "gamma_flip": flip, "computed_at": "2026-12-28T14:30:00+00:00"}


class TestAnnotation(unittest.TestCase):
    def test_call_chasing_wall_in_positive_gamma_flags(self):
        ann = gf.gex_annotation("QQQ", "CALL", ts(), 100.4, 1.0, snap())
        self.assertTrue(ann["qualifies"])
        self.assertAlmostEqual(ann["wall_dist_atr"], 0.6)
        self.assertEqual(ann["entry_vs_flip"], "above")

    def test_put_chasing_wall_flags_mirrored(self):
        ann = gf.gex_annotation("SPY", "PUT", ts(), 99.5, 1.0, snap())
        self.assertTrue(ann["qualifies"])

    def test_negative_gamma_never_flags(self):
        ann = gf.gex_annotation("QQQ", "CALL", ts(), 100.4, 1.0,
                                snap(net=-2.0e9))
        self.assertFalse(ann["qualifies"])
        self.assertEqual(ann["gamma_regime"], "negative")

    def test_wall_far_or_already_through_does_not_flag(self):
        far = gf.gex_annotation("IWM", "CALL", ts(), 98.0, 1.0, snap())
        self.assertFalse(far["qualifies"])
        through = gf.gex_annotation("IWM", "CALL", ts(), 101.5, 1.0, snap())
        self.assertFalse(through["qualifies"])
        self.assertLess(through["wall_dist_atr"], 0)

    def test_unknown_cases(self):
        self.assertIsNone(gf.gex_annotation(
            "NVDA", "CALL", ts(), 100.0, 1.0, snap())["qualifies"])
        self.assertIsNone(gf.gex_annotation(
            "QQQ", "CALL", ts(day=24), 100.0, 1.0, snap())["qualifies"])
        self.assertIsNone(gf.gex_annotation(
            "QQQ", "CALL", ts(), 100.0, 1.0, None)["qualifies"])
        self.assertIsNone(gf.gex_annotation(
            "QQQ", "CALL", ts(), 100.0, None, snap())["qualifies"])


class TestLiveWiring(unittest.TestCase):
    def setUp(self):
        fd, self.db = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.conn = lf.connect(self.db)
        self.fwd_start = datetime(2026, 12, 1, tzinfo=timezone.utc)

    def tearDown(self):
        self.conn.close()
        os.unlink(self.db)

    def _sig(self, when, direction="CALL", entry=100.4):
        return Signal(index=0, ts=when, direction=direction, score=9.5,
                      components={}, entry=entry, stop=entry - 1,
                      tp1=entry + 1, tp2=entry + 2, tp3=entry + 3, atr=1.0)

    def test_snapshot_taken_once_inside_window_and_reused(self):
        client = FakeClient()
        morning = datetime(2026, 12, 28, 9, 31, tzinfo=ET)
        out = gf.ensure_snapshots(self.conn, SESSION, ["QQQ"],
                                  client=client, now_et=morning)
        self.assertIsNotNone(out["QQQ"])
        calls = client.calls_made
        again = gf.ensure_snapshots(self.conn, SESSION, ["QQQ"],
                                    client=client, now_et=morning)
        self.assertIsNotNone(again["QQQ"])
        self.assertEqual(client.calls_made, calls)  # frozen, no refetch

    def test_no_snapshot_outside_window(self):
        client = FakeClient()
        evening = datetime(2026, 12, 28, 15, 0, tzinfo=ET)
        out = gf.ensure_snapshots(self.conn, SESSION, ["SPY"],
                                  client=client, now_et=evening)
        self.assertIsNone(out["SPY"])
        self.assertEqual(client.calls_made, 0)

    def test_failed_snapshot_recorded_and_spaced(self):
        class Boom(FakeClient):
            def chain(self, symbol, expiry_ts_=None):
                raise RuntimeError("yahoo down")
        morning = datetime(2026, 12, 28, 9, 31, tzinfo=ET)
        out = gf.ensure_snapshots(self.conn, SESSION, ["IWM"],
                                  client=Boom(), now_et=morning)
        self.assertIsNone(out["IWM"])
        row = self.conn.execute(
            "SELECT status, attempts FROM gex_snapshots "
            "WHERE symbol='IWM'").fetchone()
        self.assertEqual((row["status"], row["attempts"]), ("error", 1))
        # Immediate retry is spaced out, not hammered.
        gf.ensure_snapshots(self.conn, SESSION, ["IWM"],
                            client=Boom(), now_et=morning)
        row = self.conn.execute(
            "SELECT attempts FROM gex_snapshots WHERE symbol='IWM'"
        ).fetchone()
        self.assertEqual(row["attempts"], 1)

    def test_record_signal_annotates_from_snapshot(self):
        morning = datetime(2026, 12, 28, 9, 31, tzinfo=ET)
        gf.ensure_snapshots(self.conn, SESSION, ["QQQ"],
                            client=FakeClient(), now_et=morning)
        new = lf.record_signals(self.conn, "QQQ", [self._sig(ts())],
                                "forward", self.fwd_start)
        ann = new[0]["shadow_f_gex_wall"]
        self.assertIsNotNone(ann)
        self.assertIsNotNone(ann["qualifies"])
        stored = self.conn.execute(
            "SELECT shadow_f FROM signals WHERE symbol='QQQ'").fetchone()
        self.assertIn(stored["shadow_f"], (0, 1))
        stats = lf.shadow_stats(self.conn)["F_gex_wall_from_2026-12-28"]
        self.assertEqual(stats["evaluated"], 1)
        self.assertEqual(stats["unknown"], 0)
        self.assertEqual(stats["sessions"], 1)

    def test_missing_snapshot_is_unknown_and_single_name_untouched(self):
        new = lf.record_signals(self.conn, "SPY", [self._sig(ts())],
                                "forward", self.fwd_start)
        self.assertIsNone(new[0]["shadow_f_gex_wall"]["qualifies"])
        stats = lf.shadow_stats(self.conn)["F_gex_wall_from_2026-12-28"]
        self.assertEqual(stats["unknown"], 1)
        self.assertEqual(stats["evaluated"], 0)
        new = lf.record_signals(self.conn, "NVDA", [self._sig(ts())],
                                "forward", self.fwd_start)
        self.assertIsNone(new[0]["shadow_f_gex_wall"])

    def test_pre_start_signal_not_annotated(self):
        when = datetime(2026, 12, 24, 10, 0, tzinfo=ET)
        new = lf.record_signals(self.conn, "QQQ", [self._sig(when)],
                                "forward", self.fwd_start)
        self.assertIsNone(new[0]["shadow_f_gex_wall"])


if __name__ == "__main__":
    unittest.main()
