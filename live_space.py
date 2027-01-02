#!/usr/bin/env python3
"""SubMOA live space: SPY, QQQ and IWM, on their own.

A self-contained runtime. It scans with the frozen scoring in
scanner.py, keeps its own ledger, follows its paper positions on live
option quotes and serves one page on this machine. It never opens
the main ledger: everything it writes is in one folder, live_data/,
apart from the copies in BACKUP_DIR and BACKUP_BUCKET. Its results are
a separate series and are never pooled with the main one. Rules:
docs/live-space.md.

    submoa start    # start in the background and show the address

The other commands are in COMMANDS below. Settings are KEY=VALUE lines
in live_data/settings.env: NTFY_TOPIC, NTFY_URL or NTFY_TOKEN if
needed, BACKUP_DIR and BACKUP_BUCKET. Without a topic nothing is sent.
Set SEC_CONTACT for the separate insider paper ledger (docs/insider.md).
"""
import argparse
import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import freedom24
import live_backup
import live_charts
import live_forward as lf
import live_insider
import live_modules
import live_page
import live_paper
import live_phone
import live_rule
import module_ledger
from data_quality import assess_bars, error_record
from live_phone import make_topic, notify, ntfy_url
from scanner import Config, scan

HOME = os.path.join(lf.HERE, "live_data")
SYMBOLS = live_paper.SYMBOLS
WARSAW = ZoneInfo("Europe/Warsaw")      # every time shown to the owner
PORT = 8787
AT_SECOND = 20          # act this long after each minute starts
AFTER_CLOSE = 20        # minutes kept running to resolve the last trades
PAUSE_MINUTES = 15      # after Yahoo answers 429
MIN_BARS = 80
OPENING_CHECK = 9 * 60 + 40     # ET, minutes after midnight
TROUBLE_MINUTES = 3     # failing this long sends one alert
RECHECK_MINUTES = 30    # how often the page's channel list is renewed
WAIT_SECONDS = 30       # for the space to start or stop
LOW_BATTERY = 30        # percent, about one session on a laptop
QUIET_MINUTES = 12      # silence in the session before ntfy raises the alarm
RENEW_MINUTES = 5       # ntfy.sh takes 250 messages a day
LONGEST_ALARM = timedelta(hours=71)     # ntfy.sh refuses more than 3 days
RETRY_MINUTES = 30      # after a copy failed

COMMANDS = {
    "start": "start in the background and show the address",
    "stop": "stop it",
    "restart": "stop it and start it again",
    "status": "is it running, and what is it doing",
    "check": "test every data channel; records nothing",
    "alerts": "make or show the ntfy topic and send a test",
    "connect": "add your Freedom24 key and compare its quotes",
    "disconnect": "remove that key from this Mac",
    "backup": "copy the databases now and read the copy back",
    "restore": "put a copy into an empty data folder: restore COPY",
    "report": "running figures, not a verdict",
    "modules": "each setup on its own: entries and results so far",
    "insider": "insider buying: filings and paper positions",
    "verdict": "the pass/fail rule, at its fixed looks only",
    "run": "run in this window until Ctrl+C",
    "once": "one scan and one quote pass"}

with open(os.path.join(lf.HERE, "VERSION")) as _handle:
    VERSION = _handle.read().strip()


def utcnow():
    return datetime.now(timezone.utc)


def warsaw(at):
    """An ISO time as the owner reads it: 31 Dec, 15:30."""
    moment = datetime.fromisoformat(at).astimezone(WARSAW)
    return f"{moment.day} {moment:%b, %H:%M}"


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


def last_end(now):
    """When the newest finished session was over for SubMOA."""
    local = now.astimezone(lf.ET)
    day = local.date()
    while True:
        if lf._is_session_day(day):
            close = lf.session_close_minutes(day)
            end = datetime(day.year, day.month, day.day, close // 60,
                           close % 60, tzinfo=lf.ET) \
                + timedelta(minutes=AFTER_CLOSE + 1)
            if end <= local:
                return end
        day -= timedelta(days=1)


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
        self.home = home
        self.research = None  # Injected only by the offline fixture.
        self.ledger = os.path.join(home, "ledger.db")
        self.paper = os.path.join(home, "paper.db")
        self.modules = os.path.join(home, "modules.db")
        self.module_page = os.path.join(home, "modules.json")
        self.insider = os.path.join(home, "insider.db")
        self.insider_page = os.path.join(home, "insider.json")
        self.insider_shown = False
        self.minute_bars_from = live_modules.minute_bars
        self.minutes_paused = None
        self.state = os.path.join(home, "sniper_state.json")
        self.live = os.path.join(home, "live_paper.json")
        self.chart = os.path.join(home, "chart.json")
        self.log = os.path.join(home, "live.log")
        self.settings = os.path.join(home, "settings.env")
        self.lock = os.path.join(home, "space.lock")
        self.clock, self.bars_from = clock, bars_from
        self.quotes_from, self.vix_from = quotes_from, vix_from
        self.broker = "Freedom24"      # or "your Freedom24" when signed in
        self.newest = {}               # symbol -> start of its last bar
        self.paused_until = None
        self.checked_on, self.port = None, PORT
        self.battery_told_on = None
        self.charts, self.rule = {}, None     # for the page only
        self.chart_basis = {}
        self.channels = None                  # last channel check
        self.alarm, self.alarm_refused = None, False  # held by ntfy
        self.copied, self.copy_error = None, None     # newest copy
        self.copy_again_at = None
        self.seen = None                      # end of the last scan pass

    @contextlib.contextmanager
    def only_one(self):
        with open(self.lock, "a+") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit("SubMOA is already running") from None
            handle.truncate(0)
            handle.write(str(os.getpid()))
            handle.flush()
            yield

    def running(self):
        """Process number of the running copy, or None."""
        with open(self.lock, "a+") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return None
            except BlockingIOError:
                handle.seek(0)
                return int(handle.read() or 0)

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
        new, closed, errors, seen = [], [], {}, {}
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
                    entries, geometry = [], {}
                    signals = scan(bars, Config(), state_out=entries,
                                   chart_out=geometry)
                    new += lf.record_signals(conn, symbol, signals,
                                             "forward", start, bars,
                                             premarket)
                    closed += lf.resolve_open(conn, symbol, bars)
                    lf.write_state_snapshot(conn, symbol, entries, bars)
                    self.newest[symbol] = bars[-1].ts
                    self.draw(symbol, bars, entries, geometry)
                    seen[symbol] = bars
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
        frames = self.apart(seen)
        if seen:
            self.publish_charts(seen, frames)
        return {"new": new, "closed": closed, "errors": errors}

    def draw(self, symbol, bars, entries, geometry):
        """Chart data. A fault here must never cost a signal."""
        try:
            self.charts[symbol] = live_page.chart(bars, entries, geometry)
            self.chart_basis[symbol] = {5: live_charts.basis(bars)}
        except Exception as exc:
            self.charts.pop(symbol, None)
            self.chart_basis.pop(symbol, None)
            print(f"chart {symbol}: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)

    def apart(self, seen):
        """Each module's own entries, after the scan is recorded and the
        ledger is closed. A fault here never costs a signal."""
        if not seen:
            return {}
        frames = {}
        try:
            told, self.minutes_paused = live_modules.run(
                self.modules, seen, self.clock(), VERSION,
                self.minute_bars_from, self.minutes_paused, frames_out=frames)
            for symbol, one in told.items():
                for frame, error in one["errors"].items():
                    print(f"modules {symbol} {frame}: {error}",
                          file=sys.stderr, flush=True)
            write_json(self.module_page, live_page.modules(
                self.modules, self.clock()))
        except Exception as exc:
            print(f"modules: {type(exc).__name__}: {exc}",
                  file=sys.stderr, flush=True)
        return frames

    def publish_charts(self, seen, frames):
        """Export only after recording. Never mix frames from different
        sessions, and don't lose the 5-minute chart to a missing study."""
        for symbol in seen:
            view = self.charts.get(symbol)
            if not view or view["date"] != seen[symbol][-1].ts.date().isoformat():
                continue
            view["frames"] = {}
            view["minute_enabled"] = bool(
                self.minute_bars_from and live_modules.wanted())
            for length, payload in frames.get(symbol, {}).items():
                try:
                    bars, study = payload
                    if not bars or bars[-1].ts.date().isoformat() != view["date"]:
                        continue
                    view["frames"][str(length)] = live_charts.frame(
                        bars, length, **study)
                    self.chart_basis[symbol] = {**self.chart_basis[symbol],
                                                length: live_charts.basis(bars)}
                except Exception as exc:
                    print(f"chart {symbol} {length}: {type(exc).__name__}",
                          file=sys.stderr, flush=True)
            for key, read, path, scope in (
                    ("signals", live_charts.signals, self.ledger, view["date"]),
                    ("setups", live_charts.setups, self.modules, view)):
                try:
                    view[key] = read(path, symbol, scope)
                except Exception as exc:
                    view[key] = None
                    print(f"chart {symbol} {key}: {type(exc).__name__}",
                          file=sys.stderr, flush=True)
        try:
            write_json(self.chart, self.charts)
        except Exception as exc:
            print(f"chart export: {type(exc).__name__}", file=sys.stderr, flush=True)

    def page_data(self, now, scanned):
        """Extra figures for the page, or none of them if one fails."""
        try:
            if scanned or self.rule is None:
                self.rule = live_page.rule(self.ledger, self.paper, now)
            return {"market": live_page.market(now), "rule": self.rule,
                    "coverage": live_page.coverage(self.ledger, now),
                    "channels": self.channels,
                    **live_page.history(self.paper, now)}
        except Exception as exc:
            print(f"page: {type(exc).__name__}: {exc}", file=sys.stderr,
                  flush=True)
            return {}

    def channels_old(self, now):
        return self.channels is not None and now - datetime.fromisoformat(
            self.channels["at"]) >= timedelta(minutes=RECHECK_MINUTES)

    def check_channels(self):
        rows = check(self, self.port)
        self.channels = {"at": self.clock().isoformat(), "rows": [
            row for row in rows if row[0] not in ("Page", "Ledger")]}
        return rows

    def look_back(self):
        """What an earlier run left: its last sign of life and copy."""
        with contextlib.suppress(OSError, ValueError, KeyError):
            with open(self.live) as handle:
                self.seen = datetime.fromisoformat(
                    json.load(handle)["updated_at"])
        with contextlib.suppress(OSError, ValueError, KeyError):
            self.copied = live_backup.newest(self.home)

    def keep_alarm(self, now):
        """Move the held message on, so it arrives only in silence."""
        market = live_page.market(now)
        opens, closes = (datetime.fromisoformat(market[key])
                         for key in ("opens_at", "closes_at"))
        name, quiet = f"submoa-{opens.date()}", \
            timedelta(minutes=QUIET_MINUTES)
        if market["open"]:
            due, step = now + quiet, timedelta(minutes=RENEW_MINUTES)
        elif opens + quiet - now <= LONGEST_ALARM:
            due, step = opens + quiet, timedelta(0)
        else:
            due, step = now + LONGEST_ALARM, timedelta(hours=6)
        old = self.alarm
        if old and old["name"] == name and due \
                - datetime.fromisoformat(old["due"]) <= step:
            return
        what = f"closes {warsaw(closes.isoformat())}" if market["open"] \
            else f"opens {warsaw(opens.isoformat())}"
        self.alarm_refused = not live_phone.set_alarm(
            name, due, "SubMOA is not running",
            f"Last seen {warsaw(now.isoformat())}. The US market {what}. "
            "Check that its computer is on, awake and online, then run: "
            "submoa start")
        if not self.alarm_refused:
            self.alarm = {"name": name, "due": due.isoformat()}
            if old and old["name"] != name:
                live_phone.clear_alarm(old["name"])

    def scan_insider(self):
        """One bounded batch. No live quotes or scanner state involved."""
        now = self.clock()
        if not live_insider.outside(now):
            return
        try:
            result = live_insider.step(self.insider, now, VERSION,
                                       clock=self.clock)
            for row in result["alerts"]:
                tell(f"{row['symbol']}: insider buying",
                     f"{row['buyer']} bought ${row['usd']:,.2f}. "
                     f"Paper entry at the {row['entry_day']} US open.")
            if result["errors"]:
                print("insider:", "; ".join(result["errors"]),
                      file=sys.stderr, flush=True)
            if result["did"] or result["errors"] or not self.insider_shown:
                write_json(self.insider_page, live_insider.page(
                    self.insider, self.clock(), result))
                self.insider_shown = True
        except Exception as exc:
            print(f"insider: {type(exc).__name__}", file=sys.stderr,
                  flush=True)

    def back_up(self, now):
        """One checked copy after each session. True if one was made."""
        if not os.path.exists(self.paper) or (
                self.copied and self.copied >= last_end(now)) or (
                self.copy_again_at and now < self.copy_again_at):
            return False
        try:
            live_backup.save(self.home, now.astimezone(lf.ET), VERSION)
            self.copied, self.copy_error = now, None
            return True
        except Exception as exc:
            first = self.copy_error is None
            self.copy_error = f"{type(exc).__name__}: {exc}"
            self.copy_again_at = now + timedelta(minutes=RETRY_MINUTES)
            if first:
                tell("Backup failed", f"{self.copy_error}. SubMOA tries "
                     f"again every {RETRY_MINUTES} minutes.", 4)
            return False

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
                               "alarm": self.alarm,
                               **live_paper.report(self.ledger,
                                                   self.paper),
                               **self.page_data(now, bool(symbols))})
        # Record first. A failed or missing input must not reuse stale bars.
        if symbols and getattr(self.research, "fixture_preview", False) is True:
            try:
                expected = last_bar(now)
                self.research.offer(
                    {s: expected if s not in scanned["errors"]
                     and self.newest.get(s) == expected else None
                     for s in symbols}, now)
            except Exception as exc:
                print(f"research unknown: {type(exc).__name__}",
                      file=sys.stderr, flush=True)
        return {"scan": scanned, "paper": passed}


# --------------------------------------------------------------------------- #
# Alerts
# --------------------------------------------------------------------------- #

EXITS = {"TP1": "Target reached", "SL": "Stop reached",
         "TIME": "Sold before the close"}


def contract_name(ticker):
    """+SPY.05JAN2027.C730 as SPY 730 call."""
    symbol, _, strike = ticker.lstrip("+").split(".", 2)
    return f"{symbol} {strike[1:]} {'call' if strike[0] == 'C' else 'put'}"


def messages(passed):
    """(title, text) for a paper trade that closed or opened."""
    out = []
    for closed in passed["closed"]:
        name = contract_name(closed["option_ticker"])
        out.append(
            (f"Closed: {name}", "No exit price was available. Paper trade.")
            if closed["status"] == "unpriced" else
            (f"Closed: {name}, {closed['pnl_usd']:+.2f} USD",
             f"{EXITS[closed['exit_reason']]}. Paid "
             f"{closed['entry_ask']:.2f}, sold at {closed['exit_bid']:.2f}, "
             f"{closed['premium_return']:+.0%} after commission. "
             f"Paper trade, one contract."))
    for s in passed["signals"]:
        if s["decision"] == "opened":
            vix = f"VIX {s['vix']:.1f}" if s["vix"] else "VIX unknown"
            out.append((
                f"Opened: {contract_name(s['option_ticker'])} at "
                f"{s['option_ask']:.2f}",
                f"{s['symbol']} {s['spot']:.2f}, target {s['tp1']:.2f}, "
                f"stop {s['stop']:.2f}. Bid {s['option_bid']:.2f}, {vix}, "
                f"seen {s['lag_minutes']:.1f} min after the bar. "
                f"Paper trade, one contract."))
    return out


def load_settings(path):
    """Settings file into the environment, which wins if both are set."""
    with contextlib.suppress(FileNotFoundError), open(path) as handle:
        for line in handle:
            key, found, value = line.strip().partition("=")
            if found and not key.startswith("#"):
                os.environ.setdefault(key.strip(), value.strip())


# --------------------------------------------------------------------------- #
# Channel check
# --------------------------------------------------------------------------- #

def ago(seconds):
    return f"{seconds:.0f} s old" if seconds < 120 else \
        f"{seconds / 60:.0f} min old" if seconds < 7200 else \
        f"{seconds / 3600:.0f} h old"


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
    detail = f"newest bar {warsaw(min(newest).isoformat())}"
    expected = last_bar(now)
    late = expected and min(newest) < expected \
        - timedelta(minutes=lf.BAR_MINUTES)
    return "problem" if late else "ok", detail


def _vix(space):
    at, value = space.vix_from()
    age = (space.clock() - datetime.fromisoformat(at)).total_seconds()
    late = lf.market_open(space.clock().astimezone(lf.ET)) and age > 1800
    return "problem" if late else "ok", f"{value:.2f}, {ago(age)}"


def _quotes(space):
    """Two answers from one request: ETF quotes and option quotes."""
    got = live_paper.check(space.clock, space.quotes_from)
    quotes, is_open = got["quotes"], got["market_open"]

    def age(key):
        ages = [q[key] for q in quotes]
        return None if None in ages else max(ages)
    etf, option = age("etf_age_s"), age("option_age_s")

    def told(seconds):
        return "no time stamp" if seconds is None else f"up to {ago(seconds)}"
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


def _alarm(space):
    """The message ntfy holds in case SubMOA goes quiet."""
    if not live_phone.topic():
        return "problem", "needs an ntfy topic; run: submoa alerts"
    if space.alarm_refused:
        return "problem", "ntfy did not take the message"
    if space.alarm is None:
        return "unknown", "set while SubMOA runs"
    due = datetime.fromisoformat(space.alarm["due"])
    if due < space.clock():
        return "problem", f"not moved on since {warsaw(due.isoformat())}"
    return "ok", f"after {QUIET_MINUTES} min of silence" \
        if live_page.market(space.clock())["open"] \
        else f"at {warsaw(due.isoformat())} if SubMOA is off"


def _copy(space):
    where = live_backup.folder(space.home)
    place = "also in Google Cloud Storage" if live_backup.bucket() \
        else "on this computer only; set BACKUP_DIR" \
        if where.startswith(space.home) else os.path.basename(where)
    if space.copy_error:
        return "problem", f"{space.copy_error}, {place}"
    at = space.copied
    if at is None:
        return "unknown", f"first copy after the session, {place}"
    return "problem" if at < last_end(space.clock()) \
        - timedelta(days=1) else "ok", \
        f"{warsaw(at.isoformat())}, read back, {place}"


def _power():
    """This Mac's battery, or None where there is none to report."""
    try:
        told = subprocess.run(["pmset", "-g", "batt"], capture_output=True,
                              text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    charge = re.search(r"(\d+)%", told)
    if charge is None:
        return None
    if "AC Power" in told:
        return "ok", f"plugged in, battery {charge[1]}%"
    return ("problem", f"battery {charge[1]}% and not charging; plug it in") \
        if int(charge[1]) < LOW_BATTERY else \
        ("ok", f"on battery, {charge[1]}% left")


def _page(port):
    try:
        data = _get(f"http://127.0.0.1:{port}/live_paper.json")
    except ConnectionRefusedError:
        return "unknown", "not running"
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ConnectionRefusedError):
            return "unknown", "not running; start it with: submoa start"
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
    sec, scan, audit = ask(lambda: live_insider.health(
        space.insider_page, space.clock()), 3)
    power = _power()
    return [(name, *answer) for name, answer in (
        ("Price bars (Yahoo)", ask(lambda: _bars(space))[0]),
        ("VIX (Yahoo)", ask(lambda: _vix(space))[0]),
        (f"ETF quotes ({space.broker})", etf),
        (f"Option quotes ({space.broker})", option),
        ("Ledger", ask(lambda: _ledger(space))[0]),
        ("SEC (Form 4)", sec),
        ("Insider scan", scan),
        ("Quarterly SEC audit", audit),
        ("Alerts (ntfy)", ask(_alerts)[0]),
        ("Outage alarm (ntfy)", _alarm(space)),
        ("Backup", _copy(space)),
        ("Power (this Mac)", power),
        ("Page", ask(lambda: _page(port))[0])) if answer]


def check_text(rows):
    return "\n".join(f"{name}: {state}, {detail}"
                     for name, state, detail in rows)


# --------------------------------------------------------------------------- #
# Loop
# --------------------------------------------------------------------------- #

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
    first = space.checked_on != local.date() \
        and local.hour * 60 + local.minute >= OPENING_CHECK
    if lf.market_open(local) and (first or space.channels_old(now)):
        rows = space.check_channels()
        low = [detail for name, state, detail in rows
               if name.startswith("Power") and state == "problem"]
        if first:
            space.checked_on = local.date()
            bad = [name for name, state, _ in rows if state == "problem"]
            tell(f"Opening check: {', '.join(bad) if bad else 'all working'}",
                 check_text(rows), 4 if bad else 3)
        elif low and space.battery_told_on != local.date():
            tell("Plug the Mac in", f"{low[0].capitalize()}. SubMOA stops "
                 "when the Mac does.", 4)
        if low:
            space.battery_told_on = local.date()
    problems = list(result["scan"]["errors"].values()) \
        + list((result["paper"] or {}).get("errors", ()))
    return "; ".join(problems) or None


def missed(space, now):
    """Say what an outage in this session cost, once it is over."""
    opened = datetime.fromisoformat(live_page.market(now)["opens_at"])
    if space.seen is None or opened > now:
        return
    since = max(space.seen, opened)
    if now - since >= timedelta(minutes=QUIET_MINUTES):
        tell("SubMOA is back", f"Nothing was scanned from "
             f"{warsaw(since.isoformat())} to {warsaw(now.isoformat())}. "
             "Signals from that time are recorded as late and not traded.")


def run(space, sleep=time.sleep):
    failing = 0
    while True:
        now = space.clock()
        space.keep_alarm(now)
        if not in_hours(now):
            space.back_up(now)
            space.scan_insider()
        else:
            missed(space, now)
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
            space.seen = space.clock()
        now = space.clock()
        following = now.replace(second=AT_SECOND, microsecond=0)
        if following <= now:
            following += timedelta(minutes=1)
        sleep((following - now).total_seconds())


def start(space, port):
    """Run in the background, awake while the lid is open."""
    if space.running() is not None:
        print(f"SubMOA is already running: http://127.0.0.1:{port}")
        return 0
    command = [sys.executable, os.path.join(lf.HERE, "submoa"), "run",
               "--home", space.home, "--port", str(port)]
    if shutil.which("caffeinate"):      # macOS: no idle sleep
        command = ["caffeinate", "-i", *command]
    with open(space.log, "a") as handle:
        child = subprocess.Popen(command, stdin=subprocess.DEVNULL,
                                 stdout=handle, stderr=handle,
                                 start_new_session=True)
    for _ in range(WAIT_SECONDS * 4):
        time.sleep(.25)
        if child.poll() is not None:
            break
        with contextlib.suppress(Exception):
            state, _ = _page(port)
            if state == "ok" and space.running():
                print(f"SubMOA {VERSION} is running: "
                      f"http://127.0.0.1:{port}")
                return 0
    print(f"SubMOA did not start. See {space.log}", file=sys.stderr)
    return 1


def forget_alarm(space):
    """Stopped on purpose, so nothing may arrive later."""
    now = space.clock()
    opens = datetime.fromisoformat(live_page.market(now)["opens_at"])
    for day in {now.astimezone(lf.ET).date(), opens.date()}:
        live_phone.clear_alarm(f"submoa-{day}")


def stop(space):
    pid = space.running()
    if pid is None:
        forget_alarm(space)
        print("SubMOA is not running")
        return 0
    if not pid:
        print("This copy was started by version 1.1.0 or older. Stop it "
              "with: pkill -f 'submoa run'", file=sys.stderr)
        return 1
    os.kill(pid, signal.SIGTERM)
    for _ in range(WAIT_SECONDS * 4):
        time.sleep(.25)
        if space.running() is None:
            forget_alarm(space)
            print("SubMOA has stopped")
            return 0
    print("SubMOA is still finishing; try again", file=sys.stderr)
    return 1


def status(space, port):
    """What `submoa status` prints. Reads the page's own figures."""
    if space.running() is None:
        print("SubMOA is not running. Start it with: submoa start")
        return 1
    try:
        with open(space.live) as handle:
            live = json.load(handle)
    except FileNotFoundError:
        print("SubMOA is starting")
        return 0
    market = live_page.market(space.clock())
    lines = [
        f"SubMOA {live['version']} is running: http://127.0.0.1:{port}",
        "US market open, closes " + warsaw(market["closes_at"])
        if market["open"] else
        "US market closed, opens " + warsaw(market["opens_at"]),
        f"Last update {warsaw(live['updated_at'])}",
        *(f"Open: {contract_name(held['option_ticker'])}" + (
            "" if held["usd_now"] is None
            else f", {held['usd_now']:+.2f} USD if sold now")
          for held in live["open_positions"]),
        f"Paper trades closed: {live['paper']['closed']}, "
        f"total {live['paper']['total_usd_one_contract']:+.2f} USD"
        if live["paper"]["closed"] else "No paper trade has closed yet"]
    if not live["open_positions"]:
        lines.insert(3, "No open position")
    power = _power()
    if power:
        lines.append(f"Power: {power[1]}")
    lines += [f"Problem: {error}" for error in live["errors"]]
    print("\n".join(lines))
    return 0


def restore(space, copy):
    """Bring a copy back. Never on top of existing data."""
    if not copy:
        print(f"Which copy? They are in {live_backup.folder(space.home)}",
              file=sys.stderr)
        return 1
    if space.running() is not None:
        print("Stop SubMOA first: submoa stop", file=sys.stderr)
        return 1
    try:
        told = live_backup.restore(copy, space.home)
    except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
        print(f"Nothing was restored. {exc}", file=sys.stderr)
        return 1
    rows = told["files"]["ledger.db"]["rows"]["signals"]
    print(f"Restored the copy of {warsaw(told['at'])}, {rows} signals. "
          "Settings are not in a copy; run: submoa alerts")
    return 0


def usage():
    lines = [f"  {name:12}{text}" for name, text in COMMANDS.items()]
    return "Commands:\n" + "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="submoa", description=__doc__.splitlines()[0], epilog=usage(),
        usage="submoa COMMAND [COPY] [--home FOLDER] [--port PORT]",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version",
                    version=f"SubMOA {VERSION}")
    ap.add_argument("command", nargs="?", choices=COMMANDS,
                    metavar="COMMAND", help="one of the commands below")
    ap.add_argument("copy", nargs="?", metavar="COPY",
                    help="for restore: the folder of one copy")
    ap.add_argument("--home", default=HOME, help="data folder")
    ap.add_argument("--port", type=int, default=PORT, help="page port")
    args = ap.parse_args(argv)
    if not args.command:
        ap.print_help()
        return 0
    space = Space(os.path.abspath(args.home))
    space.port = args.port
    load_settings(space.settings)
    if os.environ.get("QUOTES") == "account":
        space.quotes_from = freedom24.quotes_from()
        space.broker = "your Freedom24"
    if args.command in ("connect", "disconnect"):
        return freedom24.main(space, args.command)
    if args.command == "start":
        return start(space, args.port)
    if args.command == "stop":
        return stop(space)
    if args.command == "restart":
        return stop(space) or start(space, args.port)
    if args.command == "status":
        return status(space, args.port)
    if args.command == "backup":
        path = live_backup.save(
            space.home, space.clock().astimezone(lf.ET), VERSION)
        print(f"Copied and read back: {path}")
        return 0
    if args.command == "restore":
        return restore(space, args.copy)
    if args.command == "check":
        space.look_back()
        if space.running() is not None:
            with contextlib.suppress(OSError, ValueError, KeyError):
                with open(space.live) as handle:
                    space.alarm = json.load(handle)["alarm"]
        rows = check(space, args.port)
        for name, state, detail in rows:
            print(f"{state.upper():8} {name:31} {detail}")
        return 1 if any(state == "problem" for _, state, _ in rows) else 0
    if args.command == "alerts":
        topic = os.environ.get("NTFY_TOPIC", "").strip() \
            or make_topic(space.settings)
        print(f"Topic:  {topic}\nWeb:    {ntfy_url()}/{topic}\n"
              f"Anyone who knows the topic can read your alerts.")
        sent = notify("SubMOA alerts work", "This is a test.")
        print("Test sent" if sent else "The test could not be sent")
        return 0 if sent else 1
    if args.command == "insider":
        if not os.environ.get("SEC_CONTACT", "").strip():
            print(live_insider.NOT_SET)
        if os.path.exists(space.insider):
            import insider_ledger
            import insider_verdict
            data = insider_ledger.read(space.insider)
            print(insider_ledger.text(data))
            today = space.clock().astimezone(lf.ET).date()
            print(insider_verdict.text(insider_verdict.evaluate_data(
                data, today)))
        elif os.environ.get("SEC_CONTACT", "").strip():
            print("No insider scan yet")
        return 0
    if args.command == "modules":
        if not os.path.exists(space.modules):
            print("No module entries yet", file=sys.stderr)
            return 1
        print(module_ledger.text(module_ledger.read(space.modules)))
        return 0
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
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        if not os.environ.get("SEC_CONTACT", "").strip():
            with contextlib.suppress(OSError):
                write_json(space.insider_page, {"idle": live_insider.NOT_SET})
                space.insider_shown = True
        live_page.serve(space, args.port)
        print(f"SubMOA {VERSION}: http://127.0.0.1:{args.port}", flush=True)
        space.look_back()
        try:
            space.keep_alarm(space.clock())
            space.tick(SYMBOLS)        # show the last session right away
            space.check_channels()
            space.tick([])
            run(space)
        except KeyboardInterrupt:
            forget_alarm(space)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
