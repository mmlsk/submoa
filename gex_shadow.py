#!/usr/bin/env python3
"""
gex_shadow.py — shadow F: pre-open gamma-exposure (GEX) annotation
for SPY/QQQ/IWM only.

Source idea (Threads post by @northtapeai, 2026-12-21): QQQ gamma
levels computed from options open interest — call wall, put wall,
gamma flip, net GEX — with positive dealer gamma damping moves.
The post discloses no methodology (expiry window, OI vintage, dealer
sign), so every definition below is ours, fixed before the first
signal (2026-12-28) and never tuned on outcomes.

Pre-stated hypothesis (before its first signal, 2026-12-28):
  Index (SPY/QQQ/IWM) Sniper signals flagged as chasing into a gamma
  wall in a positive-gamma regime — net GEX > 0 and the wall in the
  signal direction within 1.0 ATR ahead of entry — have worse
  expectancy than other evaluated index Sniper signals
  out-of-sample. Judge after at least 30 sessions with a snapshot
  AND at least 50 flagged signals, grouped by day; R is
  underlying-price R before options costs. Raw net GEX, walls, flip
  and wall distances are stored on every evaluated signal so the
  negative-gamma side can be described, but it is not a second
  hypothesis to tune on.

Fixed definition (ours):
  - Symbols: SPY, QQQ, IWM only. Single names are never annotated.
  - One snapshot per symbol per session, taken on the first scan
    pass of the session inside 09:00-10:30 ET and frozen for the
    day. A snapshot that cannot be taken inside that window is
    missing for the day (signals annotate unknown), never backfilled
    from a late fetch. Open interest is the prior close's, as
    published by Yahoo; it is not intraday flow.
  - Spot for the computation: prior session close
    (regularMarketPreviousClose), falling back to the quote price.
  - Expiries: listed expiries dated session_date .. session_date+7
    calendar days inclusive.
  - Gamma: Black-Scholes, r = 0.04, T from session open 09:30 ET
    to expiry-day 16:00 ET, per-contract IV from the chain.
    Contracts need strike > 0, openInterest > 0, 0.01 < IV < 3.
  - Sign assumption (unverifiable, labelled): dealers long calls,
    short puts — call GEX positive, put GEX negative.
  - Net GEX: sum of sign * gamma * OI * 100 * S^2 * 0.01, i.e.
    dollars of delta change per 1% spot move.
  - Call/put wall: strike with the largest absolute call/put gamma
    exposure in the window. With near expiries included this often
    sits near ATM; that is a property of the definition, recorded
    as-is rather than adjusted after seeing outcomes.
  - Gamma flip: hypothetical spot in [0.90S, 1.10S] closest to S
    where net GEX (same OI/IV/T) crosses zero; None if no crossing.
  - Flag: net GEX > 0 AND 0 <= signed wall distance <= 1.0 ATR,
    where signed distance is (call_wall - entry) for CALL and
    (entry - put_wall) for PUT. Entry already through the wall is
    not flagged. Missing snapshot/ATR -> qualifies None (unknown),
    never a silent "not flagged".

Annotation only. Never blocks recording, never changes the main
ledger, threshold, score, or shadows A-E/G/H. No score points and
no hard gate from this metric. Educational tool, not advice.
"""
import json
import math
import sqlite3
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
START_DATE = date(2026, 12, 28)
SYMBOLS = ("SPY", "QQQ", "IWM")
EXPIRY_WINDOW_DAYS = 7
RISK_FREE_RATE = 0.04
WALL_FLAG_ATR = 1.0
SNAPSHOT_WINDOW = (time(9, 0), time(10, 30))
MAX_SNAPSHOT_ATTEMPTS = 4
RETRY_AFTER_MINUTES = 20

SNAPSHOT_SCHEMA = """
CREATE TABLE IF NOT EXISTS gex_snapshots (
  session_date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  status TEXT NOT NULL,            -- ok | error
  attempts INTEGER NOT NULL DEFAULT 0,
  last_attempt_at TEXT,
  computed_at TEXT,
  spot REAL, net_gex REAL,
  call_wall REAL, put_wall REAL, gamma_flip REAL,
  detail TEXT,
  PRIMARY KEY (session_date, symbol)
);
"""


def _npdf(x):
    return math.exp(-x * x / 2.0) / math.sqrt(2.0 * math.pi)


def bs_gamma(spot, strike, years, iv, rate=RISK_FREE_RATE):
    """Black-Scholes gamma per share; 0 for degenerate inputs."""
    if spot <= 0 or strike <= 0 or years <= 0 or iv <= 0:
        return 0.0
    d1 = (math.log(spot / strike)
          + (rate + 0.5 * iv * iv) * years) / (iv * math.sqrt(years))
    return _npdf(d1) / (spot * iv * math.sqrt(years))


def _years_to_expiry(session_date, expiry_date):
    """T from session open 09:30 ET to expiry-day 16:00 ET."""
    start = datetime.combine(session_date, time(9, 30), tzinfo=ET)
    end = datetime.combine(expiry_date, time(16, 0), tzinfo=ET)
    return max((end - start).total_seconds(), 3600.0) / (365.25 * 86400)


def _net_gex_at(spot, contracts):
    """Net $ GEX per 1% at a hypothetical spot (same OI/IV/T)."""
    total = 0.0
    for sign, strike, years, iv, oi in contracts:
        total += (sign * bs_gamma(spot, strike, years, iv)
                  * oi * 100.0 * spot * spot * 0.01)
    return total


def _gamma_flip(spot, contracts):
    """Zero-crossing of net GEX in [0.9S, 1.1S] closest to spot."""
    lo, hi, steps = 0.90 * spot, 1.10 * spot, 200
    prev_x, prev_y = lo, _net_gex_at(lo, contracts)
    crossings = []
    for i in range(1, steps + 1):
        x = lo + (hi - lo) * i / steps
        y = _net_gex_at(x, contracts)
        if prev_y == 0.0:
            crossings.append(prev_x)
        elif (prev_y < 0) != (y < 0):
            # Linear interpolation inside the bracket.
            crossings.append(prev_x + (x - prev_x) * abs(prev_y)
                             / (abs(prev_y) + abs(y)))
        prev_x, prev_y = x, y
    if not crossings:
        return None
    return min(crossings, key=lambda c: abs(c - spot))


def compute_snapshot(symbol, session_date, client):
    """Compute one symbol's frozen GEX snapshot for a session.

    `client` is iv_history.YahooOptions (or a test double with the
    same chain(symbol, expiry_ts=None) interface). Raises on any
    missing input; callers record the failure, never fabricate.
    """
    first = client.chain(symbol)
    quote = first.get("quote") or {}
    spot = quote.get("regularMarketPreviousClose") \
        or quote.get("regularMarketPrice")
    if not spot:
        raise ValueError(f"{symbol}: no spot in Yahoo quote")
    spot = float(spot)
    expiries = []
    for ts in first.get("expirationDates") or []:
        exp = datetime.fromtimestamp(ts, timezone.utc).date()
        if session_date <= exp <= session_date + timedelta(
                days=EXPIRY_WINDOW_DAYS):
            expiries.append((exp, ts))
    if not expiries:
        raise ValueError(f"{symbol}: no expiries in 0-{EXPIRY_WINDOW_DAYS}d window")
    contracts = []          # (sign, strike, years, iv, oi)
    call_by_strike, put_by_strike = {}, {}
    n_contracts = n_used = 0
    for exp, ts in expiries:
        chain = (client.chain(symbol, ts).get("options") or [{}])[0]
        years = _years_to_expiry(session_date, exp)
        for side, sign in (("calls", 1), ("puts", -1)):
            for c in chain.get(side) or []:
                n_contracts += 1
                strike, oi, iv = (c.get("strike"),
                                  c.get("openInterest") or 0,
                                  c.get("impliedVolatility") or 0)
                if not strike or oi <= 0 or not (0.01 < iv < 3.0):
                    continue
                strike, oi, iv = float(strike), float(oi), float(iv)
                contracts.append((sign, strike, years, iv, oi))
                gex = (bs_gamma(spot, strike, years, iv)
                       * oi * 100.0 * spot * spot * 0.01)
                book = call_by_strike if sign > 0 else put_by_strike
                book[strike] = book.get(strike, 0.0) + gex
                n_used += 1
    if not contracts or not call_by_strike or not put_by_strike:
        raise ValueError(f"{symbol}: no usable OI/IV contracts")
    net = _net_gex_at(spot, contracts)
    return {
        "symbol": symbol,
        "session_date": session_date.isoformat(),
        "spot": spot,
        "spot_source": "prior_close" if quote.get(
            "regularMarketPreviousClose") else "quote_price",
        "net_gex": net,
        "net_gex_bn_per_1pct": round(net / 1e9, 4),
        "call_wall": max(call_by_strike, key=call_by_strike.get),
        "put_wall": max(put_by_strike, key=put_by_strike.get),
        "gamma_flip": _gamma_flip(spot, contracts),
        "expiries": [exp.isoformat() for exp, _ in expiries],
        "contracts_seen": n_contracts,
        "contracts_used": n_used,
        "definition": ("expiries 0-7d, calls+/puts-, BS gamma r=0.04, "
                       "T from 09:30 ET session open, OI prior close, "
                       "spot prior close"),
    }


def ensure_snapshot_table(conn):
    conn.executescript(SNAPSHOT_SCHEMA)


def get_snapshot(conn, symbol, session_date):
    """Stored ok snapshot dict for (symbol, session), else None."""
    ensure_snapshot_table(conn)
    row = conn.execute(
        "SELECT detail FROM gex_snapshots WHERE session_date=? "
        "AND symbol=? AND status='ok'",
        (session_date.isoformat(), symbol)).fetchone()
    if row is None:
        return None
    detail = row[0] if not isinstance(row, sqlite3.Row) else row["detail"]
    return json.loads(detail) if detail else None


def ensure_snapshots(conn, session_date, symbols=SYMBOLS, client=None,
                     now_et=None):
    """Take today's frozen snapshots if inside the morning window.

    Returns {symbol: snapshot-or-None}. Outside 09:00-10:30 ET, on a
    non-session day handled by the caller, or after the attempt cap,
    missing symbols stay missing (unknown), never late-fetched.
    Failures are recorded with their error; retries inside the
    window are spaced by RETRY_AFTER_MINUTES.
    """
    ensure_snapshot_table(conn)
    now_et = now_et or datetime.now(ET)
    out = {}
    wanted = [s for s in symbols if s in SYMBOLS]
    for symbol in wanted:
        snap = get_snapshot(conn, symbol, session_date)
        if snap is not None:
            out[symbol] = snap
            continue
        out[symbol] = None
        if session_date < START_DATE or session_date != now_et.date():
            continue
        if not (SNAPSHOT_WINDOW[0] <= now_et.time() <= SNAPSHOT_WINDOW[1]):
            continue
        row = conn.execute(
            "SELECT attempts, last_attempt_at FROM gex_snapshots "
            "WHERE session_date=? AND symbol=?",
            (session_date.isoformat(), symbol)).fetchone()
        attempts = row[0] if row else 0
        if attempts >= MAX_SNAPSHOT_ATTEMPTS:
            continue
        if row and row[1]:
            last = datetime.fromisoformat(row[1])
            if now_et.astimezone(timezone.utc) - last < timedelta(
                    minutes=RETRY_AFTER_MINUTES):
                continue
        attempts += 1
        attempt_iso = now_et.astimezone(timezone.utc).isoformat()
        try:
            if client is None:
                from iv_history import YahooOptions
                client = YahooOptions()
            snap = compute_snapshot(symbol, session_date, client)
        except Exception as exc:  # record, never fabricate
            conn.execute(
                """INSERT INTO gex_snapshots
                   (session_date,symbol,status,attempts,last_attempt_at,detail)
                   VALUES (?,?, 'error', ?, ?, ?)
                   ON CONFLICT(session_date,symbol) DO UPDATE SET
                     status='error', attempts=excluded.attempts,
                     last_attempt_at=excluded.last_attempt_at,
                     detail=excluded.detail""",
                (session_date.isoformat(), symbol, attempts, attempt_iso,
                 json.dumps({"error": f"{type(exc).__name__}: {exc}"})))
            conn.commit()
            from provenance import record_manifest_safe
            record_manifest_safe(
                conn, "yahoo_options_delayed", status="error",
                vintage=session_date.isoformat(),
                retrieved_at=attempt_iso,
                payload={"symbol": symbol,
                         "error": f"{type(exc).__name__}: {exc}"},
                payload_kind="stored_summary",
                detail={"use": "shadow F GEX snapshot",
                        "symbol": symbol, "attempts": attempts})
            continue
        snap["computed_at"] = attempt_iso
        conn.execute(
            """INSERT INTO gex_snapshots
               (session_date,symbol,status,attempts,last_attempt_at,
                computed_at,spot,net_gex,call_wall,put_wall,gamma_flip,detail)
               VALUES (?,?, 'ok', ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(session_date,symbol) DO UPDATE SET
                 status='ok', attempts=excluded.attempts,
                 last_attempt_at=excluded.last_attempt_at,
                 computed_at=excluded.computed_at, spot=excluded.spot,
                 net_gex=excluded.net_gex, call_wall=excluded.call_wall,
                 put_wall=excluded.put_wall, gamma_flip=excluded.gamma_flip,
                 detail=excluded.detail""",
            (session_date.isoformat(), symbol, attempts, attempt_iso,
             attempt_iso, snap["spot"], snap["net_gex"], snap["call_wall"],
             snap["put_wall"], snap["gamma_flip"], json.dumps(snap)))
        conn.commit()
        from provenance import record_manifest_safe
        record_manifest_safe(
            conn, "yahoo_options_delayed", status="ok",
            vintage=session_date.isoformat(),
            retrieved_at=attempt_iso, payload=snap,
            payload_kind="stored_summary",
            detail={"use": "shadow F GEX snapshot",
                    "symbol": symbol, "attempts": attempts,
                    "contracts_used": snap.get("contracts_used")})
        out[symbol] = snap
    return out


def gex_annotation(symbol, direction, signal_ts, entry, atr, snapshot):
    """Shadow F annotation for one signal; qualifies=True means flagged.

    Unknown (qualifies None) for non-index symbols, pre-start dates,
    a missing snapshot, or a missing ATR — never a silent negative.
    """
    base = {"shadow": "F_gex_wall", "symbol": symbol,
            "session_date": signal_ts.date().isoformat()}
    if symbol not in SYMBOLS:
        return {**base, "qualifies": None,
                "reason": "symbol not in shadow F index set"}
    if signal_ts.date() < START_DATE:
        return {**base, "qualifies": None,
                "reason": f"before shadow F start {START_DATE.isoformat()}"}
    if snapshot is None:
        return {**base, "qualifies": None,
                "reason": "no GEX snapshot for session"}
    if not atr or atr <= 0:
        return {**base, "qualifies": None, "reason": "missing ATR",
                "net_gex_bn_per_1pct": snapshot["net_gex_bn_per_1pct"]}
    call_dist = (snapshot["call_wall"] - entry) / atr
    put_dist = (entry - snapshot["put_wall"]) / atr
    wall_dist = call_dist if direction == "CALL" else put_dist
    flip = snapshot.get("gamma_flip")
    flagged = snapshot["net_gex"] > 0 and 0.0 <= wall_dist <= WALL_FLAG_ATR
    return {
        **base,
        "qualifies": bool(flagged),
        "reason": ("positive gamma, wall within 1 ATR ahead"
                   if flagged else "not flagged"),
        "net_gex_bn_per_1pct": snapshot["net_gex_bn_per_1pct"],
        "gamma_regime": "positive" if snapshot["net_gex"] > 0 else "negative",
        "snapshot_spot": snapshot["spot"],
        "call_wall": snapshot["call_wall"],
        "put_wall": snapshot["put_wall"],
        "gamma_flip": flip,
        "entry_vs_flip": (None if flip is None else
                          "above" if entry >= flip else "below"),
        "call_wall_dist_atr": round(call_dist, 3),
        "put_wall_dist_atr": round(put_dist, 3),
        "wall_dist_atr": round(wall_dist, 3),
        "snapshot_computed_at": snapshot.get("computed_at"),
    }
