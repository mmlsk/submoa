"""Paper record only. No scanner, broker, network or shared database.

Detection first saves individual filings. Only after a full listing can
we add up one person's buys across filings. Later discoveries are noted
beside that day's record, never used to rewrite it.
"""
import json
import math
import sqlite3
import statistics
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import insider_rule as rule
from insider_prices import Bar
from insider_rule import DAY, ET

FULL = ("daily_index", "full_text")
PAPER_USD = 1000
ATTEMPTS = 3
GRACE = 5
FIRST_MONTH = "2027-04"
MIN_POSITIONS = 20
EW_COVERAGE = .95
_date = date.fromisoformat

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans(
    day TEXT, source TEXT, rows INTEGER, errors TEXT, recorded_at TEXT,
    UNIQUE(day, source, recorded_at, rows, errors));
CREATE TABLE IF NOT EXISTS source_checks(
    day TEXT, source TEXT, comparison TEXT, recorded_at TEXT,
    UNIQUE(day, source, comparison));
CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS detectors(
    day TEXT, source TEXT, listed INTEGER, complete INTEGER, recorded_at TEXT,
    PRIMARY KEY(day, source));
CREATE TABLE IF NOT EXISTS sightings(
    day TEXT, accession TEXT, source TEXT, recorded_at TEXT,
    PRIMARY KEY(day, accession, source));
CREATE TABLE IF NOT EXISTS filings(
    day TEXT, accession TEXT, row_data TEXT, attempts INTEGER DEFAULT 0,
    done INTEGER DEFAULT 0, error TEXT, recorded_at TEXT, attempted_at TEXT,
    PRIMARY KEY(day, accession));
CREATE TABLE IF NOT EXISTS formed(
    day TEXT PRIMARY KEY, mode TEXT, recorded_at TEXT);
CREATE TABLE IF NOT EXISTS purchases(
    accession TEXT, line INTEGER, filed TEXT, issuer_cik TEXT,
    symbol TEXT, owner_cik TEXT, usd REAL, data TEXT, recorded_at TEXT,
    mode TEXT, after_listing INTEGER, PRIMARY KEY(accession, line));
CREATE INDEX IF NOT EXISTS filed_purchases ON purchases(filed, issuer_cik);
CREATE TABLE IF NOT EXISTS universe(
    as_of TEXT PRIMARY KEY, members TEXT, problems TEXT, recorded_at TEXT);
CREATE TABLE IF NOT EXISTS prices(
    symbol TEXT, day TEXT, source TEXT, open REAL, high REAL, low REAL,
    close REAL, volume REAL, factor REAL, recorded_at TEXT,
    PRIMARY KEY(symbol, day, recorded_at));
CREATE TABLE IF NOT EXISTS downloads(
    symbol TEXT, source TEXT, first TEXT, last TEXT, days TEXT,
    recorded_at TEXT, PRIMARY KEY(symbol, recorded_at));
CREATE TABLE IF NOT EXISTS signals(
    id INTEGER PRIMARY KEY, definition TEXT NOT NULL, filed TEXT NOT NULL,
    issuer_cik TEXT NOT NULL, symbol TEXT, owner_cik TEXT, buyer TEXT,
    usd REAL, accession TEXT, role TEXT, title TEXT, indirect INTEGER,
    plan INTEGER, buyers_30d INTEGER, accepted TEXT, hours_to_open REAL,
    recorded_at TEXT NOT NULL, mode TEXT CHECK(mode IN ('forward','backfill')),
    late INTEGER NOT NULL, in_universe INTEGER, group_name TEXT,
    as_of TEXT, universe_at TEXT, eligible INTEGER, detail TEXT,
    screened_at TEXT, status TEXT NOT NULL
        CHECK(status IN ('open','entered','closed','no_entry')),
    entry_day TEXT, due_day TEXT, priced INTEGER, entry_price REAL,
    entered_at TEXT, entry_source TEXT, paper_usd REAL, shares REAL,
    exit_day TEXT, exit_price REAL, closed_at TEXT, reason TEXT,
    missing_sessions INTEGER, entry_factor REAL, exit_factor REAL,
    price_source TEXT, downloaded_at TEXT, gross_bp REAL, cost_bp REAL,
    net_bp REAL, pnl_usd REAL, UNIQUE(filed, issuer_cik));
CREATE TABLE IF NOT EXISTS annotations(
    signal_id INTEGER, name TEXT, value TEXT, recorded_at TEXT,
    PRIMARY KEY(signal_id, name));
CREATE TABLE IF NOT EXISTS months(
    month TEXT PRIMARY KEY, figures TEXT, recorded_at TEXT);
CREATE TRIGGER IF NOT EXISTS final_signal BEFORE UPDATE ON signals
WHEN OLD.status IN ('closed','no_entry')
BEGIN SELECT RAISE(ABORT,'final signal'); END;
CREATE TRIGGER IF NOT EXISTS retain_signal BEFORE DELETE ON signals
BEGIN SELECT RAISE(ABORT,'keep the record'); END;
CREATE TRIGGER IF NOT EXISTS fixed_signal BEFORE UPDATE OF
    definition, filed, symbol, issuer_cik, owner_cik, buyer, usd, accession,
    title, role, indirect, plan, buyers_30d, accepted, hours_to_open, mode,
    late, recorded_at, entry_day, due_day ON signals
BEGIN SELECT RAISE(ABORT,'fixed at detection'); END;
CREATE TRIGGER IF NOT EXISTS retain_screen BEFORE UPDATE ON signals
WHEN (OLD.eligible IS NOT NULL AND NEW.eligible IS NOT OLD.eligible)
 OR (OLD.in_universe IS NOT NULL AND NEW.in_universe IS NOT OLD.in_universe)
BEGIN SELECT RAISE(ABORT,'fixed at screening'); END;
CREATE TRIGGER IF NOT EXISTS retain_entry BEFORE UPDATE OF
    entry_price,entered_at,entry_source,priced,shares,cost_bp ON signals
WHEN OLD.status='entered'
BEGIN SELECT RAISE(ABORT,'fixed at entry'); END;
CREATE TRIGGER IF NOT EXISTS retain_ticker BEFORE INSERT ON annotations
WHEN NEW.name='pricing_symbol' AND NOT EXISTS (
    SELECT 1 FROM signals WHERE id=NEW.signal_id
    AND status='open' AND entry_price IS NULL)
BEGIN SELECT RAISE(ABORT,'ticker fixed at entry'); END;
"""


def connect(path):
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA recursive_triggers=ON")
    conn.executescript(SCHEMA)
    for table in ("annotations", "purchases", "prices", "universe",
                  "downloads", "source_checks", "formed", "months"):
        for verb in ("UPDATE", "DELETE"):
            conn.execute(f"""
                CREATE TRIGGER IF NOT EXISTS keep_{table}_{verb}
                BEFORE {verb} ON {table}
                BEGIN SELECT RAISE(ABORT,'write once'); END""")
    return conn


def _dump(value):
    return json.dumps(value, sort_keys=True, default=str, allow_nan=False)


def _time(now):
    if isinstance(now, str):
        now = datetime.fromisoformat(now)
    return now.replace(tzinfo=ET) if not now.tzinfo else now.astimezone(ET)


def _stamp(now):
    return _time(now).isoformat()


def _mode(day, mode):
    return "backfill" if day < rule.START else mode


def _plus(day, n):
    for _ in range(n):
        day = rule.entry_day(day)
    return day


def _through(now):
    today = _time(now).date()
    if _time(now) < rule.at_close(today):
        today -= DAY
    return rule.session_on(today)


def state(conn, key):
    one = conn.execute("SELECT value FROM state WHERE key=?", (key,))
    row = one.fetchone()
    return json.loads(row[0]) if row else {}


def save(conn, key, value):
    with conn:
        conn.execute("INSERT OR REPLACE INTO state VALUES (?, ?)",
                     (key, _dump(value)))


def record_scan(conn, day, source, rows, errors, now):
    if not isinstance(rows, int):
        rows = len(rows or [])
    if isinstance(errors, (tuple, list)):
        errors = "; ".join(map(str, errors))
    with conn:
        conn.execute("INSERT OR IGNORE INTO scans VALUES (?,?,?,?,?)",
                     (str(day), source, rows, str(errors or ""), _stamp(now)))


def check(conn, day, source, comparison, now):
    with conn:
        conn.execute("""
            INSERT OR IGNORE INTO source_checks VALUES (?,?,?,?)""",
                     (str(day), source, _dump(comparison), _stamp(now)))


def listed(conn, day, source, rows, now, complete=True):
    """Listing a second detector never requeues a successful download."""
    stamp = _stamp(now)
    with conn:
        for item in rows:
            key = (str(day), item["accession"])
            conn.execute("""
                INSERT OR IGNORE INTO sightings VALUES (?,?,?,?)""",
                         (*key, source, stamp))
            conn.execute("""
                INSERT OR IGNORE INTO filings
                    (day,accession,row_data,recorded_at) VALUES (?,?,?,?)""",
                         (*key, _dump(item), stamp))
        conn.execute("""
            INSERT INTO detectors
            SELECT ?,?,count(*),?,? FROM sightings WHERE day=? AND source=?
            ON CONFLICT(day,source) DO UPDATE SET
                listed=excluded.listed,
                complete=max(complete,excluded.complete),
                recorded_at=excluded.recorded_at
            WHERE listed<excluded.listed OR complete<excluded.complete""",
                     (str(day), source, bool(complete), stamp,
                      str(day), source))


def waiting(conn, day):
    rows = conn.execute("""
        SELECT row_data,attempts,error FROM filings
        WHERE day=? AND NOT done AND attempts<? ORDER BY attempts,accession
        """, (str(day), ATTEMPTS))
    return [dict(json.loads(r[0]), attempts=r[1], error=r[2]) for r in rows]


def sightings(conn, day):
    sources = conn.execute("SELECT source FROM detectors WHERE day=?",
                           (str(day),))
    result = {r[0]: [] for r in sources}
    for source, accession in conn.execute("""
            SELECT source, accession FROM sightings WHERE day=?
            ORDER BY accession""", (str(day),)):
        result[source].append(accession)
    return result


def _formed(conn, day):
    return conn.execute("SELECT * FROM formed WHERE day=?",
                        (str(day),)).fetchone()


def _public(parsed, now):
    if not parsed or parsed.get("form") != "4":
        return True
    accepted = parsed.get("accepted")
    return (parsed.get("filed") and parsed["filed"] <= _time(now).date() and
            (not accepted or _time(accepted) <= _time(now)))


def _add(conn, parsed, now, mode):
    extra = False
    for p in rule.purchases(parsed):
        day = p["filed"]
        formed = _formed(conn, day)
        added = conn.execute("""
            INSERT OR IGNORE INTO purchases VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (p["accession"], p["line"], str(day), p["issuer_cik"],
                  p["symbol"], p["owner_cik"], p["usd"], _dump(p),
                  _stamp(now), _mode(day, mode), bool(formed)))
        if added.rowcount and formed:
            extra = True
    # Sum after all the transactions in this accession have arrived.
    if not extra:
        return []
    issuer = p["issuer_cik"] or p["symbol"]
    rows = [r for r in _purchases(conn, day)
            if (r["issuer_cik"] or r["symbol"]) == issuer]
    signals = rule.signals(rows)
    if _time(now) >= rule.at_open(rule.entry_day(day)):
        _late(conn, p, signals, now, mode)
    elif signals:
        return _supplement(conn, signals[0], p["accession"], now, mode)
    return []


def _supplement(conn, signal, accession, now, mode):
    """A later listing is still timely until the entry open."""
    stamp = _stamp(now)
    key = _signal(conn, signal, now, mode)
    if key:
        _note(conn, key, "added_after_first_listing", stamp, stamp)
        _screen(conn, _get(conn, key), now)
        return [_get(conn, key)]
    prior = conn.execute("""
        SELECT id FROM signals WHERE definition=? AND filed=?
        AND issuer_cik=?""", (rule.DEFINITION, str(signal["filed"]),
                              signal["issuer_cik"] or signal["symbol"]))
    row = prior.fetchone()
    if row:
        # One note per accession: an issuer can file more than twice.
        note = dict(accession=accession, usd=signal["usd"],
                    buyer=signal["buyer"], owner_cik=signal["owner_cik"])
        _note(conn, row[0], "later_filing:" + accession, note, stamp)
    return []


def _late(conn, purchase, signals, now, mode):
    day = purchase["filed"]
    info = dict(accession=purchase["accession"], symbol=purchase["symbol"])
    conn.execute("INSERT OR IGNORE INTO source_checks VALUES (?,?,?,?)",
                 (str(day), "late_filing", _dump(info), _stamp(now)))
    for s in signals:
        ticker, member, how = resolve(_dated(conn, day), s["symbol"],
                                      s["issuer_cik"])
        s.update(symbol=ticker, in_universe=member, mode=_mode(day, mode),
                 resolved_by=how, eligible=eligibility(conn, ticker, day, now))
        conn.execute("INSERT OR IGNORE INTO source_checks VALUES (?,?,?,?)",
                     (str(day), "late_signal", _dump(s), _stamp(now)))


def fetched(conn, day, row, parsed, error, now, mode="forward"):
    """Commit receipt and purchase; return any timely catch-up signals."""
    if parsed and not _public(parsed, now):
        error = "filing not public yet"
    if parsed and parsed["accession"] != row["accession"]:
        error = "accession mismatch"
    with conn:
        result = conn.execute("""
            UPDATE filings SET done=?,error=?,attempted_at=?,
                attempts=attempts+1
            WHERE day=? AND accession=? AND NOT done AND attempts<?
            """, (not error, str(error) if error else None, _stamp(now),
                  str(day), row["accession"], ATTEMPTS))
        if result.rowcount and not error:
            return _add(conn, parsed, now, mode)
    return []


def _purchases(conn, day):
    rows = conn.execute("""
        SELECT data FROM purchases WHERE filed=? ORDER BY accession,line
        """, (str(day),))
    return [dict(json.loads(r[0]), filed=day) for r in rows]


def progress(conn, day):
    rows = conn.execute("SELECT * FROM detectors WHERE day=?", (str(day),))
    detectors = {r["source"]: dict(r) for r in rows}
    complete = any(d["complete"] and s in FULL for s, d in detectors.items())
    count, failed, remaining = conn.execute("""
        SELECT count(*),sum(NOT done AND attempts>=?),
            sum(NOT done AND attempts<?) FROM filings WHERE day=?""",
        (ATTEMPTS, ATTEMPTS, str(day))).fetchone()
    signals = conn.execute("SELECT * FROM signals WHERE filed=?", (str(day),))
    return dict(listed=count, failed=failed or 0, remaining=remaining or 0,
                detectors=detectors, complete=complete,
                formed=bool(_formed(conn, day)),
                signals=list(map(dict, signals)),
                purchases=_purchases(conn, day))


def last_complete(conn, source):
    row = conn.execute("""
        SELECT max(day) FROM detectors JOIN formed USING(day)
        WHERE source=? AND complete""", (source,)).fetchone()
    return _date(row[0]) if row[0] else None


# Prices are revisions, not replacements. A download records the sessions
# actually present. A later split can revise factors but not a prior result.

def _envelope(bars):
    if "bars" in bars:
        return bars["bars"], bars.get("errors", {}), bars.get("source", "?")
    return bars, {}, "fixture"


def _prices(conn, symbol, first, last, stamp):
    data = conn.execute("""
        SELECT day,open,high,low,close,volume,factor,source,recorded_at
        FROM prices WHERE symbol=? AND day BETWEEN ? AND ?
          AND recorded_at<=? ORDER BY day,recorded_at
        """, (symbol, str(first), str(last), stamp))
    return {_date(r[0]): r for r in data}


def _store_prices(conn, symbol, source, series, through, stamp):
    daily = {b.day: b for b in series if b.day <= through
             and rule.is_session(b.day)}
    if not daily:
        return
    first, last = min(daily), max(daily)
    added = conn.execute("""
        INSERT OR IGNORE INTO downloads VALUES (?,?,?,?,?,?)
        """, (symbol, source, str(first), str(last), _dump(sorted(daily)),
              stamp))
    if not added.rowcount:
        return
    old = _prices(conn, symbol, first, last, stamp)
    for day, b in daily.items():
        values = tuple(v if v is not None and math.isfinite(v) else None
                       for v in b[1:])
        if day in old and old[day][1:8] == (*values, source):
            continue
        conn.execute("INSERT INTO prices VALUES (?,?,?,?,?,?,?,?,?,?)",
                     (symbol, str(day), source, *values, stamp))


def store(conn, bars, snapshot=None, now=None):
    """Save a partial price batch without ticking the position clock."""
    now = now or datetime.now(ET)
    through, stamp = _through(now), _stamp(now)
    series, errors, source = _envelope(bars)
    received = False
    with conn:
        if snapshot and snapshot.get("as_of") and snapshot.get("members"):
            day = str(snapshot["as_of"])
            if day <= str(through):
                received = conn.execute("""
                    INSERT OR IGNORE INTO universe VALUES (?,?,?,?)
                    """, (day, _dump(snapshot["members"]),
                          _dump(snapshot.get("problems", [])), stamp)).rowcount
        for symbol, daily in series.items():
            if symbol and symbol not in errors:
                _store_prices(conn, symbol, source, daily, through, stamp)
        if received:
            _late_holdings(conn, _date(day), now)


def snapshot(conn, day):
    row = conn.execute("""
        SELECT * FROM universe WHERE as_of<=? ORDER BY as_of DESC LIMIT 1
        """, (str(day),)).fetchone()
    if row:
        return dict(as_of=_date(row[0]), members=json.loads(row[1]),
                    problems=json.loads(row[2]))


def _dated(conn, day):
    day = rule.session_on(day)
    snap = snapshot(conn, day)
    if snap and snap["as_of"] >= rule.session_on(day - DAY):
        return snap


def _member_cik(member):
    if isinstance(member, dict):
        return str(member.get("cik") or "").strip().lstrip("0")
    return ""


def resolve(snapshot, symbol, issuer_cik):
    """Prefer the exact share class, then the issuer's first listed ticker."""
    ticker = (symbol or "").strip().upper()
    if ticker in ("", "NONE", "N/A", "N.A.", "NA", "NULL", "-"):
        ticker = None
    if snapshot is None:
        return ticker, None, "unknown"
    members = snapshot["members"]
    cik = str(issuer_cik or "").strip().lstrip("0")
    listed = bool(ticker and ticker in members)
    mapped = _member_cik(members.get(ticker))
    if listed and (not cik or not mapped or mapped == cik):
        return ticker, True, "symbol"
    if cik:
        matches = [s for s, m in members.items() if _member_cik(m) == cik]
        if matches:
            return min(matches), True, "cik"
    if listed:
        # A reorganisation may precede the fund's update of its CIK.
        return ticker, True, "cik_mismatch"
    return ticker, False, "outside" if ticker else "missing"


def _ticker(row):
    return row.get("pricing_symbol") or row["symbol"]


def _late_holdings(conn, day, now):
    """A new snapshot may cover the filing session or the prior session."""
    rows = conn.execute("""
        SELECT * FROM signals WHERE filed>=? AND filed<?
        AND in_universe IS NULL AND recorded_at<=?""",
                        (str(day), str(_plus(day, 2)), _stamp(now)))
    for row in rows:
        if row["status"] == "open":
            _screen(conn, row, now)
            continue
        snap = _dated(conn, _date(row["filed"]))
        ticker, _, _ = resolve(snap, row["symbol"], row["issuer_cik"])
        if ticker != row["symbol"]:
            _note(conn, row["id"], "ticker_mismatch", ticker, _stamp(now))


def _download(conn, symbol, stamp, cover=None):
    """A shorter detector window cannot replace a position's history."""
    item = conn.execute("""
        SELECT * FROM downloads WHERE symbol=? AND recorded_at<=?
        AND first<=? ORDER BY recorded_at DESC LIMIT 1""",
                        (symbol, stamp, str(cover or date.max))).fetchone()
    if not item:
        return {}, None
    prices = _prices(conn, symbol, item["first"], item["last"],
                     item["recorded_at"])
    days = map(_date, json.loads(item["days"]))
    return {d: Bar(d, *prices[d][1:7]) for d in days}, item


def _note(conn, key, name, value, stamp):
    return conn.execute("""
        INSERT OR IGNORE INTO annotations VALUES (?,?,?,?)""",
                        (key, name, _dump(value), stamp)).rowcount


def _notes(conn, key):
    data = conn.execute("""
        SELECT name,value FROM annotations WHERE signal_id=?""", (key,))
    return {name: json.loads(value) for name, value in data}


def eligibility(conn, symbol, day, now):
    """Historical audit: use a stored download covering the screen only."""
    through = rule.session_on(day)
    if through > _through(now):
        return None
    item = conn.execute("""
        SELECT recorded_at FROM downloads WHERE symbol=? AND recorded_at<=?
            AND first<=? AND last>=? ORDER BY recorded_at DESC LIMIT 1""",
                        (symbol, _stamp(now), str(through), str(through)))
    row = item.fetchone()
    if row:
        prices, _ = _download(conn, symbol, row[0])
        return rule.eligible(prices.values(), day)[0]


def _screen(conn, row, now):
    """Only fill facts about the filing session, never later membership."""
    day = rule.session_on(_date(row["filed"]))
    stamp, last = _stamp(now), _through(now)
    if last < day:
        return
    key = row["id"]
    notes = _notes(conn, key)
    symbol = notes.get("pricing_symbol") or row["symbol"]
    if row["in_universe"] is None and "unknown_universe" not in notes:
        snap = _dated(conn, day)
        if snap:
            ticker, inside, how = resolve(snap, symbol, row["issuer_cik"])
            if ticker != symbol:
                if row["status"] != "open" or row["entry_price"] is not None:
                    _note(conn, key, "ticker_mismatch", ticker, stamp)
                    return symbol
                _note(conn, key, "pricing_symbol", ticker, stamp)
                symbol = ticker
            if how == "cik":
                _note(conn, key, "resolved_by", how, stamp)
            member = snap["members"].get(symbol)
            if how == "cik_mismatch":
                mismatch = dict(issuer_cik=row["issuer_cik"],
                                member_cik=member["cik"])
                _note(conn, key, "cik_mismatch", mismatch, stamp)
            group = member.get("group") if isinstance(member, dict) else member
            conn.execute("""
                UPDATE signals SET in_universe=?, group_name=?, as_of=?,
                    universe_at=? WHERE id=? AND in_universe IS NULL""",
                         (inside, group, str(snap["as_of"]),
                          stamp, key))
        elif last >= _plus(day, GRACE):
            _note(conn, key, "unknown_universe", "no dated holdings", stamp)
        else:
            # Do not lock a liquidity screen for the wrong share class.
            return symbol
    if row["eligible"] is None and "unknown_screen" not in notes:
        prices, _ = _download(conn, symbol, stamp)
        flag, detail = rule.eligible(prices.values(), day)
        if flag is not None:
            conn.execute("""
                UPDATE signals SET eligible=?, detail=?, screened_at=?
                WHERE id=? AND eligible IS NULL""",
                         (flag, _dump(detail), stamp, key))
        elif last >= _plus(day, GRACE):
            _note(conn, key, "unknown_screen", detail, stamp)
    return symbol


def _signal(conn, signal, now, mode):
    day, issuer = signal["filed"], signal["issuer_cik"] or signal["symbol"]
    symbol, _, how = resolve(_dated(conn, day), signal["symbol"], issuer)
    entry = rule.entry_day(day)
    start = rule.at_open(entry)
    accepted = signal["accepted"]
    hours = None
    if accepted:
        hours = (start.timestamp() - _time(accepted).timestamp()) / 3600
    count = conn.execute("""
        SELECT count(DISTINCT owner_cik) FROM purchases
        WHERE issuer_cik=? AND filed BETWEEN ? AND ? AND recorded_at<=?
        """, (issuer, str(day - DAY * 29), str(day), _stamp(now))).fetchone()
    data = dict(signal, symbol=symbol, definition=rule.DEFINITION,
                filed=str(day),
                issuer_cik=issuer, mode=_mode(day, mode), buyers=count[0],
                now=_stamp(now), late=_time(now) >= start, hours=hours,
                entry=str(entry), due=str(rule.exit_day(entry)),
                paper=PAPER_USD)
    added = conn.execute("""
        INSERT OR IGNORE INTO signals
        (definition,filed,issuer_cik,symbol,owner_cik,buyer,usd,accession,
         role,title,indirect,plan,buyers_30d,accepted,hours_to_open,
         recorded_at,mode,late,entry_day,due_day,paper_usd,status)
        VALUES (:definition,:filed,:issuer_cik,:symbol,:owner_cik,:buyer,
         :usd,:accession,:role,:title,:indirect,:plan,:buyers,:accepted,
         :hours,:now,:mode,:late,:entry,:due,:paper,'open')""", data)
    if added.rowcount:
        raw = signal.get("symbol_raw", signal["symbol"])
        if raw != symbol:
            _note(conn, added.lastrowid, "filing_symbol", raw, _stamp(now))
        if how == "cik":
            _note(conn, added.lastrowid, "resolved_by", how, _stamp(now))
        same = conn.execute("""
            SELECT id FROM signals WHERE issuer_cik=? AND entry_day=?
            AND id<>? ORDER BY id LIMIT 1""",
                            (issuer, str(entry), added.lastrowid)).fetchone()
        if same:
            _note(conn, added.lastrowid, "same_entry_as", same[0], _stamp(now))
        return added.lastrowid


def _form(conn, day, now, mode):
    fresh = []
    if not _formed(conn, day):
        for signal in rule.signals(_purchases(conn, day)):
            key = _signal(conn, signal, now, mode)
            if key:
                fresh.append(key)
    conn.execute("INSERT OR IGNORE INTO formed VALUES (?,?,?)",
                 (str(day), _mode(day, mode), _stamp(now)))
    rows = conn.execute("""
        SELECT * FROM signals WHERE filed=? AND status IN ('open','entered')
        """, (str(day),))
    for row in rows:
        _screen(conn, row, now)
    return [_get(conn, key) for key in fresh]


def form(conn, day, snapshot, bars, now, mode="forward"):
    store(conn, bars, snapshot, now)
    step = progress(conn, day)
    if not step["complete"] or step["remaining"] or day > _time(now).date():
        return []
    with conn:
        return _form(conn, day, now, mode)


def record(conn, found, snapshot, bars, now, mode="forward"):
    """Convenience for a completed day's parsed filings, not a batch."""
    store(conn, bars, snapshot, now)
    days = set()
    fresh = []
    with conn:
        for parsed in found:
            if parsed and parsed.get("form") == "4" and _public(parsed, now):
                fresh.extend(_add(conn, parsed, now, mode))
                days.add(parsed["filed"])
        for day in sorted(days):
            fresh.extend(_form(conn, day, now, mode))
        return fresh


def _get(conn, key):
    row = conn.execute("SELECT * FROM signals WHERE id=?", (key,))
    return _joined(conn, row.fetchone())


def _joined(conn, row):
    result = dict(row)
    result.update(_notes(conn, row["id"]))
    for field in ("in_universe", "eligible", "late", "priced",
                  "indirect", "plan"):
        if result[field] is not None:
            result[field] = bool(result[field])
    result["counted"] = bool(
        result["mode"] == "forward" and not result["late"] and
        result["definition"] == rule.DEFINITION and
        result["in_universe"] and result["eligible"] and result["priced"])
    result["excess_bp"] = None
    if result.get("iwm_bp") is not None and result["net_bp"] is not None:
        result["excess_bp"] = result["net_bp"] - result["iwm_bp"]
    for name in ("iwm_bp", "ijr_bp", "ew_bp", "mark", "mark_day"):
        result.setdefault(name, None)
    return result


def _positive(value):
    return value is not None and math.isfinite(value) and value > 0


def _answered(symbol, bars, download, today):
    series, errors, _ = _envelope(bars)
    if symbol in errors:
        return errors[symbol] in ("no bars", "HTTP 404")
    return symbol in series or (download is not None and
                                _through(download["recorded_at"]) >= today)


def enter(conn, bars, today, now):
    """Use the entry open only. Never roll a missed entry to a later day."""
    store(conn, bars, now=now)
    through, stamp = min(today, _through(now)), _stamp(now)
    iwm, _ = _download(conn, "IWM", stamp)
    changed = []
    with conn:
        for r in pending(conn):
            symbol = _screen(conn, r, now)
            day = _date(r["entry_day"])
            if r["status"] != "open" or day > through:
                continue
            prices, download = _download(conn, symbol, stamp, day)
            bar = prices.get(day)
            key = r["id"]
            if bar and _positive(bar.open):
                conn.execute("""
                    UPDATE signals SET status='entered', priced=1,
                        entry_price=?, entered_at=?, entry_source=?,
                        shares=?, cost_bp=? WHERE id=? AND status='open'""",
                             (bar.open, stamp, download["source"],
                              PAPER_USD / bar.open, rule.cost_bp(bar.open),
                              key))
            else:
                if bar is not None:
                    _note(conn, key, "invalid_open", str(day), stamp)
                # Even an explicit "no bars" can be a delayed publication.
                # Do not make it final on the day the open was expected.
                if _elapsed(iwm, day, through) < GRACE:
                    continue
                conn.execute("""
                    UPDATE signals SET status='no_entry', priced=0,
                        closed_at=?, reason='no_price'
                    WHERE id=? AND status='open'""", (stamp, key))
            changed.append(_get(conn, key))
    return changed


def _elapsed(iwm, day, through):
    return sum(day < d <= through and bool(_trust(b)) for d, b in iwm.items())


def _end(prices, iwm, entry, due, through):
    """Only the 60th session decides. Earlier halts never end a trade."""
    first = prices.get(entry)
    if through < due or not first or not _positive(first.factor):
        return None
    if _trust(prices.get(due)):
        return due, "hold", 0
    if _elapsed(iwm, due, through) < GRACE:
        return None
    last = _last_valid(prices, entry, due)
    if last:
        reason = "bad_price" if due in prices else "bars_stopped"
        return last, reason, _elapsed(iwm, last, due)


def _last_valid(prices, first, last):
    return max((d for d, b in prices.items() if first <= d <= last
                and _trust(b)), default=None)


def _trust(bar):
    return bar and _positive(bar.close) and _positive(bar.factor)


def _faults(conn, row, prices, through, stamp):
    """An extraordinary move is worth noting but cannot shorten a hold."""
    day = _date(row["entry_day"])
    prev = prices.get(rule.session_on(day - DAY))
    while day <= min(through, _date(row["due_day"])):
        bar = prices.get(day)
        if not _trust(bar):
            _note(conn, row["id"], "missing_or_bad_bar", str(day), stamp)
        elif _trust(prev):
            ratio = bar.close * bar.factor / (prev.close * prev.factor)
            if ratio < .5 or ratio > 1.8:
                _note(conn, row["id"], "large_move", str(day), stamp)
        prev = bar
        day = rule.entry_day(day)


def close(conn, bars, today, now):
    """Lock the cash result and the exact adjustment vintage together."""
    store(conn, bars, now=now)
    through, stamp = min(today, _through(now)), _stamp(now)
    iwm, _ = _download(conn, "IWM", stamp)
    changed = []
    with conn:
        for r in pending(conn):
            if r["status"] != "entered":
                continue
            symbol, key = _ticker(r), r["id"]
            entry, due = _date(r["entry_day"]), _date(r["due_day"])
            prices, download = _download(conn, symbol, stamp, entry)
            if not download or not _answered(symbol, bars, download, through):
                continue
            known = min(through, _through(download["recorded_at"]))
            _faults(conn, r, prices, known, stamp)
            if through > known and _envelope(bars)[0].get(symbol):
                continue
            outcome = _end(prices, iwm, entry, due, through)
            if not outcome:
                continue
            day, reason, missing = outcome
            if not _trust(prices[day]):
                continue
            start = prices[entry]._replace(open=r["entry_price"])
            end = prices[day]
            gross, net = rule.trade_return(start, end)
            conn.execute("""
                UPDATE signals SET status='closed', exit_day=?, exit_price=?,
                    closed_at=?, reason=?, missing_sessions=?, entry_factor=?,
                    exit_factor=?, price_source=?, downloaded_at=?,
                    gross_bp=?, net_bp=?, pnl_usd=?
                WHERE id=? AND status='entered'""",
                         (str(day), end.close, stamp, reason, missing,
                          start.factor, end.factor, download["source"],
                          download["recorded_at"], gross, net,
                          net * PAPER_USD / 10_000, key))
            changed.append(_get(conn, key))
    return changed


def _return(prices, first, last):
    if not _trust(prices.get(last)):
        return None
    start = prices.get(first)
    if not start or not _positive(start.open) or not _positive(start.factor):
        return None
    return rule.trade_return(start, prices[last])[0]


def _ew(conn, row, first, last, stamp):
    if not row["as_of"]:
        return {}
    snap = snapshot(conn, _date(row["as_of"]))
    values = []
    screened = eligible_count = 0
    for symbol in snap["members"]:
        prices, meta = _download(conn, symbol, stamp, first)
        if not meta or meta["source"] != "alpaca":
            continue
        eligible, _ = rule.eligible(prices.values(), _date(row["filed"]))
        if eligible is None:
            continue
        screened += 1
        if eligible:
            eligible_count += 1
            end = _last_valid(prices, first, last)
            if end and _through(meta["recorded_at"]) >= last:
                ret = _return(prices, first, end)
                if ret is not None:
                    values.append(ret)
    coverage = len(values) / eligible_count if eligible_count else None
    fraction = screened / len(snap["members"])
    figures = dict(ew_members=len(values), ew_eligible=eligible_count,
                   ew_coverage=coverage, ew_screened=fraction)
    if values and coverage >= EW_COVERAGE and fraction >= EW_COVERAGE:
        figures["ew_bp"] = statistics.fmean(values)
    return figures


def _delayed(conn, row, iwm, stamp):
    notes = _notes(conn, row["id"])
    symbol = notes.get("pricing_symbol") or row["symbol"]
    prices, meta = _download(conn, symbol, stamp, row["entry_day"])
    if not prices or not iwm:
        return
    for delay in (1, 5):
        name = "delay_" + str(delay)
        start = _plus(_date(row["entry_day"]), delay)
        if name in notes:
            continue
        through = min(max(iwm), _through(meta["recorded_at"]))
        end = _end(prices, iwm, start, rule.exit_day(start), through)
        if not end:
            continue
        day, reason, _ = end
        gross = _return(prices, start, day)
        ref = _return(iwm, start, day)
        if gross is None or ref is None:
            continue
        value = dict(entry_day=str(start), exit_day=str(day), reason=reason,
                     net_bp=gross - rule.cost_bp(prices[start].open),
                     gross_bp=gross, iwm_bp=ref, source=meta["source"])
        _note(conn, row["id"], name, value, stamp)


def benchmark(conn, bars, now=None):
    """Add only missing comparisons. Count new benchmark figures."""
    if now is None:
        latest = conn.execute("SELECT max(recorded_at) FROM downloads")
        now = latest.fetchone()[0]
        if not now:
            return 0
    store(conn, bars, now=now)
    stamp = _stamp(now)
    funds = {s: _download(conn, s, stamp)[0] for s in ("IWM", "IJR")}
    added = 0
    cache = {}
    with conn:
        rows = conn.execute("""
            SELECT * FROM signals WHERE status='closed' AND closed_at<=?
            """, (stamp,))
        for row in rows:
            first, last = _date(row["entry_day"]), _date(row["exit_day"])
            notes = _notes(conn, row["id"])
            for symbol, series in funds.items():
                name = symbol.lower() + "_bp"
                ret = _return(series, first, last)
                if name not in notes and ret is not None:
                    added += _note(conn, row["id"], name, ret, stamp)
            if ("ew_bp" not in notes and row["price_source"] == "alpaca"
                    and ("ew_incomplete" not in notes or
                         _through(now) <= _plus(_date(row["due_day"]), 10))):
                key = row["as_of"], first, last
                if key not in cache:
                    cache[key] = _ew(conn, row, first, last, stamp)
                figures = cache[key]
                if "ew_bp" in figures:
                    for name, value in figures.items():
                        wrote = _note(conn, row["id"], name, value, stamp)
                        added += wrote if name == "ew_bp" else 0
                else:
                    _note(conn, row["id"], "ew_incomplete", figures, stamp)
            errors = _envelope(bars)[1]
            ticker = notes.get("pricing_symbol") or row["symbol"]
            if (ticker not in errors and
                    ("delay_1" not in notes or "delay_5" not in notes)):
                _delayed(conn, row, funds["IWM"], stamp)
        _freeze(conn, stamp)
    return added


def pending(conn, delayed=False):
    rows = conn.execute("""
        SELECT * FROM signals WHERE status IN ('open','entered')
        ORDER BY id""")
    result = [_joined(conn, r) for r in rows]
    if delayed:
        last = conn.execute("""
            SELECT max(day) FROM prices WHERE symbol='IWM'""").fetchone()[0]
        for r in conn.execute("SELECT * FROM signals WHERE status='closed'"):
            if not last or _date(last) < _plus(_date(r["due_day"]), 10):
                result.append(_joined(conn, r))
    return result


# Calendar time. A repeat purchase adds a trade but no second slot:
# a symbol held without a break pays only at the edges of the spell.

def _reference(conn):
    """IWM close-to-close, each pair from one vintage only."""
    history = {}
    rows = conn.execute("""
        SELECT day,close,factor,source,recorded_at FROM prices
        WHERE symbol='IWM' ORDER BY recorded_at,day""")
    result = {}
    for day, close_px, factor, source, stamp in rows:
        day = _date(day)
        if not _positive(close_px) or not _positive(factor):
            continue
        value = close_px * factor
        history[day, source] = value
        prev = history.get((rule.session_on(day - DAY), source))
        if prev and day >= rule.START:
            result.setdefault(day, value / prev - 1)
    return result


def _active(conn, rows, last, needed):
    active = defaultdict(dict)
    for r in rows:
        if not r["counted"]:
            continue
        start = _date(r["entry_day"])
        end = min(last, _date(r["due_day"]))
        if not any(start <= d <= end for d in needed):
            continue
        stamp = r["downloaded_at"] or "9999"
        ticker = _ticker(r)
        prices, _ = _download(conn, ticker, stamp, start)
        previous = prices.get(rule.session_on(start - DAY))
        day = start
        while day <= end:
            bar = prices.get(day)
            # Both sides of a daily return use the same split factors,
            # even when a second position overlaps a completed one.
            if day in needed:
                active[day][ticker] = (r, bar, previous)
            if _trust(bar):
                previous = bar
            day = rule.entry_day(day)
    return active


def _unsettled(rows):
    """Do not count a month while a price or screen can change it."""
    waiting = set()
    for r in rows:
        if r["late"] or r["mode"] != "forward":
            continue
        if r["counted"] and r["status"] == "entered":
            waiting.add(r["due_day"][:7])
        if (r["in_universe"] is False or r["eligible"] is False
                or "ticker_mismatch" in r):
            continue
        if r["status"] == "open":
            waiting.add(r["entry_day"][:7])
        if ((r["in_universe"] is None and "unknown_universe" not in r)
                or (r["eligible"] is None and "unknown_screen" not in r)):
            waiting.update((r["filed"][:7], r["entry_day"][:7]))
    return waiting


def _calendar(conn, rows):
    ref = _reference(conn)
    if not ref:
        return []
    last = max(ref)
    # Load only unfrozen months, plus a session at either edge to
    # distinguish a new purchase from a continuous holding.
    frozen = _frozen(conn)
    needed = set()
    day = rule.START
    while day <= last:
        if day.isoformat()[:7] not in frozen:
            needed.update((rule.session_on(day - DAY), day,
                           rule.entry_day(day)))
        day = rule.entry_day(day)
    if not needed:
        return []
    active = _active(conn, rows, last, needed)
    waiting = _unsettled(rows)
    months = []
    day = rule.START
    while day <= last:
        month = day.isoformat()[:7]
        if month in frozen:
            day = rule.entry_day(day)
            continue
        held = active[rule.session_on(day - DAY)]
        if not months or months[-1]["month"] != month:
            months.append(dict(month=month, sessions=0, active_days=0))
            port = market = double = 1
            positions = 0
            missing = False
        item = months[-1]
        later = rule.entry_day(day)
        values, costs = [], []
        for symbol, (r, bar, previous) in active[day].items():
            first = symbol not in held
            final = str(day) == r["due_day"] and symbol not in active[later]
            cost = (first + final) * r["cost_bp"] / 20_000
            if not _trust(bar):
                # No mark, no return in today's mean. For a stopped
                # stock the exit half-cost still belongs on day 60.
                if cost:
                    costs.append(cost)
                continue
            prev = None
            if _trust(previous):
                prev = previous.close * previous.factor
            if first and bar and _positive(bar.factor):
                prev = r["entry_price"] * bar.factor
            if not prev:
                missing = True
                continue
            costs.append(cost)
            values.append(bar.close * bar.factor / prev - 1)
        if day not in ref:
            missing = True
        else:
            ret = statistics.fmean(values) if values else ref[day]
            fee = statistics.fmean(costs) if costs else 0
            port *= 1 + ret - fee
            double *= 1 + ret - 2 * fee
            market *= 1 + ref[day]
            positions += len(values)
            item["sessions"] += 1
            item["active_days"] += bool(values)
        complete = (not missing and later.month != day.month and
                    month not in waiting)
        mean = positions / item["sessions"] if item["sessions"] else 0
        warmup = month < FIRST_MONTH
        item.update(complete=complete, warmup=warmup,
                    counted=complete and not warmup and mean >= MIN_POSITIONS,
                    mean_positions=mean, mean_open=mean,
                    missing=missing,
                    port_bp=None if missing else (port - 1) * 10_000,
                    iwm_bp=None if missing else (market - 1) * 10_000,
                    double_bp=None if missing else (double - market) * 10_000,
                    excess_bp=None if missing else (port - market) * 10_000)
        day = later
    return months


def _frozen(conn):
    return {m: json.loads(data) for m, data in conn.execute(
        "SELECT month,figures FROM months ORDER BY month")}


def _freeze(conn, stamp):
    """Only a price pass may seal a month, never the display or verdict."""
    last = _through(stamp)
    # A historical replay must not label later knowledge with today's stamp.
    if conn.execute("""
            SELECT 1 FROM downloads WHERE recorded_at>? LIMIT 1""",
                    (stamp,)).fetchone():
        return
    frozen = _frozen(conn)
    day = rule.START
    while day <= last:
        end = (day.replace(day=28) + 4 * DAY).replace(day=1)
        if rule.session_on(end - DAY) > last:
            return
        if str(day)[:7] not in frozen:
            break
        day = end
    if day > last:
        return
    rows = conn.execute("SELECT * FROM signals WHERE mode='forward' "
                        "ORDER BY filed,id")
    for m in _calendar(conn, [_joined(conn, r) for r in rows]):
        if m["complete"] and m["month"] not in frozen:
            conn.execute("INSERT OR IGNORE INTO months VALUES (?,?,?)",
                         (m["month"], _dump(m), stamp))


def _monthly(conn, forward):
    frozen = _frozen(conn)
    for m in _calendar(conn, forward):
        if m["month"] not in frozen:
            # Marks can arrive in separate batches. Until the price
            # pass ends even the last session's figures are provisional.
            m.update(complete=False, counted=False)
            frozen[m["month"]] = m
    return [frozen[k] for k in sorted(frozen)]


def _latest(conn):
    scans = {}
    for r in conn.execute("SELECT * FROM scans ORDER BY recorded_at,rowid"):
        scans[r["source"]] = dict(r)
    return list(scans.values())


def _problem_note(name, value):
    """Plain wording shared by the page and command, not stored notes."""
    if name == "unknown_screen":
        return f"screen unknown: {value['reason']} through {value['through']}"
    if name == "unknown_universe":
        return f"universe membership unknown: {value}"
    if name == "invalid_open":
        return f"no usable opening price on {value}"
    return f"no usable price on {value}"


def _problems(conn, scans, rows):
    problems = [f"{s['source']}: {s['errors']}" for s in scans if s["errors"]]
    for day, accession, error in conn.execute("""
            SELECT day,accession,error FROM filings WHERE error IS NOT NULL
            ORDER BY day DESC LIMIT 20"""):
        problems.append(f"{day} {accession}: {error}")
    for row in rows:
        if row["mode"] == "forward":
            for name in ("unknown_universe", "unknown_screen",
                         "missing_or_bad_bar", "invalid_open"):
                if name in row:
                    note = _problem_note(name, row[name])
                    problems.append(
                        f"{row['symbol']} (filed {row['filed']}): {note}")
    return problems


def _view(conn):
    data = conn.execute("SELECT * FROM signals ORDER BY filed,id")
    rows = [_joined(conn, r) for r in data]
    forward = [r for r in rows if r["mode"] == "forward"]
    opened = [r for r in forward if r["status"] in ("open", "entered")]
    closed = [r for r in forward if r["status"] == "closed"]
    for row in opened:
        if row["status"] == "entered":
            prices, _ = _download(conn, _ticker(row), "9999")
            marks = [b for b in prices.values()
                     if str(b.day) >= row["entry_day"] and _trust(b)]
            if marks:
                mark = max(marks, key=lambda b: b.day)
                row.update(mark=mark.close, mark_day=str(mark.day))
    monthly = _monthly(conn, forward)
    excess = [m["excess_bp"] for m in monthly if m["counted"]]
    counts = {s: sum(r["status"] == s for r in forward)
              for s in ("open", "entered", "closed", "no_entry")}
    purchases = conn.execute("SELECT count(*) FROM purchases").fetchone()[0]
    counts.update(forward=len(forward), backfill=len(rows) - len(forward),
                  purchases=purchases, late=sum(r["late"] for r in forward),
                  counted=sum(r["counted"] for r in forward))
    scans = _latest(conn)
    latest = {src: str(day) for src in FULL
              if (day := last_complete(conn, src))}
    # Other detector comparisons stay available in SQL. Only the two
    # missing-signal checks can change coverage in the verdict.
    checks = conn.execute("""
        SELECT * FROM source_checks
        WHERE source IN ('quarterly_audit','late_signal') ORDER BY rowid""")
    checks = [dict(r, comparison=json.loads(r["comparison"])) for r in checks]
    return dict(counts=counts, signals=rows, open=opened, closed=closed,
                source_checks=checks,
                scans=scans, problems=_problems(conn, scans, rows),
                monthly=monthly, months=len(excess), last_complete=latest,
                mean_excess_bp=statistics.fmean(excess) if excess else None)


def read(path):
    """A consistent, read-only view. A fresh home needs no database."""
    path = Path(path)
    if not path.exists():
        with closing(connect(":memory:")) as conn:
            return _view(conn)
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        return _view(conn)


def page(path, now):
    data = read(path)
    data.pop("signals")
    data.pop("source_checks")
    data["closed"] = sorted(data["closed"], key=lambda r: r["closed_at"],
                            reverse=True)[:100]
    return data


def _bp(value):
    return "unknown" if value is None else f"{value:+.1f} bp"


def text(data):
    """Plain figures, with the backfill kept out of the forward record."""
    counts = data["counts"]
    lines = [
        f"Insider purchases: {counts['purchases']} market-wide "
        f"({rule.DEFINITION})",
        f"Forward: {counts['forward']} signals, {counts['late']} late, "
        f"{counts['counted']} counted. Backfill: {counts['backfill']} apart.",
        f"Waiting for entry: {counts['open']}. Held: {counts['entered']}. "
        f"Closed: {counts['closed']}. No entry: {counts['no_entry']}.",
        f"Mean monthly excess over IWM after costs: "
        f"{_bp(data['mean_excess_bp'])} in {data['months']} counted months.",
        "Running paper figures, not a verdict.",
    ]
    for m in data["monthly"][-12:]:
        note = ("warm-up" if m["warmup"] else
                "incomplete" if not m["complete"] else
                "counted" if m["counted"] else "thin")
        lines.append(f"  {m['month']} {_bp(m['excess_bp'])}, "
                     f"{m['mean_positions']:.1f} open on average ({note})")
    for row in data["open"] + data["closed"][-10:]:
        state = row["status"]
        if state == "closed":
            state += f" {row['exit_day']} net {_bp(row['net_bp'])}, "
            state += f"over IWM {_bp(row['excess_bp'])}"
        if not row["counted"]:
            state += " (not counted)"
        lines.append(f"  {row['filed']} {row['symbol']} "
                     f"USD {row['usd']:,.0f}: {state}")
    for scan in data["scans"]:
        lines.append(f"  {scan['source']}: {scan['recorded_at']}, "
                     f"{scan['rows']} rows")
    lines.extend(f"  Problem: {p}" for p in data["problems"])
    return "\n".join(lines)
