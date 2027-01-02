"""Append-only local observation sidecar. Off unless explicitly injected.

Only fixture recording is enabled in this version. No environment switch,
account endpoints, alerts, HTTP writes or backfill/reclassification path.
"""
from __future__ import annotations
import contextlib
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import queue
import sqlite3
import sys
import tempfile
import threading
from zoneinfo import ZoneInfo

from research_signals import decision, DEFINITION

SCHEMA = "submoa.fixture-observation.v1"
ET = ZoneInfo("America/New_York")
SQL = """
CREATE TABLE IF NOT EXISTS observations(
 seq INTEGER PRIMARY KEY,
 id TEXT NOT NULL UNIQUE,
 source TEXT NOT NULL CHECK(source='fixture'),
 body TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS no_revision BEFORE UPDATE ON observations
 BEGIN SELECT RAISE(ABORT, 'immutable'); END;
CREATE TRIGGER IF NOT EXISTS no_deletion BEFORE DELETE ON observations
 BEGIN SELECT RAISE(ABORT, 'immutable'); END;
CREATE TRIGGER IF NOT EXISTS no_replacement BEFORE INSERT ON observations
 WHEN EXISTS(SELECT 1 FROM observations WHERE id=NEW.id OR seq=NEW.seq)
 BEGIN SELECT RAISE(ABORT, 'already observed'); END;
"""


def canonical(obj):
    return json.dumps(obj, allow_nan=False, sort_keys=True,
                      ensure_ascii=False, separators=(",", ":"))


def atomic(path, body):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as out:
            out.write(body)
            out.flush()
            os.fchmod(out.fileno(), 0o444)
            os.fsync(out.fileno())
        os.replace(name, path)
        parent = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class Recorder:
    def __init__(self, parent, feed=None, *, fixture=False):
        self.fixture_preview = fixture is True and callable(feed)
        if not self.fixture_preview:
            return
        self.feed = feed
        self.root = Path(parent) / "fixture-research-v1"
        if self.root.is_symlink():
            raise ValueError("no redirected writes")
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = self.root / "observations.sqlite3"
        self.snapshot = self.root / "research.json"
        if self.db.is_symlink() or self.snapshot.is_symlink():
            raise ValueError("no redirected state")
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            db.executescript(SQL)
        self._queue = queue.Queue(maxsize=8)
        self.worker = threading.Thread(target=self._run, daemon=True)
        self.worker.start()

    def offer(self, completed, now):
        if self.fixture_preview:
            try:
                self._queue.put_nowait((dict(completed), now))
            except queue.Full:
                print("research unknown: queue full", file=sys.stderr)

    def finish(self):
        """Fixture test/preview only. Never invoked by the scanner."""
        if self.fixture_preview and self.worker.is_alive():
            self._queue.join()
            self._queue.put(None)
            self.worker.join(timeout=3)

    def flush(self):
        if self.fixture_preview:
            self._queue.join()

    def _run(self):
        while True:
            task = self._queue.get()
            try:
                if task is None:
                    return
                self._process(*task)
            except Exception as exc:
                reason = "storage error: " + type(exc).__name__
                print("research unknown: " + reason, file=sys.stderr)
                with contextlib.suppress(Exception):
                    self.publish([self.unknown("SPY", task[1], reason)])
            finally:
                self._queue.task_done()

    @staticmethod
    def key(symbol, when, phase):
        key = "/".join((SCHEMA, DEFINITION, symbol, when, phase))
        return hashlib.sha256(key.encode()).hexdigest()[:20]

    def unknown(self, s, now, why):
        at = now.astimezone(ET).isoformat()
        return dict(id=self.key(s, at, "unknown"), source="fixture",
                    definition=DEFINITION, state="unknown",
                    symbol=s, session=at[:10], as_of=at,
                    evidence="Synthetic only", freshness="Unavailable",
                    reason=why, eligibility="Unknown. No order.")

    def _process(self, completed, now):
        for s in ("SPY", "QQQ", "IWM"):
            if s not in completed:
                continue
            if completed[s] is None:
                self.append(self.unknown(s, now, "Missing or stale completed bar"))
                continue
            try:
                last = completed[s]
                if last.utcoffset() is None or now.utcoffset() is None:
                    raise ValueError("missing bar")
                at = last.astimezone(ET)
                if not "2016-02-01" <= at.date().isoformat() <= "2023-12-29":
                    raise PermissionError("outside synthetic calendar")
                if at.date() != now.astimezone(ET).date():
                    raise ValueError("wrong session")
                frame, annotation = self.feed(s, at, now)
                if frame.get("source") != "fixture":
                    raise PermissionError("fixture input required")
                # A stale observation must not be painted on today's data.
                for field in ("bar_start", "decision", "observed"):
                    t = datetime.fromisoformat(frame[field])
                    if (t.utcoffset() is None or t.date() != at.date()
                            or t.utcoffset() != at.utcoffset()):
                        raise ValueError("wrong observation clock")
                if datetime.fromisoformat(frame["observed"]) > now:
                    raise ValueError("observation in the future")
                if datetime.fromisoformat(frame["bar_start"]) > at:
                    raise ValueError("missing confirmed bar")
                result = decision(frame)
                if result["state"] == "unknown":
                    event = self.unknown(s, now, result["reason"])
                else:
                    phase = annotation["phase"]
                    if phase not in ("observation", "resolution"):
                        raise ValueError("unsupported phase")
                    if phase == "observation" and datetime.fromisoformat(frame["bar_start"]) != at:
                        raise ValueError("superseded bar")
                    if phase == "resolution":
                        for field in ("fill", "exit_from", "exit_to"):
                            when = datetime.fromisoformat(annotation[field])
                            if when > now or when.astimezone(ET).date() != at.date():
                                raise ValueError("invalid resolution clock")
                    event = dict(annotation)
                    event.update(id=self.key(s, frame["decision"], phase),
                        source="fixture", definition=DEFINITION,
                        state=result["state"], symbol=s,
                        session=at.date().isoformat(), cell=frame["cell"],
                        bar_start=frame["bar_start"], decision=frame["decision"],
                        observed=frame["observed"], reason=result["reason"],
                        as_of=now.astimezone(ET).isoformat(),
                        evidence="Synthetic only", freshness="Frozen fixture",
                        side="Long" if s in result["picks"] else "None",
                        eligibility="Excluded from trading and paper counts")
                canonical(event)
            except Exception as exc:
                event = self.unknown(s, now, "fixture input: " + type(exc).__name__)
            self.append(event)

    def append(self, event):
        if not self.fixture_preview or event.get("source") != "fixture":
            raise PermissionError("research recorder disabled")
        with contextlib.closing(sqlite3.connect(self.db, timeout=1)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                previous = db.execute(
                    "SELECT body FROM observations WHERE id=?",
                    (event["id"],)).fetchone()
                if not previous:
                    db.execute("INSERT INTO observations(id,source,body) "
                               "VALUES (?,?,?)", (event["id"], "fixture",
                                                  canonical(event)))
            # The first payload wins on repeat delivery, even after restart.
            rows = db.execute("SELECT body FROM observations ORDER BY seq")
            current = {}
            for (body,) in rows:
                val = json.loads(body)
                current[val["symbol"]] = val
            self.publish(list(current.values()))

    def publish(self, events):
        atomic(self.snapshot, canonical(dict(schema=SCHEMA, events=events,
            source="fixture", orders=False, status="NO DEMONSTRATED EDGE")))

    @staticmethod
    def read():
        return {"state": "offline fixture", "quotes": {}, "max_age_s": 0}

    def routes(self, web):
        if not self.fixture_preview:
            return {}
        base = Path(web)
        page = self.root / "fixture.html"
        original = (base / "index.html").read_text(encoding="utf8")
        html = original.replace("<title>SubMOA</title>",
                   '<title>SubMOA | Offline fixture</title>'
                   '<meta http-equiv="Content-Security-Policy" '
                   'content="default-src \'self\'; connect-src \'self\'; '
                   'style-src \'self\' \'unsafe-inline\'; object-src \'none\'">')
        html = html.replace("</head>", '<link rel="stylesheet" '
                            'href="/research.css"></head>')
        html = html.replace("<body>", '<body class="fixture">')
        html = html.replace("</h1>", '</h1><span id="lab-notice">'
                            'Offline fixture · Synthetic prices · No orders</span>')
        html = html.replace('<div id="chart-header">',
            '<div id="lab-tools"></div><div id="chart-header">')
        html = html.replace('<div class="head"><h2 id="readings-title"',
            '<div id="lab-readings" aria-label="Research event"></div>'
            '<div class="head"><h2 id="readings-title"')
        html = html.replace('</body>', '<script src="/research.js"></script></body>')
        for marker in ('<body class="fixture">', 'id="lab-notice"',
                       'id="lab-tools"', 'id="lab-readings"', 'src="/research.js"'):
            if html.count(marker) != 1:
                raise ValueError("fixture cannot safely label this page")
        atomic(page, html)
        return {"/": (page, "text/html; charset=utf-8"),
                "/research.json": (self.snapshot, "application/json"),
                "/research.js": (base / "research.js", "text/javascript"),
                "/research.css": (base / "research.css", "text/css")}
