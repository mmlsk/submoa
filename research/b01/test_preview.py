"""The fixture changes no scanner, paper or module output."""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import live_forward
import live_page
import research_signals
from . import preview, rules
from .fence import sha


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        value = datetime(2023, 8, 31, 16, 1, tzinfo=live_forward.ET)
        return value.astimezone(tz) if tz else value.replace(tzinfo=None)


def rows(file):
    # Only the temporary synthetic host below is passed here.
    with closing(sqlite3.connect(Path(file).as_uri() + "?mode=ro", uri=True)) as db:
        return list(db.iterdump())


class Preview(unittest.TestCase):
    def test_shared_decision_path_is_the_registered_one(self):
        self.assertEqual(research_signals.DEFINITION, rules.PLAN["version"])
        self.assertEqual(sha(research_signals.__file__),
                         rules.PLAN["source_sha256"]["tree/research_signals.py"])

    def run_fixture(self, enabled, fault=False):
        with tempfile.TemporaryDirectory() as home, \
                patch.object(live_forward, "datetime", FixedClock), \
                patch("urllib.request.urlopen", side_effect=AssertionError("no network")) as fetch:
            space = preview.preview_space(home, enabled, fault)
            try:
                routes = live_page.files(space)
                self.assertEqual("/research.json" in routes, enabled)
                if enabled:
                    result = preview.snapshot(space)
                    self.assertTrue(result["snapshot_readonly"])
                    self.assertFalse(result["snapshot"]["orders"])
                    events = result["snapshot"]["events"]
                    self.assertTrue(events)
                    if fault:
                        self.assertTrue(all(e["state"] == "unknown" for e in events))
                    else:
                        phases = [e["phase"] for e in result["events"] if e["symbol"] == "SPY"]
                        self.assertEqual(phases, ["observation", "resolution"])
                else:
                    self.assertFalse((Path(home) / "fixture-research-v1").exists())
                self.assertFalse(Path(space.insider).exists())
                self.assertFalse(Path(space.insider_page).exists())
                fetch.assert_not_called()
                exports = {k: json.loads(Path(getattr(space, k)).read_text())
                           for k in ("state", "chart", "live", "module_page")}
                tables = {k: rows(getattr(space, k)) for k in ("ledger", "paper", "modules")}
                return exports, tables
            finally:
                if enabled:
                    space.research.finish()

    def test_primary_outputs_unchanged_on_success_or_interruption(self):
        original = self.run_fixture(False)
        self.assertEqual(original, self.run_fixture(True))
        self.assertEqual(original, self.run_fixture(True, fault=True))
