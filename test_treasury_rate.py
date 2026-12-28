import io
import unittest
from datetime import date

import treasury_rate as tr

XML = b"""<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"
      xmlns:d="http://schemas.microsoft.com/ado/2007/08/dataservices"
      xmlns:m="http://schemas.microsoft.com/ado/2007/08/dataservices/metadata">
 <entry><content type="application/xml"><m:properties>
  <d:NEW_DATE m:type="Edm.DateTime">2026-12-23T00:00:00</d:NEW_DATE>
  <d:BC_1MONTH m:type="Edm.Double">4.38</d:BC_1MONTH>
  <d:BC_3MONTH m:type="Edm.Double">4.49</d:BC_3MONTH>
 </m:properties></content></entry>
 <entry><content type="application/xml"><m:properties>
  <d:NEW_DATE m:type="Edm.DateTime">2026-12-24T00:00:00</d:NEW_DATE>
  <d:BC_1MONTH m:type="Edm.Double">4.35</d:BC_1MONTH>
  <d:BC_3MONTH m:type="Edm.Double">4.46</d:BC_3MONTH>
 </m:properties></content></entry>
 <entry><content type="application/xml"><m:properties>
  <d:NEW_DATE m:type="Edm.DateTime">2026-12-28T00:00:00</d:NEW_DATE>
  <d:BC_1MONTH m:type="Edm.Double">9.99</d:BC_1MONTH>
  <d:BC_3MONTH m:type="Edm.Double">9.99</d:BC_3MONTH>
 </m:properties></content></entry>
</feed>"""


class TestParseAndSelect(unittest.TestCase):
    def test_parse_namespaced_feed(self):
        rows = tr.parse_treasury_xml(XML)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[1]["date"], date(2026, 12, 24))
        self.assertEqual(rows[1]["bc_1month"], 4.35)

    def test_prior_close_only_never_same_day(self):
        # Signal Mon 2026-12-28 must use Thu 24 Dec curve (4.35%),
        # never the same-day 28 Dec row (published after close).
        info = tr.select_rate(tr.parse_treasury_xml(XML),
                              date(2026, 12, 28))
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["rate"], 0.0435)
        self.assertEqual(info["tenor"], "1Mo")
        self.assertEqual(info["vintage_date"], "2026-12-24")

    def test_stale_curve_falls_back_labelled(self):
        info = tr.select_rate(tr.parse_treasury_xml(XML),
                              date(2027, 1, 20))
        self.assertEqual(info["status"], "fallback")
        self.assertEqual(info["rate"], 0.04)
        self.assertIn("days before", info["reason"])

    def test_3mo_tenor_fallback(self):
        rows = [{"date": date(2026, 12, 24), "bc_1month": None,
                 "bc_3month": 4.46}]
        info = tr.select_rate(rows, date(2026, 12, 28))
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["tenor"], "3Mo")
        self.assertEqual(info["rate"], 0.0446)

    def test_no_prior_curve_falls_back(self):
        info = tr.select_rate([], date(2026, 12, 28))
        self.assertEqual(info["status"], "fallback")
        self.assertNotEqual(info["rate"], 0.0)


class TestFetch(unittest.TestCase):
    def test_fetch_hashes_raw_xml(self):
        info = tr.fetch_rate(date(2026, 12, 28),
                             opener=lambda url: io.BytesIO(XML))
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["rate"], 0.0435)
        self.assertEqual(len(info["payload_sha256"]), 64)
        self.assertIn("202612", info["source_url"])

    def test_fetch_failure_is_labelled_fallback(self):
        def boom(url):
            raise OSError("network down")
        info = tr.fetch_rate(date(2026, 12, 28), opener=boom)
        self.assertEqual(info["status"], "fallback")
        self.assertEqual(info["rate"], 0.04)
        self.assertIn("network down", info["reason"])


if __name__ == "__main__":
    unittest.main()
