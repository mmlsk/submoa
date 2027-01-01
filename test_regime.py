import unittest
from datetime import datetime, timedelta

import regime
import scanner
from scanner import Bar


def session(day, closes, first=100.0, volume=1000.0):
    """One session of 5-minute bars that close at these prices."""
    out, last = [], first
    for count, close in enumerate(closes):
        out.append(Bar(datetime(2027, 1, day, 9, 30)
                       + timedelta(minutes=5 * count), last,
                       max(last, close), min(last, close), close, volume))
        last = close
    return out


def quiet(days, move=0.1):
    """Sessions that each end `move` above their open of 100."""
    return [bar for day in days
            for bar in session(day, [100.0, 100.0 + move, 100.0 + move])]


class TestReading(unittest.TestCase):
    def test_a_reading_uses_nothing_after_its_own_bar(self):
        bars = scanner.demo_bars(days=40)
        whole = regime.read(bars)
        for cut in (len(bars) - 70, len(bars) - 33, len(bars) - 1):
            part = regime.read(bars[:cut])
            self.assertTrue(part)
            for ts, reading in part.items():
                self.assertEqual(reading, whole[ts])

    def test_an_earlier_session_reads_the_same_as_it_did_that_day(self):
        bars = scanner.demo_bars(days=40)
        day = bars[-200].ts.date()
        until = [bar for bar in bars if bar.ts.date() <= day]
        self.assertEqual(regime.read(bars, day), regime.read(until))

    def test_the_label_follows_the_noise_area(self):
        before = quiet(range(4, 16))            # 12 sessions, usual move 0.1%
        for closes, label in (([100.0, 100.5, 100.05], "trend_up"),
                              ([100.0, 99.5, 100.05], "trend_down"),
                              ([100.0, 100.05, 100.05], "range")):
            today = session(16, closes, first=100.1)
            got = list(regime.read(before + today).values())
            self.assertEqual(got[1]["label"], label)
            self.assertEqual(got[2]["label"], "range")
            self.assertEqual(got[1]["definition"], regime.DEFINITION)
        self.assertAlmostEqual(got[1]["upper"], 100.1 * 1.001, places=3)
        self.assertAlmostEqual(got[1]["lower"], 100.1 * 0.999, places=3)

    def test_too_little_history_is_unknown_with_the_reason(self):
        bars = quiet(range(4, 4 + regime.MIN_DAYS))     # 9 earlier sessions
        got = list(regime.read(bars).values())
        self.assertEqual({r["label"] for r in got}, {"unknown"})
        self.assertIn("9 earlier sessions", got[0]["reason"])
        self.assertIsNone(got[0]["noise"])
        bars = quiet(range(4, 5 + regime.MIN_DAYS))
        self.assertEqual({r["label"] for r in regime.read(bars).values()},
                         {"range"})

    def test_a_bar_earlier_sessions_never_had_is_unknown(self):
        bars = quiet(range(4, 16)) + session(16, [100.0, 100.1, 100.1, 103.0])
        got = list(regime.read(bars).values())
        self.assertEqual([r["label"] for r in got],
                         ["range", "range", "range", "unknown"])

    def test_measurements(self):
        bars = quiet(range(4, 16)) + session(
            16, [100.0, 100.4, 100.2], first=100.1, volume=3000.0)
        got = list(regime.read(bars).values())
        self.assertAlmostEqual(got[1]["noise"], (100.4 / 100.1 - 1) / 0.001,
                               places=2)
        self.assertAlmostEqual(got[2]["straight"], 0.1 / 0.7, places=3)
        self.assertEqual(got[2]["volume"], 3.0)
        self.assertIsNone(got[2]["opening_range"])      # needs 30 minutes
        self.assertEqual(got[0]["gap"], 0.0)    # opened where it closed
        wide = quiet(range(4, 16)) + session(16, [100.3], first=100.3)
        self.assertAlmostEqual(list(regime.read(wide).values())[0]["gap"],
                               (100.3 / 100.1 - 1) / (1 - 100 / 100.1),
                               places=2)

    def test_no_bars_and_an_unknown_day(self):
        self.assertEqual(regime.read([]), {})
        self.assertEqual(regime.read(quiet([4]), datetime(2027, 2, 1).date()),
                         {})


if __name__ == "__main__":
    unittest.main()
