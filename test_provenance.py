import hashlib
import json
import sqlite3
import unittest

import provenance as prov


class TestProvenance(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row

    def tearDown(self):
        self.conn.close()

    def test_registry_covers_all_snapshot_sources(self):
        for source_id in ("yahoo_5m", "yahoo_options_delayed",
                          "treasury_par_yield", "mboum_iv_rank",
                          "sina_usstock_5m"):
            reg = prov.SOURCE_REGISTRY[source_id]
            for field in ("endpoint", "terms", "vintage_rule",
                          "use_scope", "definition_version"):
                self.assertTrue(reg[field], (source_id, field))
            # No credential material in endpoint templates.
            self.assertNotIn("api_key", reg["endpoint"].lower())
            self.assertNotIn("crumb=", reg["endpoint"].lower())

    def test_record_manifest_hashes_payload(self):
        payload = {"symbol": "SPY", "status": "ok"}
        record = prov.record_manifest(
            self.conn, "yahoo_5m", status="ok",
            vintage="2026-12-28", payload=payload)
        expected = hashlib.sha256(json.dumps(
            payload, sort_keys=True).encode()).hexdigest()
        self.assertEqual(record["payload_sha256"], expected)
        row = self.conn.execute(
            "SELECT * FROM provenance_manifest").fetchone()
        self.assertEqual(row["source_id"], "yahoo_5m")
        self.assertEqual(row["vintage"], "2026-12-28")
        self.assertIn("Completed bars only", row["vintage_rule"])

    def test_raw_bytes_hashed_as_is(self):
        record = prov.record_manifest(
            self.conn, "treasury_par_yield", payload=b"<xml/>",
            payload_kind="raw_xml")
        self.assertEqual(record["payload_sha256"],
                         hashlib.sha256(b"<xml/>").hexdigest())

    def test_unknown_source_rejected_but_safe_variant_never_raises(self):
        with self.assertRaises(ValueError):
            prov.record_manifest(self.conn, "nope")
        record, error = prov.record_manifest_safe(self.conn, "nope")
        self.assertIsNone(record)
        self.assertIn("unknown provenance source", error)


if __name__ == "__main__":
    unittest.main()
