#!/usr/bin/env python3
"""Index ETF test: do SPY/QQQ/IWM signals pay after costs?

A pre-registered, read-only judgement of a subset of the forward
ledger. Rules, start date, look schedule and decision boundaries are
fixed in docs/audits/index-etf-test-2026-12-30.md before the first
counted session. This module opens the ledger read-only: it never
records, alters or blocks a signal, and the scan pass does not import
it. All 12 symbols keep recording as before.

Two questions, in this order:
  1. move    does the ETF price move pay after a fixed cost at the
             level of a micro index future?
  2. option  does buying the suggested 0DTE contract pay after spread
             and commission? It can only pass once question 1 has.

One trade in this test means: a signal that reached the ledger within
5 minutes of its bar close, had a live ETF price, was not already
through its stop or target, and arrived while no other test trade was
open. Every one of those facts is known at entry time, so no trade is
dropped because of how it ended. A trade without a usable option quote
still counts for question 1 and is reported as unpriced for question 2.

Option value. Yahoo's own impliedVolatility is not used: on 0DTE
contracts it was observed at about 5% when the quotes implied about
27% (2026-12-30, 15:16 ET). Chain quotes also trail the live ETF price
by about 15 minutes. IV is therefore solved from the quoted mid at the
ETF price the quotes themselves imply (put-call parity), as of 15
minutes before the fetch, and the entry is then priced at the live ETF
price. Estimates, not fills.

Usage:
    python3 index_test.py [--db forward_ledger.db] [--json]
                          [--show-running]
"""
import argparse
import json
import math
import os
import sqlite3
import statistics
from datetime import date, datetime, timedelta, timezone

import premium_r as pr
from live_forward import (BAR_MINUTES, DEFAULT_DB, ET, _is_session_day,
                          session_close_minutes)

DEFINITION_VERSION = "index_etf_v1_2027-01-04"
START_DATE = date(2027, 1, 4)      # first counted session; no backfill
SYMBOLS = ("SPY", "QQQ", "IWM")    # also the same-bar priority order
MIN_SCORE = 9.0                    # the frozen generation threshold
MAX_LAG_MINUTES = 5.0              # bar close -> ledger and quote
QUOTE_DELAY_MINUTES = 15           # Yahoo option chain delay
COMMISSION = pr.FREEDOM24_COMMISSION_PER_SHARE  # per side, per share
MIN_DELTA = 0.10                   # below this R per delta is unstable
MOVE_COST = 0.0001                 # round trip, share of ETF price
STRESS = 2.0                       # cost multiple a PASS must survive

# Group-sequential design: three equally spaced looks, Pocock
# boundary, two-sided 5% (2.5% for a false PASS).
LOOKS = (80, 160, 240)             # covered sessions
BOUNDARY = 2.289
MIN_COVERAGE = 0.80                # scan passes per counted session
MIN_PRICED = 0.80                  # share with the needed price


# --------------------------------------------------------------------------- #
# Pricing
# --------------------------------------------------------------------------- #

def _close_dt(day):
    minutes = session_close_minutes(day)
    return datetime(day.year, day.month, day.day, minutes // 60,
                    minutes % 60, tzinfo=ET)


def _years(at, day):
    """Years to the session close; 0DTE dies at 13:00 on early closes."""
    return max((_close_dt(day) - at).total_seconds(), 0.0) / (365 * 86400)


def implied_vol(price, direction, spot, strike, years, rate):
    """IV by bisection, or None when no IV in 1%-400% explains price."""
    if not (price > 0 and spot > 0 and strike > 0 and years > 0):
        return None
    low, high = 0.01, 4.0
    if not (pr.bs_price(direction, spot, strike, years, low, rate) < price
            < pr.bs_price(direction, spot, strike, years, high, rate)):
        return None
    for _ in range(60):
        mid = (low + high) / 2
        if pr.bs_price(direction, spot, strike, years, mid, rate) < price:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def option_result(trade, exit_price, exit_at, spread_mult=1.0):
    """(net R per delta-adjusted planned risk, return on premium).

    Buy at modelled mid plus half the spread, sell at modelled mid
    minus half the spread, commission both ways. A worthless option is
    not sold, so it costs no exit commission.
    """
    day, rate, iv = trade["session"], trade["rate"], trade["iv"]
    half = trade["spread"] * spread_mult / 2
    entry_mid = pr.bs_price(trade["direction"], trade["spot"],
                            trade["strike"], _years(trade["entry_at"], day),
                            iv, rate)
    exit_mid = pr.bs_price(trade["direction"], exit_price, trade["strike"],
                           _years(exit_at, day), iv, rate)
    paid = entry_mid + half + COMMISSION
    received = exit_mid - half
    received = received - COMMISSION if received > 0 else 0.0
    return ((received - paid) / (abs(trade["delta"]) * trade["risk"]),
            (received - paid) / paid)


# --------------------------------------------------------------------------- #
# Selection: only facts known at entry
# --------------------------------------------------------------------------- #

def _minutes_after_close(stamp, signal_ts):
    closed = signal_ts + timedelta(minutes=BAR_MINUTES)
    return (datetime.fromisoformat(stamp) - closed).total_seconds() / 60


def option_entry(row, snap, day, entry_at):
    """Entry-side option facts, or None when the quote is unusable."""
    needed = ("strike", "bid", "ask", "implied_forward")
    if any(snap.get(k) is None for k in needed) \
            or not 0 < snap["bid"] <= snap["ask"] \
            or snap.get("expiry_date") != day.isoformat():   # 0DTE only
        return None
    rate = snap.get("risk_free_rate") or pr.FALLBACK_RATE_INFO["rate"]
    quoted_at = entry_at - timedelta(minutes=QUOTE_DELAY_MINUTES)
    quote_years, years = _years(quoted_at, day), _years(entry_at, day)
    iv = implied_vol((snap["bid"] + snap["ask"]) / 2, row["direction"],
                     snap["implied_forward"] * math.exp(-rate * quote_years),
                     snap["strike"], quote_years, rate)
    if iv is None or years <= 0:
        return None
    delta = pr.greeks(row["direction"], snap["spot"], snap["strike"],
                      years, iv, rate)["delta"]
    if abs(delta or 0) < MIN_DELTA:
        return None
    return {"strike": snap["strike"], "spread": snap["ask"] - snap["bid"],
            "iv": iv, "rate": rate, "delta": delta}


def candidate(row):
    """(trade dict, None) or (None, reason) for one ledger row."""
    signal_ts = datetime.fromisoformat(row["signal_ts"])
    if row["score"] < MIN_SCORE:
        return None, "below_threshold"
    if _minutes_after_close(row["recorded_at"], signal_ts) \
            > MAX_LAG_MINUTES:
        return None, "late"
    snap = json.loads(row["premium_detail"]) if row["premium_detail"] \
        else {}
    risk = abs(row["entry"] - row["stop"])
    if not snap.get("fetched_at_utc") or not snap.get("spot") or risk <= 0:
        return None, "no_price"
    if _minutes_after_close(snap["fetched_at_utc"], signal_ts) \
            > MAX_LAG_MINUTES:
        return None, "late"
    day, spot = signal_ts.date(), snap["spot"]
    sign = 1 if row["direction"] == "CALL" else -1
    if sign * (spot - row["stop"]) <= 0 or sign * (row["tp1"] - spot) <= 0:
        return None, "already_resolved"
    entry_at = datetime.fromisoformat(snap["fetched_at_utc"]).astimezone(ET)
    option = option_entry(row, snap, day, entry_at)
    return {"id": row["id"], "symbol": row["symbol"], "session": day,
            "direction": row["direction"], "signal_ts": signal_ts,
            "entry_at": entry_at, "spot": spot, "risk": risk,
            "priced": option is not None, **(option or {})}, None


def select_trades(rows):
    """One position at a time across the three ETFs.

    Returns (trades, reasons): reasons counts every signal once.
    """
    order = {s: i for i, s in enumerate(SYMBOLS)}
    rows = sorted((r for r in rows if r["symbol"] in order),
                  key=lambda r: (datetime.fromisoformat(r["signal_ts"]),
                                 order[r["symbol"]]))
    trades, reasons, busy_until = [], {}, None
    for row in rows:
        trade, reason = candidate(row)
        if trade and busy_until and trade["entry_at"] < busy_until:
            trade, reason = None, "position_open"
        reasons[reason or "trade"] = reasons.get(reason or "trade", 0) + 1
        if not trade:
            continue
        if row["status"] == "open":
            trade["status"] = "open"
            busy_until = _close_dt(trade["session"])
        else:
            sign = 1 if row["direction"] == "CALL" else -1
            exit_price = row["entry"] + sign * trade["risk"] \
                * row["r_multiple"]
            # Bars give a level's bar, not its minute: use the bar end.
            exit_at = max(datetime.fromisoformat(row["outcome_ts"])
                          + timedelta(minutes=BAR_MINUTES),
                          trade["entry_at"])
            trade["status"], trade["exit_at"] = row["status"], exit_at
            gross = sign * (exit_price - trade["spot"]) / trade["risk"]
            cost = MOVE_COST * trade["spot"] / trade["risk"]
            trade["gross_r"] = gross
            trade["move_r"] = gross - cost
            trade["move_stress_r"] = gross - STRESS * cost
            if trade["priced"]:
                trade["option_r"], trade["premium_return"] = option_result(
                    trade, exit_price, exit_at)
                trade["option_stress_r"] = option_result(
                    trade, exit_price, exit_at, STRESS)[0]
            busy_until = exit_at
        trades.append(trade)
    return trades, reasons


# --------------------------------------------------------------------------- #
# Sessions and decision
# --------------------------------------------------------------------------- #

def session_coverage(day, run_stamps):
    """Share of 5-minute slots, 09:50 to 30 min before close, scanned."""
    first, last = 9 * 60 + 50, session_close_minutes(day) - 30
    seen = set()
    for stamp in run_stamps:
        at = datetime.fromisoformat(stamp).astimezone(ET)
        minutes = at.hour * 60 + at.minute
        if at.date() == day and first <= minutes < last:
            seen.add(minutes // BAR_MINUTES)
    return len(seen) / ((last - first) // BAR_MINUTES)


def t_stat(values):
    if len(values) < 2:
        return None
    spread = statistics.stdev(values)
    if spread == 0:
        return None
    return statistics.fmean(values) / (spread / math.sqrt(len(values)))


def look_result(daily, stress):
    """One question at one look: numbers plus whether it clears."""
    t = t_stat(daily)
    out = {"total_r": round(sum(daily), 3),
           "mean_daily_r": round(statistics.fmean(daily), 4),
           "t": None if t is None else round(t, 3),
           "total_without_best_2_days": round(sum(sorted(daily)[:-2]), 3),
           "total_at_double_cost": round(sum(stress), 3)}
    out["clears"] = bool(t is not None and t >= BOUNDARY
                         and out["total_without_best_2_days"] > 0
                         and out["total_at_double_cost"] > 0)
    return out


def evaluate(rows, coverage, today, show_running=False):
    """Full report. coverage: {session date: share of passes seen}.

    Only the first 80, 160 and 240 counted sessions are ever judged,
    so running this more often cannot change a verdict.
    """
    in_test = {d: share for d, share in coverage.items()
               if START_DATE <= d < today}
    counted = sorted(d for d, s in in_test.items() if s >= MIN_COVERAGE)
    by_day = {d: [] for d in counted}
    for row in rows:
        day = date.fromisoformat(row["signal_ts"][:10])
        if row["symbol"] in SYMBOLS and day in by_day:
            by_day[day].append(row)
    results = {d: select_trades(by_day[d]) for d in counted}

    def daily(days, key):
        return [sum(t.get(key, 0.0) for t in results[d][0]) for d in days]

    def tally(days):
        """(reason counts, share with ETF price, share with option)."""
        reasons = {}
        for d in days:
            for key, n in results[d][1].items():
                reasons[key] = reasons.get(key, 0) + n
        timely = sum(n for k, n in reasons.items()
                     if k not in ("late", "below_threshold"))
        trades = [t for d in days for t in results[d][0]]
        return (reasons,
                round(1 - reasons.get("no_price", 0) / timely, 3)
                if timely else 0.0,
                round(sum(t["priced"] for t in trades) / len(trades), 3)
                if trades else 0.0)

    reasons, etf_share, option_share = tally(counted)
    report = {"definition_version": DEFINITION_VERSION,
              "start_date": START_DATE.isoformat(),
              "sessions_counted": len(counted),
              "sessions_excluded_low_coverage": sorted(
                  d.isoformat() for d, s in in_test.items()
                  if s < MIN_COVERAGE),
              "signals": reasons, "etf_priced_share": etf_share,
              "option_priced_share": option_share,
              "move": "COLLECTING" if counted else "NOT_STARTED",
              "option": "WAITING_FOR_MOVE", "looks": [],
              "next_look": None}
    for size in LOOKS:
        if len(counted) < size:
            report["next_look"] = size
            break
        days = counted[:size]
        if any(t["status"] == "open" for d in days for t in results[d][0]):
            report["next_look"], report["blocked_by_open_signals"] = \
                size, True
            break
        _, etf_share, option_share = tally(days)
        look = {"sessions": size, "etf_priced_share": etf_share,
                "option_priced_share": option_share,
                "move": look_result(daily(days, "move_r"),
                                    daily(days, "move_stress_r")),
                "option": look_result(daily(days, "option_r"),
                                      daily(days, "option_stress_r"))}
        report["looks"].append(look)
        last = size == LOOKS[-1]
        if report["move"] != "PASS":
            if etf_share < MIN_PRICED:
                report["move"] = "INVALID"
            elif look["move"]["clears"]:
                report["move"] = "PASS"
            elif look["move"]["total_r"] <= 0:
                report["move"] = "STOP"
            else:
                report["move"] = "INCONCLUSIVE" if last else "CONTINUE"
        if report["move"] in ("INVALID", "STOP", "INCONCLUSIVE"):
            report["option"] = "NOT_JUDGED"
            break
        if report["move"] == "PASS":
            if option_share < MIN_PRICED:
                report["option"] = "INVALID"
                break
            if look["option"]["clears"]:
                report["option"] = "PASS"
                break
            report["option"] = "NOT_SHOWN" if last else "CONTINUE"
    if show_running:
        trades = [t for d in counted for t in results[d][0]
                  if "move_r" in t]
        report["running_not_a_verdict"] = {"trades": len(trades), **{
            key: round(statistics.fmean(t[key] for t in trades
                                        if key in t), 4)
            if any(key in t for t in trades) else None
            for key in ("gross_r", "move_r", "option_r",
                        "premium_return")}}
    return report


# --------------------------------------------------------------------------- #
# Ledger access: read-only
# --------------------------------------------------------------------------- #

def load(db_path):
    """(forward ETF rows, {session: coverage}) without writing."""
    if not os.path.exists(db_path):
        raise FileNotFoundError(db_path)
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        marks = ",".join("?" * len(SYMBOLS))
        rows = [dict(r) for r in conn.execute(
            f"SELECT * FROM signals WHERE mode='forward' AND symbol IN "
            f"({marks}) AND substr(signal_ts,1,10)>=?",
            (*SYMBOLS, START_DATE.isoformat()))]
        # A pass counts only if all three ETFs were fetched in it.
        runs = [r[0] for r in conn.execute(
            f"SELECT run_at FROM data_quality WHERE symbol IN ({marks}) "
            f"AND status!='error' AND run_at>=? GROUP BY run_at "
            f"HAVING COUNT(DISTINCT symbol)=?",
            (*SYMBOLS, START_DATE.isoformat(), len(SYMBOLS)))]
    finally:
        conn.close()
    by_day = {}
    for stamp in runs:
        by_day.setdefault(
            datetime.fromisoformat(stamp).astimezone(ET).date(),
            []).append(stamp)
    today, day, coverage = datetime.now(ET).date(), START_DATE, {}
    while day < today:             # sessions with no passes at all too
        if _is_session_day(day):
            coverage[day] = session_coverage(day, by_day.get(day, []))
        day += timedelta(days=1)
    return rows, coverage


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--show-running", action="store_true",
                    help="also print running results between looks; "
                         "they are not a verdict")
    args = ap.parse_args(argv)
    rows, coverage = load(args.db)
    report = evaluate(rows, coverage, datetime.now(ET).date(),
                      args.show_running)
    report["generated_at_utc"] = datetime.now(timezone.utc).isoformat()
    if args.json:
        print(json.dumps(report, indent=2))
        return 0
    print(f"{report['definition_version']}: move {report['move']}, "
          f"option {report['option']}")
    print(f"Sessions counted: {report['sessions_counted']}"
          f" (next look at {report['next_look'] or '-'});"
          f" excluded for low coverage: "
          f"{len(report['sessions_excluded_low_coverage'])}")
    print("Signals: " + (", ".join(
        f"{k} {v}" for k, v in sorted(report["signals"].items()))
        or "none"))
    for look in report["looks"]:
        print(f"Look {look['sessions']}: " + "; ".join(
            f"{k} {look[k]['total_r']:+.2f}R, t={look[k]['t']}"
            for k in ("move", "option")))
    if "running_not_a_verdict" in report:
        print("Running, not a verdict: "
              + json.dumps(report["running_not_a_verdict"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
