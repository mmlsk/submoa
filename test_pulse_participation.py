#!/usr/bin/env python3
"""Tests for shadow J (Pulse participation)."""
import os
import sys
import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scanner import Bar  # noqa: E402
import pulse_participation as pp  # noqa: E402

ET = ZoneInfo("America/New_York")
SIGNAL_DAY = date(2026, 12, 28)  # Monday, shadow J start


def bar(day, hh, mm, close=100.0, volume=1000.0, hi=None, lo=None):
    return Bar(ts=datetime(day.year, day.month, day.day, hh, mm, tzinfo=ET),
               open=close, high=hi if hi is not None else close + 0.5,
               low=lo if lo is not None else close - 0.5,
               close=close, volume=volume)


def prior_sessions(n=10, volume=1000.0, skip=()):
    """n prior weekdays, each with the 10:50/10:55/11:00 slot bars."""
    days = []
    d = SIGNAL_DAY - timedelta(days=1)
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    bars = []
    for i, day in enumerate(days):
        vol = 0.0 if i in skip else volume
        for hh, mm in ((10, 50), (10, 55), (11, 0)):
            bars.append(bar(day, hh, mm, volume=vol))
    return bars


def signal_day_bars(window_volume=1000.0, close_loc=0.9):
    """Today 09:30..11:00; close_loc sets close inside each bar range."""
    bars = []
    t = datetime(2026, 12, 28, 9, 30, tzinfo=ET)
    end = datetime(2026, 12, 28, 11, 0, tzinfo=ET)
    while t <= end:
        in_window = t.hour == 10 and t.minute >= 50 or t == end
        vol = window_volume if in_window else 1000.0
        lo, hi = 99.0, 101.0
        close = lo + close_loc * (hi - lo)
        bars.append(Bar(ts=t, open=100.0, high=hi, low=lo,
                        close=close, volume=vol))
        t += timedelta(minutes=5)
    return bars


SIG_TS = datetime(2026, 12, 28, 11, 0, tzinfo=ET)


class TestPulseParticipation(unittest.TestCase):
    def test_qualifies_high_rvol_and_share(self):
        bars = prior_sessions() + signal_day_bars(window_volume=2000.0)
        ann = pp.pulse_participation_annotation("CALL", SIG_TS, 2.0, bars)
        self.assertTrue(ann["qualifies"])
        self.assertAlmostEqual(ann["rvol"], 2.0)
        self.assertEqual(ann["baseline_sessions"], 10)
        self.assertGreaterEqual(ann["directional_share"], 0.55)
        self.assertTrue(ann["climax_proxy"])

    def test_not_qualifying_low_rvol(self):
        bars = prior_sessions() + signal_day_bars(window_volume=1000.0)
        ann = pp.pulse_participation_annotation("CALL", SIG_TS, 2.0, bars)
        self.assertFalse(ann["qualifies"])
        self.assertAlmostEqual(ann["rvol"], 1.0)

    def test_not_qualifying_share_against_direction(self):
        # Closes near bar highs: buyer share high, so a PUT fails share.
        bars = prior_sessions() + signal_day_bars(window_volume=2000.0,
                                                  close_loc=0.9)
        ann = pp.pulse_participation_annotation("PUT", SIG_TS, 2.0, bars)
        self.assertFalse(ann["qualifies"])
        self.assertLess(ann["directional_share"], 0.55)

    def test_put_qualifies_when_closes_near_lows(self):
        bars = prior_sessions() + signal_day_bars(window_volume=2000.0,
                                                  close_loc=0.1)
        ann = pp.pulse_participation_annotation("PUT", SIG_TS, 2.0, bars)
        self.assertTrue(ann["qualifies"])

    def test_unknown_insufficient_baseline(self):
        bars = prior_sessions(n=4) + signal_day_bars(window_volume=2000.0)
        ann = pp.pulse_participation_annotation("CALL", SIG_TS, 2.0, bars)
        self.assertIsNone(ann["qualifies"])
        self.assertEqual(ann["baseline_sessions"], 4)

    def test_zero_volume_baseline_sessions_excluded(self):
        # 3 of 10 prior sessions zero-volume (early-close prints):
        # excluded, baseline from the other 7, still evaluated.
        bars = prior_sessions(skip=(0, 1, 2)) + \
            signal_day_bars(window_volume=2000.0)
        ann = pp.pulse_participation_annotation("CALL", SIG_TS, 2.0, bars)
        self.assertTrue(ann["qualifies"])
        self.assertEqual(ann["baseline_sessions"], 7)
        self.assertEqual(ann["baseline_excluded"], 3)
        self.assertAlmostEqual(ann["rvol"], 2.0)

    def test_unknown_zero_volume_signal_window(self):
        bars = prior_sessions() + signal_day_bars(window_volume=0.0)
        ann = pp.pulse_participation_annotation("CALL", SIG_TS, 2.0, bars)
        self.assertIsNone(ann["qualifies"])

    def test_unknown_missing_signal_bar(self):
        bars = prior_sessions() + signal_day_bars()[:-1]
        ann = pp.pulse_participation_annotation("CALL", SIG_TS, 2.0, bars)
        self.assertIsNone(ann["qualifies"])

    def test_baseline_never_uses_today(self):
        # Huge volume earlier today must not enter the baseline mean.
        today = signal_day_bars(window_volume=1500.0)
        for b in today:
            if b.ts.hour == 9:
                b.volume = 10_000_000.0
        ann = pp.pulse_participation_annotation(
            "CALL", SIG_TS, 2.0, prior_sessions() + today)
        self.assertAlmostEqual(ann["baseline_mean_volume"], 3000.0)
        self.assertAlmostEqual(ann["rvol"], 1.5)
        self.assertTrue(ann["qualifies"])  # boundary counts

    def test_absorption_proxy_descriptive(self):
        # Signal range 2.0 with ATR 4.0 -> 0.5 ATR, RVOL 1.6.
        bars = prior_sessions() + signal_day_bars(window_volume=1600.0)
        ann = pp.pulse_participation_annotation("CALL", SIG_TS, 4.0, bars)
        self.assertTrue(ann["absorption_proxy"])
        self.assertFalse(ann["climax_proxy"])


if __name__ == "__main__":
    unittest.main()
