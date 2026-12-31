#!/usr/bin/env python3
"""SubMOA live space: SPY, QQQ and IWM, on their own.

A self-contained runtime. It scans with the frozen scoring in
scanner.py, keeps its own ledger, follows one paper position on live
option quotes and serves one page on this machine. It never opens
the main ledger: everything it writes is in one folder, live_data/.
Its results are a separate series and are never pooled with the main
one. Rules: docs/live-space.md.

    submoa run      # scan, quotes and the page
    submoa check    # test every data channel; records nothing
    submoa alerts   # make or show the ntfy topic and send a test
    submoa report   # running figures, not a verdict
    submoa verdict  # the pass/fail rule, at its fixed looks only
    submoa once     # one scan and one quote pass

Settings are KEY=VALUE lines in live_data/settings.env: NTFY_TOPIC, and
NTFY_URL or NTFY_TOKEN if needed. Without a topic nothing is sent.
"""
import argparse
import contextlib
import fcntl
import functools
import http.server
import json
import os
import secrets
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

import live_forward as lf
import live_paper
import live_rule
from data_quality import assess_bars, error_record
from scanner import Config, scan

HOME = os.path.join(lf.HERE, "live_data")
PAGE = os.path.join(lf.HERE, "live_space.html")
SYMBOLS = live_paper.SYMBOLS
PORT = 8787
AT_SECOND = 20          # act this long after each minute starts
AFTER_CLOSE = 20        # minutes kept running to resolve the last trades
PAUSE_MINUTES = 15      # after Yahoo answers 429
MIN_BARS = 80
OPENING_CHECK = 9 * 60 + 40     # ET, minutes after midnight
TROUBLE_MINUTES = 3     # failing this long sends one alert

with open(os.path.join(lf.HERE, "VERSION")) as _handle:
    VERSION = _handle.read().strip()


def utcnow():
    return datetime.now(timezone.utc)


def write_json(path, data):
    """Atomic, so the page never reads half a file."""
    with open(f"{path}.tmp", "w") as handle:
        json.dump(data, handle, indent=1)
    os.replace(f"{path}.tmp", path)


# --------------------------------------------------------------------------- #
# Clock
# --------------------------------------------------------------------------- #

def last_bar(now):
    """Start of the newest completed session bar, or None before 09:35."""
    local = now.astimezone(lf.ET)
    if not lf._is_session_day(local.date()):
        return None
    minutes = min(local.hour * 60 + local.minute,
                  lf.session_close_minutes(local.date()))
    start = minutes // lf.BAR_MINUTES * lf.BAR_MINUTES - lf.BAR_MINUTES
    if start < 9 * 60 + 30:
        return None
    return local.replace(hour=start // 60, minute=start % 60, second=0,
                         microsecond=0)


def in_hours(now):
    local = now.astimezone(lf.ET)
    return last_bar(now) is not None and local.hour * 60 + local.minute \
        <= lf.session_close_minutes(local.date()) + AFTER_CLOSE


# --------------------------------------------------------------------------- #
# Scan
# --------------------------------------------------------------------------- #

class Space:
    """The live space's files plus what it needs to remember."""

    def __init__(self, home=HOME, clock=utcnow,
                 bars_from=lf.fetch_yahoo_with_premarket,
                 quotes_from=live_paper.fetch_quotes,
                 vix_from=live_paper.fetch_vix):
        os.makedirs(home, exist_ok=True)
        self.ledger = os.path.join(home, "ledger.db")
        self.paper = os.path.join(home, "paper.db")
        self.state = os.path.join(home, "sniper_state.json")
        self.live = os.path.join(home, "live_paper.json")
        self.settings = os.path.join(home, "settings.env")
        self.lock = os.path.join(home, "space.lock")
        self.clock, self.bars_from = clock, bars_from
        self.quotes_from, self.vix_from = quotes_from, vix_from
        self.newest = {}               # symbol -> start of its last bar
        self.paused_until = None
        self.checked_on, self.port = None, PORT

    @contextlib.contextmanager
    def only_one(self):
        with open(self.lock, "w") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit("The live space is already running")
            yield

    def due(self, now):
        """Symbols whose newest completed bar has not arrived yet."""
        expected = last_bar(now)
        if expected is None or (self.paused_until
                                and now < self.paused_until):
            return []
        return [s for s in SYMBOLS
                if s not in self.newest or self.newest[s] < expected]

    def scan(self, symbols):
        """Fetch, score, record and resolve; one failure stays its own."""
        conn = lf.connect(self.ledger)
        start, run_at = lf.forward_start(conn), self.clock().isoformat()
        new, closed, errors = [], [], {}
        try:
            for symbol in symbols:
                try:
                    bars, premarket = self.bars_from(symbol)
                    lf.record_data_quality(conn, assess_bars(
                        symbol, bars, self.clock().astimezone(lf.ET),
                        lf.session_close_minutes, lf._is_session_day),
                        run_at)
                    if len(bars) < MIN_BARS:
                        raise ValueError(f"only {len(bars)} bars")
                    entries = []
                    signals = scan(bars, Config(), state_out=entries)
                    new += lf.record_signals(conn, symbol, signals,
                                             "forward", start, bars,
                                             premarket)
                    closed += lf.resolve_open(conn, symbol, bars)
                    lf.write_state_snapshot(conn, symbol, entries, bars)
                    self.newest[symbol] = bars[-1].ts
                except Exception as exc:  # logged, never a made-up bar
                    conn.rollback()
                    errors[symbol] = f"{type(exc).__name__}: {exc}"
                    lf.record_data_quality(conn, error_record(
                        symbol, errors[symbol],
                        self.clock().astimezone(lf.ET)), run_at)
                    if getattr(exc, "code", None) == 429:
                        self.paused_until = self.clock() \
                            + timedelta(minutes=PAUSE_MINUTES)
                        break
            lf.export_state_json(conn, self.state)
        finally:
            conn.close()
        return {"new": new, "closed": closed, "errors": errors}

    def tick(self, symbols=None):
        """Scan whatever is due, then one quote pass."""
        symbols = self.due(self.clock()) if symbols is None else symbols
        scanned = self.scan(symbols) if symbols else \
            {"new": [], "closed": [], "errors": {}}
        if not os.path.exists(self.ledger):
            return {"scan": scanned, "paper": None}
        passed = live_paper.run_pass(self.ledger, self.paper, self.clock,
                                     self.quotes_from, self.vix_from)
        now = self.clock()
        write_json(self.live, {"version": VERSION,
                               "updated_at": now.isoformat(),
                               "market_open": lf.market_open(
                                   now.astimezone(lf.ET)),
                               "errors": passed["errors"],
                               **live_paper.report(self.ledger,
                                                   self.paper)})
        return {"scan": scanned, "paper": passed}


# --------------------------------------------------------------------------- #
# Alerts
# --------------------------------------------------------------------------- #

def messages(passed):
    """(title, text) for a paper trade that closed or opened."""
    out, closed = [], passed["closed"]
    if closed:
        contract = closed["option_ticker"].lstrip("+")
        out.append(
            (f"Closed: {contract}", "No exit price was available")
            if closed["status"] == "unpriced" else
            (f"Closed: {contract} {closed['pnl_usd']:+.2f} USD",
             f"{closed['exit_reason']}. Paid {closed['entry_ask']:.2f}, "
             f"bid {closed['exit_bid']:.2f}, {closed['premium_return']:+.0%} "
             f"after commission. Paper trade, one contract."))
    for s in passed["signals"]:
        if s["decision"] == "opened":
            vix = f"VIX {s['vix']:.1f}" if s["vix"] else "VIX unknown"
            out.append((
                f"{s['symbol']} {s['direction']}: "
                f"{s['option_ticker'].lstrip('+')} at {s['option_ask']:.2f}",
                f"ETF {s['spot']:.2f}, target {s['tp1']:.2f}, stop "
                f"{s['stop']:.2f}. Bid {s['option_bid']:.2f}, {vix}, seen "
                f"{s['lag_minutes']:.1f} min after the bar. Paper trade."))
    return out


def load_settings(path):
    """Settings file into the environment, which wins if both are set."""
    with contextlib.suppress(FileNotFoundError), open(path) as handle:
        for line in handle:
            key, found, value = line.strip().partition("=")
            if found and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


def ntfy_url():
    return (os.environ.get("NTFY_URL", "").strip()
            or "https://ntfy.sh").rstrip("/")


def make_topic(path):
    """Add a random topic to the settings file, readable only by you."""
    topic = f"submoa-{secrets.token_hex(8)}"
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600),
              "a") as handle:
        handle.write(f"NTFY_TOPIC={topic}\n")
    os.environ["NTFY_TOPIC"] = topic
    return topic


def notify(title, text, priority=3):
    """Send to ntfy when a topic is configured. Never stops the space."""
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return False
    headers = {"Content-Type": "application/json"}
    if os.environ.get("NTFY_TOKEN", "").strip():
        headers["Authorization"] = \
            f"Bearer {os.environ['NTFY_TOKEN'].strip()}"
    request = urllib.request.Request(
        ntfy_url(), json.dumps({
            "topic": topic, "title": title, "message": text,
            "priority": priority}).encode(), headers)
    try:
        urllib.request.urlopen(request, timeout=10).close()
        return True
    except (OSError, ValueError) as exc:   # the topic stays out of logs
        print(f"ntfy: {type(exc).__name__}", file=sys.stderr)
        return False


# --------------------------------------------------------------------------- #
# Channel check
# --------------------------------------------------------------------------- #

def _get(url):
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)


def _bars(space):
    now, newest = space.clock(), []
    for symbol in SYMBOLS:
        bars = space.bars_from(symbol)[0]
        if len(bars) < MIN_BARS:
            return "problem", f"{symbol}: only {len(bars)} bars"
        newest.append(bars[-1].ts)
    detail = f"newest bar {min(newest):%d %b %H:%M} ET"
    expected = last_bar(now)
    late = expected and min(newest) < expected \
        - timedelta(minutes=lf.BAR_MINUTES)
    return "problem" if late else "ok", detail


def _vix(space):
    at, value = space.vix_from()
    age = (space.clock() - datetime.fromisoformat(at)).total_seconds() / 60
    late = lf.market_open(space.clock().astimezone(lf.ET)) and age > 30
    return "problem" if late else "ok", \
        f"{value:.2f}, {age:.0f} min old"


def _quotes(space):
    """Two answers from one request: ETF quotes and option quotes."""
    got = live_paper.check(space.clock, space.quotes_from)
    quotes, is_open = got["quotes"], got["market_open"]

    def age(key):
        ages = [q[key] for q in quotes]
        return None if None in ages else max(ages)
    etf, option = age("etf_age_s"), age("option_age_s")

    def told(seconds):
        return "no time stamp" if seconds is None else \
            f"up to {seconds:.0f} s old" if seconds < 120 else \
            f"up to {seconds / 60:.0f} min old"
    statuses = ", ".join(f"{q['symbol']} {q['status']}" for q in quotes)
    if not is_open:
        if any(q["status"] in ("no_price", "missing") for q in quotes):
            return [("problem", f"no answer for some: {statuses}")] * 2
        return ("ok", "answering; market closed, " + (
            told(etf) if all(q["etf_quoted"] for q in quotes)
            else "no overnight bid or ask")), \
            ("unknown", f"answering, {told(option)}; whether they are live "
                        f"shows only while the market is open")
    return (("ok" if etf is not None and etf <= live_paper.MAX_QUOTE_AGE
             and all(q["etf_quoted"] for q in quotes)
             else "problem", told(etf)),
            ("ok" if all(q["status"] == "live" for q in quotes)
             else "problem", f"{statuses}; {told(option)}"))


def _ledger(space):
    if not os.path.exists(space.ledger):
        return "unknown", "not started yet"
    counts = []
    for path in (space.ledger, space.paper):
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                return "problem", f"{os.path.basename(path)} is damaged"
            counts.append(conn.execute(
                "SELECT COUNT(*) FROM signals").fetchone()[0])
        finally:
            conn.close()
    return "ok", f"{counts[0]} signals, {counts[1]} labelled"


def _alerts():
    if not _get(f"{ntfy_url()}/v1/health").get("healthy"):
        return "problem", "the ntfy server reports a fault"
    if not os.environ.get("NTFY_TOPIC", "").strip():
        return "problem", "no topic yet; run: submoa alerts"
    return "ok", "server healthy, topic set"


def _page(port):
    try:
        data = _get(f"http://127.0.0.1:{port}/live_paper.json")
    except ConnectionRefusedError:
        return "unknown", "not running"
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ConnectionRefusedError):
            return "unknown", "not running; start it with: submoa run"
        raise
    return "ok", f"version {data['version']} at http://127.0.0.1:{port}"


def check(space, port=PORT):
    """[(channel, ok|problem|unknown, detail)]. Records nothing."""
    def ask(question, count=1):
        try:
            answer = question()
            return answer if count > 1 else [answer]
        except Exception as exc:
            return [("problem", f"{type(exc).__name__}: {exc}")] * count
    etf, option = ask(lambda: _quotes(space), 2)
    return [(name, *answer) for name, answer in (
        ("Price bars (Yahoo)", ask(lambda: _bars(space))[0]),
        ("VIX (Yahoo)", ask(lambda: _vix(space))[0]),
        ("ETF quotes (Freedom24)", etf),
        ("Option quotes (Freedom24)", option),
        ("Ledger", ask(lambda: _ledger(space))[0]),
        ("Alerts (ntfy)", ask(_alerts)[0]),
        ("Page", ask(lambda: _page(port))[0]))]


def check_text(rows):
    return "\n".join(f"{name}: {state}, {detail}"
                     for name, state, detail in rows)


# --------------------------------------------------------------------------- #
# Page and loop
# --------------------------------------------------------------------------- #

class Pages(http.server.BaseHTTPRequestHandler):
    """The page and the two state files, nothing else."""

    def __init__(self, *args, files, **kwargs):
        self.files = files
        super().__init__(*args, **kwargs)

    def do_GET(self):
        path, kind = self.files.get(self.path.split("?")[0], (None, None))
        try:
            with open(path or os.devnull, "rb") as handle:
                body = handle.read()
        except FileNotFoundError:
            path = None
        self.send_response(200 if path else 404)
        self.send_header("Content-Type", kind or "text/plain")
        self.send_header("Content-Length", str(len(body) if path else 0))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if path:
            self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(space, port=PORT):
    """The page at http://127.0.0.1:PORT, reachable from here only."""
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", port), functools.partial(Pages, files={
            "/": (PAGE, "text/html; charset=utf-8"),
            "/sniper_state.json": (space.state, "application/json"),
            "/live_paper.json": (space.live, "application/json")}))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def log(result, now):
    """One line per event; quiet minutes print nothing."""
    passed = result["paper"] or {}
    for s in passed.get("signals", ()):
        print(f"{now:%H:%M:%S}Z {s['symbol']} {s['direction']} "
              f"{s['timing']}, {s['decision']}", flush=True)
    problems = [f"{k} {v}" for k, v in result["scan"]["errors"].items()] \
        + list(passed.get("errors", ()))
    if problems:
        print(f"{now:%H:%M:%S}Z problem: {'; '.join(problems)}",
              file=sys.stderr, flush=True)


def tell(title, text, priority=3):
    print(f"{title}. {text}", flush=True)
    notify(title, text, priority)


def minute(space, now):
    """One tick with its alerts. Returns what went wrong, or None."""
    result = space.tick()
    log(result, now)
    for title, text in messages(result["paper"]) if result["paper"] else ():
        tell(title, text, 4)
    local = now.astimezone(lf.ET)
    if space.checked_on != local.date() \
            and local.hour * 60 + local.minute >= OPENING_CHECK \
            and lf.market_open(local):
        space.checked_on = local.date()
        rows = check(space, space.port)
        bad = [name for name, state, _ in rows if state == "problem"]
        tell(f"Opening check: {', '.join(bad) if bad else 'all working'}",
             check_text(rows), 4 if bad else 3)
    problems = list(result["scan"]["errors"].values()) \
        + list((result["paper"] or {}).get("errors", ()))
    return "; ".join(problems) or None


def run(space, sleep=time.sleep):
    failing = 0
    while True:
        now = space.clock()
        if in_hours(now):
            try:
                problem = minute(space, now)
            except Exception as exc:   # one bad minute never ends the day
                problem = f"{type(exc).__name__}: {exc}"
                print(f"{now:%H:%M:%S}Z {problem}", file=sys.stderr,
                      flush=True)
            if problem:
                failing += 1
                if failing == TROUBLE_MINUTES:
                    tell("Data problem", problem, 4)
            else:
                if failing >= TROUBLE_MINUTES:
                    tell("Data is back", f"After {failing} minutes")
                failing = 0
        now = space.clock()
        following = now.replace(second=AT_SECOND, microsecond=0)
        if following <= now:
            following += timedelta(minutes=1)
        sleep((following - now).total_seconds())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="submoa",
                                 description=__doc__.splitlines()[0])
    ap.add_argument("--version", action="version",
                    version=f"SubMOA {VERSION}")
    ap.add_argument("command", choices=("run", "check", "alerts", "report",
                                        "verdict", "once"))
    ap.add_argument("--home", default=HOME)
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args(argv)
    space = Space(args.home)
    space.port = args.port
    load_settings(space.settings)
    if args.command == "check":
        rows = check(space, args.port)
        for name, state, detail in rows:
            print(f"{state.upper():8} {name:26} {detail}")
        return 1 if any(state == "problem" for _, state, _ in rows) else 0
    if args.command == "alerts":
        topic = os.environ.get("NTFY_TOPIC", "").strip() \
            or make_topic(space.settings)
        print(f"Topic:  {topic}\nWeb:    {ntfy_url()}/{topic}\n"
              f"Anyone who knows the topic can read your alerts.")
        sent = notify("SubMOA alerts work", "This is a test.")
        print("Test sent" if sent else "The test could not be sent")
        return 0 if sent else 1
    if args.command in ("report", "verdict"):
        if not (os.path.exists(space.ledger)
                and os.path.exists(space.paper)):
            print("The live space has not run yet", file=sys.stderr)
            return 1
        if args.command == "verdict":
            print(live_rule.text(live_rule.evaluate(
                space.ledger, space.paper,
                space.clock().astimezone(lf.ET).date())))
            return 0
        print(json.dumps(live_paper.report(space.ledger, space.paper),
                         indent=2))
        return 0
    with space.only_one():
        if args.command == "once":
            result = space.tick(SYMBOLS)
            print(json.dumps(result, indent=2, default=str))
            return 1 if result["scan"]["errors"] else 0
        serve(space, args.port)
        print(f"Live space: http://127.0.0.1:{args.port}", flush=True)
        with contextlib.suppress(KeyboardInterrupt):
            space.tick(SYMBOLS)        # show the last session right away
            run(space)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
