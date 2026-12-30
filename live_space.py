#!/usr/bin/env python3
"""SubMOA live space: SPY, QQQ and IWM, on their own.

A self-contained runtime. It scans with the frozen scoring in
scanner.py, keeps its own ledger, follows one paper position on live
option quotes and serves one page on this machine. It never opens
the main ledger: everything it writes is in one folder, live_data/.
Its results are a separate series and are never pooled with the main
one. Rules: docs/live-space.md.

    python3 live_space.py run      # scan, quotes and the page
    python3 live_space.py once     # one scan and one quote pass
    python3 live_space.py check    # are option quotes live? writes nothing
    python3 live_space.py report   # running figures, not a verdict

Alerts: set NTFY_TOPIC (and NTFY_URL, NTFY_TOKEN if needed) in the
environment. Without it nothing is sent.
"""
import argparse
import contextlib
import fcntl
import functools
import http.server
import json
import os
import sys
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import live_forward as lf
import live_paper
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
        self.lock = os.path.join(home, "space.lock")
        self.clock, self.bars_from = clock, bars_from
        self.quotes_from, self.vix_from = quotes_from, vix_from
        self.newest = {}               # symbol -> start of its last bar
        self.paused_until = None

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
        write_json(self.live, {"updated_at": now.isoformat(),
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


def notify(title, text):
    """Send to ntfy when a topic is configured. Never stops the space."""
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return False
    headers = {"Content-Type": "application/json"}
    if os.environ.get("NTFY_TOKEN", "").strip():
        headers["Authorization"] = \
            f"Bearer {os.environ['NTFY_TOKEN'].strip()}"
    request = urllib.request.Request(
        os.environ.get("NTFY_URL", "").strip() or "https://ntfy.sh",
        json.dumps({"topic": topic, "title": title,
                    "message": text}).encode(), headers)
    try:
        urllib.request.urlopen(request, timeout=10).close()
        return True
    except (OSError, ValueError) as exc:   # the topic stays out of logs
        print(f"ntfy: {type(exc).__name__}", file=sys.stderr)
        return False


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


def run(space, sleep=time.sleep):
    while True:
        now = space.clock()
        if in_hours(now):
            try:
                result = space.tick()
                log(result, now)
                for title, text in messages(result["paper"]) \
                        if result["paper"] else ():
                    print(f"{title}. {text}", flush=True)
                    notify(title, text)
            except Exception as exc:   # one bad minute never ends the day
                print(f"{now:%H:%M:%S}Z {type(exc).__name__}: {exc}",
                      file=sys.stderr, flush=True)
        now = space.clock()
        following = now.replace(second=AT_SECOND, microsecond=0)
        if following <= now:
            following += timedelta(minutes=1)
        sleep((following - now).total_seconds())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("run", "once", "check", "report"))
    ap.add_argument("--home", default=HOME)
    ap.add_argument("--port", type=int, default=PORT)
    args = ap.parse_args(argv)
    if args.command == "check":
        print(json.dumps(live_paper.check(utcnow), indent=2))
        return 0
    space = Space(args.home)
    if args.command == "report":
        if not os.path.exists(space.ledger):
            print("The live space has not run yet", file=sys.stderr)
            return 1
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
