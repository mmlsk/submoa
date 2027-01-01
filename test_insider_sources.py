"""Tests of insider_sources with saved samples; no network."""
import io
import json
import os
import unittest
import urllib.error
from datetime import date

import insider_sources as src

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                    "testdata", "insider")
DAY = date(2023, 1, 5)
SIGNALS = [{"symbol": "HPK", "filed": "2023-01-05"},
           {"symbol": "VIR", "filed": "2023-01-05"},
           {"symbol": "XOS", "filed": "2023-01-05"}]
KEYS = {"FINNHUB_KEY": "k-finn", "FMP_KEY": "k-fmp",
        "SECAPI_KEY": "k-sec", "SEC_CONTACT": "test@example.org"}


def sample(name):
    """A saved sample without its note."""
    with open(os.path.join(HERE, "sources_" + name + ".json")) as handle:
        doc = json.load(handle)
    return doc.get("rows", doc)


def fake(body=None, code=None, log=None):
    """A get that returns body, or raises HTTP code."""
    def get(url, headers=None, data=None):
        if log is not None:
            log.append((url, headers or {}, data))
        if code:
            raise urllib.error.HTTPError(url, code, "x", {}, io.BytesIO())
        return json.dumps(body).encode()
    return get


class Sources(unittest.TestCase):
    def test_execbuys_rows_for_day(self):
        rows = src.candidates("execbuys", DAY,
                              get=fake(sample("execbuys")), env={})
        self.assertEqual([r["symbol"] for r in rows], ["HPK", "PLX", "VIR"])
        self.assertEqual(rows[0]["filed"], "2023-01-05")
        self.assertEqual(rows[0]["source"], "execbuys")
        self.assertAlmostEqual(rows[2]["usd"], 127125.0)

    def test_execbuys_outside_window(self):
        out = src.check("execbuys", date(2023, 6, 1), SIGNALS,
                        get=fake(sample("execbuys")), env={})
        self.assertEqual(out["status"], "unavailable")
        self.assertIn("window", out["reason"])

    def test_compare(self):
        rows = src.candidates("execbuys", DAY,
                              get=fake(sample("execbuys")), env={})
        out = src.compare(SIGNALS, rows + rows[:1])
        self.assertEqual(out["agree"], 2)
        self.assertEqual([r["symbol"] for r in out["missing_here"]],
                         ["PLX"])
        self.assertEqual([s["symbol"] for s in out["missing_there"]],
                         ["XOS"])

    def test_check_market_filters_and_not_confirmed(self):
        signals = [dict(s, issuer_cik=None) for s in SIGNALS]
        out = src.check("execbuys", DAY, signals,
                        get=fake(sample("execbuys")), env={})
        # HPK is a ten-percent owner only in the sample: ignored.
        self.assertEqual((out["status"], out["agree"]), ("ok", 1))
        self.assertEqual(out["ignored"],
                         {"ten_percent_only": 1, "under_min_usd": 0})
        self.assertEqual([r["symbol"] for r in out["missing_here"]],
                         ["PLX"])
        self.assertEqual(out["not_confirmed"], [
            {"filed": "2023-01-05", "symbol": "HPK", "issuer_cik": None},
            {"filed": "2023-01-05", "symbol": "XOS", "issuer_cik": None}])

    def test_not_confirmed_only_for_filtered_source(self):
        out = src.check("secapi", DAY, SIGNALS,
                        get=fake(sample("secapi")), env=KEYS)
        self.assertNotIn("not_confirmed", out)
        self.assertNotIn("ignored", out)

    def test_normalise(self):
        for raw, want in (("NASDAQ:SVC", "SVC"), (" brk.b ", "BRK-B"),
                          ("NYSE: BF/B", "BF-B"), ("x:y:abc", "ABC"),
                          (None, "")):
            self.assertEqual(src.normalise(raw), want)

    def test_compare_by_cik_then_symbol(self):
        sig = [{"filed": "2026-12-15", "symbol": "NASDAQ:SVC",
                "issuer_cik": "0000945394"},
               {"filed": "2026-12-15", "symbol": "ABC",
                "issuer_cik": None}]
        cand = [{"filed": "2026-12-15", "symbol": "SVX",
                 "issuer_cik": "0000945394"},
                {"filed": "2026-12-15", "symbol": "abc",
                 "issuer_cik": "0000000001"},
                {"filed": "2026-12-15", "symbol": "SVC",
                 "issuer_cik": "0000000002"}]
        out = src.compare(sig, cand)
        self.assertEqual(out["agree"], 2)
        # Both carry a CIK and the CIKs differ: no match on symbol.
        self.assertEqual([c["issuer_cik"] for c in out["missing_here"]],
                         ["0000000002"])
        self.assertEqual(out["missing_there"], [])

    def test_execbuys_issuer_cik_from_url(self):
        rows = src.candidates("execbuys", DAY,
                              get=fake(sample("execbuys")), env={})
        self.assertEqual(rows[2]["issuer_cik"], "0001661908")

    def test_ignore_small_rows_summed_by_owner(self):
        def row(owner, usd, role="Director", cik="0000000009"):
            return {"filed": "2023-01-05", "symbol": "ZZ", "owner": owner,
                    "role": role, "usd": usd, "issuer_cik": cik}
        rows = [row("A", 60000), row("A", 50000), row("B", 99999),
                row("C", 500000, "10% owner"),
                row("D", 500000, "Director, 10% owner"),
                row("E", 40000, cik="0000000008"),
                row("E", 70000, cik="0000000009")]
        kept, ignored = src.ignore(rows)
        self.assertEqual([(r["owner"], r["usd"]) for r in kept],
                         [("A", 60000), ("A", 50000), ("D", 500000)])
        self.assertEqual(ignored,
                         {"ten_percent_only": 1, "under_min_usd": 3})

    def test_secapi_pages_and_header(self):
        log = []
        rows = src.candidates("secapi", DAY, env=KEYS,
                              get=fake(sample("secapi"), log=log))
        self.assertEqual([r["symbol"] for r in rows], ["XOS", "HPK"])
        self.assertEqual(rows[1]["role"], "10%")
        url, headers, data = log[0]
        self.assertNotIn("k-sec", url)
        self.assertEqual(headers["Authorization"], "k-sec")
        self.assertIn("2023-01-05", json.loads(data)["query"])

    def test_fmp_latest_page(self):
        rows = src.candidates("fmp", DAY, get=fake(sample("fmp")),
                              env=KEYS)
        self.assertEqual([r["symbol"] for r in rows], ["HPK"])
        self.assertIsNone(src.candidates(
            "fmp", date(2023, 1, 3), get=fake(sample("fmp")), env=KEYS))

    def test_finnhub_per_symbol_budget_and_order(self):
        log = []
        ticks = iter([0, 0, 0, 100, 100])
        out = src.check("finnhub", DAY, SIGNALS, env=KEYS,
                        get=fake(sample("finnhub"), log=log),
                        symbols=["VIR", "HPK", "XOS"],
                        clock=lambda: next(ticks))
        self.assertEqual(out["symbols_checked"], ["VIR", "HPK"])
        self.assertEqual(out["symbols_skipped"], 1)
        self.assertNotIn("k-finn", log[0][0])
        self.assertEqual(log[0][1]["X-Finnhub-Token"], "k-finn")
        self.assertEqual(out["agree"], 1)

    def test_finnhub_asks_by_trade_date(self):
        """Live 2027-01-02: from/to select trades, not filings."""
        def asked(day):
            log = []
            src.candidates("finnhub", day, env=KEYS, symbols=["VIR"],
                           get=fake(sample("finnhub"), log=log))
            return log[0][0]
        self.assertIn("from=2022-11-21&to=2023-01-05", asked(DAY))
        # Never a trade from the sealed months.
        self.assertIn("from=2026-10-01&to=2026-10-20",
                      asked(date(2026, 10, 20)))

    def test_finnhub_max_symbols(self):
        out = src.check("finnhub", DAY, SIGNALS, env=KEYS,
                        get=fake(sample("finnhub")), max_symbols=1)
        self.assertEqual(out["symbols_checked"], ["HPK"])
        self.assertEqual(out["symbols_skipped"], 2)

    def test_429_pauses(self):
        for name in ("execbuys", "finnhub", "secapi"):
            out = src.check(name, DAY, SIGNALS, get=fake(code=429),
                            env=KEYS)
            self.assertEqual(out["status"], "paused", name)

    def test_missing_key(self):
        out = src.check("secapi", DAY, SIGNALS, get=fake({}), env={})
        self.assertEqual(out["status"], "unavailable")
        self.assertIn("SECAPI_KEY", out["reason"])
        self.assertEqual(src.active({}), ["execbuys"])
        self.assertEqual(src.active(KEYS), list(src.SOURCES))

    def test_malformed_never_raises(self):
        def get(url, headers=None, data=None):
            return b"<html>k-sec</html>"
        out = src.check("secapi", DAY, SIGNALS, get=get, env=KEYS)
        self.assertEqual(out["status"], "unavailable")
        self.assertNotIn("k-sec", out["reason"])
        self.assertIsNone(src.candidates("nope", DAY, env={}))

    def test_sealed_day_refused(self):
        log = []
        out = src.check("execbuys", date(2026, 3, 2), SIGNALS,
                        get=fake(sample("execbuys"), log=log), env={})
        self.assertEqual(out["status"], "unavailable")
        self.assertEqual(log, [])

    def test_metadata(self):
        for spec in src.SOURCES.values():
            self.assertIn(spec["scope"], ("market", "symbol"))
            self.assertTrue(spec["per_min"] > 0 and spec["terms"])


if __name__ == "__main__":
    unittest.main()
