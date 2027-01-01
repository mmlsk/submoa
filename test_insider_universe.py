"""insider_universe: holdings parsing, pooling and the CIK map."""
import json
import os
import unittest
from datetime import date

import insider_universe as u

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "testdata", "insider")


def text(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as handle:
        return handle.read()


FILES = {f: text("universe_%s_20231229.csv" % f) for f in u.FUNDS}


def sec_map():
    table, titles = {}, {}
    for item in json.loads(text("universe_company_tickers.json")).values():
        table[item["ticker"]] = "%010d" % item["cik_str"]
        titles[item["ticker"]] = item["title"]
    return table, titles


class Parse(unittest.TestCase):
    def test_date_and_equities_only(self):
        result = u.parse(FILES["IJH"])
        self.assertEqual(result["as_of"], date(2023, 12, 29))
        tickers = [r["ticker"] for r in result["rows"]]
        self.assertEqual(tickers, ["DECK", "CSL", "FHI", "GHC", "UA"])
        self.assertNotIn("FAH4", tickers)          # futures
        self.assertNotIn("MARGIN_USD", tickers)    # margin
        self.assertIsNone(result["rows"][0]["cusip"])
        self.assertEqual(result["rows"][4]["class"], "C")

    def test_duplicates_once(self):
        rows = u.parse(FILES["IJR"])["rows"]
        self.assertEqual([r["ticker"] for r in rows].count("CWEN"), 1)

    def test_not_a_holdings_file(self):
        with self.assertRaises(ValueError):
            u.parse("hello\nworld\n")

    def test_holdings_uses_get_and_dated_url(self):
        asked = []

        def get(url, headers):
            asked.append(url)
            return FILES["IWM"].encode("utf-8-sig")
        result = u.holdings("IWM", get, as_of=date(2023, 12, 29))
        self.assertEqual(result["as_of"], date(2023, 12, 29))
        self.assertIn("portfolioId=239710", asked[0])
        self.assertIn("asOfDate=20231229", asked[0])
        self.assertNotIn("asOfDate", u.url("IWM"))

    def test_sealed_dated_file_refused(self):
        with self.assertRaises(ValueError):
            u.url("IWM", date(2025, 7, 1))


class Pool(unittest.TestCase):
    def test_groups(self):
        h = {f: u.parse(t) for f, t in FILES.items()}
        groups = u.pooled(h["IJH"], h["IJR"], h["IWM"], h["IVV"])
        self.assertEqual(groups["DECK"], "IJH_IJR")
        self.assertEqual(groups["ELF"], "IJH_IJR")   # IJR and IWM
        self.assertEqual(groups["SMCI"], "IWM_EXCL")
        self.assertNotIn("REG", groups)              # IVV name
        self.assertNotIn("-", groups)
        self.assertNotIn("P5N994", groups)

    def test_plain_lists(self):
        row = lambda t: {"ticker": t}               # noqa: E731
        self.assertEqual(u.pooled([row("A")], [], [row("A"), row("B")],
                                  [row("B")]), {"A": "IJH_IJR"})


class Snapshot(unittest.TestCase):
    def setUp(self):
        self.tickers, self.titles = sec_map()
        self.titles["SSD"] = "Solidion Technology Inc."   # a reused one
        self.snap = u.snapshot(tickers=self.tickers, titles=self.titles,
                               files=FILES)

    def test_members_and_classes(self):
        m = self.snap["members"]
        self.assertEqual(self.snap["as_of"], date(2023, 12, 29))
        self.assertEqual(m["GEF-B"]["ishares"], "GEFB")
        self.assertEqual(m["GEF-B"]["cik"], self.tickers["GEF-B"])
        self.assertIn("RUSHB", m)                   # Nasdaq ticker
        self.assertIn("BELFB", m)
        self.assertEqual(m["SMCI"]["group"], "IWM_EXCL")
        self.assertNotIn("REG", m)

    def test_problems_listed_not_dropped(self):
        kinds = {}
        for p in self.snap["problems"]:
            kinds.setdefault(p["problem"], []).append(p)
        self.assertEqual([p["ticker"] for p in kinds["name_differs"]],
                         ["SSD"])       # MSTR: MicroStrategy, Strategy
        self.assertIn("P5N994", [p["ticker"]
                                 for p in kinds["no_listed_ticker"]])
        self.assertIn("-", [p["ticker"] for p in kinds["no_listed_ticker"]])
        self.assertNotIn("funds_dated_differently", kinds)

    def test_unmapped_kept_with_no_cik(self):
        tickers = dict(self.tickers)
        del tickers["DECK"]
        snap = u.snapshot(tickers=tickers, files=FILES)
        self.assertIsNone(snap["members"]["DECK"]["cik"])
        self.assertIn({"problem": "no_cik", "ticker": "DECK",
                       "name": "DECKERS OUTDOOR CORP"}, snap["problems"])

    def test_no_sec_contact_is_a_problem(self):
        snap = u.snapshot(files=FILES, env={})
        self.assertEqual(snap["problems"][0]["problem"], "no_sec_map")
        self.assertTrue(all(m["cik"] is None
                            for m in snap["members"].values()))

    def test_sec_tickers_user_agent(self):
        seen = {}

        def get(url, headers):
            seen.update(headers)
            return text("universe_company_tickers.json").encode()
        table = u.sec_tickers(get, {"SEC_CONTACT": "a@b.c"})
        self.assertEqual(seen["User-Agent"], "SubMOA research a@b.c")
        self.assertEqual(table["BRK-B"], self.tickers["BRK-B"])
        self.assertEqual(len(table["AAPL"]), 10)


class Names(unittest.TestCase):
    def test_similar(self):
        self.assertTrue(u.similar("GREIF INC CLASS B", "GREIF, INC."))
        self.assertFalse(u.similar("SUNTRUST BANKS INC", "Solidion Tech"))
        self.assertTrue(u.similar("THE REALREAL", "TheRealReal, Inc."))

    def test_normalise(self):
        table = {"BRK-B": "1", "RUSHB": "2", "BF-B": "3"}
        self.assertEqual(u.normalise("BRKB", table), "BRK-B")
        self.assertEqual(u.normalise("BRK.B", table), "BRK-B")
        self.assertEqual(u.normalise("RUSHB", table), "RUSHB")
        self.assertIsNone(u.normalise("ZZZB", table))


if __name__ == "__main__":
    unittest.main()
