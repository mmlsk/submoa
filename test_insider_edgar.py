"""Offline unit tests for insider_edgar.py using trimmed SEC fixtures."""
from datetime import date
import io
import json
import os
import tempfile
import unittest
import urllib.error
import zipfile

import insider_edgar as ed

FIX_DIR = os.path.join(
    os.path.dirname(__file__), "testdata", "insider"
)


def _read_fix(name):
    with open(os.path.join(FIX_DIR, name), encoding="utf-8") as fh:
        return fh.read()


def _http_err(code, url="https://www.sec.gov/x"):
    return urllib.error.HTTPError(url, code, f"HTTP {code}", {}, None)


class FakeClock:
    """Deterministic clock and sleep recorder for rate-limit tests."""

    def __init__(self):
        self.now = 100.0
        self.sleeps = []

    def clock(self):
        return self.now

    def sleep(self, secs):
        self.sleeps.append(secs)
        self.now += secs


class TestSecClient(unittest.TestCase):
    """Tests for Sec headers, pacing, retries, and 429 Paused stop."""

    def test_requires_contact(self):
        with self.assertRaises(ValueError):
            ed.Sec("")

    def test_user_agent_and_rate_limit(self):
        clk = FakeClock()
        seen_headers = []

        def fake_get(url, headers):
            seen_headers.append(dict(headers))
            return b"ok"

        sec = ed.Sec(
            "test@example.invalid",
            get=fake_get,
            sleep=clk.sleep,
            per_second=5,
            clock=clk.clock,
        )
        self.assertEqual(sec.text("https://www.sec.gov/1"), "ok")
        self.assertEqual(sec.text("https://www.sec.gov/2"), "ok")
        self.assertEqual(
            seen_headers[0]["User-Agent"],
            "SubMOA research test@example.invalid",
        )
        self.assertEqual(len(clk.sleeps), 1)
        self.assertAlmostEqual(clk.sleeps[0], 0.2, places=6)

    def test_retries_5xx_then_succeeds(self):
        clk = FakeClock()
        calls = [0]

        def fake_get(url, headers):
            calls[0] += 1
            if calls[0] < 3:
                raise _http_err(503, url)
            return b"recovered"

        sec = ed.Sec(
            "test@example.invalid",
            get=fake_get,
            sleep=clk.sleep,
            clock=clk.clock,
        )
        self.assertEqual(sec.text("https://www.sec.gov/x"), "recovered")
        self.assertEqual(calls[0], 3)

    def test_429_once_backs_off_second_raises_paused(self):
        clk = FakeClock()
        calls = [0]

        def fake_get(url, headers):
            calls[0] += 1
            if calls[0] in (1, 3):
                raise _http_err(429, url)
            return b"ok"

        sec = ed.Sec(
            "test@example.invalid",
            get=fake_get,
            sleep=clk.sleep,
            clock=clk.clock,
        )
        self.assertEqual(sec.text("https://www.sec.gov/a"), "ok")
        self.assertEqual(sec.strikes, 1)
        with self.assertRaises(ed.Paused):
            sec.text("https://www.sec.gov/b")
        self.assertEqual(sec.strikes, 2)

    def test_restored_strikes_persists_across_instances(self):
        clk = FakeClock()

        def fake_get(url, headers):
            raise _http_err(429, url)

        sec = ed.Sec(
            "test@example.invalid",
            get=fake_get,
            sleep=clk.sleep,
            clock=clk.clock,
            strikes=1,
        )
        with self.assertRaises(ed.Paused):
            sec.text("https://www.sec.gov/c")
        self.assertEqual(sec.strikes, 2)


class TestDetectors(unittest.TestCase):
    """Tests for all four SEC-native detectors and company_tickers."""

    def test_daily_index_real_fixture_and_404(self):
        body = _read_fix("edgar_daily_index.idx")
        clk = FakeClock()

        def fake_get(url, headers):
            if "20230920" in url:
                return body.encode("utf-8")
            raise _http_err(404, url)

        sec = ed.Sec(
            "t@example.invalid", get=fake_get, sleep=clk.sleep, clock=clk.clock
        )
        rows = ed.daily_index(sec, date(2023, 9, 20))
        self.assertEqual(len(rows), 7)
        forms = {r["form"] for r in rows}
        self.assertEqual(forms, {"4", "4/A"})
        for r in rows:
            self.assertEqual(r["seen_by"], "daily_index")
            self.assertEqual(r["filed"], date(2023, 9, 20))
            self.assertEqual(len(r["cik"]), 10)
            self.assertTrue(r["url"].endswith(".txt"))

        self.assertIsNone(ed.daily_index(sec, date(2023, 9, 21)))

    def test_daily_index_rejects_malformed(self):
        clk = FakeClock()
        sec = ed.Sec(
            "t@example.invalid",
            get=lambda u, h: b"<html>error</html>",
            sleep=clk.sleep,
            clock=clk.clock,
        )
        with self.assertRaises(ValueError):
            ed.daily_index(sec, date(2023, 9, 20))

    def test_latest_feed_real_atom_fixture(self):
        body = _read_fix("edgar_atom.xml")
        clk = FakeClock()
        sec = ed.Sec(
            "t@example.invalid",
            get=lambda u, h: body.encode("utf-8"),
            sleep=clk.sleep,
            clock=clk.clock,
        )
        rows = ed.latest_feed(sec, pages=2)
        self.assertGreaterEqual(len(rows), 2)
        accs = [r["accession"] for r in rows]
        self.assertEqual(len(accs), len(set(accs)))
        for r in rows:
            self.assertEqual(r["seen_by"], "latest_feed")
            self.assertIn(r["form"], ("4", "4/A"))
            self.assertTrue(r["url"].endswith(".txt"))
            self.assertIsNotNone(r["accepted"])
            self.assertIsInstance(r["filed"], date)

    def test_full_text_real_efts_fixture_and_errors(self):
        body = _read_fix("edgar_efts.json")
        clk = FakeClock()
        sec = ed.Sec(
            "t@example.invalid",
            get=lambda u, h: body.encode("utf-8"),
            sleep=clk.sleep,
            clock=clk.clock,
        )
        rows = ed.full_text(sec, date(2023, 9, 20))
        self.assertEqual(len(rows), 4)
        for r in rows:
            self.assertEqual(r["seen_by"], "full_text")
            self.assertEqual(r["filed"], date(2023, 9, 20))
            self.assertEqual(len(r["cik"]), 10)

        bad_sec = ed.Sec(
            "t@example.invalid",
            get=lambda u, h: b'{"hits": {"total": {"value": 10}, "hits": []}}',
            sleep=clk.sleep,
            clock=clk.clock,
        )
        with self.assertRaises(ValueError):
            ed.full_text(bad_sec, date(2023, 9, 20))

        mal_sec = ed.Sec(
            "t@example.invalid",
            get=lambda u, h: b'{"error": "bad"}',
            sleep=clk.sleep,
            clock=clk.clock,
        )
        with self.assertRaises(ValueError):
            ed.full_text(mal_sec, date(2023, 9, 20))

    def test_full_text_recovers_from_deterministic_500_page(self):
        all_hits = [
            {
                "_source": {
                    "adsh": f"0001-23-{i:06d}",
                    "form": "4",
                    "ciks": ["0000123456"],
                    "file_date": "2023-01-04",
                }
            }
            for i in range(150)
        ]
        clk = FakeClock()

        def fake_get(url, headers):
            off = int(url.split("from=")[1].split("&")[0])
            if off == 100:
                raise _http_err(500, url)
            page = all_hits[off:off + 100]
            return json.dumps({
                "hits": {"total": {"value": 150}, "hits": page}
            }).encode("utf-8")

        sec = ed.Sec(
            "t@example.invalid",
            get=fake_get,
            sleep=clk.sleep,
            clock=clk.clock,
        )
        rows = ed.full_text(sec, date(2023, 1, 4))
        self.assertEqual(len(rows), 150)
        self.assertEqual(len({r["accession"] for r in rows}), 150)

    def test_recent_for_submissions_and_archive(self):
        sub = json.loads(_read_fix("edgar_submissions.json"))
        sub["filings"]["files"] = [{
            "name": "CIK0001800000-submissions-001.json",
            "filingTo": "2023-09-20",
        }]
        arch = {
            "form": ["4", "8-K"],
            "accessionNumber": [
                "0001234567-23-000001",
                "0001234567-23-000002",
            ],
            "filingDate": ["2023-09-15", "2023-09-15"],
            "acceptanceDateTime": [
                "2023-09-15T20:10:00.000Z",
                "2023-09-15T20:11:00.000Z",
            ],
        }
        clk = FakeClock()

        def fake_get(url, headers):
            if "submissions-001.json" in url:
                return json.dumps(arch).encode("utf-8")
            return json.dumps(sub).encode("utf-8")

        sec = ed.Sec(
            "t@example.invalid", get=fake_get, sleep=clk.sleep, clock=clk.clock
        )
        rows = ed.recent_for(sec, sub["cik"], date(2023, 9, 1))
        accs = {r["accession"] for r in rows}
        self.assertIn("0001234567-23-000001", accs)
        self.assertNotIn("0001234567-23-000002", accs)
        for r in rows:
            self.assertEqual(r["seen_by"], "submissions")
            self.assertIn(r["form"], ("4", "4/A"))
            self.assertTrue(
                r["accepted"].endswith("-04:00")
                or r["accepted"].endswith("-05:00")
            )

    def test_company_tickers_and_filing(self):
        tks = _read_fix("edgar_tickers.json")
        raw_f4 = _read_fix("edgar_form4_buy.txt")
        clk = FakeClock()

        def fake_get(url, headers):
            if "company_tickers.json" in url:
                return tks.encode("utf-8")
            return raw_f4.encode("utf-8")

        sec = ed.Sec(
            "t@example.invalid", get=fake_get, sleep=clk.sleep, clock=clk.clock
        )
        mp = ed.company_tickers(sec)
        self.assertEqual(len(mp), 5)
        for tk, cik in mp.items():
            self.assertEqual(tk, tk.upper())
            self.assertEqual(len(cik), 10)
        got = ed.filing(sec, {"url": "https://www.sec.gov/test.txt"})
        self.assertIn("<ownershipDocument>", got)


class TestForm4Parser(unittest.TestCase):
    """Tests for Form 4 XML parser across real edge cases."""

    def test_standard_buy(self):
        p = ed.parse(_read_fix("edgar_form4_buy.txt"))
        self.assertEqual(p["form"], "4")
        self.assertEqual(p["symbol"], "ABEO")
        self.assertEqual(p["filed"], date(2023, 9, 20))
        self.assertTrue(p["accepted"].startswith("2023-09-20T"))
        self.assertEqual(len(p["issuer_cik"]), 10)
        self.assertGreaterEqual(len(p["owners"]), 1)
        p_trades = [t for t in p["trades"] if t["code"] == "P"]
        self.assertTrue(p_trades)
        self.assertTrue(p_trades[0]["acquired"])
        self.assertTrue(p_trades[0]["direct"])
        self.assertGreater(p_trades[0]["shares"], 0)
        self.assertGreater(p_trades[0]["price"], 0)

    def test_amend_joint_and_derivative_only(self):
        p = ed.parse(_read_fix("edgar_form4_amend.txt"))
        self.assertEqual(p["form"], "4/A")
        self.assertEqual(p["symbol"], "LEU")
        self.assertGreaterEqual(len(p["owners"]), 2)
        self.assertEqual(p["trades"], [])

    def test_indirect_and_multi_owner(self):
        p = ed.parse(_read_fix("edgar_form4_indirect.txt"))
        self.assertEqual(p["symbol"], "BASE")
        self.assertGreaterEqual(len(p["owners"]), 2)
        self.assertIn(False, [t["direct"] for t in p["trades"]])

    def test_10b51_flag(self):
        p = ed.parse(_read_fix("edgar_form4_10b51.txt"))
        self.assertEqual(p["symbol"], "LQDA")
        self.assertIs(p["plan"], True)

    def test_missing_price(self):
        p = ed.parse(_read_fix("edgar_form4_noprice.txt"))
        self.assertEqual(p["symbol"], "NMRA")
        self.assertIn(None, [t["price"] for t in p["trades"]])

    def test_malformed_and_missing_xml_returns_none(self):
        self.assertIsNone(ed.parse(""))
        self.assertIsNone(ed.parse("no xml here"))
        self.assertIsNone(ed.parse("<ownershipDocument><broken"))

    def test_symbol_normalisation_and_raw_preserved(self):
        base = _read_fix("edgar_form4_buy.txt")
        cases = [
            ("NASDAQ:SVC", "SVC", "NASDAQ:SVC"),
            ("NYSE: BRK.B", "BRK-B", "NYSE: BRK.B"),
            ("MOG/A", "MOG-A", "MOG/A"),
            ('"[ S V C ]"', "SVC", '"[ S V C ]"'),
            ("EXCH:NASDAQ:foo.a", "FOO-A", "EXCH:NASDAQ:foo.a"),
            ("", None, ""),
            ("NONE", None, "NONE"),
            ("N/A", None, "N/A"),
            ("NA", None, "NA"),
            ("Not Applicable", None, "Not Applicable"),
            ("[N/A]", None, "[N/A]"),
        ]
        for raw, expected, expected_raw in cases:
            txt = base.replace(
                "<issuerTradingSymbol>ABEO</issuerTradingSymbol>",
                f"<issuerTradingSymbol>{raw}</issuerTradingSymbol>",
            )
            p = ed.parse(txt)
            self.assertEqual(p["symbol"], expected, msg=raw)
            self.assertEqual(p["symbol_raw"], expected_raw, msg=raw)


class TestQuarterlyAudit(unittest.TestCase):
    """Tests for streaming low-memory quarterly_audit()."""

    def _build_tiny_zip(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "SUBMISSION.tsv",
                "ACCESSION_NUMBER\tFILING_DATE\tDOCUMENT_TYPE\t"
                "ISSUERCIK\tISSUERTRADINGSYMBOL\n"
                "0001-23-000001\t20-SEP-2023\t4\t123456\tABC\n"
                "0001-23-000002\t20-SEP-2023\t4\t123456\tABC\n"
                "0001-23-000003\t20-SEP-2023\t4/A\t123456\tABC\n"
                "0001-23-000004\t20-SEP-2023\t4\t654321\tXYZ\n",
            )
            zf.writestr(
                "REPORTINGOWNER.tsv",
                "ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNER_RELATIONSHIP\n"
                "0001-23-000001\t999001\tOfficer\n"
                "0001-23-000002\t999001\tOfficer\n"
                "0001-23-000003\t999001\tOfficer\n"
                "0001-23-000004\t999002\t10% Owner\n",
            )
            zf.writestr(
                "NONDERIV_TRANS.tsv",
                "ACCESSION_NUMBER\tTRANS_CODE\tTRANS_ACQUIRED_DISP_CD\t"
                "TRANS_SHARES\tTRANS_PRICEPERSHARE\n"
                "0001-23-000001\tP\tA\t6000\t10.0\n"
                "0001-23-000002\tP\tA\t5000\t10.0\n"
                "0001-23-000003\tP\tA\t9999\t10.0\n"
                "0001-23-000004\tP\tA\t20000\t10.0\n",
            )
        return buf.getvalue()

    def test_streams_parses_and_deletes_zip(self):
        zbytes = self._build_tiny_zip()
        clk = FakeClock()

        def fake_get(url, headers):
            if "2023q3" in url:
                return zbytes
            raise _http_err(404, url)

        sec = ed.Sec(
            "t@example.invalid", get=fake_get, sleep=clk.sleep, clock=clk.clock
        )
        with tempfile.TemporaryDirectory() as tmp:
            rows = ed.quarterly_audit(sec, 2023, 3, tmp)
            self.assertEqual(os.listdir(tmp), [])
            self.assertEqual(len(rows), 1)
            r = rows[0]
            self.assertEqual(r["filed"], date(2023, 9, 20))
            self.assertEqual(r["symbol"], "ABC")
            self.assertEqual(r["owner_cik"], "0000999001")
            self.assertEqual(r["issuer_cik"], "0000123456")
            self.assertEqual(r["usd"], 110000.0)
            self.assertEqual(
                r["accessions"], ["0001-23-000001", "0001-23-000002"]
            )
            self.assertIsNone(ed.quarterly_audit(sec, 2026, 4, tmp))

    def test_quarterly_audit_normalises_symbols(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "SUBMISSION.tsv",
                "ACCESSION_NUMBER\tFILING_DATE\tDOCUMENT_TYPE\t"
                "ISSUERCIK\tISSUERTRADINGSYMBOL\n"
                "0002-23-000001\t20-SEP-2023\t4\t111111\tNASDAQ:SVC\n"
                "0002-23-000002\t20-SEP-2023\t4\t222222\tBRK.B\n"
                "0002-23-000003\t20-SEP-2023\t4\t333333\tMOG/A\n"
                "0002-23-000004\t20-SEP-2023\t4\t444444\tN/A\n",
            )
            zf.writestr(
                "REPORTINGOWNER.tsv",
                "ACCESSION_NUMBER\tRPTOWNERCIK\tRPTOWNER_RELATIONSHIP\n"
                "0002-23-000001\t900001\tDirector\n"
                "0002-23-000002\t900002\tOfficer\n"
                "0002-23-000003\t900003\tOfficer\n"
                "0002-23-000004\t900004\tDirector\n",
            )
            zf.writestr(
                "NONDERIV_TRANS.tsv",
                "ACCESSION_NUMBER\tTRANS_CODE\tTRANS_ACQUIRED_DISP_CD\t"
                "TRANS_SHARES\tTRANS_PRICEPERSHARE\n"
                "0002-23-000001\tP\tA\t10000\t10.0\n"
                "0002-23-000002\tP\tA\t10000\t10.0\n"
                "0002-23-000003\tP\tA\t10000\t10.0\n"
                "0002-23-000004\tP\tA\t10000\t10.0\n",
            )
        zbytes = buf.getvalue()
        clk = FakeClock()
        sec = ed.Sec(
            "t@example.invalid",
            get=lambda u, h: zbytes,
            sleep=clk.sleep,
            clock=clk.clock,
        )
        with tempfile.TemporaryDirectory() as tmp:
            rows = ed.quarterly_audit(sec, 2023, 3, tmp)
        by_cik = {r["issuer_cik"]: r["symbol"] for r in rows}
        self.assertEqual(by_cik["0000111111"], "SVC")
        self.assertEqual(by_cik["0000222222"], "BRK-B")
        self.assertEqual(by_cik["0000333333"], "MOG-A")
        self.assertIsNone(by_cik["0000444444"])


if __name__ == "__main__":
    unittest.main()
