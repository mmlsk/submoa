"""Live option quotes and paper positions, for the live space.

Reads the live space's own ledger (see live_space.py) and writes to a
second database. Sends no orders and needs no account or key. Rules:
docs/live-space.md.

Each pass:
  1. follows each open paper position with real option quotes;
  2. gives each new signal a timing label, using only facts known when
     this pass first saw it. A signal found after its target or stop
     was hit is labelled so and left out of the statistics; its ledger
     row stays as it is;
  3. records VIX, and the bid, ask and Greeks of the contract that
     expires on the next session day;
  4. opens a paper position in it if that ETF has none open. SPY and QQQ
     each have their own slot. IWM is recorded but not traded.

Every position also has a twin: the contract that expires the same day,
bought and sold in the same passes. It is there to be compared, and
never decides anything.

Quotes come from Freedom24's documented public export. An option quote
is called live only if it is under a minute old and agrees with the
ETF price in the same response (put-call parity).
"""
import json
import math
import sqlite3
import statistics
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import premium_r as pr
from live_forward import (BAR_MINUTES, ET, _is_session_day,
                          session_close_minutes)

DEFINITION_VERSION = "live_paper_v2_2026-12-31"
SYMBOLS = ("SPY", "QQQ", "IWM")     # also the order on the same bar
TRADED = ("SPY", "QQQ")             # one position each
MAX_LAG_MINUTES = 5.0               # bar close -> first seen with a price
MAX_QUOTE_AGE = 60                  # seconds
MAX_PARITY_GAP = 0.0005             # of ETF price, beyond half spreads
EXIT_BEFORE_CLOSE = 10              # minutes
PAUSE_MINUTES = 15                  # after HTTP 403 or 429
COMMISSION = pr.FREEDOM24_OPTION_COMMISSION_PER_CONTRACT  # USD per side
MULTIPLIER = pr.OPTION_CONTRACT_MULTIPLIER
RATE = pr.FALLBACK_RATE_INFO["rate"]  # parity only

QUOTES_URL = "https://tradernet.com/securities/export?tickers="
VIX_URL = ("https://query1.finance.yahoo.com/v8/finance/chart/%5EVIX"
           "?interval=1m&range=1d")
MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS signals (
  symbol TEXT NOT NULL, signal_ts TEXT NOT NULL, direction TEXT NOT NULL,
  ledger_id INTEGER NOT NULL, definition_version TEXT NOT NULL,
  entry REAL NOT NULL, stop REAL NOT NULL, tp1 REAL NOT NULL,
  first_seen_at TEXT NOT NULL, lag_minutes REAL NOT NULL,
  timing TEXT NOT NULL,     -- on_time|late|target_hit|stop_hit|no_price
  decision TEXT NOT NULL,   -- opened|position_open|observe_only|
                            -- no_live_option|not_on_time
  spot REAL, option_ticker TEXT, option_status TEXT,
  option_bid REAL, option_ask REAL, option_iv REAL, option_delta REAL,
  option_age_s REAL, implied_spot REAL,
  vix REAL, vix_at TEXT, note TEXT,
  UNIQUE(symbol, signal_ts, direction)
);
CREATE TABLE IF NOT EXISTS positions (
  id INTEGER PRIMARY KEY,
  symbol TEXT NOT NULL, signal_ts TEXT NOT NULL, direction TEXT NOT NULL,
  ledger_id INTEGER NOT NULL, option_ticker TEXT NOT NULL,
  stop REAL NOT NULL, tp1 REAL NOT NULL, risk REAL NOT NULL,
  opened_at TEXT NOT NULL, entry_spot REAL NOT NULL,
  entry_ask REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',   -- open|closed|unpriced
  exit_reason TEXT,         -- TP1|SL|TIME; set before a price is found
  closed_at TEXT, exit_spot REAL, exit_bid REAL, exit_age_s REAL,
  pnl_usd REAL, premium_return REAL, move_r REAL,
  UNIQUE(symbol, signal_ts, direction)
);
DROP INDEX IF EXISTS one_open_position;   -- v1: one for both ETFs
CREATE UNIQUE INDEX IF NOT EXISTS one_open_per_etf
  ON positions(symbol) WHERE status='open';
CREATE TABLE IF NOT EXISTS twins (       -- the same-day contract beside it
  position_id INTEGER PRIMARY KEY, option_ticker TEXT NOT NULL,
  option_status TEXT NOT NULL,           -- entry_ask only if live
  entry_ask REAL, exit_bid REAL, exit_age_s REAL, pnl_usd REAL
);
CREATE TABLE IF NOT EXISTS marks (
  position_id INTEGER NOT NULL, at TEXT NOT NULL,
  spot REAL, bid REAL, ask REAL, iv REAL, delta REAL, age_s REAL
);
CREATE TABLE IF NOT EXISTS vix (quote_at TEXT PRIMARY KEY, value REAL);
"""


# --------------------------------------------------------------------------- #
# Quotes
# --------------------------------------------------------------------------- #

def fetch_quotes(tickers, timeout=15):
    """{ticker: raw quote}; unknown tickers are absent."""
    url = QUOTES_URL + "+".join(urllib.parse.quote(t, safe="")
                                for t in tickers)
    request = urllib.request.Request(url,
                                     headers={"User-Agent": "submoa/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    if not isinstance(data, list):
        raise ValueError("quote export did not return a list")
    return {item["c"]: item for item in data}


def fetch_vix(timeout=15):
    """(quote time UTC ISO, value) from Yahoo."""
    request = urllib.request.Request(
        VIX_URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        meta = json.load(response)["chart"]["result"][0]["meta"]
    return (datetime.fromtimestamp(meta["regularMarketTime"],
                                   timezone.utc).isoformat(),
            float(meta["regularMarketPrice"]))


def _number(value):
    """Finite float or None; the feed sends NaN for some Greeks."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def parse_quote(raw, now):
    """Bid, ask, IV, delta and quote time, or None if absent."""
    if raw is None:
        return None
    stamps = []
    for key in ("bbt", "bat"):
        try:
            stamps.append(datetime.fromisoformat(raw[key]).replace(
                tzinfo=timezone(timedelta(minutes=raw["UTCOffset"]))))
        except (KeyError, TypeError, ValueError):
            pass
    at = max(stamps, default=None)   # either side changing is a new quote
    return {"bid": _number(raw.get("bbp")), "ask": _number(raw.get("bap")),
            "iv": _number(raw.get("iv")), "delta": _number(raw.get("delta")),
            "at": at, "age": (now - at).total_seconds() if at else None}


def _usable(quote):
    return bool(quote and quote["bid"] and quote["ask"]
                and 0 < quote["bid"] <= quote["ask"])


def _fresh(quote):
    return _usable(quote) and quote["age"] is not None \
        and abs(quote["age"]) <= MAX_QUOTE_AGE


def _mid(quote):
    return (quote["bid"] + quote["ask"]) / 2


def expiry(day):
    """The next session day: one to four calendar days ahead."""
    day += timedelta(days=1)
    while not _is_session_day(day):
        day += timedelta(days=1)
    return day


def expires(ticker):
    """+SPY.05JAN2027.C730 as 2027-01-05."""
    text = ticker.split(".")[1]
    return datetime(int(text[5:]), MONTHS.index(text[2:5]) + 1,
                    int(text[:2])).date()


def contract_pair(symbol, direction, price, day):
    """(own ticker, opposite ticker, strike) at the nearest whole strike."""
    strike = round(price)
    base = f"+{symbol}.{day.day:02d}{MONTHS[day.month - 1]}{day.year}."
    call, put = f"{base}C{strike}", f"{base}P{strike}"
    return (call, put, strike) if direction == "CALL" \
        else (put, call, strike)


def option_check(own, other, direction, strike, spot, now, day):
    """(status, ETF price implied by the option pair).

    Only 'live' may open a paper position. A feed that is late but
    stamped as current would show up as off_market.
    """
    if own is None:
        return "missing", None
    if not _usable(own):
        return "unusable", None
    implied = None
    if _usable(other):
        call, put = (own, other) if direction == "CALL" else (other, own)
        years = pr._years_to_expiry(day.isoformat(), now.astimezone(ET))
        implied = _mid(call) - _mid(put) + strike * math.exp(-RATE * years)
    if not _fresh(own):
        return "stale", implied
    if not _fresh(other):
        return "unverified", implied
    allowed = MAX_PARITY_GAP * spot + (own["ask"] - own["bid"]
                                       + other["ask"] - other["bid"]) / 2
    return ("live" if abs(implied - spot) <= allowed else "off_market",
            implied)


# --------------------------------------------------------------------------- #
# Databases
# --------------------------------------------------------------------------- #

def connect(path):
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def ledger_rows(path):
    """The space's forward signals, oldest first, opened read-only."""
    conn = sqlite3.connect(f"file:{urllib.parse.quote(path)}?mode=ro",
                           uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT id,symbol,signal_ts,direction,entry,stop,tp1,status,"
            "r_multiple FROM signals WHERE mode='forward'")]
    finally:
        conn.close()
    return sorted(rows, key=lambda r: (datetime.fromisoformat(r["signal_ts"]),
                                       SYMBOLS.index(r["symbol"])))


def _key(row):
    return row["symbol"], row["signal_ts"], row["direction"]


def _sign(row):
    return 1 if row["direction"] == "CALL" else -1


def _session(row):
    return datetime.fromisoformat(row["signal_ts"]).date()


def _lag(row, now):
    closed = datetime.fromisoformat(row["signal_ts"]) \
        + timedelta(minutes=BAR_MINUTES)
    return (now - closed).total_seconds() / 60


# --------------------------------------------------------------------------- #
# One pass
# --------------------------------------------------------------------------- #

def _fetch(conn, tickers, now, fetch):
    """(quotes, error). Stops asking for a while when refused."""
    paused = conn.execute(
        "SELECT value FROM meta WHERE key='pause_until'").fetchone()
    if paused and now < datetime.fromisoformat(paused["value"]):
        return {}, f"quotes paused until {paused['value']}"
    try:
        return fetch(tickers), None
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if getattr(exc, "code", None) in (403, 429):
            conn.execute(
                "INSERT OR REPLACE INTO meta VALUES ('pause_until',?)",
                ((now + timedelta(minutes=PAUSE_MINUTES)).isoformat(),))
        return {}, f"{type(exc).__name__}: {exc}"


def result(ask, bid):
    """(USD, share of cost) for one contract, commission both ways.

    A worthless option is not sold, so it has no exit commission.
    """
    paid = ask * MULTIPLIER + COMMISSION
    received = bid * MULTIPLIER - COMMISSION if bid > 0 else 0.0
    return round(received - paid, 2), round((received - paid) / paid, 4)


def _sellable(option, day):
    """Whether this quote may close a position from `day`.

    A worthless option may stop updating, so an old quote from that day
    is accepted and its age is stored. Refusing it would drop losing
    trades. After an outage a later day's quote counts, if it has a bid.
    """
    if not option or option["bid"] is None or not option["ask"] \
            or not 0 <= option["bid"] <= option["ask"] or not option["at"]:
        return False
    quoted = option["at"].astimezone(ET).date()
    return quoted == day or quoted > day and option["bid"] > 0


def close_twin(conn, pos, quotes, now):
    """Sell the same-day contract in the pass that closed its position."""
    twin = conn.execute("SELECT * FROM twins WHERE position_id=? AND "
                        "entry_ask IS NOT NULL", (pos["id"],)).fetchone()
    option = twin and parse_quote(quotes.get(twin["option_ticker"]), now)
    if _sellable(option, _session(pos)):
        conn.execute("UPDATE twins SET exit_bid=?,exit_age_s=?,pnl_usd=? "
                     "WHERE position_id=?",
                     (option["bid"], option["age"],
                      result(twin["entry_ask"], option["bid"])[0],
                      pos["id"]))


def follow_position(conn, pos, quotes, ledger_status, now):
    """Mark one open position and close it when a rule says so."""
    day, sign = _session(pos), _sign(pos)
    etf = parse_quote(quotes.get(f"{pos['symbol']}.US"), now)
    option = parse_quote(quotes.get(pos["option_ticker"]), now)
    spot = _mid(etf) if _fresh(etf) else None
    if option:
        conn.execute("INSERT INTO marks VALUES (?,?,?,?,?,?,?,?)",
                     (pos["id"], now.isoformat(), spot, option["bid"],
                      option["ask"], option["iv"], option["delta"],
                      option["age"]))
    local = now.astimezone(ET)
    reason = pos["exit_reason"]
    if not reason:
        if spot is not None and sign * (spot - pos["tp1"]) >= 0:
            reason = "TP1"
        elif spot is not None and sign * (spot - pos["stop"]) <= 0:
            reason = "SL"
        elif ledger_status in ("TP1", "SL"):   # touched between passes
            reason = ledger_status
        elif local.date() > day or local.hour * 60 + local.minute \
                >= session_close_minutes(day) - EXIT_BEFORE_CLOSE:
            reason = "TIME"
    if not reason:
        return None
    conn.execute("UPDATE positions SET exit_reason=? WHERE id=?",
                 (reason, pos["id"]))
    if _sellable(option, day):
        bid = option["bid"]
        move = sign * (spot - pos["entry_spot"]) / pos["risk"] \
            if spot is not None else None
        conn.execute(
            "UPDATE positions SET status='closed',closed_at=?,exit_spot=?,"
            "exit_bid=?,exit_age_s=?,pnl_usd=?,premium_return=?,move_r=? "
            "WHERE id=?",
            (now.isoformat(), spot, bid, option["age"],
             *result(pos["entry_ask"], bid),
             None if move is None else round(move, 4), pos["id"]))
        close_twin(conn, pos, quotes, now)
    elif local.date() > expires(pos["option_ticker"]):
        conn.execute("UPDATE positions SET status='unpriced',closed_at=? "
                     "WHERE id=?", (now.isoformat(), pos["id"]))
    else:
        return None                    # try again on the next pass
    return dict(conn.execute("SELECT * FROM positions WHERE id=?",
                             (pos["id"],)).fetchone())


def label_signal(conn, row, quotes, note, vix, now):
    """Record one new signal and open a position if the rules allow."""
    day, sign, lag = _session(row), _sign(row), _lag(row, now)
    out = {"symbol": row["symbol"], "signal_ts": row["signal_ts"],
           "direction": row["direction"], "ledger_id": row["id"],
           "definition_version": DEFINITION_VERSION,
           "entry": row["entry"], "stop": row["stop"], "tp1": row["tp1"],
           "first_seen_at": now.isoformat(), "lag_minutes": round(lag, 2),
           "decision": "not_on_time", "note": note}
    etf = parse_quote(quotes.get(f"{row['symbol']}.US"), now)
    if row["status"] in ("TP1", "SL"):
        out["timing"] = "target_hit" if row["status"] == "TP1" \
            else "stop_hit"
    elif lag > MAX_LAG_MINUTES or row["status"] != "open":
        out["timing"] = "late"
    elif not _fresh(etf):
        out["timing"] = "no_price"
    else:
        spot = _mid(etf)
        ticker, opposite, strike = contract_pair(
            row["symbol"], row["direction"], row["entry"], expiry(day))
        own = parse_quote(quotes.get(ticker), now)
        status, implied = option_check(
            own, parse_quote(quotes.get(opposite), now),
            row["direction"], strike, spot, now, expiry(day))
        out.update(spot=spot, option_ticker=ticker, option_status=status,
                   implied_spot=implied, vix_at=vix[0], vix=vix[1])
        if own:
            out.update(option_bid=own["bid"], option_ask=own["ask"],
                       option_iv=own["iv"], option_delta=own["delta"],
                       option_age_s=own["age"])
        if sign * (spot - row["tp1"]) >= 0:
            out["timing"] = "target_hit"
        elif sign * (spot - row["stop"]) <= 0:
            out["timing"] = "stop_hit"
        else:
            out["timing"] = "on_time"
            if row["symbol"] not in TRADED:
                out["decision"] = "observe_only"
            elif conn.execute("SELECT 1 FROM positions WHERE status='open' "
                              "AND symbol=?", (row["symbol"],)).fetchone():
                out["decision"] = "position_open"
            elif status != "live":
                out["decision"] = "no_live_option"
            else:
                out["decision"] = "opened"
                opened = conn.execute(
                    "INSERT INTO positions (symbol,signal_ts,direction,"
                    "ledger_id,option_ticker,stop,tp1,risk,opened_at,"
                    "entry_spot,entry_ask) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (*_key(row), row["id"], ticker, row["stop"],
                     row["tp1"], abs(row["entry"] - row["stop"]),
                     now.isoformat(), spot, own["ask"])).lastrowid
                ticker, opposite, _ = contract_pair(
                    row["symbol"], row["direction"], row["entry"], day)
                own = parse_quote(quotes.get(ticker), now)
                status = option_check(
                    own, parse_quote(quotes.get(opposite), now),
                    row["direction"], strike, spot, now, day)[0]
                conn.execute(
                    "INSERT INTO twins (position_id,option_ticker,"
                    "option_status,entry_ask) VALUES (?,?,?,?)",
                    (opened, ticker, status,
                     own["ask"] if status == "live" else None))
    conn.execute(
        f"INSERT INTO signals ({','.join(out)}) "
        f"VALUES ({','.join('?' * len(out))})", tuple(out.values()))
    return out


def run_pass(ledger, db, clock, quotes_from=fetch_quotes,
             vix_from=fetch_vix):
    """One pass, stored whole or not at all."""
    rows = ledger_rows(ledger)
    conn = connect(db)
    try:
        with conn:
            return _pass(conn, rows, clock, quotes_from, vix_from)
    finally:
        conn.close()


def _pass(conn, rows, clock, quotes_from, vix_from):
    now = clock()
    seen = {_key(r) for r in conn.execute(
        "SELECT symbol,signal_ts,direction FROM signals")}
    new = [r for r in rows if _key(r) not in seen]
    held = conn.execute(
        "SELECT p.*,t.option_ticker AS twin FROM positions p LEFT JOIN "
        "twins t ON t.position_id=p.id AND t.entry_ask IS NOT NULL "
        "WHERE p.status='open' ORDER BY p.id").fetchall()
    fresh = [r for r in new
             if r["status"] == "open" and _lag(r, now) <= MAX_LAG_MINUTES]
    tickers = [t for pos in held
               for t in (f"{pos['symbol']}.US", pos["option_ticker"],
                         pos["twin"]) if t]
    for row in fresh:
        day = _session(row)
        tickers += [f"{row['symbol']}.US", *(
            t for end in (expiry(day), day) for t in contract_pair(
                row["symbol"], row["direction"], row["entry"], end)[:2])]
    quotes, error, vix, vix_error = {}, None, (None, None), None
    if tickers:
        quotes, error = _fetch(conn, list(dict.fromkeys(tickers)), now,
                               quotes_from)
    quoted = clock()                   # quotes are as of now, not before
    try:
        vix = vix_from()
        conn.execute("INSERT OR IGNORE INTO vix VALUES (?,?)", vix)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        vix_error = f"VIX {type(exc).__name__}: {exc}"
    errors = [e for e in (error, vix_error) if e]
    status = {_key(r): r["status"] for r in rows}
    closed = [done for pos in held if (done := follow_position(
        conn, pos, quotes, status.get(_key(pos)), quoted))]
    return {"at": quoted.isoformat(), "closed": closed, "signals": [
        label_signal(conn, row, quotes, "; ".join(errors) or None
                     if row in fresh else None, vix, quoted)
        for row in new], "errors": errors}


# --------------------------------------------------------------------------- #
# Check and report
# --------------------------------------------------------------------------- #

def check(clock, quotes_from=fetch_quotes):
    """The at-the-money pair a signal would use now. Records nothing.

    ETF bids and asks are empty overnight, so a closed market falls back
    to the last trade to pick the strike.
    """
    local = clock().astimezone(ET)
    day, minutes = local.date(), local.hour * 60 + local.minute
    close = session_close_minutes(day)
    is_open = _is_session_day(day) and 9 * 60 + 30 <= minutes < close
    if minutes >= close:
        day += timedelta(days=1)
    while not _is_session_day(day):
        day += timedelta(days=1)
    day = expiry(day)

    def price(raw, now):
        quote = parse_quote(raw, now)
        if _usable(quote):
            return _mid(quote)
        return _number(raw.get("ltp")) if raw and not is_open else None
    etfs, now = quotes_from([f"{s}.US" for s in SYMBOLS]), clock()
    pairs = {s: contract_pair(s, "CALL", p, day) for s in SYMBOLS
             if (p := price(etfs.get(f"{s}.US"), now))}
    quotes = quotes_from([t for s, p in pairs.items()
                          for t in (f"{s}.US", *p[:2])]) if pairs else {}
    now, out = clock(), []
    for symbol in SYMBOLS:
        raw = quotes.get(f"{symbol}.US")
        etf, spot = parse_quote(raw, now) or {}, price(raw, now)
        row = {"symbol": symbol, "etf": spot, "status": "no_price",
               "etf_quoted": _usable(etf), "etf_age_s": etf.get("age"),
               "option_age_s": None}
        if spot:
            call, put, strike = pairs[symbol]
            own = parse_quote(quotes.get(call), now)
            status, implied = option_check(
                own, parse_quote(quotes.get(put), now), "CALL", strike,
                spot, now, day)
            row.update(contract=call, status=status, implied=implied,
                       option_age_s=own and own["age"])
        out.append(row)
    return {"market_open": is_open, "quotes": out}


def report(ledger, db):
    """Running figures, for the status file and the command line."""
    conn = connect(db)
    try:
        signals = [dict(r) for r in conn.execute(
            "SELECT * FROM signals ORDER BY first_seen_at, signal_ts")]
        positions = [dict(r) for r in conn.execute(
            "SELECT * FROM positions ORDER BY id")]
        marks = [dict(r) for r in conn.execute(
            "SELECT m.* FROM marks m JOIN positions p ON p.id=m.position_id "
            "WHERE p.status='open' ORDER BY m.rowid")]
        twins = {r["position_id"]: dict(r) for r in conn.execute(
            "SELECT * FROM twins WHERE entry_ask IS NOT NULL")}
        vix = conn.execute("SELECT * FROM vix ORDER BY quote_at DESC "
                           "LIMIT 1").fetchone()
    finally:
        conn.close()
    results = {_key(r): r["r_multiple"] for r in ledger_rows(ledger)
               if r["status"] != "open"}

    def count(field):
        values = [s[field] for s in signals]
        return {v: values.count(v) for v in sorted(set(values))}

    def ledger_r(on_time):
        values = [results[_key(s)] for s in signals
                  if (s["timing"] == "on_time") == on_time
                  and results.get(_key(s)) is not None]
        return {"closed": len(values), "mean_r": round(
            statistics.fmean(values), 4) if values else None}

    def now(pos):
        """An open position with its newest quote and what it is worth."""
        own = [m for m in marks if m["position_id"] == pos["id"]]
        bids = [m["bid"] for m in own if m["bid"] is not None]
        mark = own[-1] if own else None
        return {**pos, "mark": mark, "best_bid": max(bids, default=None),
                "usd_now": result(pos["entry_ask"], mark["bid"])[0]
                if mark and mark["bid"] is not None else None}

    closed = [p for p in positions if p["status"] == "closed"]
    pairs = [(p["pnl_usd"], twins[p["id"]]["pnl_usd"]) for p in closed
             if p["id"] in twins and twins[p["id"]]["pnl_usd"] is not None]
    return {
        "definition_version": DEFINITION_VERSION,
        "note": "Running figures, not a verdict. Paper trades, not fills.",
        "signals": len(signals), "timing": count("timing"),
        "decisions": count("decision"),
        "ledger_r_counted": ledger_r(True),
        "ledger_r_left_out": ledger_r(False),
        "paper": {
            "closed": len(closed),
            "unpriced": sum(p["status"] == "unpriced" for p in positions),
            "old_exit_quote": sum(p["exit_age_s"] > MAX_QUOTE_AGE
                                  for p in closed),
            "total_usd_one_contract": round(
                sum(p["pnl_usd"] for p in closed), 2),
            "mean_return_on_premium": round(statistics.fmean(
                p["premium_return"] for p in closed), 4)
            if closed else None},
        "beside_same_day": {
            "pairs": len(pairs),
            "next_day_usd": round(sum(own for own, _ in pairs), 2),
            "same_day_usd": round(sum(twin for _, twin in pairs), 2)},
        "vix": dict(vix) if vix else None,
        "open_positions": [now(p) for p in positions
                           if p["status"] == "open"],
        "recent_signals": signals[-30:][::-1],
        "recent_positions": positions[-30:][::-1]}
