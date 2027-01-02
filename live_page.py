"""The live space's page: what it shows and the server behind it.

Display only. It reads what the scanner and the paper trades stored and
never scores, records or judges anything itself, so changing the page
cannot change a result.
"""
import functools
import gzip
import http.server
import json
import os
import threading
from datetime import datetime, timedelta

import live_charts
import live_forward as lf
import live_paper
import live_rule
import module_ledger

WEB = os.path.join(lf.HERE, "web")
OPEN = 9 * 60 + 30              # ET, minutes after midnight


def _minutes(at):
    return at.hour * 60 + at.minute


def _at(day, minutes):
    return datetime(day.year, day.month, day.day, minutes // 60,
                    minutes % 60, tzinfo=lf.ET)


def chart(bars, entries, geometry=None):
    """The newest session of one ETF: bars, VWAP and the scanner's scores.

    entries: what scan() reported per bar. A bar it did not score keeps
    the reason instead, so a gap is never drawn as a low score.
    """
    return live_charts.frame(bars, lf.BAR_MINUTES, entries, geometry)


def market(now):
    """Whether it is open, and when it next opens or closes."""
    local = now.astimezone(lf.ET)
    day = local.date()
    is_open = lf._is_session_day(day) and OPEN <= _minutes(local) \
        < lf.session_close_minutes(day)
    if not lf._is_session_day(day) \
            or _minutes(local) >= lf.session_close_minutes(day):
        day += timedelta(days=1)
        while not lf._is_session_day(day):
            day += timedelta(days=1)
    return {"open": is_open,
            "opens_at": _at(day, OPEN).isoformat(),
            "closes_at": _at(day, lf.session_close_minutes(day)).isoformat()}


def coverage(ledger, now):
    """Today's price bars: in time, missed or still to come.

    Outside the session it shows the last one that was followed, or the
    next one: a day nobody was running is not a day of missed bars.
    """
    local = now.astimezone(lf.ET)
    got = live_rule.received(live_rule._read(
        ledger, "SELECT run_at,symbol,status,last_bar_ts FROM data_quality "
        "WHERE last_bar_ts>=?",
        ((local - timedelta(days=7)).date().isoformat(),)))
    day = local.date()
    if not lf._is_session_day(day) or _minutes(local) < OPEN or (
            day not in got
            and _minutes(local) >= lf.session_close_minutes(day)):
        followed = [d for d in got if d < day]
        day = max(followed) if followed else \
            datetime.fromisoformat(market(now)["opens_at"]).date()
    states = []
    for slot in live_rule.slots(day):
        due = _at(day, slot) + timedelta(
            minutes=lf.BAR_MINUTES + live_rule.MAX_BAR_DELAY)
        both = len(got.get(day, {}).get(slot, ())) == len(live_paper.TRADED)
        states.append("in_time" if both else
                      "missed" if local > due else "waiting")
    return {"date": day.isoformat(), "bars": states,
            "first_at": _at(day, live_rule.FIRST_BAR).isoformat(),
            "needed": live_rule.MIN_COVERAGE}


def rule(ledger, paper, now):
    """The verdict so far, plus when each look is due at the earliest."""
    today = now.astimezone(lf.ET).date()
    out = live_rule.evaluate(ledger, paper, today)
    out["meaning"] = live_rule.MEANING[out["verdict"]]
    day, count, due = max(today, live_rule.START), out["counted_sessions"], {}
    while count < live_rule.LOOKS[-1]:
        if lf._is_session_day(day):
            count += 1
            if count in live_rule.LOOKS:
                due[count] = day.isoformat()
        day += timedelta(days=1)
    out["due"], out["starts_at"] = due, _at(live_rule.START, OPEN).isoformat()
    return out


def history(paper, now):
    """Every finished paper trade, and VIX today."""
    trades = live_rule._read(
        paper, "SELECT closed_at,symbol,direction,exit_reason,pnl_usd "
        "FROM positions WHERE status='closed' ORDER BY closed_at,id")
    total = 0.0
    for trade in trades:
        total += trade["pnl_usd"]
        trade["running_usd"] = round(total, 2)
    day = now.astimezone(lf.ET).date()
    vix = live_rule._read(paper, "SELECT quote_at,value FROM vix "
                          "WHERE quote_at>=? ORDER BY quote_at",
                          (_at(day, OPEN).astimezone(
                              live_rule.UTC).isoformat(),))
    return {"results": trades, "vix_today": vix}


def _figures(name, told):
    return {"name": name, "marked": told.get("marked", []), **{
        key: value if isinstance(value, int) or value is None
        else round(value, 4) for key, value in told.items()
        if key != "marked"}}


def modules(path, now):
    """The module ledger for the page: each setup on its own so far."""
    rows = module_ledger.read(path)
    tables = module_ledger.summary(rows)
    return {
        "updated_at": now.isoformat(),
        "definition": module_ledger.DEFINITION,
        "entries": len(rows),
        "sessions": len({row["signal_ts"][:10] for row in rows}),
        "recorded": module_ledger.counts(path),
        "timeframes": [{
            "minutes": minutes,
            "modules": [_figures(name, tables[minutes]["modules"][name])
                        for name in module_ledger.MODULES
                        if name in tables[minutes]["modules"]],
            "known": [_figures(f"{split}: {value}",
                               tables[minutes]["known"][split, value])
                      for split, values in module_ledger.SPLITS.items()
                      for value in (*values, "unknown")
                      if (split, value) in tables[minutes]["known"]]}
            for minutes in tables],
        "watch": [{**cell, "value": None if cell["value"] is None
                   else round(cell["value"], 4),
                   "t": None if cell["t"] is None else round(cell["t"], 2)}
                  for cell in module_ledger.watch(rows)]}


# --------------------------------------------------------------------------- #
# Server
# --------------------------------------------------------------------------- #

class Pages(http.server.BaseHTTPRequestHandler):
    """A fixed list of files, nothing else."""

    def __init__(self, *args, files, tape, **kwargs):
        self.files, self.tape = files, tape
        super().__init__(*args, **kwargs)

    def do_GET(self):
        name = self.path.split("?")[0]
        if name == "/quotes.json":
            body = json.dumps(self.tape.read(), allow_nan=False).encode()
            return self.respond(200, "application/json", body)
        path, kind = self.files.get(name, (None, None))
        tag = None
        try:
            with open(path or os.devnull, "rb") as handle:
                if path and name.endswith(".json"):
                    # Atomic replacement means the opened inode always
                    # describes the bytes sent, even mid-scan.
                    stat = os.fstat(handle.fileno())
                    tag = f'W/"{stat.st_ino}-{stat.st_mtime_ns}-{stat.st_size}"'
                    if self.headers.get("If-None-Match") == tag:
                        self.send_response(304)
                        self.send_header("ETag", tag)
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        return
                body = handle.read()
        except FileNotFoundError:
            path = None
        self.respond(200 if path else 404, kind or "text/plain",
                     body if path else b"", tag)

    def respond(self, status, kind, body, tag=None):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("X-Content-Type-Options", "nosniff")
        if tag:
            self.send_header("ETag", tag)
            self.send_header("Vary", "Accept-Encoding")
            encodings = self.headers.get("Accept-Encoding", "").split(",")
            if len(body) > 4096 and "gzip" in (v.strip() for v in encodings):
                body = gzip.compress(body, compresslevel=2)
                self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if body:
            self.wfile.write(body)

    def log_message(self, *args):
        pass


def files(space):
    web = {name: (os.path.join(WEB, name.lstrip("/")), kind)
           for name, kind in (
               ("/app.js", "text/javascript; charset=utf-8"),
               ("/chart.js", "text/javascript; charset=utf-8"),
               ("/chart-plot.js", "text/javascript; charset=utf-8"),
               ("/chart.css", "text/css; charset=utf-8"),
               ("/style.css", "text/css; charset=utf-8"),
               ("/instruments.js", "text/javascript; charset=utf-8"),
               ("/instruments.css", "text/css; charset=utf-8"),
               ("/modules.js", "text/javascript; charset=utf-8"),
               ("/insider.js", "text/javascript; charset=utf-8"),
               ("/modules.css", "text/css; charset=utf-8"),
               ("/mark.svg", "image/svg+xml"),
               *((f"/barlow-{weight}.woff2", "font/woff2")
                 for weight in (400, 500, 600)))}
    # Only the fixture replaces the page. The normal JSON endpoints below
    # keep their own files, including the independent insider ledger.
    lab = getattr(space, "research", None)
    if getattr(lab, "fixture_preview", False) is True:
        try:
            web.update(lab.routes(WEB))
        except Exception as exc:
            # Never present synthetic prices on an unlabelled live page.
            web["/"] = (os.path.join(WEB, "research-unavailable.txt"),
                        "text/plain; charset=utf-8")
            print(f"research unknown: {type(exc).__name__}")
    return {"/": (os.path.join(WEB, "index.html"),
                  "text/html; charset=utf-8"), **web,
            "/submoa.pine": (os.path.join(lf.HERE, "sniper_rebuild.pine"),
                              "text/plain; charset=utf-8"),
            "/sniper_state.json": (space.state, "application/json"),
            "/live_paper.json": (space.live, "application/json"),
            "/chart.json": (space.chart, "application/json"),
            "/modules.json": (space.module_page, "application/json"),
            "/insider.json": (space.insider_page, "application/json")}


def serve(space, port):
    """The page at http://127.0.0.1:PORT, reachable from here only."""
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", port), functools.partial(
            Pages, files=files(space), tape=live_charts.QuoteTape(space)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
