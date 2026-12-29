#!/usr/bin/env python3
"""Daily IV recording from free Yahoo Finance option chains.

One observation per ticker per US session: ATM call/put implied
volatility averaged, from the listed expiry closest to 30 DTE
(accepted window 21-45 DTE) so the tenor is comparable day to day.
Stored in iv_history.db next to this file, separate from the signal
ledger. Yahoo is an unofficial best-effort endpoint: failures are
reported per ticker and never fabricate a value.

IV rank for a signal uses only sessions strictly before the signal
date (most recent prior IV vs the 20+ sessions before it), so the
gate never sees same-day-after-close or future data.

Record-only IV skew/term snapshot (Desk2Quant-audit step 3, picked
2026-12-27, recording from the 2026-12-28 session): the same chain
fetch also stores, per ticker, put IV at 95%/90% moneyness and call
IV at 105%/110% moneyness from the ~30 DTE expiry (nearest listed
strike, rejected if >3% from target moneyness), skew_5pct =
put95 - call105, skew_10pct = put90 - call110, and nearest-expiry
ATM IV with term_slope = atm_30dte - nearest_atm (nearest listed
expiry strictly after the session day and before the ~30 DTE pick;
a 0DTE chain after the close is never the term point — verified
live 2026-12-27 that Yahoo's default chain for the 2026-12-28
session is the 0DTE expiry, so the next expiry is fetched). Yahoo chain history is perishable, so
this records now and judges later. NO gate, NO score points, NO
shadow annotation yet.

Pre-stated candidate hypothesis (before the first recording):
PUT signals in sessions following a high-skew close — skew_5pct
in the top tercile of that symbol's prior recorded sessions
(expanding window, at least 20 prior sessions; join is prior
session only) — have worse premium-R-minus-underlying-R than other
evaluated PUT signals, because downside premium is relatively
expensive when put skew is steep. Judge grouped by session after
at least 30 recorded sessions and 50 evaluated PUT signals with
premium R, and only after shadows F/G/H have a first reading and
the shadow J decision is made. Unknown stays unknown with the
reason stored; partial rows keep the points that exist.

Tier-1 addition (picked 2026-12-29, recording from the 2026-12-30
session, definition nearest_skew_v1_2026-12-30): the same moneyness
skew points are also recorded at the nearest expiry (the tenor
SubMOA actually trades, 0-7 DTE, where skew is steeper than at
~30 DTE), from the nearest chain already fetched for the term
point — no extra Yahoo fetch. Record-only, same status discipline;
earlier rows keep NULL nearest-skew fields, never backfilled. The
pre-stated high-skew PUT hypothesis above stays tied to the ~30 DTE
skew_5pct series; nearest-skew is measurement for a future,
separately pre-stated question.
"""
import argparse
import http.cookiejar
import json
import os
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(HERE, "iv_history.db")
SYMBOLS = ["SPY", "QQQ", "IWM", "AAPL", "MSFT", "NVDA", "AMZN",
           "GOOGL", "META", "TSLA", "AMD", "MU"]
MIN_HISTORY = 20
# NYSE full-day closures 2026-2027. Recording on one of these would
# store the prior session's stale chain as a fake new session and
# pollute the IV-rank history, so record_today skips them (and
# weekends) without touching Yahoo.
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


def is_session_day(d):
    return d.weekday() < 5 and d not in MARKET_HOLIDAYS

SCHEMA = """
CREATE TABLE IF NOT EXISTS iv_history (
  session_date TEXT NOT NULL,          -- ET date of the snapshot
  symbol TEXT NOT NULL,
  atm_iv REAL NOT NULL,                -- decimal, e.g. 0.25
  spot REAL, expiry_date TEXT, dte INTEGER,
  call_iv REAL, put_iv REAL,
  recorded_at TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'yahoo',
  PRIMARY KEY (session_date, symbol)
);
CREATE TABLE IF NOT EXISTS iv_skew_history (
  session_date TEXT NOT NULL,
  symbol TEXT NOT NULL,
  status TEXT NOT NULL,                -- ok | partial | unknown
  spot REAL, expiry_date TEXT, dte INTEGER,   -- ~30 DTE expiry
  atm_iv REAL,
  put_iv_95 REAL, call_iv_105 REAL, skew_5pct REAL,
  put_iv_90 REAL, call_iv_110 REAL, skew_10pct REAL,
  nearest_expiry_date TEXT, nearest_dte INTEGER,
  nearest_atm_iv REAL, term_slope REAL,  -- atm_30dte - nearest_atm
  detail TEXT,                           -- JSON: strikes/reasons
  recorded_at TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'yahoo',
  PRIMARY KEY (session_date, symbol)
);
"""
SKEW_START_DATE = date(2026, 12, 28)
NEAREST_SKEW_START_DATE = date(2026, 12, 30)
NEAREST_SKEW_DEFINITION = "nearest_skew_v1_2026-12-30"
SKEW_MAX_MONEYNESS_GAP = 0.03  # nearest strike within 3% of target
NEAREST_SKEW_COLUMNS = ("nearest_put_iv_95", "nearest_call_iv_105",
                        "nearest_skew_5pct", "nearest_put_iv_90",
                        "nearest_call_iv_110", "nearest_skew_10pct")


def connect(db_path=DEFAULT_DB):
    conn = sqlite3.connect(db_path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    # Tier-1 nearest-expiry skew columns (from 2026-12-30 rows;
    # earlier rows keep NULL, never backfilled).
    cols = {r[1] for r in conn.execute(
        "PRAGMA table_info(iv_skew_history)")}
    for col in NEAREST_SKEW_COLUMNS:
        if col not in cols:
            conn.execute(
                f"ALTER TABLE iv_skew_history ADD COLUMN {col} REAL")
    conn.commit()
    return conn


def pick_expiry(expiration_timestamps, today):
    """Expiry (date) closest to 30 DTE within 21-45, else None."""
    best = None
    for ts in expiration_timestamps or []:
        exp = datetime.fromtimestamp(ts, timezone.utc).date()
        dte = (exp - today).days
        if 21 <= dte <= 45 and (best is None or abs(dte - 30) < abs(best[1] - 30)):
            best = (exp, dte, ts)
    return best


def atm_iv_from_chain(chain, spot):
    """Average ATM call/put IV from one expiry's chain dict."""
    ivs = {}
    for side in ("calls", "puts"):
        contracts = [c for c in chain.get(side) or []
                     if c.get("impliedVolatility")
                     and 0.01 < c["impliedVolatility"] < 3.0
                     and c.get("strike")]
        if not contracts:
            return None
        atm = min(contracts, key=lambda c: abs(c["strike"] - spot))
        ivs[side] = float(atm["impliedVolatility"])
    return (ivs["calls"] + ivs["puts"]) / 2.0, ivs["calls"], ivs["puts"]


class YahooOptions:
    """Crumb-authenticated Yahoo options client (free, unofficial)."""

    def __init__(self, timeout=20):
        self.timeout = timeout
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        self.headers = {"User-Agent": "Mozilla/5.0"}
        try:
            self.opener.open(urllib.request.Request(
                "https://fc.yahoo.com", headers=self.headers),
                timeout=timeout).read()
        except Exception:
            pass  # cookie may still be set despite the 404
        self.crumb = self.opener.open(urllib.request.Request(
            "https://query1.finance.yahoo.com/v1/test/getcrumb",
            headers=self.headers), timeout=timeout).read().decode().strip()
        if not self.crumb:
            raise ValueError("empty Yahoo crumb")

    def _get(self, url):
        req = urllib.request.Request(url, headers=self.headers)
        with self.opener.open(req, timeout=self.timeout) as resp:
            return json.load(resp)

    def chain(self, symbol, expiry_ts=None):
        url = (f"https://query1.finance.yahoo.com/v7/finance/options/{symbol}"
               f"?crumb={urllib.parse.quote(self.crumb)}")
        if expiry_ts:
            url += f"&date={int(expiry_ts)}"
        result = (self._get(url).get("optionChain", {}).get("result") or [None])[0]
        if not result:
            raise ValueError(f"{symbol}: empty Yahoo options response")
        return result


def _iv_at_moneyness(contracts, spot, target_moneyness):
    """(iv, strike, moneyness) nearest target, or (None, reason)."""
    usable = [c for c in contracts or []
              if c.get("impliedVolatility")
              and 0.01 < c["impliedVolatility"] < 3.0
              and c.get("strike")]
    if not usable:
        return None, "no usable IV contracts on side"
    target = spot * target_moneyness
    best = min(usable, key=lambda c: abs(float(c["strike"]) - target))
    strike = float(best["strike"])
    if abs(strike / spot - target_moneyness) > SKEW_MAX_MONEYNESS_GAP:
        return None, (f"nearest strike {strike} is "
                      f"{strike / spot:.3f} moneyness, >3% from "
                      f"{target_moneyness:.2f} target")
    return (round(float(best["impliedVolatility"]), 6), strike,
            round(strike / spot, 4))


def skew_from_chain(chain, spot):
    """Moneyness IV points + skews from one expiry's chain."""
    points, detail = {}, {}
    for name, side, moneyness in (
            ("put_iv_95", "puts", 0.95), ("put_iv_90", "puts", 0.90),
            ("call_iv_105", "calls", 1.05),
            ("call_iv_110", "calls", 1.10)):
        got = _iv_at_moneyness(chain.get(side), spot, moneyness)
        if got[0] is None:
            points[name] = None
            detail[name] = {"unknown_reason": got[1]}
        else:
            iv, strike, actual = got
            points[name] = iv
            detail[name] = {"strike": strike, "moneyness": actual}
    def _diff(a, b):
        return round(a - b, 6) if a is not None and b is not None \
            else None
    points["skew_5pct"] = _diff(points["put_iv_95"],
                                points["call_iv_105"])
    points["skew_10pct"] = _diff(points["put_iv_90"],
                                 points["call_iv_110"])
    return points, detail


def fetch_atm_iv(client, symbol, today=None):
    today = today or datetime.now(ET).date()
    first = client.chain(symbol)
    spot = (first.get("quote") or {}).get("regularMarketPrice")
    if not spot:
        raise ValueError(f"{symbol}: no spot in Yahoo quote")
    picked = pick_expiry(first.get("expirationDates"), today)
    if not picked:
        raise ValueError(f"{symbol}: no expiry in 21-45 DTE window")
    exp, dte, exp_ts = picked
    chain = (first.get("options") or [{}])[0]
    if chain.get("expirationDate") != exp_ts:
        chain = (client.chain(symbol, exp_ts).get("options") or [{}])[0]
    got = atm_iv_from_chain(chain, float(spot))
    if not got:
        raise ValueError(f"{symbol}: no usable ATM IV")
    atm_iv, call_iv, put_iv = got
    row = {"symbol": symbol, "atm_iv": round(atm_iv, 6),
           "spot": float(spot), "expiry_date": exp.isoformat(),
           "dte": dte, "call_iv": round(call_iv, 6),
           "put_iv": round(put_iv, 6)}
    # Record-only skew/term from the same fetches (step 3).
    points, detail = skew_from_chain(chain, float(spot))
    # Term point: nearest listed expiry strictly after the session
    # day (never the 0DTE chain Yahoo defaults to) and before the
    # ~30 DTE pick; fetch it when it is not the default chain.
    future = sorted(
        (datetime.fromtimestamp(ts, timezone.utc).date(), ts)
        for ts in first.get("expirationDates") or []
        if datetime.fromtimestamp(ts, timezone.utc).date() > today)
    nearest_exp, nearest_ts = future[0] if future else (None, None)
    nearest_dte = (nearest_exp - today).days if nearest_exp else None
    nearest_atm, term_slope = None, None
    nearest_skew = {col: None for col in NEAREST_SKEW_COLUMNS}
    if nearest_exp is None or nearest_exp >= exp:
        detail["term"] = {"unknown_reason":
                          "no listed expiry between session day "
                          "and ~30 DTE pick"}
        nearest_exp = nearest_dte = None
    else:
        default_chain = (first.get("options") or [{}])[0]
        nearest_chain = default_chain \
            if default_chain.get("expirationDate") == nearest_ts \
            else (client.chain(symbol, nearest_ts)
                  .get("options") or [{}])[0]
        got_nearest = atm_iv_from_chain(nearest_chain, float(spot))
        if got_nearest:
            nearest_atm = round(got_nearest[0], 6)
            term_slope = round(row["atm_iv"] - nearest_atm, 6)
        else:
            detail["term"] = {"unknown_reason":
                              "no usable ATM IV at nearest expiry"}
        # Tier-1: same moneyness skew at the nearest (traded) tenor,
        # from the chain already fetched. Record-only from the
        # start session; before it, fields stay None by design.
        if today >= NEAREST_SKEW_START_DATE:
            npoints, ndetail = skew_from_chain(nearest_chain,
                                               float(spot))
            nearest_skew = {
                "nearest_put_iv_95": npoints["put_iv_95"],
                "nearest_call_iv_105": npoints["call_iv_105"],
                "nearest_skew_5pct": npoints["skew_5pct"],
                "nearest_put_iv_90": npoints["put_iv_90"],
                "nearest_call_iv_110": npoints["call_iv_110"],
                "nearest_skew_10pct": npoints["skew_10pct"],
            }
            detail["nearest_skew"] = {
                "definition": NEAREST_SKEW_DEFINITION,
                "status": ("ok" if npoints["skew_5pct"] is not None
                           else "partial" if any(
                               v is not None for v in
                               nearest_skew.values())
                           else "unknown"),
                "points": ndetail}
        else:
            detail["nearest_skew"] = {
                "definition": NEAREST_SKEW_DEFINITION,
                "status": "not_started",
                "starts": NEAREST_SKEW_START_DATE.isoformat()}
    skew = {**points, **nearest_skew,
            "nearest_expiry_date": nearest_exp.isoformat()
            if nearest_exp else None,
            "nearest_dte": nearest_dte,
            "nearest_atm_iv": nearest_atm,
            "term_slope": term_slope, "detail": detail}
    skew["status"] = ("ok" if points["skew_5pct"] is not None
                      and term_slope is not None else
                      "partial" if any(
                          v is not None for v in
                          (points["skew_5pct"], points["skew_10pct"],
                           term_slope)) else "unknown")
    row["skew"] = skew
    return row


def record_today(symbols=SYMBOLS, db_path=DEFAULT_DB, polite_delay=0.4,
                 client=None, session_date=None):
    session_date = session_date or datetime.now(ET).date()
    if not is_session_day(session_date):
        return {"session_date": session_date.isoformat(),
                "skipped": "not a US market session day",
                "recorded": {}, "errors": {},
                "sessions_recorded": {},
                "min_history_for_rank": MIN_HISTORY}
    conn = connect(db_path)
    if client is None:
        try:
            client = YahooOptions()
        except Exception as exc:
            # Client construction (crumb fetch) failure must not kill
            # the whole job silently; report it like a symbol error.
            conn.close()
            return {"session_date": session_date.isoformat(),
                    "recorded": {},
                    "errors": {"client": f"{type(exc).__name__}: {exc}"},
                    "skew_status": {}, "sessions_recorded": {},
                    "min_history_for_rank": MIN_HISTORY}
    recorded, errors, skew_status = {}, {}, {}

    def _store_skew(symbol, row=None, error=None):
        """Record-only skew/term row; unknown keeps its reason."""
        skew = (row or {}).get("skew") or {}
        status = skew.get("status", "unknown")
        detail = skew.get("detail") or {}
        if error:
            detail = {**detail, "unknown_reason": error}
        conn.execute(
            """INSERT INTO iv_skew_history
               (session_date,symbol,status,spot,expiry_date,dte,atm_iv,
                put_iv_95,call_iv_105,skew_5pct,put_iv_90,call_iv_110,
                skew_10pct,nearest_expiry_date,nearest_dte,
                nearest_atm_iv,term_slope,detail,recorded_at,
                nearest_put_iv_95,nearest_call_iv_105,
                nearest_skew_5pct,nearest_put_iv_90,
                nearest_call_iv_110,nearest_skew_10pct)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(session_date,symbol) DO UPDATE SET
                 status=excluded.status, spot=excluded.spot,
                 expiry_date=excluded.expiry_date, dte=excluded.dte,
                 atm_iv=excluded.atm_iv, put_iv_95=excluded.put_iv_95,
                 call_iv_105=excluded.call_iv_105,
                 skew_5pct=excluded.skew_5pct,
                 put_iv_90=excluded.put_iv_90,
                 call_iv_110=excluded.call_iv_110,
                 skew_10pct=excluded.skew_10pct,
                 nearest_expiry_date=excluded.nearest_expiry_date,
                 nearest_dte=excluded.nearest_dte,
                 nearest_atm_iv=excluded.nearest_atm_iv,
                 term_slope=excluded.term_slope,
                 detail=excluded.detail,
                 recorded_at=excluded.recorded_at,
                 nearest_put_iv_95=excluded.nearest_put_iv_95,
                 nearest_call_iv_105=excluded.nearest_call_iv_105,
                 nearest_skew_5pct=excluded.nearest_skew_5pct,
                 nearest_put_iv_90=excluded.nearest_put_iv_90,
                 nearest_call_iv_110=excluded.nearest_call_iv_110,
                 nearest_skew_10pct=excluded.nearest_skew_10pct""",
            (session_date.isoformat(), symbol, status,
             (row or {}).get("spot"), (row or {}).get("expiry_date"),
             (row or {}).get("dte"), (row or {}).get("atm_iv"),
             skew.get("put_iv_95"), skew.get("call_iv_105"),
             skew.get("skew_5pct"), skew.get("put_iv_90"),
             skew.get("call_iv_110"), skew.get("skew_10pct"),
             skew.get("nearest_expiry_date"), skew.get("nearest_dte"),
             skew.get("nearest_atm_iv"), skew.get("term_slope"),
             json.dumps(detail),
             datetime.now(timezone.utc).isoformat(),
             skew.get("nearest_put_iv_95"),
             skew.get("nearest_call_iv_105"),
             skew.get("nearest_skew_5pct"),
             skew.get("nearest_put_iv_90"),
             skew.get("nearest_call_iv_110"),
             skew.get("nearest_skew_10pct")))
        skew_status[symbol] = status
    for symbol in symbols:
        try:
            row = fetch_atm_iv(client, symbol, today=session_date)
            conn.execute(
                """INSERT INTO iv_history
                   (session_date,symbol,atm_iv,spot,expiry_date,dte,
                    call_iv,put_iv,recorded_at)
                   VALUES (?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(session_date,symbol) DO UPDATE SET
                     atm_iv=excluded.atm_iv, spot=excluded.spot,
                     expiry_date=excluded.expiry_date, dte=excluded.dte,
                     call_iv=excluded.call_iv, put_iv=excluded.put_iv,
                     recorded_at=excluded.recorded_at""",
                (session_date.isoformat(), symbol, row["atm_iv"], row["spot"],
                 row["expiry_date"], row["dte"], row["call_iv"], row["put_iv"],
                 datetime.now(timezone.utc).isoformat()))
            _store_skew(symbol, row=row)
            conn.commit()
            recorded[symbol] = {k: v for k, v in row.items()
                                if k != "skew"}
            recorded[symbol]["skew_5pct"] = row["skew"]["skew_5pct"]
            recorded[symbol]["term_slope"] = row["skew"]["term_slope"]
            recorded[symbol]["nearest_skew_5pct"] = \
                row["skew"].get("nearest_skew_5pct")
        except Exception as exc:  # report, never fabricate
            errors[symbol] = f"{type(exc).__name__}: {exc}"
            _store_skew(symbol, error=errors[symbol])
            conn.commit()
        if polite_delay:
            time.sleep(polite_delay)
    counts = {r["symbol"]: r["n"] for r in conn.execute(
        "SELECT symbol, COUNT(*) n FROM iv_history GROUP BY symbol")}
    # Provenance manifest (2026-12-26): one row per recording run.
    from provenance import record_manifest_safe
    manifest, manifest_error = record_manifest_safe(
        conn, "yahoo_options_delayed",
        status="ok" if recorded else "error",
        vintage=session_date.isoformat(),
        payload={"recorded": recorded, "errors": errors,
                 "skew_status": skew_status},
        payload_kind="stored_summary",
        detail={"recorded_symbols": sorted(recorded),
                "error_symbols": sorted(errors),
                "skew_status": skew_status,
                "use": "daily ATM IV + record-only skew/term"})
    conn.close()
    return {"session_date": session_date.isoformat(),
            "recorded": recorded, "errors": errors,
            "skew_status": skew_status,
            "sessions_recorded": counts,
            "min_history_for_rank": MIN_HISTORY,
            "provenance_manifest": (
                {"payload_sha256": manifest["payload_sha256"]}
                if manifest else {"error": manifest_error})}


def iv_rank_asof(symbol, signal_date, db_path=DEFAULT_DB):
    """(rank or None, sessions_available) using prior sessions only.

    Current IV = most recent session before signal_date; history =
    the sessions before that one. Rank needs >=20 history sessions.
    """
    if not os.path.exists(db_path):
        return None, 0
    conn = connect(db_path)
    rows = [r["atm_iv"] for r in conn.execute(
        """SELECT atm_iv FROM iv_history
           WHERE symbol=? AND session_date < ? ORDER BY session_date""",
        (symbol, signal_date.isoformat()))]
    conn.close()
    if len(rows) < MIN_HISTORY + 1:
        return None, len(rows)
    current, history = rows[-1], rows[:-1][-252:]
    lo, hi = min(history), max(history)
    if hi == lo:
        return None, len(rows)
    return round(100 * (current - lo) / (hi - lo), 1), len(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Record daily ATM IV from Yahoo")
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--stats-only", action="store_true")
    args = ap.parse_args(argv)
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if args.stats_only:
        conn = connect(args.db)
        rows = [dict(r) for r in conn.execute(
            """SELECT symbol, COUNT(*) sessions, MIN(session_date) first,
                      MAX(session_date) last FROM iv_history GROUP BY symbol""")]
        skew_rows = [dict(r) for r in conn.execute(
            """SELECT symbol, COUNT(*) sessions,
                      SUM(status='ok') ok, SUM(status='partial') partial,
                      SUM(status='unknown') unknown,
                      MIN(session_date) first, MAX(session_date) last
               FROM iv_skew_history GROUP BY symbol""")]
        conn.close()
        print(json.dumps({"iv_history": rows,
                          "iv_skew_history": skew_rows,
                          "skew_start_date":
                              SKEW_START_DATE.isoformat(),
                          "min_history_for_rank": MIN_HISTORY}, indent=2))
        return 0
    result = record_today(symbols, args.db)
    # Mboum 1Y IV-rank snapshot for shadow D (interim reference while
    # Yahoo history matures). A Mboum failure never masks the Yahoo
    # recording result; it is reported in its own field.
    if not result.get("skipped"):
        try:
            from mboum_iv import record_snapshot
            result["mboum_iv_snapshot"] = record_snapshot(
                session_date=date.fromisoformat(result["session_date"]),
                db_path=args.db)
        except Exception as exc:
            result["mboum_iv_snapshot"] = {
                "error": f"{type(exc).__name__}: {exc}"}
    print(json.dumps(result, indent=2))
    return 1 if result["errors"] and not result["recorded"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
