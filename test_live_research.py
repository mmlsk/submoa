"""No external feeds, accounts, alerts or real historical inputs."""
import contextlib
from datetime import datetime, timedelta
from pathlib import Path
import json
import sqlite3
import tempfile
import threading
import unittest
from unittest.mock import patch

import live_forward as lf
import live_charts
import live_page
import live_research as lr
import live_space
import scanner

NOW = datetime(2023, 8, 31, 10, 1, tzinfo=lf.ET)


def fixture(s, last, now):
    return (dict(cell="S03", source="fixture", complete=True, gate=True,
                 threshold=-.02, rows=[dict(symbol=s, relative=-.08,
                                             ref=108, vol=20000)],
                 bar_start=last.isoformat(),
                 decision=(last+timedelta(minutes=5)).isoformat(),
                 observed=now.isoformat()), {"phase": "observation"})


class Lab(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.temp = t.name
        self.bars = [scanner.Bar(NOW-timedelta(minutes=6+5*i),
                      100, 101, 99, 100, 10000) for i in reversed(range(6))]

    def make(self, feed=fixture):
        obj = lr.Recorder(self.temp, feed, fixture=True)
        self.addCleanup(obj.finish)
        return obj

    def offer(self, lab):
        lab.offer({"SPY": self.bars[-1].ts}, NOW)
        lab.flush()
        return json.loads(lab.snapshot.read_text())["events"][0]

    def test_disabled(self):
        r = lr.Recorder(self.temp, fixture)
        r.offer({}, NOW)
        self.assertFalse(r.fixture_preview)
        self.assertFalse(list(Path(self.temp).iterdir()))
        space = live_space.Space(self.temp)
        self.assertIsNone(space.research)
        self.assertNotIn("/research.json", live_page.files(space))

    def test_duplicate_restart_readonly(self):
        lab = self.make()
        first = self.offer(lab)
        self.assertEqual(first["state"], "setup")
        self.assertEqual(first, self.offer(lab))
        self.assertEqual(lab.snapshot.stat().st_mode & 0o777, 0o444)
        lab.finish()
        lab.snapshot.unlink()  # simulate lost derived snapshot in a temporary fixture
        other = self.make()
        self.assertEqual(first, self.offer(other))
        other.append(dict(first, reason="late revision"))
        self.assertEqual(first, json.loads(other.snapshot.read_text())["events"][0])
        with contextlib.closing(sqlite3.connect(other.db)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM observations").fetchone()[0],1)
            for operation in ["UPDATE observations SET body='{}'",
                              "DELETE FROM observations",
                              "INSERT OR REPLACE INTO observations VALUES(1, 'other', 'fixture', '{}')",
                              "INSERT OR REPLACE INTO observations SELECT * FROM observations"]:
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute(operation)
        with self.assertRaises(PermissionError):
            other.append(dict(first, source="forward"))

    def test_error_and_stale(self):
        def down(*args):
            raise TimeoutError("do not copy private data")
        r = self.make(down)
        event = self.offer(r)
        self.assertEqual(event["state"], "unknown")
        self.assertNotIn("private data", event["reason"])
        self.assertIn("TimeoutError", event["reason"])
        r.offer({"SPY": None}, NOW+timedelta(minutes=5))
        r.flush()
        self.assertEqual(json.loads(r.snapshot.read_text())["events"][0]["state"],"unknown")
        self.assertFalse(r.read()["quotes"])

    def test_not_on_scan_critical_path(self):
        release, started = threading.Event(), threading.Event()
        def slow(*args):
            started.set()
            if not release.wait(5):
                raise TimeoutError("worker should not block the primary tick")
            return fixture(*args)
        lab = self.make(slow)
        self.addCleanup(release.set)
        bars = scanner.demo_bars(days=12)
        shift = NOW.replace(tzinfo=None)-timedelta(minutes=6)-bars[-1].ts
        bars = [scanner.Bar((b.ts+shift).replace(tzinfo=lf.ET),
                     b.open,b.high,b.low,b.close,b.volume) for b in bars]
        space=live_space.Space(str(Path(self.temp)/'sim'),lambda: NOW,
                lambda s:(bars,[]),lambda keys:{},lambda:(NOW.isoformat(),15.))
        space.research = lab
        space.minute_bars_from=None
        with patch("urllib.request.urlopen",side_effect=AssertionError("network")):
            got=space.tick(["SPY"])
        self.assertFalse(got['scan']['errors'])
        self.assertTrue(started.wait(1))
        self.assertFalse(lab.snapshot.exists())
        self.assertTrue(Path(space.live).is_file())
        release.set()
        lab.flush()
        self.assertTrue(lab.snapshot.is_file())
        self.assertNotIn('research',json.loads(Path(space.chart).read_text())['SPY'])
        self.assertNotIn('research',json.loads(Path(space.live).read_text()))

    def test_invalid_source_and_incomplete(self):
        def f(*args):
            frame, event = fixture(*args)
            frame["source"]="paper_offline"
            return frame,event
        self.assertEqual(self.offer(self.make(f))["state"],"unknown")

    def test_missing_host_feed_supersedes_success(self):
        r = self.make()
        self.assertEqual(self.offer(r)["state"], "setup")
        def down(*args):
            raise TimeoutError("missing host")
        space = live_space.Space(str(Path(self.temp)/"scan"), lambda: NOW,
                down, lambda keys: {}, lambda: (NOW.isoformat(),15.))
        space.research = r
        space.newest["SPY"] = self.bars[-1].ts  # stale state on a failed retry
        space.minute_bars_from = None
        with patch("urllib.request.urlopen", side_effect=AssertionError("network")):
            got = space.tick(["SPY"])
        self.assertIn("SPY",got["scan"]["errors"])
        r.flush()
        event = json.loads(r.snapshot.read_text())["events"][0]
        self.assertEqual(event["state"],"unknown")
        self.assertIn("completed bar",event["reason"])
        self.assertNotIn("side",event)

    def test_fixture_cannot_relabel_an_old_session(self):
        def old(s, last, now):
            return fixture(s, last-timedelta(days=1), now-timedelta(days=1))
        obj = self.make(old)
        self.assertEqual(self.offer(obj)["state"],"unknown")

    def test_incomplete_bar_never_creates_overlay(self):
        def incomplete(*args):
            f,n = fixture(*args)
            f["complete"] = False
            return f,n
        event = self.offer(self.make(incomplete))
        self.assertEqual(event["state"], "unknown")
        self.assertIn("unconfirmed", event["reason"])

    def test_route_isolation(self):
        obj=self.make()
        self.offer(obj)
        s=live_space.Space(str(Path(self.temp)/"scan"))
        s.research = obj
        routes=live_page.files(s)
        self.assertEqual(routes['/research.json'][0],obj.snapshot)
        self.assertNotIn(obj.db,[x[0] for x in routes.values()])
        html=Path(routes['/'][0]).read_text()
        self.assertIn("Offline fixture",html)
        self.assertEqual(html.count('id="lab-readings"'),1)
        self.assertEqual(routes["/insider.json"][0],s.insider_page)
        self.assertIn('src="/insider.js"',html)
        self.assertFalse(Path(s.insider).exists())

    def test_insider_not_scheduled_or_written(self):
        r = self.make()
        s = live_space.Space(str(Path(self.temp)/"host-new"), lambda: NOW,
                lambda sym:([],[]), lambda keys:{}, lambda:(NOW.isoformat(),15.))
        s.research = r
        with patch.object(live_space.live_insider,"step",side_effect=AssertionError("no polling")) as poll:
            s.tick(["SPY"])
            r.flush()
            poll.assert_not_called()
        self.assertFalse(Path(s.insider).exists())
        self.assertFalse(Path(s.insider_page).exists())

    def test_offline_even_if_page_generation_fails(self):
        host = live_space.Space(str(Path(self.temp)/"offline"), lambda: NOW)
        host.research = self.make()
        with patch.object(host.research, "routes", side_effect=OSError):
            routes = live_page.files(host)
        self.assertNotIn("/research.json", routes)
        path, kind = routes["/"]
        self.assertTrue(kind.startswith("text/plain"))
        self.assertIn("Offline fixture unavailable", Path(path).read_text())
        self.assertEqual(routes["/insider.json"][0], host.insider_page)
        with patch("live_paper.fetch_quotes", side_effect=AssertionError) as fetch:
            self.assertEqual(live_charts.QuoteTape(host).read(),
                             host.research.read())
            fetch.assert_not_called()

    def test_changed_page_cannot_silently_drop_fixture_label(self):
        lab = self.make()
        with patch.object(Path, "read_text", return_value="<body>Example</body>"):
            with self.assertRaisesRegex(ValueError, "safely label"):
                lab.routes(live_page.WEB)
        self.assertFalse((lab.root / "fixture.html").exists())
