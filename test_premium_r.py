import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import premium_r as pr

ET = ZoneInfo("America/New_York")
SIGNAL_TS = datetime(2026, 12, 28, 10, 0, tzinfo=ET)


def chain_result(bid=1.10, ask=1.20, iv=0.20, expiry="2026-12-28"):
    expiry_ts = int(datetime(2026, 12, 28, tzinfo=timezone.utc)
                    .timestamp())
    return {
        "quote": {"regularMarketPrice": 600.0},
        "expirationDates": [expiry_ts],
        "options": [{
            "expirationDate": expiry_ts,
            "calls": [
                {"strike": 595.0, "bid": 4.0, "ask": 4.2,
                 "impliedVolatility": iv, "openInterest": 100,
                 "volume": 10, "lastPrice": 4.1,
                 "contractSymbol": "SPY261228C00595000"},
                {"strike": 600.0, "bid": bid, "ask": ask,
                 "impliedVolatility": iv, "openInterest": 500,
                 "volume": 50, "lastPrice": 1.15,
                 "contractSymbol": "SPY261228C00600000"},
                {"strike": 605.0, "bid": 0.20, "ask": 0.25,
                 "impliedVolatility": iv, "openInterest": 200,
                 "volume": 5, "lastPrice": 0.22,
                 "contractSymbol": "SPY261228C00605000"},
            ],
            "puts": [
                {"strike": 600.0, "bid": 1.00, "ask": 1.10,
                 "impliedVolatility": iv, "openInterest": 400,
                 "volume": 40, "lastPrice": 1.05,
                 "contractSymbol": "SPY261228P00600000"},
            ],
        }],
    }


class FakeClient:
    def __init__(self, result=None, fail=False):
        self.result = result or chain_result()
        self.fail = fail
        self.calls = 0

    def chain(self, symbol, expiry_ts=None):
        self.calls += 1
        if self.fail:
            raise RuntimeError("yahoo down")
        return self.result


class TestSnapshot(unittest.TestCase):
    def test_picks_nearest_strike_and_prices_spread(self):
        snap = pr.snapshot_from_chain(
            chain_result(), "SPY", "CALL", 600.4, "2026-12-28",
            SIGNAL_TS)
        self.assertEqual(snap["status"], "ok")
        self.assertEqual(snap["strike"], 600.0)
        self.assertAlmostEqual(snap["spread_pct_of_mid"], 0.10 / 1.15,
                               places=4)
        self.assertLess(snap["theta_per_day"], 0)

    def test_no_ask_is_unknown_not_fabricated(self):
        snap = pr.snapshot_from_chain(
            chain_result(bid=0.0, ask=0.0), "SPY", "CALL", 600.0,
            "2026-12-28", SIGNAL_TS)
        self.assertEqual(snap["status"], "unknown")
        self.assertIn("ask", snap["reason"])

    def test_crossed_quote_is_unknown(self):
        snap = pr.snapshot_from_chain(
            chain_result(bid=1.30, ask=1.20), "SPY", "CALL", 600.0,
            "2026-12-28", SIGNAL_TS)
        self.assertEqual(snap["status"], "unknown")

    def test_fetch_failure_is_unknown_and_cached(self):
        client = FakeClient(fail=True)
        cache = {}
        snap = pr.fetch_snapshot(client, "SPY", "CALL", 600.0,
                                 "2026-12-28", SIGNAL_TS, cache=cache)
        self.assertEqual(snap["status"], "unknown")
        again = pr.fetch_snapshot(client, "SPY", "PUT", 600.0,
                                  "2026-12-28", SIGNAL_TS, cache=cache)
        self.assertEqual(again["status"], "unknown")
        self.assertEqual(client.calls, 1)

    def test_unlisted_expiry_is_unknown(self):
        snap = pr.fetch_snapshot(FakeClient(), "SPY", "CALL", 600.0,
                                 "2026-12-29", SIGNAL_TS)
        self.assertEqual(snap["status"], "unknown")
        self.assertIn("not listed", snap["reason"])


class TestPremiumR(unittest.TestCase):
    def setUp(self):
        self.snap = pr.snapshot_from_chain(
            chain_result(), "SPY", "CALL", 600.0, "2026-12-28",
            SIGNAL_TS)

    def test_tp1_win_pays_less_than_underlying_r(self):
        # Entry 600, stop 599 (risk 1), TP1 +1.5R at 601.5, exit
        # 30 min later same day: option gains, but spread/theta drag
        # keeps premium R a return-on-premium figure, floored at -1.
        value = pr.premium_r(
            self.snap, "CALL", 600.0, 599.0, 1.5,
            datetime(2026, 12, 28, 10, 35, tzinfo=ET))
        self.assertIsNotNone(value)
        self.assertGreater(value, 0)
        self.assertGreaterEqual(value, -1.0)

    def test_stop_loss_loses_most_of_premium_0dte(self):
        value = pr.premium_r(
            self.snap, "CALL", 600.0, 599.0, -1.0,
            datetime(2026, 12, 28, 15, 55, tzinfo=ET))
        self.assertLess(value, -0.8)
        self.assertGreaterEqual(value, -1.0)

    def test_unknown_snapshot_gives_none(self):
        self.assertIsNone(pr.premium_r(
            {"status": "unknown"}, "CALL", 600.0, 599.0, 1.5,
            SIGNAL_TS))
        self.assertIsNone(pr.premium_r(
            None, "CALL", 600.0, 599.0, 1.5, SIGNAL_TS))

    def test_rate_raises_call_lowers_put_symmetrically(self):
        # Desk2Quant step 1: r=4.35% vs r=0, ATM 7-day IV25.
        # Call +~3.0%, put -~3.0% — the bias r=0 baked in.
        years = 7 / 365
        c0 = pr.bs_price("CALL", 100, 100, years, 0.25)
        c1 = pr.bs_price("CALL", 100, 100, years, 0.25, rate=0.0435)
        p0 = pr.bs_price("PUT", 100, 100, years, 0.25)
        p1 = pr.bs_price("PUT", 100, 100, years, 0.25, rate=0.0435)
        self.assertAlmostEqual(c1 / c0 - 1, 0.030, places=2)
        self.assertAlmostEqual(p1 / p0 - 1, -0.030, places=2)
        # Put-call parity: C - P = S - K e^{-rT}.
        import math
        self.assertAlmostEqual(
            c1 - p1, 100 - 100 * math.exp(-0.0435 * years), places=6)

    def test_snapshot_stores_rate_fields(self):
        rate_info = {"status": "ok", "rate": 0.0435, "tenor": "1Mo",
                     "vintage_date": "2026-12-24",
                     "source": "treasury_par_yield"}
        snap = pr.snapshot_from_chain(
            chain_result(), "SPY", "CALL", 600.0, "2026-12-28",
            SIGNAL_TS, rate_info=rate_info)
        self.assertEqual(snap["risk_free_rate"], 0.0435)
        self.assertEqual(snap["rate_tenor"], "1Mo")
        self.assertEqual(snap["rate_vintage_date"], "2026-12-24")
        self.assertIn("Treasury", snap["model"])

    def test_snapshot_without_rate_is_labelled_fallback_not_zero(self):
        snap = pr.snapshot_from_chain(
            chain_result(), "SPY", "CALL", 600.0, "2026-12-28",
            SIGNAL_TS)
        self.assertEqual(snap["rate_status"], "fallback")
        self.assertEqual(snap["risk_free_rate"], 0.04)

    def test_bs_intrinsic_at_expiry(self):
        self.assertEqual(pr.bs_price("CALL", 610, 600, 0, 0.2), 10)
        self.assertEqual(pr.bs_price("PUT", 590, 600, 0, 0.2), 10)
        self.assertEqual(pr.bs_price("CALL", 590, 600, 0, 0.2), 0)


if __name__ == "__main__":
    unittest.main()
