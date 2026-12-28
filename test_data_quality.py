import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from data_quality import assess_bars, error_record, summarise
from scanner import Bar

ET = ZoneInfo("America/New_York")
MON = date(2026, 12, 28)


def bars_for(day, upto_minutes=16 * 60, skip=()):
    out = []
    for m in range(9 * 60 + 30, upto_minutes, 5):
        if m in skip:
            continue
        ts = datetime(day.year, day.month, day.day,
                      m // 60, m % 60, tzinfo=ET)
        out.append(Bar(ts=ts, open=100, high=101, low=99, close=100,
                       volume=1000))
    return out


def assess(bars, now):
    return assess_bars("SPY", bars, now,
                       lambda d: 13 * 60 if d == date(2026, 12, 24)
                       else 16 * 60,
                       lambda d: d.weekday() < 5
                       and d != date(2026, 12, 25))


class TestAssessBars(unittest.TestCase):
    def test_complete_finished_session_ok(self):
        rec = assess(bars_for(MON),
                     datetime(2026, 12, 28, 16, 5, tzinfo=ET))
        self.assertEqual(rec["status"], "ok")
        self.assertEqual((rec["expected_bars"], rec["received_bars"]),
                         (78, 78))
        self.assertEqual(rec["missing_bars"], 0)

    def test_one_bar_tail_lag_is_lagging_not_degraded(self):
        # 10:02 ET: 09:55 bar has completed, newest received is 09:50.
        rec = assess(bars_for(MON, upto_minutes=9 * 60 + 55),
                     datetime(2026, 12, 28, 10, 2, tzinfo=ET))
        self.assertEqual(rec["status"], "lagging")
        self.assertEqual(rec["lag_bars"], 1)

    def test_two_bar_tail_lag_is_degraded(self):
        rec = assess(bars_for(MON, upto_minutes=9 * 60 + 50),
                     datetime(2026, 12, 28, 10, 2, tzinfo=ET))
        self.assertEqual(rec["status"], "degraded")
        self.assertEqual(rec["lag_bars"], 2)

    def test_interior_gaps_degrade_at_two(self):
        one = assess(bars_for(MON, skip=(600,)),
                     datetime(2026, 12, 28, 16, 5, tzinfo=ET))
        self.assertEqual(one["status"], "lagging")
        two = assess(bars_for(MON, skip=(600, 605)),
                     datetime(2026, 12, 28, 16, 5, tzinfo=ET))
        self.assertEqual(two["status"], "degraded")
        self.assertEqual(two["interior_missing_bars"], 2)

    def test_no_bars_today_is_degraded_even_with_history(self):
        friday = bars_for(date(2026, 12, 24), upto_minutes=13 * 60)
        rec = assess(friday, datetime(2026, 12, 28, 10, 0, tzinfo=ET))
        self.assertEqual(rec["status"], "degraded")
        self.assertEqual(rec["session_date"], "2026-12-28")
        self.assertEqual(rec["received_bars"], 0)

    def test_early_close_grid(self):
        rec = assess(bars_for(date(2026, 12, 24), upto_minutes=13 * 60),
                     datetime(2026, 12, 24, 13, 5, tzinfo=ET))
        self.assertEqual(rec["status"], "ok")
        self.assertEqual(rec["expected_bars"], 42)

    def test_duplicates_degrade(self):
        bars = bars_for(MON)
        bars.append(bars[-1])
        rec = assess(bars, datetime(2026, 12, 28, 16, 5, tzinfo=ET))
        self.assertEqual(rec["status"], "degraded")
        self.assertEqual(rec["duplicate_bars"], 1)

    def test_summary_rollup(self):
        ok = assess(bars_for(MON),
                    datetime(2026, 12, 28, 16, 5, tzinfo=ET))
        err = error_record("MU", "HTTPError: 429",
                           datetime(2026, 12, 28, 16, 5, tzinfo=ET))
        summary = summarise([ok, err])
        self.assertEqual(summary["status"], "degraded")
        self.assertEqual(summary["degraded_symbols"], ["MU"])


if __name__ == "__main__":
    unittest.main()
