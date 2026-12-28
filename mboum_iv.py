#!/usr/bin/env python3
"""Daily Mboum IV-rank snapshot for shadow D (from 2026-12-22).

Mboum Free gives 1-year IV rank/percentile (options-weighted IV) for
the day's most-active symbols, 20 per page, weight 2 per page. All 12
Sniper tickers were on page 1 of STOCKS/ETFS when verified on
2026-12-22, so one snapshot costs ~4 weighted requests; the helper
stops paging once every wanted symbol is found (max 5 pages/type).

This is an interim reference for shadow D while the Yahoo ATM-IV
history matures (20+ prior sessions). It is NOT the same quantity:
weighted IV across the chain vs ATM ~30 DTE. Yahoo recording
continues unchanged, and once Yahoo rank exists it takes precedence.

No-lookahead rule: a signal may only use a snapshot dated strictly
before its session date, at most 7 calendar days old (holiday gaps).
Snapshots are stored in iv_history.db, table mboum_iv_rank.
"""
import json
import os
import sqlite3
import subprocess
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(HERE, "iv_history.db")
HELPER = os.path.expanduser(
    "~/workspace/custom-connectors/custom.mboum/bin/mboum.py")
STOCKS = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA",
          "AMD", "MU"]
ETFS = ["SPY", "QQQ", "IWM"]
MAX_SNAPSHOT_AGE_DAYS = 7

SCHEMA = """
CREATE TABLE IF NOT EXISTS mboum_iv_rank (
  session_date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  weighted_iv REAL,
  iv_rank_1y REAL,
  iv_percentile_1y REAL,
  recorded_at TEXT NOT NULL,
  PRIMARY KEY (session_date, symbol)
);
"""


def connect(db_path=DEFAULT_DB):
    conn = sqlite3.connect(db_path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def pct(value):
    """'17.56%' -> 17.56; numbers pass through; junk -> None."""
    if value is None:
        return None
    try:
        return float(str(value).strip().rstrip("%").replace(",", ""))
    except ValueError:
        return None


def _fetch(asset_type, symbols):
    out = subprocess.run(
        ["python3", HELPER, "iv-rank", "--type", asset_type,
         "--symbols", ",".join(symbols), "--max-pages", "5"],
        capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise RuntimeError(f"mboum helper {asset_type}: "
                           f"{(out.stderr or out.stdout)[:300]}")
    return json.loads(out.stdout)


def record_snapshot(session_date=None, db_path=DEFAULT_DB, fetcher=_fetch):
    session_date = session_date or datetime.now(ET).date()
    conn = connect(db_path)
    # Budget guard: a same-session rerun must not re-spend weighted
    # requests or overwrite the first snapshot of the session.
    already = conn.execute(
        "SELECT COUNT(*) FROM mboum_iv_rank WHERE session_date=?",
        (session_date.isoformat(),)).fetchone()[0]
    if already >= len(STOCKS) + len(ETFS):
        conn.close()
        return {"session_date": session_date.isoformat(),
                "recorded": {}, "missing": [], "weighted_requests": 0,
                "skipped": "session already recorded"}
    recorded, missing, weighted = {}, [], 0
    for asset_type, symbols in (("STOCKS", STOCKS), ("ETFS", ETFS)):
        data = fetcher(asset_type, symbols)
        weighted += data.get("weighted_requests", 0)
        missing += data.get("missing", [])
        for symbol, row in (data.get("found") or {}).items():
            conn.execute(
                """INSERT INTO mboum_iv_rank
                   (session_date,symbol,weighted_iv,iv_rank_1y,
                    iv_percentile_1y,recorded_at)
                   VALUES (?,?,?,?,?,?)
                   ON CONFLICT(session_date,symbol) DO UPDATE SET
                     weighted_iv=excluded.weighted_iv,
                     iv_rank_1y=excluded.iv_rank_1y,
                     iv_percentile_1y=excluded.iv_percentile_1y,
                     recorded_at=excluded.recorded_at""",
                (session_date.isoformat(), symbol,
                 pct(row.get("optionsWeightedImpliedVolatility")),
                 pct(row.get("optionsImpliedVolatilityRank1y")),
                 pct(row.get("optionsImpliedVolatilityPercentile1y")),
                 datetime.now(timezone.utc).isoformat()))
            recorded[symbol] = {
                "weighted_iv": pct(row.get("optionsWeightedImpliedVolatility")),
                "iv_rank_1y": pct(row.get("optionsImpliedVolatilityRank1y")),
                "iv_percentile_1y": pct(
                    row.get("optionsImpliedVolatilityPercentile1y")),
            }
        conn.commit()  # per asset type: a later failure keeps these rows
    conn.commit()
    # Provenance manifest (2026-12-26): one row per snapshot; the
    # endpoint template in the registry never carries the API key.
    from provenance import record_manifest_safe
    manifest, manifest_error = record_manifest_safe(
        conn, "mboum_iv_rank",
        status="ok" if recorded else "error",
        vintage=session_date.isoformat(),
        payload={"recorded": recorded, "missing": sorted(missing),
                 "weighted_requests": weighted},
        payload_kind="stored_summary",
        detail={"recorded_symbols": sorted(recorded),
                "missing": sorted(missing),
                "weighted_requests": weighted})
    conn.close()
    return {"session_date": session_date.isoformat(),
            "recorded": recorded, "missing": sorted(missing),
            "weighted_requests": weighted,
            "provenance_manifest": (
                {"payload_sha256": manifest["payload_sha256"]}
                if manifest else {"error": manifest_error})}


def mboum_iv_rank_asof(symbol, signal_date, db_path=DEFAULT_DB):
    """(rank or None, snapshot_date or None); prior snapshot only."""
    if not os.path.exists(db_path):
        return None, None
    conn = connect(db_path)
    row = conn.execute(
        """SELECT session_date, iv_rank_1y FROM mboum_iv_rank
           WHERE symbol=? AND session_date < ?
           ORDER BY session_date DESC LIMIT 1""",
        (symbol, signal_date.isoformat())).fetchone()
    conn.close()
    if row is None or row["iv_rank_1y"] is None:
        return None, None
    snap = date.fromisoformat(row["session_date"])
    if (signal_date - snap).days > MAX_SNAPSHOT_AGE_DAYS:
        return None, None
    return row["iv_rank_1y"], row["session_date"]


if __name__ == "__main__":
    print(json.dumps(record_snapshot(), indent=2))
