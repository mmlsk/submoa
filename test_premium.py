import unittest, premium as pm
class TestPremium(unittest.TestCase):
    def test_expected_move(self):
        self.assertAlmostEqual(pm.expected_move(100, 0.30, 35), 9.29, places=1)
    def test_iv_rank(self):
        self.assertEqual(pm.iv_rank(0.4, [0.2]*10+[0.6]*10), 50.0)
        self.assertIsNone(pm.iv_rank(0.4, [0.2]*5))
    def test_ev_beats_winrate(self):
        self.assertLess(pm.expected_value(0.9, 0.1), 0)  # 90% win, still -EV
        self.assertGreater(pm.expected_value(0.4, 2.0), 0)
    def test_kelly_capped_and_zero_on_no_edge(self):
        self.assertEqual(pm.kelly_fraction(0.4, 1.0), 0.0)
        self.assertLessEqual(pm.kelly_fraction(0.9, 3.0), 0.02)
    def test_gate_blocks_rich_iv_and_earnings(self):
        self.assertFalse(pm.premium_gate(85, 7)[0])
        self.assertFalse(pm.premium_gate(30, 7, earnings_within=True)[0])
        self.assertTrue(pm.premium_gate(30, 7)[0])
if __name__ == "__main__": unittest.main()

class TestGateWiring(unittest.TestCase):
    def test_zero_dte_allowed(self):
        # SPY/QQQ/IWM 0DTE is the core index contract, not expired.
        self.assertTrue(pm.premium_gate(30, 0)[0])
        self.assertFalse(pm.premium_gate(30, -1)[0])
    def test_unknown_iv_rank_is_labelled(self):
        allowed, reason = pm.premium_gate(None, 2)
        self.assertTrue(allowed); self.assertIn("unknown", reason)
    def test_earnings_window_mu(self):
        from datetime import date
        self.assertTrue(pm.earnings_within_window(
            date(2026,12,16), date(2026,12,18), date(2026,12,17)))
        self.assertFalse(pm.earnings_within_window(
            date(2026,12,16), date(2026,12,16), date(2026,12,17)))
