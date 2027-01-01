"""Every setup on its own: one ledger row each time a module switches on.

The score adds 13 components into one number. This ledger takes them
apart. A module fires when its component switches on for one side, and
the entry is followed by itself: its own entry price, stop, target and
three results. The same is done on 1-minute and 15-minute bars. Four
more modules use what the score cannot see: the trend-day reading, the
other ETFs, unusual volume and the calendar. Rules and what they showed
on past sessions: docs/modules.md.

It records only. It reads the bars the scan pass fetched, plus 1-minute
bars of its own, and writes to its own database, so it cannot change a
signal, a paper trade or the pass/fail rule. Rows are never deleted or
rewritten once closed.
"""
import json
import math
import sqlite3
import statistics
import urllib.parse
from datetime import datetime, timedelta

import context
import live_forward as lf
import regime
import scanner

DEFINITION = "modules_v3_2027-01-01"
TIMEFRAMES = (1, 5, 15)     # minutes; the score itself runs on 5
OPENING_RANGE = 15          # minutes, whatever the bars
ON = 0.8                # share of a component's maximum that counts as on
EXIT_BEFORE_CLOSE = 10  # minutes, as in the live space
RUN_STOP = 0.5          # ATR: the small stop of the result with no target
LATE_MINUTES = 5        # seen later than this after its bar closed: late
NOISE = "noise_area"
SCORED = tuple(scanner.COMPONENT_MAX)
MODULES = (*SCORED, NOISE, *context.MODULES)
SIDES = (("CALL", "call_components", "put_components", "trend_up"),
         ("PUT", "put_components", "call_components", "trend_down"))
MEASURES = ("r", "bp_60", "bp_close", "bp_run")
FALSE_FINDS = 0.10      # share of marked cells allowed to be luck
PRIOR = 50              # coin-flip trades mixed into the cautious win rate
STORED = ("definition", "module", "symbol", "timeframe", "direction",
          "signal_ts", "price", "atr", "call_score", "put_score", "regime",
          "regime_detail", "context")

SCHEMA = """
CREATE TABLE IF NOT EXISTS fires (
  id INTEGER PRIMARY KEY,
  definition TEXT NOT NULL, software TEXT,
  module TEXT NOT NULL, symbol TEXT NOT NULL, direction TEXT NOT NULL,
  timeframe INTEGER NOT NULL,       -- minutes of the bars it fired on
  signal_ts TEXT NOT NULL,          -- start of the bar that fired, ET
  recorded_at TEXT NOT NULL,
  late INTEGER NOT NULL,            -- 1: found after a newer bar existed
  price REAL NOT NULL, atr REAL NOT NULL,
  call_score REAL, put_score REAL,
  regime TEXT NOT NULL, regime_detail TEXT NOT NULL,
  context TEXT NOT NULL,            -- the other ETFs and the calendar
  status TEXT NOT NULL DEFAULT 'open',   -- open | closed | no_entry
  entry REAL, stop REAL, target REAL,
  barrier TEXT,                     -- TP | SL | TIME
  r REAL,                           -- barrier result / ATR
  bars_held INTEGER,
  bp_60 REAL, bp_close REAL,        -- in the entry's direction
  through TEXT,                     -- last bar the results used
  bp_run REAL,                      -- stop half an ATR away, no target
  worst_bp REAL,                    -- largest move against the entry
  UNIQUE (module, symbol, direction, timeframe, signal_ts)
);
"""


# --------------------------------------------------------------------------- #
# Entries and results: plain functions of bars
# --------------------------------------------------------------------------- #

def _unknown(definition, reason):
    return {"definition": definition, "label": "unknown", "reason": reason}


def fires(bars, day=None, minutes=5, five=None, others=(), chart_out=None):
    """Module entries of one session, by default the newest, in order.

    `bars` are bars of `minutes`. `five` are the same ETF's 5-minute
    bars, which give the regime reading, and `others` the other ETFs'
    5-minute bars. Both can be left out; what they would have told is
    then stored as unknown.

    The scanner runs unchanged with a threshold no bar can reach, so no
    signal fires and no throttle hides a bar. A module fires on a scored
    bar when its component is at 80% of its maximum or more for one
    side only, and was below that on the scored bar before.
    """
    if len(bars) < 60:
        return []
    day = bars[-1].ts.date() if day is None else day
    five = bars if minutes == 5 else five
    states = []
    capture = {"chart_out": {}} if chart_out is not None else {}
    scanner.scan(bars, scanner.Config(
        min_score=99.0, orb_bars=max(1, OPENING_RANGE // minutes)),
        state_out=states, **capture)
    if chart_out is not None:
        # Reuse the completed module scan. This is *not* the throttled
        # five-minute signal score. Never pass these rows back to it.
        chart_out.update(entries=[s for s in states if s["ts"][:10] == day.isoformat()],
                         geometry=capture["chart_out"])
    try:        # a fault here leaves every setup recorded, unlabelled
        if five is None:
            raise ValueError("no 5-minute bars")
        readings = {ts.isoformat(): r
                    for ts, r in regime.read(five, day).items()}
        missing = "no completed 5-minute bar yet" if minutes != 5 \
            else "no reading for this bar"
    except Exception as exc:
        readings, missing = {}, f"{type(exc).__name__}: {exc}"
    try:
        theirs, fault = context.together(five, others, day)[1], None
    except Exception as exc:
        theirs, fault = [], f"{type(exc).__name__}: {exc}"

    def told(ts):
        at = context.known_at(datetime.fromisoformat(ts), minutes)
        return readings.get(at.isoformat()) or _unknown(
            regime.DEFINITION, missing)

    def note(ts, direction):
        if fault:
            return {"definition": context.DEFINITION, "reason": fault}
        return context.note(datetime.fromisoformat(ts), minutes,
                            direction, theirs)

    out, before, label_before = [], None, None
    for state in states:
        if state["ts"][:10] != day.isoformat() or not state["evaluated"]:
            continue
        reading = told(state["ts"])
        if before is not None:
            found = []
            for direction, own, other, trend in SIDES:
                for name, most in scanner.COMPONENT_MAX.items():
                    if state[own][name] >= ON * most > before[own][name] \
                            and state[other][name] < ON * most:
                        found.append((name, direction))
                if minutes == 5 and reading["label"] == trend \
                        != label_before:
                    found.append((NOISE, direction))
            out += [{"module": name, "direction": direction,
                     "signal_ts": state["ts"], "price": state["price"],
                     "atr": state["plan"]["atr"],
                     "call_score": state["call_score"],
                     "put_score": state["put_score"]}
                    for name, direction in found]
        before, label_before = state, reading["label"]
    if minutes == 5 and not fault:
        try:
            out += context.fires(bars, day, others)
        except Exception as exc:    # the scanner's modules still count
            fault = f"{type(exc).__name__}: {exc}"
    for fire in out:
        fire.update(timeframe=minutes, regime=told(fire["signal_ts"]),
                    context=note(fire["signal_ts"], fire["direction"]))
    return sorted(out, key=lambda fire: fire["signal_ts"])


def flat(fire, symbol):
    """An entry as the ledger stores it."""
    return {"definition": DEFINITION, "symbol": symbol,
            "call_score": None, "put_score": None, **fire,
            "regime": fire["regime"]["label"],
            "regime_detail": json.dumps(fire["regime"]),
            "context": json.dumps(fire["context"])}


def last_start(close_minutes, minutes):
    """Minute of the day at which the last bar an entry may use starts:
    the last one that closes 10 minutes before the session or earlier."""
    room = close_minutes - EXIT_BEFORE_CLOSE - minutes - context.OPEN
    return context.OPEN + room // minutes * minutes


def run(usable, entry, sign, atr):
    """(result, worst move against) in bp of an entry with a small stop
    and no target, over the bars it may use.

    The stop is half an ATR against the entry; a bar that opens beyond
    it fills at its open. Without a stop-out the entry is held to the
    last bar. The worst move is measured to the end whatever the stop
    did, so that other stop distances can be read from it later.
    """
    stop, out = entry - sign * RUN_STOP * atr, None
    worst = 0.0
    for bar in usable:
        low = bar.low if sign > 0 else bar.high
        worst = max(worst, -sign * (low / entry - 1) * 1e4)
        if out is None and sign * (low - stop) <= 0:
            out = bar.open if sign * (bar.open - stop) < 0 else stop
    if out is None:
        out = usable[-1].close
    return sign * (out / entry - 1) * 1e4, worst


def outcome(fire, session, close_minutes=None):
    """What one entry did, from that session's completed bars so far.

    Entry is the open of the bar after the one that fired. Stop and
    target are one ATR away; a bar that touches both counts as the stop,
    and a gap through the stop fills at the open. Everything ends with
    the last bar that closes 10 minutes before the session does or
    earlier. Returns the columns to store, with status open until
    nothing can change.
    """
    at = datetime.fromisoformat(fire["signal_ts"])
    minutes = fire.get("timeframe", 5)
    if close_minutes is None:
        close_minutes = lf.session_close_minutes(at.date())
    final = last_start(close_minutes, minutes)
    usable = [b for b in session
              if b.ts > at and b.ts.hour * 60 + b.ts.minute <= final]
    over = bool(session) and (
        session[-1].ts.date() > at.date()
        or session[-1].ts.hour * 60 + session[-1].ts.minute >= final)
    usable = [b for b in usable if b.ts.date() == at.date()]
    if not usable or usable[0].ts - at != timedelta(minutes=minutes):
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
    hour = 60 // minutes
    if len(usable) >= hour or over:
        told["bp_60"] = moved(usable[min(hour, len(usable)) - 1].close)
    if over:
        told["bp_close"] = moved(usable[-1].close)
        told["bp_run"], told["worst_bp"] = run(usable, entry, sign, atr)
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
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        columns = {row["name"] for row in conn.execute(
            "PRAGMA table_info(fires)")}
        if columns and "timeframe" not in columns:
            # The first ledger had 5-minute bars only. Its rows stay as
            # they were in fires_v1 and are copied into the wider table.
            with conn:
                conn.execute("ALTER TABLE fires RENAME TO fires_v1")
                conn.execute(SCHEMA.replace("IF NOT EXISTS ", ""))
                conn.execute(
                    "INSERT INTO fires (id,definition,software,module,"
                    "symbol,direction,timeframe,signal_ts,recorded_at,late,"
                    "price,atr,call_score,put_score,regime,regime_detail,"
                    "context,status,entry,stop,target,barrier,r,bars_held,"
                    "bp_60,bp_close,through) "
                    "SELECT id,definition,software,"
                    "module,symbol,direction,5,signal_ts,recorded_at,late,"
                    "price,atr,call_score,put_score,regime,regime_detail,?,"
                    "status,entry,stop,target,barrier,r,bars_held,bp_60,"
                    "bp_close,through FROM fires_v1", (json.dumps({
                        "definition": context.DEFINITION,
                        "reason": "recorded before context was stored"}),))
        elif columns and "bp_run" not in columns:
            # Entries closed before 2.5.0 have no small-stop result, and
            # none is worked out for them afterwards.
            with conn:
                conn.execute("ALTER TABLE fires ADD COLUMN bp_run REAL")
                conn.execute("ALTER TABLE fires ADD COLUMN worst_bp REAL")
        conn.executescript(SCHEMA)
    except BaseException:
        conn.close()
        raise
    return conn


def record(conn, symbol, minutes, bars, now, software="", five=None,
           others=(), chart_out=None):
    """Add the newest session's entries not yet in the ledger.

    An entry is late when a newer bar of its timeframe already existed,
    or when its bar had closed more than five minutes before. It was not
    seen when it happened, so it is kept, marked and left out of the
    figures.
    """
    newest, added = bars[-1].ts, 0
    stale = now > newest + timedelta(minutes=minutes + LATE_MINUTES)
    for fire in fires(bars, None, minutes, five, others, chart_out):
        row = flat(fire, symbol)
        late = stale or fire["signal_ts"] != newest.isoformat()
        added += conn.execute(
            f"INSERT OR IGNORE INTO fires ({','.join(STORED)},software,"
            f"recorded_at,late) VALUES ({','.join('?' * len(STORED))},"
            "?,?,?)", (*(row[name] for name in STORED), software,
                       now.isoformat(), int(late))).rowcount
    return added


def resolve(conn, symbol, minutes, bars):
    """Bring every open entry of one symbol and timeframe up to date.
    Returns how many closed."""
    by_day, closed = {}, 0
    for bar in bars:
        by_day.setdefault(bar.ts.date(), []).append(bar)
    for row in conn.execute(
            "SELECT * FROM fires WHERE symbol=? AND timeframe=? AND "
            "status='open'", (symbol, minutes)).fetchall():
        day = datetime.fromisoformat(row["signal_ts"]).date()
        session = by_day.get(day, [])
        if not session:
            continue                 # its bars are gone: nothing is made up
        if bars[-1].ts.date() > day:
            session = session + [bars[-1]]       # shows the day is over
        told = outcome(dict(row), session)
        conn.execute(
            "UPDATE fires SET status=?,entry=?,stop=?,target=?,barrier=?,"
            "r=?,bars_held=?,bp_60=?,bp_close=?,through=?,bp_run=?,"
            "worst_bp=? WHERE id=?",
            (told["status"], *(told.get(k) for k in (
                "entry", "stop", "target", "barrier", "r", "bars_held",
                "bp_60", "bp_close", "through", "bp_run", "worst_bp")),
             row["id"]))
        closed += told["status"] != "open"
    return closed


def run_pass(path, symbol, frames, now, software="", others=(), *, studies_out=None):
    """Record and resolve one symbol: {minutes: bars}, each on its own.

    A timeframe that fails is named in `errors` and costs the others
    nothing. Its own database, one commit for each timeframe.
    """
    conn, told = connect(path), {"new": 0, "closed": 0, "errors": {}}
    try:
        for minutes, bars in frames.items():
            try:
                if not bars:
                    raise ValueError("no bars")
                study = {} if studies_out is not None and minutes != 5 else None
                with conn:
                    told["new"] += record(conn, symbol, minutes, bars, now,
                                          software, frames.get(5), others, study)
                    told["closed"] += resolve(conn, symbol, minutes, bars)
                if study is not None:
                    studies_out[minutes] = study
            except Exception as exc:
                told["errors"][minutes] = f"{type(exc).__name__}: {exc}"
        return told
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


SPLITS = {      # what was known at the entry, and how each row is called
    "trend": ("with_trend", "against_trend", "range"),
    "others": ("agree", "differ"),
    "day": ("event", "ordinary"),
    "volume": ("busy", "quiet")}


def known(row):
    """{split: value} for one entry, or unknown where nothing was told."""
    try:
        detail = json.loads(row["regime_detail"])
        note = json.loads(row["context"])
    except (TypeError, ValueError):
        detail, note = {}, {}
    volume, of, names = detail.get("volume"), note.get("of"), \
        note.get("events")
    return {
        "trend": side(row),
        "others": "unknown" if not of else
        "agree" if note["agree"] == of else "differ",
        "day": "unknown" if names is None else
        "event" if set(names) - {"opex"} else "ordinary",
        "volume": "unknown" if volume is None else
        "busy" if volume >= 1 else "quiet"}


def summary(rows):
    """Figures by timeframe: {minutes: {"modules": {module: figures},
    "known": {(split, value): figures}}}.

    The second table pools the 13 modules of the score, which is what a
    filter on the score would act on.
    """
    out = {}
    for minutes in TIMEFRAMES:
        mine = [row for row in rows if row["timeframe"] == minutes]
        if not mine:
            continue
        by_module, by_known = {}, {}
        for row in mine:
            by_module.setdefault(row["module"], []).append(row)
            if row["module"] in SCORED:
                for split, value in known(row).items():
                    by_known.setdefault((split, value), []).append(row)
        out[minutes] = {
            "modules": mark({k: figures(v) for k, v in by_module.items()}),
            "known": {k: figures(v) for k, v in by_known.items()}}
    return out


# Cells followed in live entries; docs/strategy-search.md. The opening-
# range break on 15-minute bars was here until 2.3.1: it was not confirmed
# on 2016 to 2023 and left the list, as written down before that test.
WATCH = (
    {"name": "Fair value gap with the trend label, 5-minute bars",
     "timeframe": 5, "module": "fvg", "side": "with_trend", "measure": "r",
     "past": "+0.098 R (t 3.0) on part A, found after the fact",
     "needs": "about 800 entries"},)


def watch(rows):
    """Where each followed cell stands in the entries recorded so far."""
    out = []
    for cell in WATCH:
        mine = [row for row in rows
                if row["timeframe"] == cell["timeframe"]
                and row["module"] == cell["module"]
                and cell["side"] in (None, side(row))]
        told = figures(mine)
        out.append({**cell, "entries": told["entries"],
                    "sessions": told["sessions"],
                    "value": told[cell["measure"]],
                    "t": told[cell["measure"] + "_t"]})
    return out


def counts(path):
    """{status or 'late': rows} of everything recorded, figures or not."""
    conn = sqlite3.connect(f"file:{urllib.parse.quote(path)}?mode=ro",
                           uri=True, timeout=30)
    try:
        told = dict(conn.execute(
            "SELECT status, COUNT(*) FROM fires GROUP BY status"))
        told["late"] = conn.execute(
            "SELECT COUNT(*) FROM fires WHERE late=1").fetchone()[0]
        return told
    finally:
        conn.close()


def _cell(value, t, marked=False, width=6, digits=2):
    if value is None:
        return " " * (width + 9)
    t = "     " if t is None else f"{t:5.1f}"
    return f"{value:{width}.{digits}f} ({t}){'*' if marked else ' '}"


def _line(name, g, width=16):
    win = "" if g["win_rate"] is None else f"{g['win_rate']:.1%}"
    return (f"{name:{width}}{g['entries']:8}{win:>7}"
            f"{g['cautious_win_rate']:9.1%}  "
            + "  ".join(_cell(g[m], g[m + "_t"], m in g.get("marked", ()),
                              digits=3 if m == "r" else 2)
                        for m in MEASURES))


def text(rows, title="Module ledger"):
    """The tables `submoa modules` prints."""
    days = {row["signal_ts"][:10] for row in rows}
    head = (f"{'':16}{'entries':>8}{'wins':>7}{'cautious':>9}"
            f"{'1-ATR exits, R':>17}{'after 60 min, bp':>18}"
            f"{'to the close, bp':>18}{'small stop, bp':>18}")
    lines = [
        f"{title}: {len(rows)} entries in {len(days)} sessions "
        f"({DEFINITION}, {regime.DEFINITION}, {context.DEFINITION})",
        "Running figures, not a verdict. Before costs; t in brackets."]
    for minutes, tables in summary(rows).items():
        lines += ["", f"{minutes}-minute bars", head]
        lines += [_line(name, tables["modules"][name]) for name in MODULES
                  if name in tables["modules"]]
        lines += ["", f"{minutes}-minute bars, the score's 13 modules "
                  "together, by what was known at the entry"]
        for split, values in SPLITS.items():
            lines += [_line(f"{split}: {value}", tables["known"][key])
                      for value in (*values, "unknown")
                      for key in [(split, value)] if key in tables["known"]]
    lines += ["", "Under watch"]
    for cell in watch(rows):
        now = "nothing yet" if cell["value"] is None else (
            f"{cell['value']:.3f} " + ("" if cell["t"] is None
                                       else f"(t {cell['t']:.1f}) ")
            + f"in {cell['entries']} entries, {cell['sessions']} sessions")
        lines.append(f"  {cell['name']}: {now}. Past: {cell['past']}. "
                     f"Needs {cell['needs']}.")
    lines += [
        "",
        "wins      target before stop, of the entries that reached one",
        f"cautious  the same with {PRIOR} coin-flip trades mixed in, so "
        "that a short run cannot look like skill",
        f"small stop  stop {RUN_STOP} ATR away, no target, held to the "
        "end; entries closed before 2.5.0 have none",
        "*         survives the number of cells in its table (false-"
        f"discovery rate {FALSE_FINDS:.0%})",
        "An edge of 0.10 R needs about 800 entries to show; 0.05 R about "
        "3,200. What 1 bp of cost is in R depends on the bars: "
        "docs/modules.md."]
    return "\n".join(lines)
