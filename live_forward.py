#!/usr/bin/env python3
"""
live_forward.py — free-data live scanner + forward-test ledger.

Data: Yahoo Finance public chart endpoint (5m bars, ~1 month warm-up).
No API key. Unofficial endpoint: treat as best-effort, may be delayed or
rate-limited; failures are logged and never fabricate bars.

Ledger: SQLite (forward_ledger.db next to this file).
  - mode='forward'  : signals whose bar closed AFTER the ledger's
                      forward_start timestamp. This is the honest
                      forward test — nothing is backfilled into it.
  - mode='backfill' : historical signals recorded only to verify the
                      plumbing. Excluded from forward stats.
Outcomes are resolved bar-by-bar as new data arrives: TP1 / SL
(conservative same-bar: SL wins) / EOD (flat at session close).
Every signal is kept, win or lose. Educational tool, not financial advice.
"""
import argparse
import fcntl
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scanner import Bar, Config, scan, valid_bar  # noqa: E402
from premium import earnings_within_window, premium_gate  # noqa: E402
from iv_history import iv_rank_asof  # noqa: E402
from break_retest import break_retest_annotation  # noqa: E402
from retrace_fvg import retrace_fvg_annotation  # noqa: E402
from pulse_participation import (START_DATE as SHADOW_J_START,  # noqa: E402
                                 pulse_participation_annotation)
from cluster_exposure import (CLUSTER_OF as SHADOW_H_CLUSTER_OF,
                              MEMBERS_OF as SHADOW_H_MEMBERS,
                              START_DATE as SHADOW_H_START,
                              cluster_exposure_annotation)  # noqa: E402
from mboum_iv import mboum_iv_rank_asof  # noqa: E402
from gex_shadow import (START_DATE as SHADOW_F_START,  # noqa: E402
                        SYMBOLS as SHADOW_F_SYMBOLS,
                        ensure_snapshots as ensure_gex_snapshots,
                        get_snapshot as get_gex_snapshot,
                        gex_annotation)
from data_quality import assess_bars, error_record, summarise  # noqa: E402
import premium_r as premium_r_mod  # noqa: E402
import treasury_rate  # noqa: E402
from provenance import record_manifest_safe  # noqa: E402

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(HERE, "forward_ledger.db")
DEFAULT_SYMBOLS = ["SPY", "QQQ", "IWM", "AAPL", "MSFT", "NVDA", "AMZN",
                   "GOOGL", "META", "TSLA", "AMD", "MU"]
BAR_MINUTES = 5
DAILY_EXPIRY = {"SPY", "QQQ", "IWM"}  # listed options expire every weekday
# NYSE full-day closures 2026-2027. When a Friday weekly expiry lands
# on one, weeklies expire the prior business day (e.g. Fri 2026-12-25
# -> Thu 2026-12-24; Fri 2027-01-01 -> Thu 2026-12-31).
MARKET_HOLIDAYS = {
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16),
    date(2026, 4, 3), date(2026, 5, 25), date(2026, 6, 19),
    date(2026, 7, 3), date(2026, 9, 7), date(2026, 11, 26),
    date(2026, 12, 25),
    date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15),
    date(2027, 3, 26), date(2027, 5, 31), date(2027, 6, 18),
    date(2027, 7, 5), date(2027, 9, 6), date(2027, 11, 25),
    date(2027, 12, 24),
}
# NYSE early closes (13:00 ET): day after Thanksgiving, and
# Christmas Eve 2026. New Year's Eve 2026 is a full session.
EARLY_CLOSE_DATES = {date(2026, 11, 27), date(2026, 12, 24),
                     date(2027, 11, 26)}


def session_close_minutes(d):
    """Regular-session close, minutes after midnight ET."""
    return 13 * 60 if d in EARLY_CLOSE_DATES else 16 * 60
# Verified upcoming earnings for universe single names (shadow premium
# gate D, 2026-12-16). Update as prints are confirmed; past dates are
# inert because earnings_within_window only matches signal..expiry.
# Daily ATM IV recording from Yahoo started 2026-12-17 (iv_history.py,
# ~30 DTE tenor). IV rank stays unknown until 20+ prior sessions exist
# per ticker; until then the gate blocks only on earnings-in-window
# and must not be described as IV-filtered.
EARNINGS_DATES = {
    "MU": date(2026, 12, 17),  # after US close, Thu 17 Dec 2026
}


def premium_gate_for(symbol, signal_date, expiry_date_str, dte):
    """Shadow annotation only: never blocks recording a signal.

    The main forward ledger and shadow A/B/C stay untouched so the
    out-of-sample test is not contaminated; gate D is measured
    alongside, exactly like A/B/C.
    """
    earnings = EARNINGS_DATES.get(symbol)
    expiry = date.fromisoformat(expiry_date_str)
    within = earnings_within_window(signal_date, expiry, earnings)
    rank, sessions = iv_rank_asof(symbol, signal_date)
    source, snap_date = ("yahoo_atm_30dte", None) if rank is not None \
        else (None, None)
    if rank is None:
        # Interim: Mboum 1Y weighted-IV rank from the latest snapshot
        # strictly before the signal date (from 2026-12-22 snapshot,
        # so it can only affect signals from 2026-12-23; past shadow
        # D rows are never reclassified). Yahoo rank takes precedence
        # once 20+ prior sessions exist.
        rank, snap_date = mboum_iv_rank_asof(symbol, signal_date)
        if rank is not None:
            source = "mboum_weighted_1y"
    allowed, reason = premium_gate(rank, dte, earnings_within=within)
    return {"allowed": allowed, "reason": reason,
            "earnings_date": earnings.isoformat() if within else None,
            "iv_rank": rank, "iv_sessions": sessions,
            "iv_rank_source": source, "mboum_snapshot_date": snap_date}


def expiry_for(symbol, signal_date):
    """Suggested contract expiry + DTE (calendar days) for an intraday signal.

    SPY/QQQ/IWM: same-day 0DTE. Single names: nearest Friday weekly,
    pulled back to the prior business day when that Friday is a market
    holiday. Note the watchlist single names also list Mon/Wed expiries
    since Jan 2026; Friday is kept as the suggested contract so an
    intraday signal is not pointed at a 0-1 DTE contract by default.
    """
    if symbol in DAILY_EXPIRY:
        expiry = signal_date
    else:
        days_to_friday = (4 - signal_date.weekday()) % 7
        expiry = signal_date + timedelta(days=days_to_friday)
        while expiry in MARKET_HOLIDAYS or expiry.weekday() >= 5:
            expiry -= timedelta(days=1)
    return expiry.isoformat(), (expiry - signal_date).days


# --------------------------------------------------------------------------- #
# Free data fetch (Yahoo Finance chart endpoint)
# --------------------------------------------------------------------------- #

def _fetch_yahoo_bars(symbol, interval="5m", range_="1mo", timeout=20,
                      include_prepost=False):
    """Completed bars in ET, oldest first; after-hours prints excluded."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?interval={interval}&range={range_}"
           f"&includePrePost={'true' if include_prepost else 'false'}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    result = (data.get("chart", {}).get("result") or [None])[0]
    if not result or not result.get("timestamp"):
        raise ValueError(f"{symbol}: empty Yahoo response")
    q = result["indicators"]["quote"][0]
    now_utc = datetime.now(timezone.utc)
    bars = []
    for i, ts in enumerate(result["timestamp"]):
        o, h, l, c = q["open"][i], q["high"][i], q["low"][i], q["close"][i]
        v = q["volume"][i] or 0
        if None in (o, h, l, c):
            continue
        if not valid_bar(float(o), float(h), float(l), float(c)):
            continue  # bad print guard
        start_utc = datetime.fromtimestamp(ts, timezone.utc)
        # Only completed bars: bar [start, start+5m) must be fully in the past.
        if start_utc + timedelta(minutes=BAR_MINUTES) > now_utc:
            continue
        ts_et = start_utc.astimezone(ET)
        if ts_et.hour * 60 + ts_et.minute >= 16 * 60:
            continue  # 16:00 closing print is not a tradeable 5m bar
        bars.append(Bar(ts=ts_et, open=float(o),
                        high=float(h), low=float(l), close=float(c),
                        volume=float(v)))
    bars.sort(key=lambda b: b.ts)
    return bars


def _is_regular(b):
    # Cap at the session close so early-close days (13:00 ET) never
    # feed after-hours prints into the scanner or outcome resolution.
    return 9 * 60 + 30 <= b.ts.hour * 60 + b.ts.minute \
        < session_close_minutes(b.ts.date())


def fetch_yahoo(symbol, interval="5m", range_="1mo", timeout=20):
    """Regular-session completed bars only (scanner input)."""
    return [b for b in _fetch_yahoo_bars(symbol, interval, range_, timeout)
            if _is_regular(b)]


def fetch_yahoo_with_premarket(symbol, interval="5m", range_="1mo",
                               timeout=20):
    """(regular, premarket) completed bars from ONE Yahoo call.

    Premarket bars feed shadow E levels only; they never enter the
    scanner, whose session logic assumes a 09:30 start.
    """
    bars = _fetch_yahoo_bars(symbol, interval, range_, timeout,
                             include_prepost=True)
    regular = [b for b in bars if _is_regular(b)]
    premarket = [b for b in bars
                 if 4 * 60 <= b.ts.hour * 60 + b.ts.minute < 9 * 60 + 30]
    return regular, premarket


def market_open(now_et=None):
    now_et = now_et or datetime.now(ET)
    if now_et.weekday() >= 5 or now_et.date() in MARKET_HOLIDAYS:
        return False
    mins = now_et.hour * 60 + now_et.minute
    close = session_close_minutes(now_et.date())
    return 9 * 60 + 30 <= mins <= close + 10  # small tail to resolve EOD


# --------------------------------------------------------------------------- #
# Ledger
# --------------------------------------------------------------------------- #

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS signals (
  id INTEGER PRIMARY KEY,
  mode TEXT NOT NULL,               -- forward | backfill
  symbol TEXT NOT NULL,
  signal_ts TEXT NOT NULL,          -- bar start, ET ISO
  direction TEXT NOT NULL,          -- CALL | PUT
  score REAL NOT NULL,
  entry REAL NOT NULL, stop REAL NOT NULL,
  tp1 REAL NOT NULL, tp2 REAL NOT NULL, tp3 REAL NOT NULL,
  atr REAL, last_sweep TEXT, liq_bsl INTEGER, liq_ssl INTEGER,
  components TEXT,
  status TEXT NOT NULL DEFAULT 'open',   -- open | TP1 | SL | EOD
  outcome_ts TEXT, r_multiple REAL, max_tp INTEGER DEFAULT 0,
  mfe_r REAL, mae_r REAL, bars_held INTEGER,
  recorded_at TEXT NOT NULL,
  expiry_date TEXT, dte INTEGER,
  UNIQUE(mode, symbol, signal_ts, direction)
);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, run_at TEXT NOT NULL, symbol TEXT,
  bars INTEGER, last_bar_ts TEXT, new_signals INTEGER, error TEXT
);
CREATE TABLE IF NOT EXISTS data_quality (
  id INTEGER PRIMARY KEY,
  run_at TEXT NOT NULL,             -- UTC ISO of the scan pass
  symbol TEXT NOT NULL,
  session_date TEXT, status TEXT NOT NULL,  -- ok|lagging|degraded|error
  expected_bars INTEGER, received_bars INTEGER, missing_bars INTEGER,
  lag_bars INTEGER, last_bar_ts TEXT, detail TEXT  -- JSON record
);
CREATE TABLE IF NOT EXISTS state_snapshot (
  symbol TEXT PRIMARY KEY,
  bar_ts TEXT NOT NULL,          -- latest bar the scanner saw, ET ISO
  evaluated_ts TEXT,             -- latest bar actually scored, ET ISO
  gate TEXT,                     -- opening_range|throttle|chop when gated
  updated_at TEXT NOT NULL,      -- UTC ISO
  payload TEXT NOT NULL          -- JSON dashboard state for the symbol
);
"""


def connect(db_path=DEFAULT_DB):
    conn = sqlite3.connect(db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    # WAL + busy timeout: the 5m hook, daily summary and manual runs
    # may overlap; readers must not block the writer or vice versa.
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.executescript(SCHEMA)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_signals_mode_ts "
                 "ON signals(mode, signal_ts)")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(signals)")}
    for col, typ in (("expiry_date", "TEXT"), ("dte", "INTEGER"),
                     ("shadow_e", "INTEGER"), ("shadow_e_detail", "TEXT"),
                     ("shadow_f", "INTEGER"), ("shadow_f_detail", "TEXT"),
                     ("shadow_g", "INTEGER"), ("shadow_g_detail", "TEXT"),
                     ("shadow_h", "INTEGER"), ("shadow_h_detail", "TEXT"),
                     ("shadow_j", "INTEGER"), ("shadow_j_detail", "TEXT"),
                     ("premium_r", "REAL"), ("premium_detail", "TEXT"),
                     # Tier-1 parallel estimates (from 2026-12-30
                     # snapshots only; earlier rows stay NULL).
                     ("premium_r_freedom24_adj", "REAL"),
                     ("premium_r_markup_adj", "REAL"),
                     ("premium_r_iv_minus5", "REAL"),
                     ("premium_r_iv_plus5", "REAL"),
                     # Solved-IV parallel (from SOLVED_IV_START_DATE
                     # snapshots only; never pooled with premium_r).
                     ("premium_r_solved_iv", "REAL")):
        if col not in cols:
            conn.execute(f"ALTER TABLE signals ADD COLUMN {col} {typ}")
    # Backfill expiry/DTE for rows recorded before this column existed.
    for row in conn.execute(
            "SELECT id, symbol, signal_ts FROM signals WHERE expiry_date IS NULL"):
        exp, dte = expiry_for(row["symbol"],
                              datetime.fromisoformat(row["signal_ts"]).date())
        conn.execute("UPDATE signals SET expiry_date=?, dte=? WHERE id=?",
                     (exp, dte, row["id"]))
    conn.commit()
    row = conn.execute("SELECT value FROM meta WHERE key='forward_start_utc'").fetchone()
    if row is None:
        start = datetime.now(timezone.utc).isoformat()
        conn.execute("INSERT INTO meta VALUES ('forward_start_utc', ?)", (start,))
        conn.commit()
    return conn


def forward_start(conn):
    row = conn.execute("SELECT value FROM meta WHERE key='forward_start_utc'").fetchone()
    return datetime.fromisoformat(row["value"])


def _is_session_day(d):
    return d.weekday() < 5 and d not in MARKET_HOLIDAYS


def record_data_quality(conn, record, run_at_utc=None):
    """Persist one symbol's per-pass quality record (annotation only)."""
    conn.execute(
        "INSERT INTO data_quality (run_at,symbol,session_date,status,"
        "expected_bars,received_bars,missing_bars,lag_bars,last_bar_ts,"
        "detail) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (run_at_utc or datetime.now(timezone.utc).isoformat(),
         record["symbol"], record.get("session_date"), record["status"],
         record.get("expected_bars"), record.get("received_bars"),
         record.get("missing_bars"), record.get("lag_bars"),
         record.get("last_bar_ts"), json.dumps(record)))
    conn.commit()
    return record


def latest_data_quality(conn):
    """Most recent quality record per symbol, as a pass summary."""
    records = []
    for row in conn.execute(
            "SELECT detail FROM data_quality WHERE id IN "
            "(SELECT MAX(id) FROM data_quality GROUP BY symbol)"):
        records.append(json.loads(row["detail"]))
    return summarise(records) if records else None


# Premium-adjusted R recording starts with the 2026-12-28 session
# (wired on the 2026-12-25 holiday); earlier signals keep NULL =
# not recorded, never reclassified. A snapshot is only an entry
# quote if fetched promptly after the signal bar closes; a
# late-discovered signal's entry quote is not recoverable and
# records unknown instead of a contaminated later quote.
PREMIUM_R_START = premium_r_mod.START_DATE
PREMIUM_SNAPSHOT_MAX_LAG_MINUTES = 20


def attach_premium_snapshots(conn, new_signals, client=None, cache=None,
                             now_et=None, rate_fetcher=None):
    """Snapshot the suggested contract for new forward signals.

    Annotation only: a failed/unknown snapshot never blocks or
    alters the signal. Returns the (mutated) new_signals list with
    a 'premium' dict on each forward signal from the start date.
    """
    now_et = now_et or datetime.now(ET)
    eligible = [n for n in new_signals
                if n.get("mode") == "forward"
                and n["signal_ts"][:10] >= PREMIUM_R_START.isoformat()]
    if not eligible:
        return new_signals
    cache = cache if cache is not None else {}
    rate_fetcher = rate_fetcher or treasury_rate.fetch_rate
    rate_by_session, attempted = {}, []
    client_error = None
    if client is None:
        try:
            from iv_history import YahooOptions
            client = YahooOptions()
        except Exception as exc:  # every snapshot unknown, with reason
            client_error = f"{type(exc).__name__}: {exc}"
    for sig in eligible:
        signal_ts = datetime.fromisoformat(sig["signal_ts"])
        lag_minutes = (now_et - (signal_ts
                                 + timedelta(minutes=BAR_MINUTES))
                       ).total_seconds() / 60.0
        if lag_minutes > PREMIUM_SNAPSHOT_MAX_LAG_MINUTES:
            snap = {"status": "unknown",
                    "source": "yahoo_options_delayed",
                    "symbol": sig["symbol"],
                    "direction": sig["direction"],
                    "expiry_date": sig["expiry_date"],
                    "reason": f"discovered {lag_minutes:.0f} min after "
                              f"bar close; entry quote not recoverable"}
        elif client_error:
            snap = {"status": "unknown",
                    "source": "yahoo_options_delayed",
                    "symbol": sig["symbol"],
                    "direction": sig["direction"],
                    "expiry_date": sig["expiry_date"],
                    "reason": f"options client unavailable: {client_error}"}
        else:
            # Prior-close Treasury rate for the BS exit valuation
            # (Desk2Quant step 1, 2026-12-26): one fetch per signal
            # session per pass; fetch_rate never raises and falls
            # back to a labelled constant, never silent r=0.
            session = signal_ts.date()
            if session not in rate_by_session:
                rate_by_session[session] = rate_fetcher(session)
            snap = premium_r_mod.fetch_snapshot(
                client, sig["symbol"], sig["direction"], sig["entry"],
                sig["expiry_date"], signal_ts, cache=cache,
                rate_info=rate_by_session[session],
                trade_plan={"stop": sig.get("stop"),
                            "tp1": sig.get("tp1"),
                            "atr": sig.get("atr")})
            attempted.append(snap)
        sig["premium"] = snap
        conn.execute("UPDATE signals SET premium_detail=? WHERE id=?",
                     (json.dumps(snap), sig["id"]))
    conn.commit()
    # Provenance manifest (Desk2Quant step 2): one row per source
    # per batch. Annotation only; a manifest failure is attached
    # to the snapshots' batch record, never fatal to the scan.
    for session, rate_info in rate_by_session.items():
        record_manifest_safe(
            conn, "treasury_par_yield", status=rate_info["status"],
            vintage=rate_info.get("vintage_date"),
            retrieved_at=rate_info.get("retrieved_at_utc"),
            payload_kind="raw_xml",
            payload_sha256_override=rate_info.get("payload_sha256"),
            detail={"signal_session": session.isoformat(),
                    "rate": rate_info["rate"],
                    "tenor": rate_info.get("tenor"),
                    "reason": rate_info.get("reason")})
    if attempted:
        record_manifest_safe(
            conn, "yahoo_options_delayed",
            status="ok" if any(s["status"] == "ok" for s in attempted)
                   else "error",
            vintage=attempted[0].get("expiry_date"),
            payload=attempted, payload_kind="stored_summary",
            detail={"snapshots": len(attempted),
                    "snapshot_ok": sum(1 for s in attempted
                                       if s["status"] == "ok"),
                    "symbols": sorted({s["symbol"]
                                       for s in attempted})})
    return new_signals


def premium_stats(conn):
    """Premium-adjusted R scope: forward signals from the start date.

    Parallel accounting only. Unknown = snapshot attempted but no
    usable quote (or discovered late); not_recorded = before the
    start date. Neither is counted as 0.
    """
    rows = conn.execute(
        "SELECT * FROM signals WHERE mode='forward' "
        "AND substr(signal_ts,1,10) >= ?",
        (PREMIUM_R_START.isoformat(),)).fetchall()
    recorded, unknown, closed_prs, spreads = 0, 0, [], []
    rate_fallbacks = 0
    tier1_ok = parity_degraded = parity_unknown = 0
    closed_f24, closed_markup, closed_iv_m5, closed_iv_p5 = [], [], [], []
    solved_ok, closed_solved = 0, []
    row_keys = set(rows[0].keys()) if rows else set()
    for row in rows:
        detail = json.loads(row["premium_detail"]) \
            if row["premium_detail"] else None
        if detail and detail.get("status") == "ok":
            recorded += 1
            if detail.get("rate_status") == "fallback":
                rate_fallbacks += 1
            if detail.get("spread_pct_of_mid") is not None:
                spreads.append(detail["spread_pct_of_mid"])
            if detail.get("definition_version") == \
                    premium_r_mod.DEFINITION_VERSION:
                tier1_ok += 1
                if detail.get("parity_status") == "degraded":
                    parity_degraded += 1
                elif detail.get("parity_status") != "ok":
                    parity_unknown += 1
            if row["premium_r"] is not None:
                closed_prs.append(row["premium_r"])
            for col, acc in (("premium_r_freedom24_adj", closed_f24),
                             ("premium_r_markup_adj", closed_markup),
                             ("premium_r_iv_minus5", closed_iv_m5),
                             ("premium_r_iv_plus5", closed_iv_p5)):
                if col in row_keys and row[col] is not None:
                    acc.append(row[col])
        else:
            unknown += 1
        if detail and detail.get("solved_iv_trading_status") == "ok":
            solved_ok += 1
            if "premium_r_solved_iv" in row_keys \
                    and row["premium_r_solved_iv"] is not None:
                closed_solved.append(row["premium_r_solved_iv"])

    def _exp(values):
        return round(sum(values) / len(values), 4) if values else None
    return {
        "from": PREMIUM_R_START.isoformat(),
        "signals": len(rows), "snapshot_ok": recorded,
        "unknown": unknown, "closed_with_premium_r": len(closed_prs),
        "expectancy_premium_r": round(
            sum(closed_prs) / len(closed_prs), 4) if closed_prs else None,
        "total_premium_r": round(sum(closed_prs), 3) if closed_prs else 0.0,
        "avg_spread_pct_of_mid": round(
            sum(spreads) / len(spreads), 4) if spreads else None,
        "rate_fallbacks": rate_fallbacks,
        # Tier-1 (from 2026-12-30 snapshots): Greeks/required-move
        # recording, parity quality counts, labelled parallel
        # estimates. Headline above is unchanged for continuity.
        "tier1_from": premium_r_mod.TIER1_START_DATE.isoformat(),
        "tier1_definition": premium_r_mod.DEFINITION_VERSION,
        "tier1_snapshot_ok": tier1_ok,
        "parity_degraded": parity_degraded,
        "parity_unknown": parity_unknown,
        "main_broker": premium_r_mod.MAIN_BROKER,
        "closed_with_freedom24_adj": len(closed_f24),
        "expectancy_premium_r_freedom24_adj": _exp(closed_f24),
        "closed_with_markup_adj": len(closed_markup),
        "expectancy_premium_r_markup_adj": _exp(closed_markup),
        "expectancy_premium_r_iv_minus5": _exp(closed_iv_m5),
        "expectancy_premium_r_iv_plus5": _exp(closed_iv_p5),
        # Solved IV (own definition and start date): a parallel
        # annotation on the trading clock, never pooled with the
        # headline premium R above.
        "solved_iv_from": premium_r_mod.SOLVED_IV_START_DATE.isoformat(),
        "solved_iv_definition": premium_r_mod.SOLVED_IV_DEFINITION,
        "solved_iv_snapshot_ok": solved_ok,
        "closed_with_premium_r_solved_iv": len(closed_solved),
        "expectancy_premium_r_solved_iv": _exp(closed_solved),
        "model": "buy at ask; BS exit at entry IV, r=prior-close "
                 "1Mo Treasury par yield, minus half entry spread; "
                 "headline excl. broker commissions/markup/FX/IV "
                 "change (Freedom24 Smart USD 0.65/contract "
                 "commission-adjusted, XTB-markup comparison and "
                 "IV-shock parallels from 2026-12-30); risk unit "
                 "= premium paid (plus entry commission in the "
                 "Freedom24 parallel)",
    }


def _shadow_h_annotation(conn, symbol, direction, signal_ts,
                         data_complete=True):
    """Shadow H annotation from same-session forward ledger rows."""
    rows = conn.execute(
        "SELECT symbol,direction,signal_ts,status,outcome_ts FROM signals "
        "WHERE mode='forward' AND substr(signal_ts,1,10)=?",
        (signal_ts.date().isoformat(),)).fetchall()
    return cluster_exposure_annotation(symbol, direction, signal_ts, rows,
                                       data_complete=data_complete)


def refresh_shadow_h(conn, touched_dates, complete_symbols):
    """Recompute shadow H for touched sessions from the full ledger.

    Signals are recorded symbol-by-symbol, and a prior signal can
    arrive late; refreshing after a whole scan pass makes the
    annotation depend on actual concurrent exposure, not on symbol
    processing or discovery order. Only sessions on/after the H
    start are touched, and only the annotation columns change.
    complete_symbols are symbols whose fetch/scan succeeded in the
    pass, so their historical signals for the session are present.
    Returns {signal_id: annotation} for refreshed rows.
    """
    out = {}
    for day in sorted({d for d in touched_dates if d >= SHADOW_H_START}):
        rows = conn.execute(
            "SELECT * FROM signals WHERE mode='forward' "
            "AND substr(signal_ts,1,10)=? ORDER BY signal_ts,id",
            (day.isoformat(),)).fetchall()
        for row in rows:
            ann = cluster_exposure_annotation(
                row["symbol"], row["direction"],
                datetime.fromisoformat(row["signal_ts"]), rows,
                data_complete=all(
                    m in complete_symbols
                    for m in SHADOW_H_MEMBERS.get(
                        SHADOW_H_CLUSTER_OF.get(row["symbol"]), ())))
            shadow_h = (None if ann["qualifies"] is None
                        else int(ann["qualifies"]))
            conn.execute(
                "UPDATE signals SET shadow_h=?, shadow_h_detail=? "
                "WHERE id=?",
                (shadow_h, json.dumps(ann), row["id"]))
            out[row["id"]] = ann
    conn.commit()
    return out


def _safe_gate(symbol, signal_date, expiry_date, dte):
    try:
        return premium_gate_for(symbol, signal_date, expiry_date, dte)
    except Exception as exc:
        return {"allowed": None, "unknown": True,
                "reason": f"gate error: {type(exc).__name__}: {exc}",
                "earnings_date": None, "iv_rank": None,
                "iv_sessions": None, "iv_rank_source": None,
                "mboum_snapshot_date": None}


def _safe_annotation(fn):
    """Annotation-only semantics: a failure is unknown with reason,
    never an aborted pass that loses the alert/premium snapshot."""
    try:
        return fn()
    except Exception as exc:
        return {"qualifies": None,
                "reason": f"annotation error: {type(exc).__name__}: {exc}"}


def record_signals(conn, symbol, signals, mode, fwd_start,
                   regular_bars=None, premarket_bars=None):
    """Insert signals; forward mode only accepts bars closing after start."""
    new = []
    now_iso = datetime.now(timezone.utc).isoformat()
    for sig in signals:
        # No new day-trade entries in the last 30 min of the session
        # (after 15:30 ET normally, after 12:30 ET on early closes).
        if sig.ts.hour * 60 + sig.ts.minute > \
                session_close_minutes(sig.ts.date()) - 30:
            continue
        bar_close_utc = (sig.ts + timedelta(minutes=BAR_MINUTES)).astimezone(timezone.utc)
        if mode == "forward" and bar_close_utc <= fwd_start:
            continue
        expiry_date, dte = expiry_for(symbol, sig.ts.date())
        # Shadow E (four-level break & retest, from 2026-12-22):
        # annotation only, stored at recording time because Yahoo
        # premarket history rolls off. NULL = unknown/not evaluated,
        # never silently counted as a non-qualifying signal.
        ann = None
        if mode == "forward" and sig.ts.date() >= date(2026, 12, 22) \
                and regular_bars is not None and premarket_bars is not None:
            ann = _safe_annotation(lambda: break_retest_annotation(
                sig.direction, sig.ts, sig.atr,
                regular_bars, premarket_bars))
        shadow_e = (None if ann is None or ann["qualifies"] is None
                    else int(ann["qualifies"]))
        # Shadow F (pre-open GEX wall flag, SPY/QQQ/IWM only, from
        # 2026-12-28): annotation only, from the session's frozen
        # snapshot (taken on the first scan pass, OI prior close).
        # NULL = unknown (no snapshot / non-index / pre-start),
        # never a silent not-flagged. Earlier signals are never
        # reclassified: the snapshot lookup is by signal date and
        # snapshots only exist from the start date.
        ann_f = None
        if mode == "forward" and symbol in SHADOW_F_SYMBOLS \
                and sig.ts.date() >= SHADOW_F_START:
            ann_f = _safe_annotation(lambda: gex_annotation(
                symbol, sig.direction, sig.ts, sig.entry, sig.atr,
                get_gex_snapshot(conn, symbol, sig.ts.date())))
        shadow_f = (None if ann_f is None or ann_f["qualifies"] is None
                    else int(ann_f["qualifies"]))
        # Shadow G (retrace-depth + FVG location, from 2026-12-28):
        # annotation only, stored at recording time. NULL = unknown.
        ann_g = None
        if mode == "forward" and sig.ts.date() >= date(2026, 12, 28) \
                and regular_bars is not None:
            ann_g = _safe_annotation(lambda: retrace_fvg_annotation(
                sig.direction, sig.ts, regular_bars))
        shadow_g = (None if ann_g is None or ann_g["qualifies"] is None
                    else int(ann_g["qualifies"]))
        # Shadow H (cluster exposure, from 2026-12-28): annotation
        # only. Computed from the ledger at recording time, then
        # refreshed after the full scan pass in run_once so symbol
        # processing order and late-arriving priors cannot skew it.
        # NULL = unknown/not evaluated, never a silent non-flag.
        ann_h = None
        if mode == "forward" and sig.ts.date() >= SHADOW_H_START:
            ann_h = _safe_annotation(lambda: _shadow_h_annotation(
                conn, symbol, sig.direction, sig.ts))
        shadow_h = (None if ann_h is None or ann_h["qualifies"] is None
                    else int(ann_h["qualifies"]))
        # Shadow J (Pulse participation, from 2026-12-28): annotation
        # only, stored at recording time because Yahoo 5m volume
        # history rolls off. Flag = trailing-15m time-of-day RVOL
        # >=1.5 and 10-bar directional close-location share >=0.55
        # (fixed definition in pulse_participation.py). NULL =
        # unknown (insufficient/zero-volume baseline), never a
        # silent not-qualifying. Earlier signals not reclassified.
        ann_j = None
        if mode == "forward" and sig.ts.date() >= SHADOW_J_START \
                and regular_bars is not None:
            ann_j = _safe_annotation(lambda: pulse_participation_annotation(
                sig.direction, sig.ts, sig.atr, regular_bars))
        shadow_j = (None if ann_j is None or ann_j["qualifies"] is None
                    else int(ann_j["qualifies"]))
        cur = conn.execute(
            """INSERT OR IGNORE INTO signals
               (mode,symbol,signal_ts,direction,score,entry,stop,tp1,tp2,tp3,
                atr,last_sweep,liq_bsl,liq_ssl,components,recorded_at,
                expiry_date,dte,shadow_e,shadow_e_detail,shadow_f,shadow_f_detail,
                shadow_g,shadow_g_detail,shadow_h,shadow_h_detail,
                shadow_j,shadow_j_detail)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (mode, symbol, sig.ts.isoformat(), sig.direction, sig.score,
             sig.entry, sig.stop, sig.tp1, sig.tp2, sig.tp3, sig.atr,
             sig.last_sweep, sig.liq_bsl, sig.liq_ssl,
             json.dumps(sig.components), now_iso, expiry_date, dte,
             shadow_e, json.dumps(ann) if ann is not None else None,
             shadow_f, json.dumps(ann_f) if ann_f is not None else None,
             shadow_g, json.dumps(ann_g) if ann_g is not None else None,
             shadow_h, json.dumps(ann_h) if ann_h is not None else None,
             shadow_j, json.dumps(ann_j) if ann_j is not None else None))
        if cur.rowcount:
            new.append({"id": cur.lastrowid,
                        "symbol": symbol, "direction": sig.direction,
                        "score": round(sig.score, 2), "entry": sig.entry,
                        "stop": sig.stop, "tp1": sig.tp1, "tp2": sig.tp2,
                        "tp3": sig.tp3, "atr": sig.atr,
                        "signal_ts": sig.ts.isoformat(),
                        "expiry_date": expiry_date, "dte": dte,
                        "premium_gate": _safe_gate(
                            symbol, sig.ts.date(), expiry_date, dte),
                        "shadow_e_break_retest": ann,
                        "shadow_f_gex_wall": ann_f,
                        "shadow_g_retrace_fvg": ann_g,
                        "shadow_h_cluster_exposure": ann_h,
                        "shadow_j_pulse_participation": ann_j,
                        "mode": mode})
    conn.commit()
    return new


def resolve_open(conn, symbol, bars):
    """Resolve open signals for symbol against bars after the signal bar."""
    closed = []
    rows = conn.execute(
        "SELECT * FROM signals WHERE symbol=? AND status='open'", (symbol,)).fetchall()
    for row in rows:
        sig_ts = datetime.fromisoformat(row["signal_ts"])
        s = 1 if row["direction"] == "CALL" else -1
        risk = abs(row["entry"] - row["stop"]) or 1e-9
        future = [b for b in bars if b.ts > sig_ts]
        status, outcome_ts, r_mult, max_tp = None, None, None, 0
        mfe, mae, held = 0.0, 0.0, 0
        for b in future:
            if b.ts.date() != sig_ts.date():
                break  # EOD handled below
            held += 1
            fav_extreme = b.high if s > 0 else b.low
            adv_extreme = b.low if s > 0 else b.high
            fav = (fav_extreme - row["entry"]) * s / risk
            adv = (row["entry"] - adv_extreme) * s / risk
            mfe, mae = max(mfe, fav), max(mae, adv)
            hit_sl = b.low <= row["stop"] if s > 0 else b.high >= row["stop"]
            hit_tp1 = b.high >= row["tp1"] if s > 0 else b.low <= row["tp1"]
            if hit_sl:  # conservative: SL wins same-bar ties
                gap_r = s * (b.open - row["entry"]) / risk
                status, outcome_ts = "SL", b.ts
                r_mult = min(-1.0, gap_r)  # gap fill at open, never at stop
                break
            if hit_tp1:
                max_tp = 1
                if (b.high >= row["tp2"]) if s > 0 else (b.low <= row["tp2"]):
                    max_tp = 2
                if (b.high >= row["tp3"]) if s > 0 else (b.low <= row["tp3"]):
                    max_tp = 3
                status, outcome_ts = "TP1", b.ts
                r_mult = abs(row["tp1"] - row["entry"]) / risk
                break
        if status is None:
            session_bars = [b for b in future if b.ts.date() == sig_ts.date()]
            later = [b for b in bars if b.ts.date() > sig_ts.date()]
            now_et = datetime.now(ET)
            session_over = bool(later) or (
                now_et.date() > sig_ts.date() or
                (now_et.date() == sig_ts.date() and
                 now_et.hour * 60 + now_et.minute >=
                 session_close_minutes(sig_ts.date())))
            if session_over and session_bars:
                last = session_bars[-1]
                status, outcome_ts = "EOD", last.ts
                r_mult = s * (last.close - row["entry"]) / risk
                held = len(session_bars)
        if status:
            # Premium-adjusted R (parallel accounting, from the
            # 2026-12-28 session): estimated from the entry snapshot;
            # NULL when the snapshot was unknown/not recorded.
            detail = json.loads(row["premium_detail"]) \
                if row["premium_detail"] else None
            prem_r = premium_r_mod.premium_r(
                detail, row["direction"], row["entry"], row["stop"],
                r_mult, outcome_ts + timedelta(minutes=BAR_MINUTES))
            # Tier-1 parallel estimates (Freedom24 commission,
            # XTB-markup comparison, IV-shock scenarios);
            # all-None for pre-Tier-1 snapshots.
            scenarios = premium_r_mod.premium_r_scenarios(
                detail, row["direction"], row["entry"], row["stop"],
                r_mult, outcome_ts + timedelta(minutes=BAR_MINUTES))
            # Solved-IV parallel (own column, never pooled with
            # premium_r); None for snapshots without a solved IV.
            prem_r_solved = premium_r_mod.premium_r_solved_iv(
                detail, row["direction"], row["entry"], row["stop"],
                r_mult, outcome_ts + timedelta(minutes=BAR_MINUTES))
            conn.execute(
                """UPDATE signals SET status=?, outcome_ts=?, r_multiple=?,
                   max_tp=?, mfe_r=?, mae_r=?, bars_held=?, premium_r=?,
                   premium_r_freedom24_adj=?,
                   premium_r_markup_adj=?, premium_r_iv_minus5=?,
                   premium_r_iv_plus5=?, premium_r_solved_iv=?
                   WHERE id=?""",
                (status, outcome_ts.isoformat(), round(r_mult, 4), max_tp,
                 round(mfe, 4), round(mae, 4), held, prem_r,
                 scenarios["premium_r_freedom24_adj"],
                 scenarios["premium_r_markup_adj"],
                 scenarios["premium_r_iv_minus5"],
                 scenarios["premium_r_iv_plus5"], prem_r_solved,
                 row["id"]))
            closed.append({"id": row["id"],
                           "symbol": symbol, "direction": row["direction"],
                           "status": status, "r_multiple": round(r_mult, 3),
                           "premium_r": prem_r,
                           "score": row["score"], "mode": row["mode"],
                           "expiry_date": row["expiry_date"], "dte": row["dte"],
                           "signal_ts": row["signal_ts"]})
    conn.commit()
    return closed


SHADOW_FILTERS = {
    "A_score_gte_10": lambda r: r["score"] >= 10,
    "B_1100_1300_ET": lambda r: 11 <= int(r["signal_ts"][11:13]) < 13,
    "C_MSFT_IWM_SPY": lambda r: r["symbol"] in ("MSFT", "IWM", "SPY"),
}


def shadow_stats(conn):
    """Forward-only shadow filters from the 2026-12-15 audit.

    Computed from the same forward rows; the main ledger/threshold is
    unchanged. A shadow filter earns promotion only if it survives
    out-of-sample, not because it looked good in the audit.
    """
    rows = conn.execute(
        "SELECT * FROM signals WHERE mode='forward'").fetchall()
    out = {}
    for name, keep in SHADOW_FILTERS.items():
        sel = [r for r in rows if keep(r)]
        closed = [r for r in sel if r["status"] in ("TP1", "SL", "EOD")]
        rs = [r["r_multiple"] for r in closed]
        out[name] = {
            "signals": len(sel), "closed": len(closed),
            "open": len(sel) - len(closed),
            "tp1_winrate": round(
                sum(1 for r in closed if r["status"] == "TP1") / len(closed), 4)
            if closed else None,
            "expectancy_r": round(sum(rs) / len(rs), 4) if rs else None,
            "total_r": round(sum(rs), 3) if rs else 0.0,
        }
    # D: premium gate (2026-12-16 lessons), out-of-sample from that
    # date only. Earnings-in-window is the only live block until
    # 20+ prior IV sessions per ticker exist (recording from
    # 2026-12-17); iv_rank_asof uses prior sessions only, so D is
    # never reclassified with future IV data.
    d_rows = [r for r in rows if r["signal_ts"][:10] >= "2026-12-17"]
    d_sel = [r for r in d_rows if premium_gate_for(
        r["symbol"], date.fromisoformat(r["signal_ts"][:10]),
        r["expiry_date"], r["dte"])["allowed"]]
    d_closed = [r for r in d_sel if r["status"] in ("TP1", "SL", "EOD")]
    d_rs = [r["r_multiple"] for r in d_closed]
    out["D_premium_gate_from_2026-12-17"] = {
        "signals": len(d_sel), "closed": len(d_closed),
        "open": len(d_sel) - len(d_closed),
        "blocked": len(d_rows) - len(d_sel),
        "tp1_winrate": round(
            sum(1 for r in d_closed if r["status"] == "TP1") / len(d_closed), 4)
        if d_closed else None,
        "expectancy_r": round(sum(d_rs) / len(d_rs), 4) if d_rs else None,
        "total_r": round(sum(d_rs), 3) if d_rs else 0.0,
        "iv_rank": "per-signal; Yahoo ATM rank once 20+ prior sessions, else Mboum 1Y weighted rank from prior-day snapshot (from 2026-12-23 signals)",
    }
    # E: four-level break & retest (PMH/PDH long, PML/PDL short),
    # out-of-sample from 2026-12-22. Annotation was stored at
    # recording time; NULL means unknown and is reported, not
    # counted as non-qualifying.
    e_rows = [r for r in rows if r["signal_ts"][:10] >= "2026-12-22"]
    e_sel = [r for r in e_rows if r["shadow_e"] == 1]
    e_closed = [r for r in e_sel if r["status"] in ("TP1", "SL", "EOD")]
    e_rs = [r["r_multiple"] for r in e_closed]
    out["E_break_retest_from_2026-12-22"] = {
        "signals": len(e_sel), "closed": len(e_closed),
        "open": len(e_sel) - len(e_closed),
        "evaluated": sum(1 for r in e_rows if r["shadow_e"] is not None),
        "not_qualifying": sum(1 for r in e_rows if r["shadow_e"] == 0),
        "unknown": sum(1 for r in e_rows if r["shadow_e"] is None),
        "tp1_winrate": round(
            sum(1 for r in e_closed if r["status"] == "TP1") / len(e_closed), 4)
        if e_closed else None,
        "expectancy_r": round(sum(e_rs) / len(e_rs), 4) if e_rs else None,
        "total_r": round(sum(e_rs), 3) if e_rs else 0.0,
    }
    # F: pre-open GEX wall flag (SPY/QQQ/IWM only), out-of-sample
    # from 2026-12-28. Flagged = positive net GEX (fixed definition
    # in gex_shadow.py: expiries 0-7d, calls+/puts-, OI prior close,
    # snapshot frozen on the first scan pass) with the wall in the
    # signal direction within 1 ATR ahead of entry. Annotation
    # stored at recording time; NULL = unknown (no snapshot that
    # session), reported, never counted as not flagged. Hypothesis:
    # flagged index signals have worse expectancy than other
    # evaluated index signals; judge after >=30 sessions with a
    # snapshot AND >=50 flagged, grouped by day. Not-flagged
    # figures sit beside flagged because the hypothesis is
    # comparative. Only index rows are in scope.
    f_rows = [r for r in rows if r["signal_ts"][:10] >= "2026-12-28"
              and r["symbol"] in SHADOW_F_SYMBOLS]
    f_sel = [r for r in f_rows if r["shadow_f"] == 1]
    f_closed = [r for r in f_sel if r["status"] in ("TP1", "SL", "EOD")]
    f_rs = [r["r_multiple"] for r in f_closed]
    f_not = [r for r in f_rows if r["shadow_f"] == 0]
    f_not_closed = [r for r in f_not
                    if r["status"] in ("TP1", "SL", "EOD")]
    f_not_rs = [r["r_multiple"] for r in f_not_closed]
    out["F_gex_wall_from_2026-12-28"] = {
        "signals": len(f_sel), "closed": len(f_closed),
        "open": len(f_sel) - len(f_closed),
        "evaluated": sum(1 for r in f_rows if r["shadow_f"] is not None),
        "not_flagged": len(f_not),
        "unknown": sum(1 for r in f_rows if r["shadow_f"] is None),
        "sessions": len({r["signal_ts"][:10] for r in f_rows
                         if r["shadow_f"] is not None}),
        "flagged_sessions": len({r["signal_ts"][:10] for r in f_sel}),
        "tp1_winrate": round(
            sum(1 for r in f_closed if r["status"] == "TP1") / len(f_closed), 4)
        if f_closed else None,
        "expectancy_r": round(sum(f_rs) / len(f_rs), 4) if f_rs else None,
        "total_r": round(sum(f_rs), 3) if f_rs else 0.0,
        "not_flagged_closed": len(f_not_closed),
        "not_flagged_expectancy_r": round(
            sum(f_not_rs) / len(f_not_rs), 4) if f_not_rs else None,
        "not_flagged_total_r": round(sum(f_not_rs), 3) if f_not_rs else 0.0,
    }
    # G: retrace-depth (50.0-78.6%) + unmitigated FVG location,
    # out-of-sample from 2026-12-28 (first session after wiring on
    # the 2026-12-25 holiday). Annotation stored at recording time;
    # NULL = unknown, reported, never counted as non-qualifying.
    # Hypothesis: qualifying signals outperform other Sniper signals;
    # judge after ~50 qualifying, grouped by day/cluster.
    g_rows = [r for r in rows if r["signal_ts"][:10] >= "2026-12-28"]
    g_sel = [r for r in g_rows if r["shadow_g"] == 1]
    g_closed = [r for r in g_sel if r["status"] in ("TP1", "SL", "EOD")]
    g_rs = [r["r_multiple"] for r in g_closed]
    out["G_retrace_fvg_from_2026-12-28"] = {
        "signals": len(g_sel), "closed": len(g_closed),
        "open": len(g_sel) - len(g_closed),
        "evaluated": sum(1 for r in g_rows if r["shadow_g"] is not None),
        "not_qualifying": sum(1 for r in g_rows if r["shadow_g"] == 0),
        "unknown": sum(1 for r in g_rows if r["shadow_g"] is None),
        "tp1_winrate": round(
            sum(1 for r in g_closed if r["status"] == "TP1") / len(g_closed), 4)
        if g_closed else None,
        "expectancy_r": round(sum(g_rs) / len(g_rs), 4) if g_rs else None,
        "total_r": round(sum(g_rs), 3) if g_rs else 0.0,
    }
    # H: cluster exposure (at least third concurrent same-cluster
    # same-direction signal), out-of-sample from 2026-12-28.
    # Annotation stored at recording time and refreshed after each
    # scan pass; NULL = unknown, reported, never counted as
    # not flagged. Hypothesis: flagged signals have worse
    # expectancy and/or larger worst-day contribution than other
    # Sniper signals; judge after ~30 sessions and ~50 flagged,
    # grouped by day. Non-flagged figures are reported alongside
    # because the hypothesis is explicitly comparative.
    h_rows = [r for r in rows if r["signal_ts"][:10] >= "2026-12-28"]
    h_sel = [r for r in h_rows if r["shadow_h"] == 1]
    h_closed = [r for r in h_sel if r["status"] in ("TP1", "SL", "EOD")]
    h_rs = [r["r_multiple"] for r in h_closed]
    h_not = [r for r in h_rows if r["shadow_h"] == 0]
    h_not_closed = [r for r in h_not
                    if r["status"] in ("TP1", "SL", "EOD")]
    h_not_rs = [r["r_multiple"] for r in h_not_closed]
    out["H_cluster_exposure_from_2026-12-28"] = {
        "signals": len(h_sel), "closed": len(h_closed),
        "open": len(h_sel) - len(h_closed),
        "evaluated": sum(1 for r in h_rows if r["shadow_h"] is not None),
        "not_flagged": len(h_not),
        "unknown": sum(1 for r in h_rows if r["shadow_h"] is None),
        "sessions": len({r["signal_ts"][:10] for r in h_rows}),
        "flagged_sessions": len({r["signal_ts"][:10] for r in h_sel}),
        "tp1_winrate": round(
            sum(1 for r in h_closed if r["status"] == "TP1") / len(h_closed), 4)
        if h_closed else None,
        "expectancy_r": round(sum(h_rs) / len(h_rs), 4) if h_rs else None,
        "total_r": round(sum(h_rs), 3) if h_rs else 0.0,
        "not_flagged_closed": len(h_not_closed),
        "not_flagged_expectancy_r": round(
            sum(h_not_rs) / len(h_not_rs), 4) if h_not_rs else None,
        "not_flagged_total_r": round(sum(h_not_rs), 3) if h_not_rs else 0.0,
    }
    # J: Pulse participation (trailing-15m time-of-day RVOL >=1.5
    # and 10-bar directional close-location share >=0.55), out-of-
    # sample from 2026-12-28. Annotation stored at recording time;
    # NULL = unknown, reported, never counted as not qualifying.
    # Hypothesis: participation-confirmed signals have higher
    # expectancy than other evaluated signals; judge after >=30
    # sessions AND >=50 qualifying, grouped by day/cluster.
    # Not-qualifying figures sit beside qualifying because the
    # hypothesis is comparative. Shadow I stays reserved for the
    # correlation-regime candidate.
    j_rows = [r for r in rows if r["signal_ts"][:10] >= "2026-12-28"]
    j_sel = [r for r in j_rows if r["shadow_j"] == 1]
    j_closed = [r for r in j_sel if r["status"] in ("TP1", "SL", "EOD")]
    j_rs = [r["r_multiple"] for r in j_closed]
    j_not = [r for r in j_rows if r["shadow_j"] == 0]
    j_not_closed = [r for r in j_not
                    if r["status"] in ("TP1", "SL", "EOD")]
    j_not_rs = [r["r_multiple"] for r in j_not_closed]
    out["J_pulse_participation_from_2026-12-28"] = {
        "signals": len(j_sel), "closed": len(j_closed),
        "open": len(j_sel) - len(j_closed),
        "evaluated": sum(1 for r in j_rows if r["shadow_j"] is not None),
        "not_qualifying": len(j_not),
        "unknown": sum(1 for r in j_rows if r["shadow_j"] is None),
        "sessions": len({r["signal_ts"][:10] for r in j_rows}),
        "qualifying_sessions": len({r["signal_ts"][:10] for r in j_sel}),
        "tp1_winrate": round(
            sum(1 for r in j_closed if r["status"] == "TP1") / len(j_closed), 4)
        if j_closed else None,
        "expectancy_r": round(sum(j_rs) / len(j_rs), 4) if j_rs else None,
        "total_r": round(sum(j_rs), 3) if j_rs else 0.0,
        "not_qualifying_closed": len(j_not_closed),
        "not_qualifying_expectancy_r": round(
            sum(j_not_rs) / len(j_not_rs), 4) if j_not_rs else None,
        "not_qualifying_total_r": round(sum(j_not_rs), 3) if j_not_rs else 0.0,
    }
    return out


def stats(conn, mode):
    rows = conn.execute(
        "SELECT * FROM signals WHERE mode=?", (mode,)).fetchall()
    closed = [r for r in rows if r["status"] in ("TP1", "SL", "EOD")]
    wins = [r for r in closed if r["status"] == "TP1"]
    rs = [r["r_multiple"] for r in closed]
    gross_w = sum(r for r in rs if r > 0)
    gross_l = -sum(r for r in rs if r < 0)
    return {
        "mode": mode, "signals": len(rows), "open": len(rows) - len(closed),
        "closed": len(closed), "tp1": len(wins),
        "sl": sum(1 for r in closed if r["status"] == "SL"),
        "eod": sum(1 for r in closed if r["status"] == "EOD"),
        "winrate_tp1": round(len(wins) / len(closed), 4) if closed else None,
        "expectancy_r": round(sum(rs) / len(rs), 4) if rs else None,
        "profit_factor": round(gross_w / gross_l, 3) if gross_l else None,
        "total_r": round(sum(rs), 3) if rs else 0.0,
        "avg_score": round(sum(r["score"] for r in rows) / len(rows), 2) if rows else None,
    }


# --------------------------------------------------------------------------- #
# Dashboard state snapshot (Sniper Signal Desk)
# --------------------------------------------------------------------------- #

STATE_JSON = os.path.join(HERE, "sniper_state.json")


def write_state_snapshot(conn, symbol, state_entries, bars):
    """Upsert the symbol's latest dashboard state.

    The payload is the last *evaluated* scanner state (both-side
    scores, components, levels, hypothetical plan). If the newest bar
    was gated (opening range / throttle / chop), the gate and its bar
    time ride along and the evaluated state is labelled with its own
    timestamp — the dashboard shows "last evaluated, currently
    gated", never a score the engine did not compute. Annotation
    only: writing state never touches signals or shadows.
    """
    if not state_entries or not bars:
        return None
    # Yahoo can print bars after an early close; the dashboard state
    # is a regular-session state, so cap entries and the last bar at
    # the session close (13:00 ET early closes, else 16:00 ET).
    def _in_session(ts_iso):
        ts = datetime.fromisoformat(ts_iso)
        return ts.hour * 60 + ts.minute < session_close_minutes(ts.date())
    state_entries = [e for e in state_entries if _in_session(e["ts"])]
    session_bars = [b for b in bars
                    if b.ts.hour * 60 + b.ts.minute
                    < session_close_minutes(b.ts.date())]
    if not state_entries or not session_bars:
        return None
    bars = session_bars
    last = state_entries[-1]
    evaluated = next((e for e in reversed(state_entries) if e["evaluated"]),
                     None)
    payload = dict(evaluated) if evaluated else {}
    payload.update({
        "symbol": symbol,
        "last_bar_ts": bars[-1].ts.isoformat(),
        "last_price": bars[-1].close,
        "evaluated_ts": evaluated["ts"] if evaluated else None,
        "gate": None if last["evaluated"] else last.get("gate"),
        "gate_ts": None if last["evaluated"] else last["ts"],
        "throttle_until": last.get("throttle_until"),
    })
    open_row = conn.execute(
        "SELECT id,direction,score,signal_ts,entry,stop,tp1,tp2,tp3,"
        "expiry_date,dte FROM signals WHERE mode='forward' AND symbol=? "
        "AND status='open' ORDER BY signal_ts DESC LIMIT 1",
        (symbol,)).fetchone()
    payload["open_signal"] = dict(open_row) if open_row else None
    latest_row = conn.execute(
        "SELECT id,direction,score,signal_ts,status,r_multiple,premium_r,"
        "entry,stop,tp1,tp2,tp3,expiry_date,dte,shadow_e,shadow_f,"
        "shadow_g,shadow_h,shadow_j "
        "FROM signals WHERE mode='forward' AND symbol=? "
        "ORDER BY signal_ts DESC LIMIT 1", (symbol,)).fetchone()
    payload["latest_signal"] = dict(latest_row) if latest_row else None
    quality_row = conn.execute(
        "SELECT detail FROM data_quality WHERE symbol=? "
        "ORDER BY id DESC LIMIT 1", (symbol,)).fetchone()
    payload["data_quality"] = json.loads(quality_row["detail"]) \
        if quality_row else None
    conn.execute(
        "INSERT INTO state_snapshot VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(symbol) DO UPDATE SET bar_ts=excluded.bar_ts,"
        "evaluated_ts=excluded.evaluated_ts,gate=excluded.gate,"
        "updated_at=excluded.updated_at,payload=excluded.payload",
        (symbol, payload["last_bar_ts"], payload["evaluated_ts"],
         payload["gate"], datetime.now(timezone.utc).isoformat(),
         json.dumps(payload)))
    conn.commit()
    return payload


def export_state_json(conn, path=STATE_JSON):
    """Write the dashboard's single data file from snapshot + ledger.

    This is the Signal Desk's only data contract: the Space renders
    this file's contents and never recomputes scores, so the visual
    layer cannot drift from the tested scanner logic.
    """
    symbols = {}
    for row in conn.execute("SELECT payload FROM state_snapshot"):
        payload = json.loads(row["payload"])
        symbols[payload["symbol"]] = payload
    recent = []
    for row in conn.execute(
            "SELECT * FROM signals WHERE mode='forward' "
            "ORDER BY signal_ts DESC LIMIT 30"):
        item = dict(row)
        item["components"] = json.loads(item["components"] or "{}")
        for key in ("shadow_e_detail", "shadow_f_detail",
                    "shadow_g_detail", "shadow_h_detail",
                    "shadow_j_detail",
                    "premium_detail"):
            item[key] = json.loads(item[key]) if item.get(key) else None
        recent.append(item)
    latest_day = recent[0]["signal_ts"][:10] if recent else None
    day_rows = [r for r in recent
                if r["signal_ts"][:10] == latest_day] if latest_day else []
    # Day totals must cover the whole session, not just the recent 30.
    if latest_day:
        day_rows = [dict(r) for r in conn.execute(
            "SELECT status,r_multiple FROM signals WHERE mode='forward' "
            "AND substr(signal_ts,1,10)=?", (latest_day,))]
    data = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "market_open": market_open(),
        "forward_start_utc": forward_start(conn).isoformat(),
        "symbols": symbols,
        "recent_signals": recent,
        "latest_session": {
            "date": latest_day,
            "signals": len(day_rows),
            "open": sum(1 for r in day_rows if r["status"] == "open"),
            "closed_r": round(sum(r["r_multiple"] or 0 for r in day_rows
                                  if r["status"] != "open"), 3),
        },
        "forward_stats": stats(conn, "forward"),
        "shadow_stats": shadow_stats(conn),
        "backfill_stats": stats(conn, "backfill"),
        "data_quality": latest_data_quality(conn),
        "premium_stats": premium_stats(conn),
        "notes": [
            "Score is confluence out of 13, not a probability.",
            "R is underlying-price R before options premium, spread "
            "and slippage. Premium R (from 2026-12-28) is a parallel "
            "estimate: buy at ask, BS exit at entry IV with "
            "r=prior-close 1Mo Treasury yield, minus half the entry "
            "spread; headline excl. broker commissions/markup/FX/"
            "IV change, labelled Freedom24-commission, XTB-markup "
            "comparison and IV-shock parallels from 2026-12-30. "
            "Main execution venue from 2026-12-29: Freedom24 "
            "Smart, USD account.",
            "Data quality degraded means the pass may be incomplete "
            "(stale/missing Yahoo bars); signals are never suppressed "
            "by it, but a late signal may still surface.",
            "Backfill, forward, cumulative-filtered and true "
            "out-of-sample shadow figures are separate scopes.",
            "A gated symbol shows its last evaluated state with the "
            "gate named; unknown shadow state is not 'no'.",
        ],
    }
    tmp_path = f"{path}.tmp"
    with open(tmp_path, "w") as fh:
        json.dump(data, fh, indent=1)
    os.replace(tmp_path, path)  # atomic: readers never see torn JSON
    return data


# --------------------------------------------------------------------------- #
# One scan pass
# --------------------------------------------------------------------------- #

def run_once(symbols, db_path=DEFAULT_DB, min_score=9.0, backfill_days=0,
             polite_delay=0.4):
    """One scan pass, serialised across hook/summary/manual runs.

    A blocking flock on a sidecar file: an overlapping pass waits,
    then runs idempotently (UNIQUE + INSERT OR IGNORE), instead of
    racing the ledger, premium snapshots and H refresh.
    """
    lock_path = f"{db_path}.lock"
    with open(lock_path, "w") as lock_fh:
        fcntl.flock(lock_fh, fcntl.LOCK_EX)
        return _run_once_locked(symbols, db_path, min_score,
                                backfill_days, polite_delay)


def _run_once_locked(symbols, db_path=DEFAULT_DB, min_score=9.0,
                     backfill_days=0, polite_delay=0.4):
    conn = connect(db_path)
    fwd_start = forward_start(conn)
    cfg = Config(min_score=min_score)
    all_new, all_closed, errors, last_bars = [], [], {}, {}
    quality_records, premium_cache = [], {}
    run_at_utc = datetime.now(timezone.utc).isoformat()
    # Shadow F: freeze today's GEX snapshots on the first scan pass
    # of the session (09:00-10:30 ET window enforced in gex_shadow;
    # OI is prior close). A snapshot failure never breaks the scan:
    # that symbol's signals annotate unknown for the day.
    gex_snapshots = {}
    today_et = datetime.now(ET).date()
    if today_et >= SHADOW_F_START and today_et.weekday() < 5 \
            and today_et not in MARKET_HOLIDAYS:
        try:
            gex_snapshots = ensure_gex_snapshots(
                conn, today_et,
                [s for s in symbols if s in SHADOW_F_SYMBOLS])
        except Exception as exc:  # log in result, never fabricate
            errors["shadow_f_snapshot"] = f"{type(exc).__name__}: {exc}"
    for symbol in symbols:
        new_forward = []
        try:
            bars, premarket_bars = fetch_yahoo_with_premarket(symbol)
            # Data-quality record for this pass (annotation only):
            # coverage/freshness of the latest session, stored even
            # when the fetch is too thin to scan.
            quality_records.append(record_data_quality(
                conn,
                assess_bars(symbol, bars, datetime.now(ET),
                            session_close_minutes, _is_session_day),
                run_at_utc))
            if len(bars) < 80:
                raise ValueError(f"only {len(bars)} bars")
            last_bars[symbol] = bars[-1].ts.isoformat()
            state_entries = []
            signals = scan(bars, cfg, state_out=state_entries)
            if backfill_days:
                cutoff = bars[-1].ts - timedelta(days=backfill_days)
                recent = [s for s in signals if s.ts >= cutoff]
                all_new += record_signals(conn, symbol, recent, "backfill", fwd_start,
                                      bars, premarket_bars)
            new_forward = record_signals(
                conn, symbol, signals, "forward", fwd_start,
                bars, premarket_bars)
            # Premium snapshot before resolution, so a signal that
            # closes in this same pass still gets its parallel
            # premium R (late discoveries record unknown instead).
            attach_premium_snapshots(conn, new_forward,
                                     cache=premium_cache)
            all_new += new_forward
            all_closed += resolve_open(conn, symbol, bars)
            write_state_snapshot(conn, symbol, state_entries, bars)
            conn.execute(
                "INSERT INTO runs VALUES (NULL,?,?,?,?,?,NULL)",
                (datetime.now(timezone.utc).isoformat(), symbol, len(bars),
                 last_bars[symbol], len(new_forward)))
        except Exception as exc:  # log, never fabricate
            errors[symbol] = f"{type(exc).__name__}: {exc}"
            if symbol not in {r["symbol"] for r in quality_records}:
                quality_records.append(record_data_quality(
                    conn,
                    error_record(symbol, errors[symbol],
                                 datetime.now(ET)),
                    run_at_utc))
            conn.execute(
                "INSERT INTO runs VALUES (NULL,?,?,NULL,NULL,0,?)",
                (datetime.now(timezone.utc).isoformat(), symbol, errors[symbol]))
        conn.commit()
        if polite_delay:
            time.sleep(polite_delay)
    # Shadow H refresh: after every symbol has been recorded and
    # resolved, recompute H for today's session and any session a
    # newly recorded (possibly late-arriving) signal touched.
    touched = {datetime.fromisoformat(n["signal_ts"]).date()
               for n in all_new}
    touched.add(datetime.now(ET).date())
    try:
        refreshed_h = refresh_shadow_h(
            conn, touched, {s for s in symbols if s not in errors})
    except Exception as exc:  # annotation refresh never breaks a pass
        refreshed_h = {}
        errors["shadow_h_refresh"] = f"{type(exc).__name__}: {exc}"
    for n in all_new:
        if n.get("id") in refreshed_h:
            n["shadow_h_cluster_exposure"] = refreshed_h[n["id"]]
    # Provenance manifest (Desk2Quant step 2): one row per scan
    # pass for the Yahoo bars source, hashing the stored
    # data-quality summary (raw bars are not retained).
    quality_summary = summarise(quality_records)
    _, manifest_error = record_manifest_safe(
        conn, "yahoo_5m", status=quality_summary["status"],
        vintage=max((r.get("session_date") or ""
                     for r in quality_records), default=None) or None,
        retrieved_at=run_at_utc, payload=quality_records,
        payload_kind="stored_summary",
        detail={"symbols": len(quality_records),
                "degraded_symbols": quality_summary["degraded_symbols"],
                "lagging_symbols": quality_summary["lagging_symbols"],
                "errors": sorted(errors)})
    if manifest_error:
        errors["provenance_manifest"] = manifest_error
    # Signal Desk data file: refreshed every pass, even when the
    # market is closed, so the dashboard's as-of time stays honest.
    try:
        export_state_json(conn)
    except Exception as exc:  # never break the scan for the dashboard
        errors["state_export"] = f"{type(exc).__name__}: {exc}"
    result = {
        "run_at_utc": datetime.now(timezone.utc).isoformat(),
        "forward_start_utc": fwd_start.isoformat(),
        "market_open": market_open(),
        "new_signals": all_new,
        "closed": all_closed,
        "errors": errors,
        "last_bars": last_bars,
        "shadow_f_snapshots": {
            sym: (None if snap is None else {
                "net_gex_bn_per_1pct": snap["net_gex_bn_per_1pct"],
                "call_wall": snap["call_wall"],
                "put_wall": snap["put_wall"],
                "gamma_flip": snap["gamma_flip"],
                "computed_at": snap.get("computed_at")})
            for sym, snap in gex_snapshots.items()},
        "forward_stats": stats(conn, "forward"),
        "shadow_stats": shadow_stats(conn),
        "backfill_stats": stats(conn, "backfill"),
        "data_quality": quality_summary,
        "premium_stats": premium_stats(conn),
    }
    conn.close()
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="Free-data scanner + forward ledger")
    ap.add_argument("--symbols", default=",".join(DEFAULT_SYMBOLS))
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--min-score", type=float, default=9.0)
    ap.add_argument("--backfill-days", type=int, default=0,
                    help="also record last N days as mode=backfill (plumbing check)")
    ap.add_argument("--check-only", action="store_true",
                    help="fetch one symbol, print freshness, write nothing")
    ap.add_argument("--stats-only", action="store_true")
    args = ap.parse_args(argv)
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]

    if args.check_only:
        bars = fetch_yahoo(symbols[0])
        print(json.dumps({"symbol": symbols[0], "bars": len(bars),
                          "last_bar_et": bars[-1].ts.isoformat(),
                          "last_close": bars[-1].close,
                          "market_open": market_open()}))
        return 0
    if args.stats_only:
        conn = connect(args.db)
        print(json.dumps({"forward_start_utc": forward_start(conn).isoformat(),
                          "forward": stats(conn, "forward"),
                          "shadow": shadow_stats(conn),
                          "backfill": stats(conn, "backfill"),
                          "data_quality": latest_data_quality(conn),
                          "premium": premium_stats(conn)}, indent=2))
        conn.close()
        return 0
    result = run_once(symbols, args.db, args.min_score, args.backfill_days)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
