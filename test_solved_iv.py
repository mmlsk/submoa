"""Solved implied volatility (definition solved_iv_v1_2027-01-04).

The volatility is solved back from the option's own mid price on two
labelled clocks. Annotation only: every existing snapshot key, the
headline premium R, the Tier-1 scenarios and DEFINITION_VERSION are
unchanged, and earlier snapshots get no new keys.
"""
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import live_forward as lf
import premium_r as pr
from test_premium_r import chain_result

ET = ZoneInfo("America/New_York")
PLAN = {"stop": 598.0, "tp1": 603.0, "atr": 2.0}
RATE = {"status": "ok", "rate": 0.0372, "tenor": "1Mo",
        "vintage_date": "2026-12-29", "source": "treasury_par_yield",
        "reason": None}
CASES = [("2026-12-28", "CALL"), ("2026-12-30", "CALL"),
         ("2026-12-30", "PUT"), ("2027-01-05", "CALL"),
         ("2027-01-05", "PUT")]
# Output of premium_r.py at 4a8189b (before this change) for CASES,
# in key order, captured with the same inputs as golden_run below.
GOLDEN = json.loads(r"""
{
 "2026-12-28 CALL": {
  "snap": {
   "status": "ok",
   "source": "yahoo_options_delayed",
   "symbol": "SPY",
   "direction": "CALL",
   "expiry_date": "2026-12-28",
   "fetched_at_utc": "2026-12-28T15:05:00+00:00",
   "model": "buy at ask; BS exit at entry IV, r=prior-close 1Mo Treasury par yield, minus half entry spread; headline excl. broker commissions/markup/FX/IV change; Freedom24-commission, XTB-markup comparison and IV-shock parallels from 2026-12-30",
   "risk_free_rate": 0.0372,
   "rate_status": "ok",
   "rate_tenor": "1Mo",
   "rate_vintage_date": "2026-12-29",
   "rate_source": "treasury_par_yield",
   "rate_reason": null,
   "strike": 600.0,
   "bid": 1.1,
   "ask": 1.2,
   "last_price": 1.15,
   "iv": 0.2,
   "open_interest": 500,
   "volume": 50,
   "spot": 600.0,
   "contract_symbol": "SPY261228C00600000",
   "mid": 1.15,
   "spread": 0.1,
   "spread_pct_of_mid": 0.087,
   "theta_per_day": -2.5185
  },
  "premium_r": 1.51,
  "scenarios": {
   "premium_r_freedom24_adj": null,
   "premium_r_markup_adj": null,
   "premium_r_iv_minus5": null,
   "premium_r_iv_plus5": null
  }
 },
 "2026-12-30 CALL": {
  "snap": {
   "status": "ok",
   "source": "yahoo_options_delayed",
   "symbol": "SPY",
   "direction": "CALL",
   "expiry_date": "2026-12-30",
   "fetched_at_utc": "2026-12-30T15:05:00+00:00",
   "model": "buy at ask; BS exit at entry IV, r=prior-close 1Mo Treasury par yield, minus half entry spread; headline excl. broker commissions/markup/FX/IV change; Freedom24-commission, XTB-markup comparison and IV-shock parallels from 2026-12-30",
   "risk_free_rate": 0.0372,
   "rate_status": "ok",
   "rate_tenor": "1Mo",
   "rate_vintage_date": "2026-12-29",
   "rate_source": "treasury_par_yield",
   "rate_reason": null,
   "strike": 600.0,
   "bid": 1.1,
   "ask": 1.2,
   "last_price": 1.15,
   "iv": 0.2,
   "open_interest": 500,
   "volume": 50,
   "spot": 600.0,
   "contract_symbol": "SPY261228C00600000",
   "mid": 1.15,
   "spread": 0.1,
   "spread_pct_of_mid": 0.087,
   "theta_per_day": -2.5185,
   "definition_version": "premium_r_tier1_v3_2026-12-30",
   "delta": 0.5536,
   "gamma": 0.125797,
   "vega_per_vol_point": 0.0621,
   "premium_pct_of_entry": 0.001999,
   "moneyness": 0.999334,
   "breakeven_price": 601.2,
   "required_move": 0.8,
   "required_move_in_premium": 0.6667,
   "required_move_atr": 0.4,
   "expected_move_to_expiry": 3.1426,
   "tp1_distance": 2.6,
   "sl_distance": 2.4,
   "tp1_distance_in_premium": 2.1667,
   "sl_distance_in_premium": 2.0,
   "tp1_covers_breakeven": true,
   "parity_status": "ok",
   "parity_theoretical": 0.0153,
   "parity_bounds": [
    0.0,
    0.2
   ],
   "parity_violation": 0.0,
   "parity_tolerance": 0.6,
   "implied_forward": 600.1,
   "forward_deviation_pct": 0.000141
  },
  "premium_r": 1.51,
  "scenarios": {
   "premium_r_freedom24_adj": 1.4911,
   "premium_r_markup_adj": 1.4974,
   "premium_r_iv_minus5": 1.3832,
   "premium_r_iv_plus5": 1.673
  }
 },
 "2026-12-30 PUT": {
  "snap": {
   "status": "ok",
   "source": "yahoo_options_delayed",
   "symbol": "SPY",
   "direction": "PUT",
   "expiry_date": "2026-12-30",
   "fetched_at_utc": "2026-12-30T15:05:00+00:00",
   "model": "buy at ask; BS exit at entry IV, r=prior-close 1Mo Treasury par yield, minus half entry spread; headline excl. broker commissions/markup/FX/IV change; Freedom24-commission, XTB-markup comparison and IV-shock parallels from 2026-12-30",
   "risk_free_rate": 0.0372,
   "rate_status": "ok",
   "rate_tenor": "1Mo",
   "rate_vintage_date": "2026-12-29",
   "rate_source": "treasury_par_yield",
   "rate_reason": null,
   "strike": 600.0,
   "bid": 1.0,
   "ask": 1.1,
   "last_price": 1.05,
   "iv": 0.2,
   "open_interest": 400,
   "volume": 40,
   "spot": 600.0,
   "contract_symbol": "SPY261228P00600000",
   "mid": 1.05,
   "spread": 0.1,
   "spread_pct_of_mid": 0.0952,
   "theta_per_day": -2.4574,
   "definition_version": "premium_r_tier1_v3_2026-12-30",
   "delta": -0.4464,
   "gamma": 0.125797,
   "vega_per_vol_point": 0.0621,
   "premium_pct_of_entry": 0.001832,
   "moneyness": 0.999334,
   "breakeven_price": 598.9,
   "required_move": 1.5,
   "required_move_in_premium": 1.3636,
   "required_move_atr": 0.75,
   "expected_move_to_expiry": 3.1426,
   "tp1_distance": -2.6,
   "sl_distance": -2.4,
   "tp1_distance_in_premium": -2.3636,
   "sl_distance_in_premium": -2.1818,
   "tp1_covers_breakeven": false,
   "parity_status": "ok",
   "parity_theoretical": 0.0153,
   "parity_bounds": [
    0.0,
    0.2
   ],
   "parity_violation": 0.0,
   "parity_tolerance": 0.6,
   "implied_forward": 600.1,
   "forward_deviation_pct": 0.000141
  },
  "premium_r": 1.1365,
  "scenarios": {
   "premium_r_freedom24_adj": 1.1181,
   "premium_r_markup_adj": 1.1258,
   "premium_r_iv_minus5": 0.948,
   "premium_r_iv_plus5": 1.3505
  }
 },
 "2027-01-05 CALL": {
  "snap": {
   "status": "ok",
   "source": "yahoo_options_delayed",
   "symbol": "SPY",
   "direction": "CALL",
   "expiry_date": "2027-01-05",
   "fetched_at_utc": "2027-01-05T15:05:00+00:00",
   "model": "buy at ask; BS exit at entry IV, r=prior-close 1Mo Treasury par yield, minus half entry spread; headline excl. broker commissions/markup/FX/IV change; Freedom24-commission, XTB-markup comparison and IV-shock parallels from 2026-12-30",
   "risk_free_rate": 0.0372,
   "rate_status": "ok",
   "rate_tenor": "1Mo",
   "rate_vintage_date": "2026-12-29",
   "rate_source": "treasury_par_yield",
   "rate_reason": null,
   "strike": 600.0,
   "bid": 1.1,
   "ask": 1.2,
   "last_price": 1.15,
   "iv": 0.2,
   "open_interest": 500,
   "volume": 50,
   "spot": 600.0,
   "contract_symbol": "SPY261228C00600000",
   "mid": 1.15,
   "spread": 0.1,
   "spread_pct_of_mid": 0.087,
   "theta_per_day": -2.5185,
   "definition_version": "premium_r_tier1_v3_2026-12-30",
   "delta": 0.5536,
   "gamma": 0.125797,
   "vega_per_vol_point": 0.0621,
   "premium_pct_of_entry": 0.001999,
   "moneyness": 0.999334,
   "breakeven_price": 601.2,
   "required_move": 0.8,
   "required_move_in_premium": 0.6667,
   "required_move_atr": 0.4,
   "expected_move_to_expiry": 3.1426,
   "tp1_distance": 2.6,
   "sl_distance": 2.4,
   "tp1_distance_in_premium": 2.1667,
   "sl_distance_in_premium": 2.0,
   "tp1_covers_breakeven": true,
   "parity_status": "ok",
   "parity_theoretical": 0.0153,
   "parity_bounds": [
    0.0,
    0.2
   ],
   "parity_violation": 0.0,
   "parity_tolerance": 0.6,
   "implied_forward": 600.1,
   "forward_deviation_pct": 0.000141
  },
  "premium_r": 1.51,
  "scenarios": {
   "premium_r_freedom24_adj": 1.4911,
   "premium_r_markup_adj": 1.4974,
   "premium_r_iv_minus5": 1.3832,
   "premium_r_iv_plus5": 1.673
  }
 },
 "2027-01-05 PUT": {
  "snap": {
   "status": "ok",
   "source": "yahoo_options_delayed",
   "symbol": "SPY",
   "direction": "PUT",
   "expiry_date": "2027-01-05",
   "fetched_at_utc": "2027-01-05T15:05:00+00:00",
   "model": "buy at ask; BS exit at entry IV, r=prior-close 1Mo Treasury par yield, minus half entry spread; headline excl. broker commissions/markup/FX/IV change; Freedom24-commission, XTB-markup comparison and IV-shock parallels from 2026-12-30",
   "risk_free_rate": 0.0372,
   "rate_status": "ok",
   "rate_tenor": "1Mo",
   "rate_vintage_date": "2026-12-29",
   "rate_source": "treasury_par_yield",
   "rate_reason": null,
   "strike": 600.0,
   "bid": 1.0,
   "ask": 1.1,
   "last_price": 1.05,
   "iv": 0.2,
   "open_interest": 400,
   "volume": 40,
   "spot": 600.0,
   "contract_symbol": "SPY261228P00600000",
   "mid": 1.05,
   "spread": 0.1,
   "spread_pct_of_mid": 0.0952,
   "theta_per_day": -2.4574,
   "definition_version": "premium_r_tier1_v3_2026-12-30",
   "delta": -0.4464,
   "gamma": 0.125797,
   "vega_per_vol_point": 0.0621,
   "premium_pct_of_entry": 0.001832,
   "moneyness": 0.999334,
   "breakeven_price": 598.9,
   "required_move": 1.5,
   "required_move_in_premium": 1.3636,
   "required_move_atr": 0.75,
   "expected_move_to_expiry": 3.1426,
   "tp1_distance": -2.6,
   "sl_distance": -2.4,
   "tp1_distance_in_premium": -2.3636,
   "sl_distance_in_premium": -2.1818,
   "tp1_covers_breakeven": false,
   "parity_status": "ok",
   "parity_theoretical": 0.0153,
   "parity_bounds": [
    0.0,
    0.2
   ],
   "parity_violation": 0.0,
   "parity_tolerance": 0.6,
   "implied_forward": 600.1,
   "forward_deviation_pct": 0.000141
  },
  "premium_r": 1.1365,
  "scenarios": {
   "premium_r_freedom24_adj": 1.1181,
   "premium_r_markup_adj": 1.1258,
   "premium_r_iv_minus5": 0.948,
   "premium_r_iv_plus5": 1.3505
  }
 }
}
""")


def chain_on(day, **kwargs):
    y, m, d = map(int, day.split("-"))
    result = chain_result(**kwargs)
    result["options"][0]["expirationDate"] = int(
        datetime(y, m, d, tzinfo=timezone.utc).timestamp())
    return result


def snap_on(day, direction="CALL", hour=10, minute=5, result=None,
            entry=600.4):
    y, m, d = map(int, day.split("-"))
    return pr.snapshot_from_chain(
        result or chain_on(day), "SPY", direction, entry, day,
        datetime(y, m, d, 10, 0, tzinfo=ET),
        fetched_at=datetime(y, m, d, hour, minute,
                            tzinfo=ET).astimezone(timezone.utc),
        rate_info=RATE, trade_plan=PLAN)


def golden_run():
    out = {}
    for day, direction in CASES:
        y, m, d = map(int, day.split("-"))
        snap = pr.snapshot_from_chain(
            chain_on(day), "SPY", direction, 600.4, day,
            datetime(y, m, d, 10, 0, tzinfo=ET),
            fetched_at=datetime(y, m, d, 15, 5, tzinfo=timezone.utc),
            rate_info=RATE, trade_plan=PLAN)
        stop = 598.0 if direction == "CALL" else 602.8
        outcome = datetime(y, m, d, 11, 0, tzinfo=ET)
        out[f"{day} {direction}"] = {
            "snap": snap,
            "premium_r": pr.premium_r(snap, direction, 600.4, stop, 1.0,
                                      outcome),
            "scenarios": pr.premium_r_scenarios(
                snap, direction, 600.4, stop, 1.0, outcome)}
    return out


class TestSolver(unittest.TestCase):
    def test_round_trip_grid(self):
        for direction in ("CALL", "PUT"):
            for strike in (590.0, 600.0, 610.0):
                for years in (30 / pr.TRADING_MINUTES_PER_YEAR,
                              360 / pr.TRADING_MINUTES_PER_YEAR,
                              1 / 365, 3 / 365):
                    for rate in (0.0, 0.04):
                        for vol in (0.05, 0.1, 0.2, 0.35, 0.8, 2.0):
                            price = pr.bs_price(direction, 600.0, strike,
                                                years, vol, rate=rate)
                            iv, status = pr.solve_iv(
                                direction, price, 600.0, strike, years,
                                rate)
                            # Far from the strike with little time the
                            # time value underflows to the floor's.
                            if price <= 0:  # underflow: no price
                                self.assertEqual(status, "unknown")
                                continue
                            if status == "below_floor":
                                floor = pr.bs_price(
                                    direction, 600.0, strike, years,
                                    pr.SOLVED_IV_LOW, rate=rate)
                                self.assertLess(price - floor, 1e-6)
                                continue
                            self.assertEqual(status, "ok")
                            # Where vega is tiny (deep in the money,
                            # little time) the price pins the value
                            # only to float precision: reprice instead.
                            back = pr.bs_price(direction, 600.0, strike,
                                               years, iv, rate=rate)
                            self.assertTrue(
                                abs(iv - vol) <= 1e-5
                                or abs(back - price) < 1e-9,
                                (direction, strike, years, rate, vol,
                                 iv))

    def test_below_intrinsic_is_below_floor(self):
        self.assertEqual(
            pr.solve_iv("CALL", 4.0, 600.0, 595.0, 0.001, 0.0),
            (None, "below_floor"))
        self.assertEqual(
            pr.solve_iv("PUT", 4.0, 595.0, 600.0, 0.001, 0.0),
            (None, "below_floor"))

    def test_above_any_sensible_bound_is_above_ceiling(self):
        self.assertEqual(
            pr.solve_iv("CALL", 600.0, 600.0, 600.0, 0.01, 0.0),
            (None, "above_ceiling"))
        self.assertEqual(
            pr.solve_iv("PUT", 650.0, 600.0, 600.0, 0.01, 0.0),
            (None, "above_ceiling"))

    def test_unusable_inputs_are_unknown(self):
        for args in ((None, 600.0, 600.0, 0.01), (1.0, 0.0, 600.0, 0.01),
                     (1.0, 600.0, 600.0, 0.0), (0.0, 600.0, 600.0, 0.01),
                     (1.0, None, 600.0, 0.01)):
            self.assertEqual(pr.solve_iv("CALL", *args), (None, "unknown"))


class TestTradingClock(unittest.TestCase):
    def minutes(self, expiry, *at):
        return pr.trading_minutes_left(expiry, datetime(*at, tzinfo=ET))

    def test_same_day(self):
        self.assertEqual(self.minutes("2027-01-05", 2027, 1, 5, 10, 0),
                         (360.0, pr.TRADING_CLOCK))
        self.assertEqual(self.minutes("2027-01-05", 2027, 1, 5, 8, 0)[0],
                         390.0)
        self.assertEqual(self.minutes("2027-01-05", 2027, 1, 5, 16, 30)[0],
                         0.0)

    def test_early_close(self):
        self.assertEqual(self.minutes("2026-12-24", 2026, 12, 24, 10, 0)[0],
                         180.0)

    def test_weekend_counts_zero(self):
        self.assertEqual(self.minutes("2027-01-11", 2027, 1, 8, 15, 0)[0],
                         60.0 + 390.0)

    def test_holiday_skipped(self):
        # Monday 2027-01-18 is a market holiday.
        self.assertEqual(self.minutes("2027-01-19", 2027, 1, 15, 15, 0)[0],
                         60.0 + 390.0)

    def test_fallback_calendar_is_labelled(self):
        calendar = (lambda d: d.weekday() < 5, lambda d: 16 * 60,
                    pr.TRADING_CLOCK + "_weekday_fallback")
        minutes, label = pr.trading_minutes_left(
            "2027-01-19", datetime(2027, 1, 15, 15, 0, tzinfo=ET),
            calendar=calendar)
        self.assertEqual(minutes, 60.0 + 390.0 + 390.0)
        self.assertTrue(label.endswith("_weekday_fallback"))


class TestOldOutputUnchanged(unittest.TestCase):
    def test_byte_identical_to_previous_release(self):
        after = golden_run()
        for key, before in GOLDEN.items():
            snap = after[key]["snap"]
            old_part = dict(list(snap.items())[:len(before["snap"])])
            self.assertEqual(json.dumps(old_part),
                             json.dumps(before["snap"]), key)
            self.assertEqual(after[key]["premium_r"], before["premium_r"])
            self.assertEqual(after[key]["scenarios"], before["scenarios"])
            new_keys = set(snap) - set(before["snap"])
            if key.startswith("2027"):
                self.assertTrue(all(k.startswith(("solved_iv",
                                                  "headline_iv",
                                                  "option_last",
                                                  "spot_quote"))
                                    for k in new_keys), new_keys)
                self.assertTrue(new_keys)
            else:
                self.assertEqual(new_keys, set(), key)
        self.assertEqual(pr.DEFINITION_VERSION,
                         "premium_r_tier1_v3_2026-12-30")


class TestSnapshotFields(unittest.TestCase):
    def test_ok_snapshot_records_both_clocks(self):
        snap = snap_on("2027-01-05")
        self.assertEqual(snap["solved_iv_definition"],
                         pr.SOLVED_IV_DEFINITION)
        self.assertEqual(snap["solved_iv_price"], 1.15)
        self.assertEqual(snap["solved_iv_price_source"], "mid")
        self.assertEqual(snap["solved_iv_spot_source"], "chain_quote")
        self.assertEqual(snap["solved_iv_trading_status"], "ok")
        self.assertEqual(snap["solved_iv_calendar_status"], "ok")
        self.assertEqual(snap["solved_iv_trading_clock"], pr.TRADING_CLOCK)
        self.assertEqual(snap["solved_iv_calendar_clock"],
                         pr.CALENDAR_CLOCK)
        self.assertEqual(snap["headline_iv_clock"], pr.CALENDAR_CLOCK)
        self.assertEqual(snap["solved_iv_trading_minutes_left"], 355.0)
        # Same price, longer trading-clock year fraction: lower value.
        self.assertLess(snap["solved_iv_trading"],
                        snap["solved_iv_calendar"])
        self.assertLess(snap["solved_iv_trading_bid"],
                        snap["solved_iv_trading"])
        self.assertLess(snap["solved_iv_trading"],
                        snap["solved_iv_trading_ask"])
        back = pr.bs_price("CALL", 600.0, 600.0,
                           snap["solved_iv_trading_years"],
                           snap["solved_iv_trading"], rate=0.0372)
        self.assertAlmostEqual(back, 1.15, places=4)

    def test_quote_times_recorded_separately(self):
        result = chain_on("2027-01-05")
        result["quote"]["regularMarketTime"] = 1767625500
        result["options"][0]["calls"][1]["lastTradeDate"] = 1767624600
        snap = snap_on("2027-01-05", result=result)
        self.assertEqual(snap["spot_quote_time_utc"],
                         "2026-01-05T15:05:00+00:00")
        self.assertEqual(snap["option_last_trade_utc"],
                         "2026-01-05T14:50:00+00:00")
        self.assertIsNone(snap_on("2027-01-05")["spot_quote_time_utc"])

    def test_yahoo_iv_missing_still_solves(self):
        snap = snap_on("2027-01-05", result=chain_on("2027-01-05", iv=None))
        self.assertEqual(snap["status"], "unknown")
        self.assertEqual(snap["reason"], "no usable IV")
        self.assertEqual(snap["solved_iv_trading_status"], "ok")

    def test_zero_bid_is_unknown_no_last_price_fallback(self):
        snap = snap_on("2027-01-05",
                       result=chain_on("2027-01-05", bid=0.0, ask=1.2))
        self.assertEqual(snap["solved_iv_trading_status"], "unknown")
        self.assertIsNone(snap["solved_iv_trading"])
        self.assertIsNone(snap["solved_iv_price"])
        self.assertEqual(snap["solved_iv_reason"],
                         "no bid and ask above zero")

    def test_crossed_quote_is_unknown(self):
        snap = snap_on("2027-01-05",
                       result=chain_on("2027-01-05", bid=1.3, ask=1.2))
        self.assertEqual(snap["solved_iv_reason"], "crossed quote")
        self.assertEqual(snap["solved_iv_calendar_status"], "unknown")

    def test_under_fifteen_minutes_is_unknown(self):
        snap = snap_on("2027-01-05", hour=15, minute=50)
        self.assertEqual(snap["solved_iv_trading_minutes_left"], 10.0)
        self.assertEqual(snap["solved_iv_trading_status"], "unknown")
        self.assertIn("15 regular-session minutes",
                      snap["solved_iv_reason"])

    def test_no_spot_uses_labelled_entry(self):
        result = chain_on("2027-01-05")
        result["quote"] = {}
        snap = snap_on("2027-01-05", result=result)
        self.assertEqual(snap["solved_iv_spot"], 600.4)
        self.assertEqual(snap["solved_iv_spot_source"], "signal_entry")

    def test_annotation_failure_keeps_snapshot(self):
        original = pr._solved_iv_fields

        def boom(*args, **kwargs):
            raise ValueError("bad")
        pr._solved_iv_fields = boom
        try:
            snap = snap_on("2027-01-05")
        finally:
            pr._solved_iv_fields = original
        self.assertEqual(snap["status"], "ok")
        self.assertEqual(snap["solved_iv_trading_status"], "unknown")
        self.assertEqual(snap["solved_iv_error"], "ValueError: bad")
        self.assertIsNotNone(pr.premium_r(
            snap, "CALL", 600.4, 598.0, 1.0,
            datetime(2027, 1, 5, 11, 0, tzinfo=ET)))
        self.assertIsNone(pr.premium_r_solved_iv(
            snap, "CALL", 600.4, 598.0, 1.0,
            datetime(2027, 1, 5, 11, 0, tzinfo=ET)))


class TestPremiumRSolvedIv(unittest.TestCase):
    outcome = datetime(2027, 1, 5, 11, 0, tzinfo=ET)

    def test_value_recorded_and_separate_from_headline(self):
        snap = snap_on("2027-01-05")
        value = pr.premium_r_solved_iv(snap, "CALL", 600.4, 598.0, 1.0,
                                       self.outcome)
        self.assertIsNotNone(value)
        self.assertGreaterEqual(value, -1.0)
        self.assertNotEqual(value, pr.premium_r(
            snap, "CALL", 600.4, 598.0, 1.0, self.outcome))

    def test_at_expiry_is_intrinsic_less_half_spread(self):
        snap = snap_on("2027-01-05")
        value = pr.premium_r_solved_iv(
            snap, "CALL", 600.4, 598.0, 1.0,
            datetime(2027, 1, 5, 16, 0, tzinfo=ET))
        # Exit spot 602.8: intrinsic 2.8, less 0.05, against ask 1.2.
        self.assertAlmostEqual(value, round((2.75 - 1.2) / 1.2, 4))

    def test_after_expiry_close_is_finite_intrinsic(self):
        snap = snap_on("2027-01-05")
        expected = round((2.75 - 1.2) / 1.2, 4)
        for outcome in (datetime(2027, 1, 5, 16, 30, tzinfo=ET),
                        datetime(2027, 1, 6, 10, 0, tzinfo=ET)):
            self.assertEqual(pr.trading_minutes_left(
                "2027-01-05", outcome)[0], 0.0)
            self.assertEqual(pr.premium_r_solved_iv(
                snap, "CALL", 600.4, 598.0, 1.0, outcome), expected)
        # A stop-out at or after the close: worthless, floored at -1.
        self.assertEqual(pr.premium_r_solved_iv(
            snap, "CALL", 600.4, 598.0, -1.0,
            datetime(2027, 1, 5, 16, 30, tzinfo=ET)), -1.0)

    def test_none_before_start_or_without_solve(self):
        self.assertIsNone(pr.premium_r_solved_iv(
            snap_on("2026-12-30"), "CALL", 600.4, 598.0, 1.0,
            self.outcome))
        self.assertIsNone(pr.premium_r_solved_iv(
            snap_on("2027-01-05", hour=15, minute=50), "CALL", 600.4,
            598.0, 1.0, self.outcome))
        self.assertIsNone(pr.premium_r_solved_iv(
            None, "CALL", 600.4, 598.0, 1.0, self.outcome))


class TestLiveWiring(unittest.TestCase):
    def setUp(self):
        self.db = os.path.join(tempfile.mkdtemp(), "ledger.db")
        self.conn = lf.connect(self.db)

    def tearDown(self):
        self.conn.close()

    def _insert(self, snap, day):
        cur = self.conn.execute(
            """INSERT INTO signals (mode,symbol,signal_ts,direction,
               score,entry,stop,tp1,tp2,tp3,atr,components,
               recorded_at,expiry_date,dte,premium_detail)
               VALUES ('forward','SPY',?,'CALL',9.0,600.4,598,603,606,
                       609,2.0,'{}','t',?,0,?)""",
            (f"{day}T10:00:00-05:00", day, json.dumps(snap)))
        self.conn.commit()
        return cur.lastrowid

    def _resolve(self, day):
        from scanner import Bar
        y, m, d = map(int, day.split("-"))
        bars = [Bar(ts=datetime(y, m, d, 10, 5, tzinfo=ET), open=600.5,
                    high=603.5, low=599.5, close=603.0, volume=1000)]
        return lf.resolve_open(self.conn, "SPY", bars)

    def test_resolve_writes_column_and_stats(self):
        sid = self._insert(snap_on("2027-01-05"), "2027-01-05")
        old = self._insert(snap_on("2026-12-30"), "2026-12-30")
        self._resolve("2027-01-05")
        self._resolve("2026-12-30")
        row = self.conn.execute("SELECT * FROM signals WHERE id=?",
                                (sid,)).fetchone()
        self.assertEqual(row["status"], "TP1")
        self.assertIsNotNone(row["premium_r"])
        self.assertIsNotNone(row["premium_r_solved_iv"])
        self.assertNotEqual(row["premium_r_solved_iv"], row["premium_r"])
        old_row = self.conn.execute("SELECT * FROM signals WHERE id=?",
                                    (old,)).fetchone()
        self.assertIsNotNone(old_row["premium_r"])
        self.assertIsNone(old_row["premium_r_solved_iv"])
        stats = lf.premium_stats(self.conn)
        self.assertEqual(stats["solved_iv_definition"],
                         pr.SOLVED_IV_DEFINITION)
        self.assertEqual(stats["solved_iv_snapshot_ok"], 1)
        self.assertEqual(stats["closed_with_premium_r_solved_iv"], 1)
        self.assertEqual(stats["expectancy_premium_r_solved_iv"],
                         row["premium_r_solved_iv"])
        self.assertEqual(stats["closed_with_premium_r"], 2)

    def test_migration_adds_column_and_rerun_is_idempotent(self):
        self.conn.close()
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        raw = sqlite3.connect(path)
        raw.execute("CREATE TABLE signals (id INTEGER PRIMARY KEY, "
                    "mode TEXT, symbol TEXT, signal_ts TEXT)")
        raw.commit()
        raw.close()
        for _ in range(2):
            conn = lf.connect(path)
            cols = [r[1] for r in conn.execute(
                "PRAGMA table_info(signals)")]
            conn.close()
            self.assertEqual(cols.count("premium_r_solved_iv"), 1)
        self.conn = lf.connect(self.db)


if __name__ == "__main__":
    unittest.main()
