"""Every setup on its own: one ledger row each time a module switches on.

The score adds 13 components into one number. This ledger takes them
apart. A module fires when its component switches on for one side, and
the entry is followed by itself: its own entry price, stop, target and
three results. A 14th module fires when the regime reading turns into a
trend. Rules and what they showed on past sessions: docs/modules.md.

It records only. It reads the same bars as the scan pass and writes to
its own database, so it cannot change a signal, a paper trade or the
pass/fail rule. Rows are never deleted or rewritten once closed.
"""
import json
import math
import sqlite3
import statistics
import urllib.parse
from datetime import datetime, timedelta

import live_forward as lf
import regime
import scanner

DEFINITION = "modules_v1_2027-01-01"
ON = 0.8                # share of a component's maximum that counts as on
EXIT_BEFORE_CLOSE = 10  # minutes, as in the live space
LATE_MINUTES = 5        # seen later than this after its bar closed: late
HOUR_BARS = 12
NOISE = "noise_area"
MODULES = (*scanner.COMPONENT_MAX, NOISE)
SIDES = (("CALL", "call_components", "put_components", "trend_up"),
         ("PUT", "put_components", "call_components", "trend_down"))
MEASURES = ("r", "bp_60", "bp_close")
SIDES_OF = ("with_trend", "against_trend", "range", "unknown")
FALSE_FINDS = 0.10      # share of marked cells allowed to be luck
PRIOR = 50              # coin-flip trades mixed into the cautious win rate

SCHEMA = """
CREATE TABLE IF NOT EXISTS fires (
  id INTEGER PRIMARY KEY,
  definition TEXT NOT NULL, software TEXT,
  module TEXT NOT NULL, symbol TEXT NOT NULL, direction TEXT NOT NULL,
  signal_ts TEXT NOT NULL,          -- start of the bar that fired, ET
  recorded_at TEXT NOT NULL,
  late INTEGER NOT NULL,            -- 1: found after a newer bar existed
  price REAL NOT NULL, atr REAL NOT NULL,
  call_score REAL, put_score REAL,
  regime TEXT NOT NULL, regime_detail TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',   -- open | closed | no_entry
  entry REAL, stop REAL, target REAL,
  barrier TEXT,                     -- TP | SL | TIME
  r REAL,                           -- barrier result / ATR
  bars_held INTEGER,
  bp_60 REAL, bp_close REAL,        -- in the entry's direction
  through TEXT,                     -- last bar the results used
  UNIQUE (module, symbol, direction, signal_ts)
);
"""


# --------------------------------------------------------------------------- #
# Entries and results: plain functions of bars
# --------------------------------------------------------------------------- #

def fires(bars, day=None):
    """Module entries of one session, by default the newest, in order.

    The scanner runs unchanged with a threshold no bar can reach, so no
    signal fires and no throttle hides a bar. A module fires on a scored
    bar when its component is at 80% of its maximum or more for one
    side only, and was below that on the scored bar before.
    """
    if len(bars) < 60:
        return []
    day = bars[-1].ts.date() if day is None else day
    states = []
    scanner.scan(bars, scanner.Config(min_score=99.0), state_out=states)
    try:
        readings = {ts.isoformat(): r
                    for ts, r in regime.read(bars, day).items()}
        missing = "no reading for this bar"
    except Exception as exc:    # the setups are still recorded, unlabelled
        readings, missing = {}, f"{type(exc).__name__}: {exc}"
    out, before, label_before = [], None, None
    for state in states:
        if state["ts"][:10] != day.isoformat() or not state["evaluated"]:
            continue
        reading = readings.get(state["ts"]) or {
            "definition": regime.DEFINITION, "label": "unknown",
            "reason": missing}
        if before is not None:
            found = []
            for direction, own, other, trend in SIDES:
                for name, most in scanner.COMPONENT_MAX.items():
                    if state[own][name] >= ON * most > before[own][name] \
                            and state[other][name] < ON * most:
                        found.append((name, direction))
                if reading["label"] == trend != label_before:
                    found.append((NOISE, direction))
            out += [{"module": name, "direction": direction,
                     "signal_ts": state["ts"], "price": state["price"],
                     "atr": state["plan"]["atr"],
                     "call_score": state["call_score"],
                     "put_score": state["put_score"], "regime": reading}
                    for name, direction in found]
        before, label_before = state, reading["label"]
    return out


def outcome(fire, session, close_minutes=None):
    """What one entry did, from that session's completed bars so far.

    Entry is the open of the bar after the one that fired. Stop and
    target are one ATR away; a bar that touches both counts as the stop,
    and a gap through the stop fills at the open. Everything ends with
    the bar that closes 10 minutes before the session does. Returns the
    columns to store, with status open until nothing can change.
    """
    at = datetime.fromisoformat(fire["signal_ts"])
    if close_minutes is None:
        close_minutes = lf.session_close_minutes(at.date())
    final = close_minutes - EXIT_BEFORE_CLOSE - lf.BAR_MINUTES
    usable = [b for b in session
              if b.ts > at and b.ts.hour * 60 + b.ts.minute <= final]
    over = bool(session) and (
        session[-1].ts.date() > at.date()
        or session[-1].ts.hour * 60 + session[-1].ts.minute >= final)
    usable = [b for b in usable if b.ts.date() == at.date()]
    if not usable or usable[0].ts - at != timedelta(minutes=lf.BAR_MINUTES):
        return {"status": "no_entry" if usable or over else "open"}
    sign = 1 if fire["direction"] == "CALL" else -1
    entry, atr = usable[0].open, fire["atr"]
    stop, target = entry - sign * atr, entry + sign * atr
    told = {"status": "open", "entry": entry, "stop": stop,
            "target": target, "through": usable[-1].ts.isoformat()}

    def moved(price):
        return sign * (price / entry - 1) * 1e4

    for count, bar in enumerate(usable, 1):
        worst, best = (bar.low, bar.high) if sign > 0 else (bar.high, bar.low)
        if sign * (worst - stop) <= 0:
            gapped = sign * (bar.open - stop) < 0
            told.update(barrier="SL", bars_held=count, r=sign * (
                (bar.open if gapped else stop) - entry) / atr)
            break
        if sign * (best - target) >= 0:
            told.update(barrier="TP", bars_held=count, r=1.0)
            break
    if len(usable) >= HOUR_BARS or over:
        told["bp_60"] = moved(usable[min(HOUR_BARS, len(usable)) - 1].close)
    if over:
        told["bp_close"] = moved(usable[-1].close)
        if "barrier" not in told:
            told.update(barrier="TIME", bars_held=len(usable),
                        r=sign * (usable[-1].close - entry) / atr)
        told["status"] = "closed"
    return told


# --------------------------------------------------------------------------- #
# The ledger
# --------------------------------------------------------------------------- #

def connect(path):
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def record(conn, symbol, bars, now, software=""):
    """Add the newest session's entries not yet in the ledger.

    An entry is late when a newer bar already existed, or when its bar
    had closed more than five minutes before. It was not seen when it
    happened, so it is kept, marked and left out of the figures.
    """
    newest, added = bars[-1].ts, 0
    stale = now > newest + timedelta(minutes=lf.BAR_MINUTES + LATE_MINUTES)
    for fire in fires(bars):
        late = stale or fire["signal_ts"] != newest.isoformat()
        added += conn.execute(
            "INSERT OR IGNORE INTO fires (definition,software,module,symbol,"
            "direction,signal_ts,recorded_at,late,price,atr,call_score,"
            "put_score,regime,regime_detail) VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (DEFINITION, software, fire["module"], symbol,
             fire["direction"], fire["signal_ts"], now.isoformat(),
             int(late), fire["price"], fire["atr"], fire["call_score"],
             fire["put_score"], fire["regime"]["label"],
             json.dumps(fire["regime"]))).rowcount
    return added


def resolve(conn, symbol, bars):
    """Bring every open entry of one symbol up to date. Returns closed."""
    by_day, closed = {}, 0
    for bar in bars:
        by_day.setdefault(bar.ts.date(), []).append(bar)
    for row in conn.execute("SELECT * FROM fires WHERE symbol=? AND "
                            "status='open'", (symbol,)).fetchall():
        day = datetime.fromisoformat(row["signal_ts"]).date()
        session = by_day.get(day, [])
        if not session:
            continue                 # its bars are gone: nothing is made up
        if bars[-1].ts.date() > day:
            session = session + [bars[-1]]       # shows the day is over
        told = outcome(dict(row), session)
        conn.execute(
            "UPDATE fires SET status=?,entry=?,stop=?,target=?,barrier=?,"
            "r=?,bars_held=?,bp_60=?,bp_close=?,through=? WHERE id=?",
            (told["status"], *(told.get(k) for k in (
                "entry", "stop", "target", "barrier", "r", "bars_held",
                "bp_60", "bp_close", "through")), row["id"]))
        closed += told["status"] != "open"
    return closed


def run_pass(path, symbol, bars, now, software=""):
    """Record and resolve one symbol. Its own database, its own commit."""
    conn = connect(path)
    try:
        with conn:
            return {"new": record(conn, symbol, bars, now, software),
                    "closed": resolve(conn, symbol, bars)}
    finally:
        conn.close()


def read(path):
    """Closed entries that were seen in time, oldest first."""
    conn = sqlite3.connect(f"file:{urllib.parse.quote(path)}?mode=ro",
                           uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM fires WHERE status='closed' AND late=0 "
            "ORDER BY signal_ts, id")]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# Figures
# --------------------------------------------------------------------------- #

def clustered(values, days):
    """(mean, t) with entries of one session counted as one piece of news.

    Entries on the same day, in the same or another ETF, rise and fall
    together. Treating them as separate would overstate every t.
    """
    count = len(values)
    if count < 2:
        return (values[0] if values else None), None
    mean, sums = statistics.fmean(values), {}
    for value, day in zip(values, days):
        sums[day] = sums.get(day, 0.0) + value - mean
    if len(sums) < 2:
        return mean, None
    error = math.sqrt(sum(s * s for s in sums.values())
                      * len(sums) / (len(sums) - 1)) / count
    return mean, (mean / error if error else None)


def figures(rows):
    """One group's figures from its closed entries."""
    days = [row["signal_ts"][:10] for row in rows]
    decided = [row for row in rows if row["barrier"] in ("TP", "SL")]
    wins = sum(row["barrier"] == "TP" for row in decided)
    told = {"entries": len(rows), "sessions": len(set(days)),
            "decided": len(decided), "wins": wins,
            "win_rate": wins / len(decided) if decided else None,
            "cautious_win_rate": (wins + PRIOR / 2) / (len(decided) + PRIOR)}
    for name in MEASURES:
        kept = [(row[name], day) for row, day in zip(rows, days)
                if row[name] is not None]
        told[name], told[name + "_t"] = clustered(
            [value for value, _ in kept], [day for _, day in kept])
    return told


def mark(groups):
    """Mark the cells that survive the number of cells looked at.

    Benjamini and Hochberg's rule over every module and measure: of the
    cells it marks, about one in ten is expected to be luck.
    """
    cells = sorted(
        (math.erfc(abs(g[m + "_t"]) / math.sqrt(2)), key, m)
        for key, g in groups.items() for m in MEASURES
        if g[m + "_t"] is not None)
    passed = 0
    for rank, (p, _, _) in enumerate(cells, 1):
        if p <= FALSE_FINDS * rank / len(cells):
            passed = rank
    for g in groups.values():
        g["marked"] = []
    for _, key, measure in cells[:passed]:
        groups[key]["marked"].append(measure)
    return groups


def side(row):
    """The regime at the entry, seen from the entry's own direction."""
    if row["regime"] in ("range", "unknown"):
        return row["regime"]
    up = row["regime"] == "trend_up"
    return "with_trend" if up == (row["direction"] == "CALL") \
        else "against_trend"


def summary(rows):
    """{module: figures} and {(module, side of the regime): figures}."""
    by_module, by_side = {}, {}
    for row in rows:
        by_module.setdefault(row["module"], []).append(row)
        by_side.setdefault((row["module"], side(row)), []).append(row)
    return (mark({k: figures(v) for k, v in by_module.items()}),
            {k: figures(v) for k, v in by_side.items()})


def _cell(value, t, marked, width=6, digits=2):
    if value is None:
        return " " * (width + 9)
    t = "     " if t is None else f"{t:5.1f}"
    return f"{value:{width}.{digits}f} ({t}){'*' if marked else ' '}"


def text(rows, title="Module ledger"):
    """The table `submoa modules` prints."""
    modules, regimes = summary(rows)
    days = {row["signal_ts"][:10] for row in rows}
    lines = [
        f"{title}: {len(rows)} entries in {len(days)} sessions "
        f"({DEFINITION}, {regime.DEFINITION})",
        "Running figures, not a verdict. Before costs; t in brackets.",
        "",
        f"{'module':16}{'entries':>8}{'wins':>7}{'cautious':>9}"
        f"{'1-ATR exits, R':>17}{'after 60 min, bp':>18}"
        f"{'to the close, bp':>18}"]
    for name in MODULES:
        g = modules.get(name)
        if not g:
            continue
        win = "" if g["win_rate"] is None else f"{g['win_rate']:.1%}"
        lines.append(
            f"{name:16}{g['entries']:8}{win:>7}"
            f"{g['cautious_win_rate']:9.1%}  "
            + "  ".join(_cell(g[m], g[m + "_t"], m in g["marked"],
                              digits=3 if m == "r" else 2)
                        for m in MEASURES))
    lines += ["", "By regime at the entry: entries, 1-ATR exits in R, "
              "move to the close in bp",
              f"{'module':16}" + "".join(f"{label:>25}" for label in SIDES_OF)]
    for name in MODULES:
        cells = []
        for label in SIDES_OF:
            g = regimes.get((name, label))
            cells.append(f"{g['entries']:6} {g['r']:6.3f} "
                         f"{g['bp_close']:7.2f}".rjust(25)
                         if g and g["r"] is not None
                         and g["bp_close"] is not None else " " * 25)
        if any(c.strip() for c in cells):
            lines.append(f"{name:16}" + "".join(cells))
    lines += [
        "",
        "wins      target before stop, of the entries that reached one",
        f"cautious  the same with {PRIOR} coin-flip trades mixed in, so "
        "that a short run cannot look like skill",
        "*         survives the number of cells looked at (false-"
        f"discovery rate {FALSE_FINDS:.0%})",
        "A 1 bp cost each way round is about 0.09 R. An edge of 0.10 R "
        "needs about 800 entries to show; 0.05 R about 3,200."]
    return "\n".join(lines)
