import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from scanner import Bar
import retrace_fvg as rg

ET = ZoneInfo("America/New_York")
DAY = datetime(2026, 12, 28, tzinfo=ET)


def bar(minutes, o, h, l, c):
    ts = DAY.replace(hour=9, minute=30) + timedelta(minutes=minutes)
    return Bar(ts=ts, open=o, high=h, low=l, close=c, volume=1000)


def long_setup(signal_close=104.0):
    # 12 prior bars range 100-102, sweep to 99 close 100.5,
    # impulsive leg to 110 creating bullish FVG, retrace signal.
    bars = [bar(5 * i, 101, 102, 100, 101) for i in range(12)]
    bars.append(bar(60, 100.5, 101, 99, 100.5))      # sweep
    bars.append(bar(65, 100.5, 104, 100.4, 103.5))   # leg up
    bars.append(bar(70, 103.5, 107, 103.2, 106.5))
    bars.append(bar(75, 106.5, 110, 106, 109.5))     # BOS close > 102
    # FVG: bar at 65 high 104, bar at 75 low 106 -> gap 104-106
    bars.append(bar(80, 109.5, 109.8, 107, 107.5))   # retrace begins
    bars.append(bar(85, 107.5, 107.6, 103.8, signal_close))  # signal in FVG
    return bars


class TestRetraceFvg(unittest.TestCase):
    def test_long_retrace_in_fvg_qualifies(self):
        bars = long_setup()
        ann = rg.retrace_fvg_annotation("CALL", bars[-1].ts, bars)
        # leg 99 -> 110, close 104 => depth 6/11 = 0.545
        self.assertTrue(ann["qualifies"], ann)
        self.assertAlmostEqual(ann["retrace_depth"], 0.5455, places=3)
        self.assertTrue(ann["in_fvg"])

    def test_shallow_retrace_does_not_qualify(self):
        bars = long_setup(signal_close=108.0)
        bars[-1] = bar(85, 108.5, 108.6, 107.8, 108.0)
        ann = rg.retrace_fvg_annotation("CALL", bars[-1].ts, bars)
        self.assertFalse(ann["qualifies"])

    def test_no_sequence_is_false_not_unknown(self):
        bars = [bar(5 * i, 101, 102, 100, 101) for i in range(20)]
        ann = rg.retrace_fvg_annotation("CALL", bars[-1].ts, bars)
        self.assertFalse(ann["qualifies"])
        self.assertIsNone(ann["retrace_depth"])

    def test_insufficient_bars_unknown(self):
        bars = long_setup()[:10]
        ann = rg.retrace_fvg_annotation("CALL", bars[-1].ts, bars)
        self.assertIsNone(ann["qualifies"])

    def test_missing_signal_bar_unknown(self):
        bars = long_setup()
        ann = rg.retrace_fvg_annotation(
            "CALL", bars[-1].ts + timedelta(minutes=5), bars)
        self.assertIsNone(ann["qualifies"])

    def test_mitigated_fvg_does_not_qualify(self):
        bars = long_setup()
        # insert a close below FVG bottom (104) before signal, then back
        bars[-2] = bar(80, 109.5, 109.8, 103.5, 103.9)
        ann = rg.retrace_fvg_annotation("CALL", bars[-1].ts, bars)
        self.assertFalse(ann["qualifies"], ann)


if __name__ == "__main__":
    unittest.main()
