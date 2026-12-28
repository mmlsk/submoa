#!/usr/bin/env python3
"""
sina_compare.py — Sina-vs-Yahoo parallel 5m bar comparison (2026-12-26).

OpenBar step 1 (audit: your_files/strategy-audits/
openbar-sniper-audit-2026-12-26.md): Sniper is single-source Yahoo 5m;
before any fallback is even considered, measure how Sina's public US
minute bars agree with Yahoo's, session by session.

HARD BOUNDARY: comparison/reporting only. Sina bars never feed signals,
outcomes, shadows or the forward ledger. Results go to a separate
SQLite file (sina_compare.db), never forward_ledger.db. The live
scanner does not import this module.

Sina endpoint (public, unofficial, same grey class as Yahoo's):
  https://stock.finance.sina.com.cn/usstock/api/jsonp.php/var%20_x=/
      US_MinKService.getMinK?symbol=SPY&type=5
JSONP rows {d,o,h,l,c,v,a}; `d` is the bar END stamp in
America/New_York (verified 2026-12-26: SPY 2026-12-24 first row
09:35 close 737.38 == Yahoo 09:30-open bar close). Opens are end-5m.
Quirks seen live: a junk script prefix before `var _x=(...)`, GBK
charset header, ~13 sessions of 5m depth, and on the 2026-12-24 early
close an extra 13:05-end row (13:00 open, real volume) after the
13:00 close — the session grid filter below excludes it, exactly as
it excludes Yahoo's 13:00 closing-print bar.

Usage:
    python3 sina_compare.py [--symbols SPY QQQ ...]
                            [--session YYYY-MM-DD] [--db path]
Default session: latest completed regular session (ET).
Exit code: non-zero only if every symbol failed.
"""
import argparse
import json
import os
import sqlite3
import statistics
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scanner import Bar, valid_bar  # noqa: E402

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(HERE, "sina_compare.db")
BAR_MINUTES = 5
OPEN_MINUTES = 9 * 60 + 30
SINA_URL = ("https://stock.finance.sina.com.cn/usstock/api/jsonp.php/"
            "var%20_x=/US_MinKService.getMinK?symbol={symbol}&type=5")


# --------------------------------------------------------------------------- #
# Sina fetch + parse
# --------------------------------------------------------------------------- #

def parse_sina_jsonp(text):
    """Rows from Sina's JSONP payload, tolerating its junk prefix.

    Payload shape: /*<script>...</script>*/ var _x=([ {...}, ... ]);
    """
    start, end = text.find("["), text.rfind("]")
    if start < 0 or end <= start:
        raise ValueError("sina: no JSON array in response "
                         f"({text[:120]!r})")
    rows = json.loads(text[start:end + 1])
    if not isinstance(rows, list):
        raise ValueError("sina: JSON payload is not a list")
    return rows


def sina_rows_to_bars(rows):
    """Regular-session Bars from Sina rows; end stamps -> opens.

    Rows outside 09:30-16:00 ET opens are dropped here; the per-session
    grid filter in compare_session additionally drops early-close
    extras (e.g. a 13:00 open on a 13:00-close day).
    """
    bars = []
    for row in rows:
        try:
            end = datetime.strptime(row["d"], "%Y-%m-%d %H:%M:%S")
            o, h, l, c = (float(row[k]) for k in "ohlc")
            v = float(row.get("v") or 0)
        except (KeyError, TypeError, ValueError):
            continue  # malformed row: skip, never fabricate
        if not valid_bar(o, h, l, c):
            continue
        open_ts = (end - timedelta(minutes=BAR_MINUTES)).replace(tzinfo=ET)
        minutes = open_ts.hour * 60 + open_ts.minute
        if not OPEN_MINUTES <= minutes < 16 * 60:
            continue
        bars.append(Bar(ts=open_ts, open=o, high=h, low=l, close=c,
                        volume=v))
    bars.sort(key=lambda b: b.ts)
    return bars


def fetch_sina(symbol, timeout=20):
    """All regular-session 5m bars Sina returns for symbol, oldest first."""
    url = SINA_URL.format(symbol=urllib.parse.quote(symbol))
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0",
        "Referer": "https://finance.sina.com.cn/",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    # Header claims GBK; the numeric payload is ASCII either way.
    text = raw.decode("utf-8", errors="replace")
    bars = sina_rows_to_bars(parse_sina_jsonp(text))
    if not bars:
        raise ValueError(f"{symbol}: no regular-session Sina bars")
    return bars


def fetch_yahoo_bars(symbol):
    """Yahoo bars via the live scanner's own fetcher (read-only reuse)."""
    from live_forward import fetch_yahoo
    return fetch_yahoo(symbol)


def session_close_minutes(d):
    from live_forward import session_close_minutes as _close
    return _close(d)


def is_session_day(d):
    from live_forward import MARKET_HOLIDAYS
    return d.weekday() < 5 and d not in MARKET_HOLIDAYS


def latest_completed_session(now_et=None):
    now_et = now_et or datetime.now(ET)
    d = now_et.date()
    if is_session_day(d) and \
            now_et.hour * 60 + now_et.minute >= session_close_minutes(d):
        return d
    d -= timedelta(days=1)
    while not is_session_day(d):
        d -= timedelta(days=1)
    return d


# --------------------------------------------------------------------------- #
# Comparison
# --------------------------------------------------------------------------- #

def _by_minute(bars, session_date, grid):
    """(dict minute->Bar first occurrence, duplicate count, off-grid count)"""
    out, duplicates, off_grid = {}, 0, 0
    for b in bars:
        if b.ts.date() != session_date:
            continue
        minute = b.ts.hour * 60 + b.ts.minute
        if minute not in grid:
            off_grid += 1
        elif minute in out:
            duplicates += 1
        else:
            out[minute] = b
    return out, duplicates, off_grid


def _depth(bars):
    days = sorted({b.ts.date() for b in bars})
    return len(days), (days[0].isoformat() if days else None), \
        (days[-1].isoformat() if days else None)


def _hhmm(minute):
    return None if minute is None else f"{minute // 60:02d}:{minute % 60:02d}"


def compare_session(symbol, session_date, yahoo_bars, sina_bars,
                    close_minutes=None):
    """One symbol-session comparison record (dict; see SCHEMA columns)."""
    if close_minutes is None:
        close_minutes = session_close_minutes(session_date)
    grid = set(range(OPEN_MINUTES, close_minutes, BAR_MINUTES))
    yahoo, y_dup, y_off = _by_minute(yahoo_bars, session_date, grid)
    sina, s_dup, s_off = _by_minute(sina_bars, session_date, grid)
    matched = sorted(set(yahoo) & set(sina))

    rec = {
        "session_date": session_date.isoformat(),
        "symbol": symbol,
        "status": "ok",
        "error": None,
        "expected_bars": len(grid),
        "yahoo_bars": len(yahoo),
        "sina_bars": len(sina),
        "matched_bars": len(matched),
        "yahoo_only_bars": len(set(yahoo) - set(sina)),
        "sina_only_bars": len(set(sina) - set(yahoo)),
        "yahoo_duplicates": y_dup,
        "sina_duplicates": s_dup,
        "yahoo_off_grid": y_off,
        "sina_off_grid": s_off,
        "yahoo_gaps": len(grid - set(yahoo)),
        "sina_gaps": len(grid - set(sina)),
        "yahoo_first": _hhmm(min(yahoo) if yahoo else None),
        "yahoo_last": _hhmm(max(yahoo) if yahoo else None),
        "sina_first": _hhmm(min(sina) if sina else None),
        "sina_last": _hhmm(max(sina) if sina else None),
        # Positive: Sina's tail is behind Yahoo's (minutes).
        "tail_lag_minutes": (max(yahoo) - max(sina))
        if yahoo and sina else None,
    }
    y_depth, y_first_day, y_last_day = _depth(yahoo_bars)
    s_depth, s_first_day, s_last_day = _depth(sina_bars)
    rec.update({
        "yahoo_depth_sessions": y_depth,
        "yahoo_first_date": y_first_day,
        "yahoo_last_date": y_last_day,
        "sina_depth_sessions": s_depth,
        "sina_first_date": s_first_day,
        "sina_last_date": s_last_day,
    })

    for field in ("open", "high", "low", "close"):
        diffs = [abs(getattr(sina[m], field) - getattr(yahoo[m], field))
                 for m in matched]
        rec[f"max_abs_diff_{field}"] = max(diffs) if diffs else None
        rec[f"med_abs_diff_{field}"] = \
            statistics.median(diffs) if diffs else None
    rel_close = [abs(sina[m].close - yahoo[m].close) / yahoo[m].close
                 for m in matched if yahoo[m].close]
    rec["max_rel_diff_close"] = max(rel_close) if rel_close else None
    rec["med_rel_diff_close"] = \
        statistics.median(rel_close) if rel_close else None

    vol_ratios = [sina[m].volume / yahoo[m].volume for m in matched
                  if yahoo[m].volume > 0]
    rec["vol_ratio_median"] = \
        statistics.median(vol_ratios) if vol_ratios else None
    y_vol = sum(yahoo[m].volume for m in matched)
    s_vol = sum(sina[m].volume for m in matched)
    rec["vol_ratio_total"] = (s_vol / y_vol) if y_vol > 0 else None
    rec["detail"] = {
        "yahoo_only_minutes": sorted(set(yahoo) - set(sina)),
        "sina_only_minutes": sorted(set(sina) - set(yahoo)),
        "yahoo_gap_minutes": sorted(grid - set(yahoo)),
        "sina_gap_minutes": sorted(grid - set(sina)),
    }
    return rec


def error_record(symbol, session_date, error):
    return {"session_date": session_date.isoformat(), "symbol": symbol,
            "status": "error", "error": str(error)[:500]}


# --------------------------------------------------------------------------- #
# Storage (separate DB; idempotent per session+symbol)
# --------------------------------------------------------------------------- #

COLUMNS = [
    "session_date", "symbol", "run_at_utc", "status", "error",
    "expected_bars", "yahoo_bars", "sina_bars", "matched_bars",
    "yahoo_only_bars", "sina_only_bars", "yahoo_duplicates",
    "sina_duplicates", "yahoo_off_grid", "sina_off_grid", "yahoo_gaps",
    "sina_gaps", "yahoo_first", "yahoo_last", "sina_first", "sina_last",
    "tail_lag_minutes", "yahoo_depth_sessions", "yahoo_first_date",
    "yahoo_last_date", "sina_depth_sessions", "sina_first_date",
    "sina_last_date",
    "max_abs_diff_open", "med_abs_diff_open",
    "max_abs_diff_high", "med_abs_diff_high",
    "max_abs_diff_low", "med_abs_diff_low",
    "max_abs_diff_close", "med_abs_diff_close",
    "max_rel_diff_close", "med_rel_diff_close",
    "vol_ratio_median", "vol_ratio_total", "detail_json",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS comparisons (
  session_date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  run_at_utc TEXT NOT NULL,
  status TEXT NOT NULL,            -- ok | error
  error TEXT,
  expected_bars INTEGER, yahoo_bars INTEGER, sina_bars INTEGER,
  matched_bars INTEGER, yahoo_only_bars INTEGER, sina_only_bars INTEGER,
  yahoo_duplicates INTEGER, sina_duplicates INTEGER,
  yahoo_off_grid INTEGER, sina_off_grid INTEGER,
  yahoo_gaps INTEGER, sina_gaps INTEGER,
  yahoo_first TEXT, yahoo_last TEXT, sina_first TEXT, sina_last TEXT,
  tail_lag_minutes INTEGER,
  yahoo_depth_sessions INTEGER, yahoo_first_date TEXT,
  yahoo_last_date TEXT,
  sina_depth_sessions INTEGER, sina_first_date TEXT, sina_last_date TEXT,
  max_abs_diff_open REAL, med_abs_diff_open REAL,
  max_abs_diff_high REAL, med_abs_diff_high REAL,
  max_abs_diff_low REAL, med_abs_diff_low REAL,
  max_abs_diff_close REAL, med_abs_diff_close REAL,
  max_rel_diff_close REAL, med_rel_diff_close REAL,
  vol_ratio_median REAL, vol_ratio_total REAL,
  detail_json TEXT,
  PRIMARY KEY (session_date, symbol)
);
"""


def connect(db_path=DEFAULT_DB):
    conn = sqlite3.connect(db_path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.executescript(SCHEMA)
    return conn


def store_record(conn, rec, run_at_utc=None):
    # A failed rerun must not destroy a good comparison record.
    existing = conn.execute(
        "SELECT status FROM comparisons WHERE session_date=? AND symbol=?",
        (rec.get("session_date"), rec.get("symbol"))).fetchone()
    if existing and existing[0] == "ok" and rec.get("status") != "ok":
        return
    row = {col: rec.get(col) for col in COLUMNS}
    row["run_at_utc"] = run_at_utc or \
        datetime.now(timezone.utc).isoformat(timespec="seconds")
    detail = rec.get("detail")
    row["detail_json"] = json.dumps(detail) if detail is not None else None
    placeholders = ", ".join("?" for _ in COLUMNS)
    conn.execute(
        f"INSERT OR REPLACE INTO comparisons ({', '.join(COLUMNS)}) "
        f"VALUES ({placeholders})",
        [row[col] for col in COLUMNS])
    conn.commit()


def cumulative_sessions(conn):
    """(distinct sessions recorded, total symbol-session rows)."""
    sessions, rows = conn.execute(
        "SELECT COUNT(DISTINCT session_date), COUNT(*) "
        "FROM comparisons").fetchone()
    return sessions, rows


# --------------------------------------------------------------------------- #
# Run + CLI
# --------------------------------------------------------------------------- #

def run_comparison(symbols, session_date, db_path=DEFAULT_DB,
                   sina_fetcher=fetch_sina, yahoo_fetcher=fetch_yahoo_bars,
                   delay_seconds=0.4, sleep=time.sleep):
    """Compare every symbol; one symbol's failure never aborts the run."""
    records = []
    conn = connect(db_path)
    try:
        for i, symbol in enumerate(symbols):
            if i and delay_seconds:
                sleep(delay_seconds)
            try:
                sina_bars = sina_fetcher(symbol)
                yahoo_bars = yahoo_fetcher(symbol)
                rec = compare_session(symbol, session_date,
                                      yahoo_bars, sina_bars)
            except Exception as exc:  # per-symbol isolation, recorded
                rec = error_record(symbol, session_date,
                                   f"{type(exc).__name__}: {exc}")
            store_record(conn, rec)
            records.append(rec)
        # Provenance manifest (2026-12-26): one row per source per
        # run, hashing the stored comparison records.
        from provenance import record_manifest_safe
        ok_records = [r for r in records if r["status"] == "ok"]
        for source_id in ("sina_usstock_5m", "yahoo_5m"):
            record_manifest_safe(
                conn, source_id,
                status="ok" if ok_records else "error",
                vintage=session_date.isoformat(),
                payload=records, payload_kind="stored_summary",
                detail={"use": "sina-vs-yahoo comparison",
                        "symbols": [r["symbol"] for r in records],
                        "ok": len(ok_records),
                        "errors": [r["symbol"] for r in records
                                   if r["status"] != "ok"]})
        sessions, rows = cumulative_sessions(conn)
    finally:
        conn.close()
    return records, sessions, rows


def _fmt(value, spec=".4f"):
    return "-" if value is None else format(value, spec)


def format_summary(records, session_date, sessions, rows):
    lines = [
        f"Sina vs Yahoo 5m — session {session_date.isoformat()} "
        f"(comparison only; nothing feeds the ledger)",
        f"{'sym':<6}{'exp':>4}{'yahoo':>6}{'sina':>6}{'match':>6}"
        f"{'yOnly':>6}{'sOnly':>6}{'max|dC|':>10}{'med|dC|':>10}"
        f"{'volRatio':>9}{'sinaDepth':>10}  tail y/s",
    ]
    for rec in records:
        if rec["status"] != "ok":
            lines.append(f"{rec['symbol']:<6}ERROR {rec['error']}")
            continue
        lines.append(
            f"{rec['symbol']:<6}{rec['expected_bars']:>4}"
            f"{rec['yahoo_bars']:>6}{rec['sina_bars']:>6}"
            f"{rec['matched_bars']:>6}{rec['yahoo_only_bars']:>6}"
            f"{rec['sina_only_bars']:>6}"
            f"{_fmt(rec['max_abs_diff_close']):>10}"
            f"{_fmt(rec['med_abs_diff_close']):>10}"
            f"{_fmt(rec['vol_ratio_median'], '.3f'):>9}"
            f"{rec['sina_depth_sessions']:>10}  "
            f"{rec['yahoo_last']}/{rec['sina_last']}")
    lines.append(f"recorded: {sessions} session(s), {rows} "
                 f"symbol-session row(s) in sina_compare.db")
    return "\n".join(lines)


def main(argv=None):
    from live_forward import DEFAULT_SYMBOLS
    ap = argparse.ArgumentParser(
        description="Sina-vs-Yahoo 5m bar comparison (reporting only)")
    ap.add_argument("--symbols", nargs="+", default=DEFAULT_SYMBOLS)
    ap.add_argument("--session", type=date.fromisoformat, default=None,
                    help="session date YYYY-MM-DD "
                         "(default: latest completed)")
    ap.add_argument("--db", default=DEFAULT_DB)
    args = ap.parse_args(argv)
    session_date = args.session or latest_completed_session()
    records, sessions, rows = run_comparison(
        [s.upper() for s in args.symbols], session_date, db_path=args.db)
    print(format_summary(records, session_date, sessions, rows))
    if records and all(r["status"] != "ok" for r in records):
        return 1  # total failure only
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
