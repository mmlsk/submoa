#!/usr/bin/env python3
"""Unit tests for alert_card.py — run: python3 -m unittest test_alert_card -v"""
import unittest

import alert_card as ac


def sig(symbol, direction, hhmm, score=9.2, **kw):
    base = {"symbol": symbol, "direction": direction, "score": score,
            "signal_ts": f"2026-12-28T{hhmm}:00-05:00",
            "entry": 100.0, "stop": 99.0, "tp1": 101.0, "tp2": 102.0,
            "tp3": 103.0, "expiry_date": "2026-12-28", "dte": 0,
            "components": {"structure": 1.5, "vwap": 1.5},
            "shadow_e": 0, "shadow_f": None, "shadow_g": 1,
            "shadow_h": None, "status": "open"}
    base.update(kw)
    return base


class TestGrouping(unittest.TestCase):
    def test_same_cluster_direction_chains_within_15m(self):
        groups = ac.group_signals([
            sig("SPY", "CALL", "10:00"), sig("NVDA", "CALL", "10:10"),
            sig("IWM", "CALL", "10:25"),  # 15m after previous: chains
            sig("AMD", "CALL", "10:45"),  # 20m gap: new group
        ])
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(groups[0]["signals"]), 3)
        self.assertEqual(groups[0]["cluster"], "index_semis")

    def test_direction_and_cluster_split(self):
        groups = ac.group_signals([
            sig("SPY", "CALL", "10:00"), sig("QQQ", "PUT", "10:05"),
            sig("MSFT", "CALL", "10:05"), sig("AAPL", "CALL", "10:05"),
            sig("TSLA", "CALL", "10:05"),
        ])
        self.assertEqual(len(groups), 5)

    def test_unsorted_input_sorted_by_time(self):
        groups = ac.group_signals([
            sig("NVDA", "CALL", "10:10"), sig("SPY", "CALL", "10:00")])
        self.assertEqual([s["symbol"] for s in groups[0]["signals"]],
                         ["SPY", "NVDA"])


class TestCard(unittest.TestCase):
    def test_card_contents_and_unknown_distinct(self):
        card = ac.render_card(
            [sig("SPY", "CALL", "11:40", score=10.0),
             sig("NVDA", "CALL", "11:45")],
            [sig("AAPL", "CALL", "11:05", status="TP1",
                 r_multiple=1.83, mfe_r=2.07, mae_r=0.08,
                 bars_held=1)],
            {"signals": 182, "closed": 182, "open": 0,
             "winrate_tp1": 0.544, "expectancy_r": 0.117,
             "total_r": 21.357})
        self.assertIn("Index + semis", card)
        self.assertIn("one correlated wave, counted 2×", card)
        self.assertIn("STRONG", card)          # SPY 10.0
        self.assertIn("0DTE", card)
        self.assertIn("F GEX wall ?", card)    # unknown, dashed
        self.assertIn("chip unknown", card)
        self.assertIn("+1.83R", card)
        self.assertIn("MFE +2.07R", card)
        self.assertIn("not a probability", card)
        self.assertIn("before options", card)
        self.assertIn("182", card)

    def test_shadow_chips_states(self):
        chips = dict(ac.shadow_chips(sig("SPY", "CALL", "11:40",
                                         score=10.0)))
        self.assertEqual(chips["A ≥10"], "yes")
        self.assertEqual(chips["B 11–13 ET"], "yes")
        self.assertEqual(chips["C core"], "yes")
        self.assertEqual(chips["D premium"], "unknown")  # no gate info
        self.assertEqual(chips["E break-retest"], "no")
        self.assertEqual(chips["F GEX wall"], "unknown")
        self.assertEqual(chips["G retrace+FVG"], "yes")


class TestQualityAndPremium(unittest.TestCase):
    def test_degraded_banner_and_contract_line(self):
        card = ac.render_card(
            [sig("SPY", "CALL", "10:00", premium_detail={
                "status": "ok", "strike": 600.0, "bid": 1.10,
                "ask": 1.20, "spread_pct_of_mid": 0.087, "iv": 0.20,
                "theta_per_day": -0.45})],
            [sig("QQQ", "CALL", "09:45", status="SL",
                 r_multiple=-1.0, premium_r=-0.92, mfe_r=0.2,
                 mae_r=1.1, bars_held=3)],
            data_quality={"status": "degraded",
                          "degraded_symbols": ["MU", "AMD"]})
        self.assertIn("Data degraded this pass (MU, AMD)", card)
        self.assertIn("contract CALL 600 · ask 1.20", card)
        self.assertIn("spread 8.7%", card)
        self.assertIn("premium R -0.92 (est.)", card)

    def test_unknown_premium_snapshot_stays_visible(self):
        card = ac.render_card(
            [sig("SPY", "CALL", "10:00", premium_detail={
                "status": "unknown", "reason": "no usable ask"})],
            [])
        self.assertIn("premium snapshot: unknown (no usable ask)",
                      card)
        self.assertNotIn("Data degraded", card)


if __name__ == "__main__":
    unittest.main()
