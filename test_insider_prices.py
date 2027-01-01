"""insider_prices: raw bars, factors, the sealed guard and 429."""
import io
import os
import unittest
import urllib.error
import urllib.parse
from datetime import date, datetime

import insider_prices as p

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "testdata", "insider")
LATER = datetime(2027, 1, 5, 12, tzinfo=p.ET)
KEYS = {"ALPACA_KEY": "k", "ALPACA_SECRET": "s"}


def body(name):
    with open(os.path.join(HERE, name), "rb") as handle:
        return handle.read()


def http_error(code):
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b""))


class Guard(unittest.TestCase):
    def test_sealed(self):
        for first, last in ((date(2025, 5, 1), date(2025, 6, 2)),
                            (date(2026, 9, 30), date(2026, 10, 5)),
                            (date(2025, 1, 1), date(2027, 1, 1))):
            with self.assertRaises(ValueError):
                p.daily(["X"], first, last, get=self.fail, env={})

    def test_outside(self):
        p.guard(date(2025, 5, 1), date(2025, 6, 1))
        p.guard(date(2026, 10, 1), date(2027, 1, 4))


class Yahoo(unittest.TestCase):
    FIRST, LAST = date(2021, 6, 7), date(2021, 7, 21)

    def run_daily(self, get):
        return p.daily(["NVDA"], self.FIRST, self.LAST, get=get, env={},
                       now=LATER)

    def test_split_undone_and_factor(self):
        got = self.run_daily(lambda url, h: body(
            "prices_yahoo_NVDA_2021.json"))
        self.assertEqual(got["source"], "yahoo")
        bars = {b.day: b for b in got["bars"]["NVDA"]}
        self.assertNotIn(date(2021, 6, 10), bars)       # null close
        before, after = bars[date(2021, 7, 19)], bars[date(2021, 7, 20)]
        self.assertGreater(before.close / after.close, 3.5)
        self.assertAlmostEqual(before.factor * 4, after.factor, 3)
        # the dividend of 2021-06-09 lowers factors before that day
        self.assertLess(bars[date(2021, 6, 8)].factor,
                        bars[date(2021, 6, 9)].factor)
        self.assertLess(after.volume, before.volume * 4)

    def test_url_bounds(self):
        url = p.yahoo_url("BRK-B", self.FIRST, self.LAST)
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertIn("/chart/BRK-B?", url)
        self.assertEqual(query["interval"], ["1d"])
        start = datetime.fromtimestamp(int(query["period1"][0]), p.ET)
        end = datetime.fromtimestamp(int(query["period2"][0]), p.ET)
        self.assertEqual(start.date(), self.FIRST)
        self.assertEqual(end.date(), self.LAST)

    def test_429_stops_the_pass(self):
        asked = []

        def get(url, headers):
            asked.append(url)
            raise http_error(429)
        got = p.daily(["A", "B", "C"], self.FIRST, self.LAST, get=get,
                      env={}, now=LATER)
        self.assertEqual(len(asked), 1)
        self.assertTrue(got["paused"])
        self.assertEqual(sorted(got["errors"]), ["A", "B", "C"])

    def test_one_failure_not_the_pass(self):
        def get(url, headers):
            if "/GONE?" in url:
                raise http_error(404)
            return body("prices_yahoo_NVDA_2021.json")
        got = p.daily(["GONE", "NVDA"], self.FIRST, self.LAST, get=get,
                      env={}, now=LATER)
        self.assertEqual(got["errors"], {"GONE": "HTTP 404"})
        self.assertFalse(got["paused"])
        self.assertTrue(got["bars"]["NVDA"])

    def test_unfinished_day_dropped(self):
        get = lambda url, h: body("prices_yahoo_NVDA_2021.json")  # noqa
        during = datetime(2021, 7, 21, 15, 0, tzinfo=p.ET)
        got = p.daily(["NVDA"], self.FIRST, self.LAST, get=get, env={},
                      now=during)
        self.assertEqual(got["bars"]["NVDA"][-1].day, date(2021, 7, 20))
        after = datetime(2021, 7, 21, 16, 20, tzinfo=p.ET)
        got = p.daily(["NVDA"], self.FIRST, self.LAST, get=get, env={},
                      now=after)
        self.assertEqual(got["bars"]["NVDA"][-1].day, date(2021, 7, 21))


class Alpaca(unittest.TestCase):
    FIRST, LAST = date(2020, 8, 27), date(2020, 9, 1)

    def get(self, url, headers):
        self.asked.append((url, headers))
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if query["adjustment"] == ["all"]:
            return body("prices_alpaca_all.json")
        if "page_token" in query:
            return body("prices_alpaca_raw_page2.json")
        return body("prices_alpaca_raw_page1.json")

    def setUp(self):
        self.asked = []

    def test_pages_joined_and_factor(self):
        got = p.daily(["AAPL", "BRK-B"], self.FIRST, self.LAST,
                      get=self.get, env=KEYS, now=LATER)
        self.assertEqual(got["source"], "alpaca")
        self.assertEqual(len(self.asked), 3)
        self.assertEqual(self.asked[0][1]["APCA-API-KEY-ID"], "k")
        self.assertIn("symbols=AAPL%2CBRK.B", self.asked[0][0])
        aapl = {b.day: b for b in got["bars"]["AAPL"]}
        self.assertEqual(aapl[date(2020, 8, 28)].close, 499.23)
        self.assertLess(aapl[date(2020, 8, 28)].factor, 0.26)
        self.assertGreater(aapl[date(2020, 8, 31)].factor, 0.9)
        self.assertEqual(len(got["bars"]["BRK-B"]), 4)   # both pages
        self.assertEqual(got["errors"], {})

    def test_yahoo_without_both_keys(self):
        self.assertEqual(p.provider({"ALPACA_KEY": "k"}), "yahoo")
        self.assertEqual(p.provider(KEYS), "alpaca")

    def test_429(self):
        def get(url, headers):
            raise http_error(429)
        got = p.daily(["AAPL"], self.FIRST, self.LAST, get=get, env=KEYS,
                      now=LATER)
        self.assertTrue(got["paused"])
        self.assertIn("429", got["errors"]["AAPL"])

    def test_keys_not_in_errors(self):
        def get(url, headers):
            raise OSError("down")
        got = p.daily(["AAPL"], self.FIRST, self.LAST, get=get,
                      env={"ALPACA_KEY": "SECRETKEY",
                           "ALPACA_SECRET": "SECRETVAL"}, now=LATER)
        self.assertNotIn("SECRET", repr(got))


if __name__ == "__main__":
    unittest.main()
