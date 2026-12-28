import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from scanner import Bar
import break_retest as br

ET = ZoneInfo("America/New_York")
DAY = datetime(2026, 12, 22, tzinfo=ET)
PRIOR = DAY - timedelta(days=1)


def bar(day, hh, mm, o, h, l, c):
    return Bar(ts=day.replace(hour=hh, minute=mm), open=o, high=h,
               low=l, close=c, volume=1000)


def setup(pmh=101.0, pdh=100.0, pml=99.0, pdl=100.0):
    pre = [bar(DAY, 8, 0, 100, pmh, pml, 100)]
    regular = [
        bar(PRIOR, 10, 0, 100, pdh, pdl, 100),   # prior session range
        bar(DAY, 9, 30, 100.5, 101.8, 100.4, 101.6),  # break close > 101
        bar(DAY, 9, 35, 101.6, 101.9, 101.3, 101.7),
        bar(DAY, 9, 40, 101.4, 101.5, 101.05, 101.3),  # retest, holds
    ]
    return regular, pre


class TestBreakRetest(unittest.TestCase):
    def test_long_break_and_retest_qualifies(self):
        regular, pre = setup()
        ann = br.break_retest_annotation(
            "CALL", regular[-1].ts, 1.0, regular, pre)
        self.assertTrue(ann["qualifies"])
        self.assertEqual(ann["level"], 101.0)  # higher of PMH/PDH

    def test_wick_break_without_close_does_not_arm(self):
        regular, pre = setup()
        regular[1] = bar(DAY, 9, 30, 100.5, 101.8, 100.4, 100.9)
        regular[2] = bar(DAY, 9, 35, 100.9, 101.2, 100.8, 101.0)
        ann = br.break_retest_annotation(
            "CALL", regular[-1].ts, 1.0, regular, pre)
        self.assertFalse(ann["qualifies"])

    def test_close_back_through_level_invalidates(self):
        regular, pre = setup()
        regular[2] = bar(DAY, 9, 35, 101.6, 101.7, 100.6, 100.8)
        ann = br.break_retest_annotation(
            "CALL", regular[-1].ts, 1.0, regular, pre)
        self.assertFalse(ann["qualifies"])

    def test_no_retest_touch_does_not_qualify(self):
        regular, pre = setup()
        regular[-1] = bar(DAY, 9, 40, 101.7, 102.0, 101.6, 101.9)
        ann = br.break_retest_annotation(
            "CALL", regular[-1].ts, 1.0, regular, pre)
        self.assertFalse(ann["qualifies"])

    def test_extended_close_does_not_qualify(self):
        regular, pre = setup()
        regular[-1] = bar(DAY, 9, 40, 101.4, 101.9, 101.05, 101.8)
        ann = br.break_retest_annotation(
            "CALL", regular[-1].ts, 1.0, regular, pre)
        self.assertFalse(ann["qualifies"])  # 0.8 ATR beyond level

    def test_short_mirror_qualifies(self):
        pre = [bar(DAY, 8, 0, 100, 101, 99, 100)]
        regular = [
            bar(PRIOR, 10, 0, 100, 100, 100, 100),
            bar(DAY, 9, 30, 99.5, 99.6, 98.2, 98.4),   # break close < 99
            bar(DAY, 9, 35, 98.4, 98.7, 98.1, 98.3),
            bar(DAY, 9, 40, 98.6, 98.95, 98.5, 98.7),  # retest, holds
        ]
        ann = br.break_retest_annotation(
            "PUT", regular[-1].ts, 1.0, regular, pre)
        self.assertTrue(ann["qualifies"])
        self.assertEqual(ann["level"], 99.0)  # lower of PML/PDL

    def test_missing_premarket_is_unknown_not_no(self):
        regular, _ = setup()
        ann = br.break_retest_annotation(
            "CALL", regular[-1].ts, 1.0, regular, [])
        self.assertIsNone(ann["qualifies"])

    def test_after_hours_bar_never_sets_premarket_level(self):
        pmh, pml = br.premarket_levels(
            [bar(DAY, 17, 0, 100, 200, 50, 100)], DAY.date())
        self.assertIsNone(pmh)
        self.assertIsNone(pml)


if __name__ == "__main__":
    unittest.main()
