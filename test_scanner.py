#!/usr/bin/env python3
"""Unit tests for scanner.py — run: python3 -m unittest test_scanner -v"""
import unittest
from datetime import datetime, timedelta

import scanner as sc


def bar(i, o, h, l, c, v=1000.0):
    return sc.Bar(datetime(2026, 1, 5, 9, 30) + timedelta(minutes=5 * i),
                  o, h, l, c, v)


class TestLevels(unittest.TestCase):
    def test_dedupe_merges_close_levels(self):
        self.assertEqual(sc.dedupe_levels([100.0, 100.1, 101.0, 99.0], 0.25),
                         [99.0, 100.0, 101.0])

    def test_dedupe_drops_none(self):
        self.assertEqual(sc.dedupe_levels([None, 5.0], 0.1), [5.0])

    def test_targets_call_ordered_and_min_rr(self):
        tp1, tp2, tp3 = sc.build_targets(100.0, "CALL", [100.4, 101.2, 103.0, 108.0],
                                         atr=1.0, risk=1.0)
        self.assertLess(100.0, tp1)
        self.assertLess(tp1, tp2)
        self.assertLess(tp2, tp3)
        self.assertGreaterEqual(tp1 - 100.0, 0.8)  # min RR vs risk=1

    def test_targets_put_ordered(self):
        tp1, tp2, tp3 = sc.build_targets(100.0, "PUT", [99.6, 98.8, 97.0],
                                         atr=1.0, risk=1.0)
        self.assertGreater(100.0, tp1)
        self.assertGreater(tp1, tp2)
        self.assertGreater(tp2, tp3)

    def test_targets_atr_fallback_no_structure(self):
        self.assertEqual(sc.build_targets(100.0, "CALL", [], atr=2.0, risk=2.0),
                         (102.0, 103.6, 105.6))

    def test_targets_far_structure_not_used_for_tp1(self):
        tp1, _, _ = sc.build_targets(100.0, "CALL", [120.0], atr=1.0, risk=1.0)
        self.assertAlmostEqual(tp1, 101.0)

    def test_stop_clamped(self):
        # Structural level absurdly far -> clamped to 1.6 ATR.
        self.assertAlmostEqual(sc.build_stop(100.0, "CALL", 90.0, atr=1.0), 99.0)
        self.assertAlmostEqual(sc.build_stop(100.0, "CALL", 99.2, atr=1.0), 99.1)
        self.assertAlmostEqual(sc.build_stop(100.0, "PUT", 100.8, atr=1.0), 100.9)


class TestIndicators(unittest.TestCase):
    def test_component_max_sums_to_13(self):
        self.assertAlmostEqual(sum(sc.COMPONENT_MAX.values()), 13.0)

    def test_rsi_bounds(self):
        closes = [100 + i * 0.5 for i in range(40)]
        self.assertTrue(all(0 <= r <= 100 for r in sc.rsi_series(closes)))
        self.assertGreater(sc.rsi_series(closes)[-1], 90)

    def test_pivot_confirmed_only_after_right_bars(self):
        bars = [bar(i, 100, 100 + (5 if i == 10 else 0), 99, 100) for i in range(20)]
        pivots = sc.confirmed_pivots(bars, left=3, right=3)
        highs = [(c, p) for c, p, _, k in pivots if k == "H"]
        self.assertIn((13, 10), highs)  # known at bar 13, not bar 10

    def test_volume_profile_ordering(self):
        bars = sc.demo_bars(days=3)
        poc, vah, val = sc.volume_profile(bars, 0, 77)
        self.assertLessEqual(val, poc)
        self.assertLessEqual(poc, vah)

    def test_efficiency_ratio_trend_vs_chop(self):
        trend = [float(i) for i in range(30)]
        chop = [100 + (i % 2) for i in range(30)]
        self.assertAlmostEqual(sc.efficiency_ratio(trend, 29), 1.0)
        self.assertLess(sc.efficiency_ratio(chop, 29), 0.1)


class TestOutcome(unittest.TestCase):
    def _signal(self):
        return sc.Signal(0, datetime(2026, 1, 5, 9, 30), "CALL", 7.0, {},
                         entry=100.0, stop=99.0, tp1=101.0, tp2=102.0,
                         tp3=103.0, atr=1.0)

    def test_same_bar_sl_and_tp_is_loss(self):
        bars = [bar(0, 100, 100.5, 99.5, 100), bar(1, 100, 101.5, 98.5, 100)]
        sig = sc.simulate_outcome(bars, self._signal())
        self.assertEqual(sig.outcome, "SL")
        self.assertEqual(sig.r_multiple, -1.0)

    def test_tp1_win_r(self):
        bars = [bar(0, 100, 100.5, 99.5, 100), bar(1, 100, 101.2, 99.8, 101)]
        sig = sc.simulate_outcome(bars, self._signal())
        self.assertEqual(sig.outcome, "TP1")
        self.assertAlmostEqual(sig.r_multiple, 1.0)


class TestEndToEnd(unittest.TestCase):
    def test_demo_scan_produces_valid_signals(self):
        bars = sc.demo_bars()
        signals = sc.scan(bars, sc.Config(min_score=9.0))
        self.assertGreater(len(signals), 0)
        for s in signals:
            self.assertGreaterEqual(s.score, 9.0)
            self.assertLessEqual(s.score, 13.0)
            self.assertAlmostEqual(sum(s.components.values()), s.score, places=1)
            if s.direction == "CALL":
                self.assertLess(s.stop, s.entry)
                self.assertLess(s.entry, s.tp1)
                self.assertLess(s.tp1, s.tp2)
                self.assertLess(s.tp2, s.tp3)
            else:
                self.assertGreater(s.stop, s.entry)
                self.assertGreater(s.entry, s.tp1)
                self.assertGreater(s.tp1, s.tp2)
                self.assertGreater(s.tp2, s.tp3)
            self.assertGreaterEqual(s.rr_tp1, 0.8)

    def test_throttle_respected(self):
        signals = sc.scan(sc.demo_bars(), sc.Config(min_score=9.0, cooldown_minutes=15))
        gaps = [(b.ts - a.ts).total_seconds() / 60 for a, b in zip(signals, signals[1:])]
        self.assertTrue(all(g >= 15 for g in gaps))

    def test_higher_min_score_fewer_signals(self):
        bars = sc.demo_bars()
        lo = sc.scan(bars, sc.Config(min_score=9.0))
        hi = sc.scan(bars, sc.Config(min_score=11.0))
        self.assertLessEqual(len(hi), len(lo))

    def test_thirteen_named_components(self):
        self.assertEqual(len(sc.COMPONENT_MAX), 13)
        for name in ("open_price", "htf_mtf_bias", "ema_cross", "bos_mss",
                     "momentum_flip", "liquidity_sweep", "supply_demand"):
            self.assertIn(name, sc.COMPONENT_MAX)

    def test_htf_bias_uses_completed_buckets_only(self):
        bars = sc.demo_bars(days=3)
        bias = sc.htf_bias_series(bars, 60)
        self.assertTrue(all(b in (-1, 0, 1) for b in bias))
        self.assertEqual(bias[0], 0)  # nothing completed yet

    def test_state_out_does_not_change_signals(self):
        bars = sc.demo_bars()
        plain = sc.scan(bars, sc.Config(min_score=9.0))
        state = []
        with_state = sc.scan(bars, sc.Config(min_score=9.0),
                             state_out=state)
        key = lambda s: (s.ts, s.direction, s.score, s.entry, s.stop,
                         s.tp1, s.tp2, s.tp3)
        self.assertEqual([key(s) for s in plain],
                         [key(s) for s in with_state])
        self.assertGreater(len(state), 0)

    def test_state_entries_evaluated_and_gated(self):
        state = []
        sc.scan(sc.demo_bars(), sc.Config(min_score=9.0), state_out=state)
        evaluated = [e for e in state if e["evaluated"]]
        gated = [e for e in state if not e["evaluated"]]
        self.assertGreater(len(evaluated), 0)
        for e in gated:
            self.assertIn(e["gate"],
                          ("opening_range", "throttle", "chop"))
            self.assertNotIn("best_score", e)  # no invented score
        last = evaluated[-1]
        self.assertEqual(len(last["call_components"]), 13)
        self.assertEqual(len(last["put_components"]), 13)
        best = (last["call_components"]
                if last["best_direction"] == "CALL"
                else last["put_components"])
        self.assertAlmostEqual(sum(best.values()), last["best_score"],
                               places=1)
        self.assertAlmostEqual(
            last["edge"],
            abs(last["call_score"] - last["put_score"]), places=1)
        plan = last["plan"]
        if plan["direction"] == "CALL":
            self.assertLess(plan["stop"], plan["entry"])
            self.assertLess(plan["entry"], plan["tp1"])
        else:
            self.assertGreater(plan["stop"], plan["entry"])
            self.assertGreater(plan["entry"], plan["tp1"])

    def test_opening_range_bars_never_evaluated(self):
        # Regression: the 09:30 bar once escaped the ORB gate via a
        # stale `day` variable and was scored on a future ORB range.
        state = []
        signals = sc.scan(sc.demo_bars(), sc.Config(min_score=9.0),
                          state_out=state)
        for e in state:
            if e["ts"][11:16] in ("09:30", "09:35", "09:40"):
                self.assertFalse(e["evaluated"], e)
                self.assertEqual(e["gate"], "opening_range")
        for s in signals:
            self.assertNotIn(s.ts.strftime("%H:%M"),
                             ("09:30", "09:35", "09:40"))

    def test_discord_payload_shape(self):
        signals = sc.scan(sc.demo_bars(), sc.Config(min_score=9.0))
        payload = sc.format_discord_payload(signals[0], "SPY")
        self.assertIn("embeds", payload)
        self.assertIn("BUY", payload["embeds"][0]["title"])


if __name__ == "__main__":
    unittest.main()


class TestBacktestBugGuards(unittest.TestCase):
    def _signal(self):
        return sc.Signal(0, datetime(2026, 1, 5, 9, 30), "CALL", 9.0, {},
                         entry=100.0, stop=99.0, tp1=101.0, tp2=102.0,
                         tp3=103.0, atr=1.0)

    def test_gap_through_stop_fills_at_open_not_stop(self):
        bars = [bar(0, 100, 100.5, 99.5, 100), bar(1, 97.0, 97.5, 96.5, 97.0)]
        sig = sc.simulate_outcome(bars, self._signal())
        self.assertEqual(sig.outcome, "SL")
        self.assertAlmostEqual(sig.r_multiple, -3.0)  # open 97, risk 1

    def test_bad_print_rejected(self):
        self.assertFalse(sc.valid_bar(100, 99, 98, 100))   # high < close
        self.assertFalse(sc.valid_bar(100, 101, 99, -5))   # negative
        self.assertFalse(sc.valid_bar(100, float('nan'), 99, 100))
        self.assertTrue(sc.valid_bar(100, 101, 99, 100.5))
