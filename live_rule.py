"""The live space's pass/fail rule. Reads only; records nothing.

Rule, reasons and limits: docs/live-space-rule.md, fixed on 2026-12-31
before the first counted session. v2 differs from v1 only in the trades
it judges: the next expiry, and one position per ETF. Changing a number
here means a new version and a new start date.
"""
import math
import sqlite3
import statistics
import urllib.parse
from datetime import date, datetime, timedelta, timezone

import live_forward as lf
import live_paper as lp

RULE_VERSION = "live_rule_v2_2027-01-04"
PAPER_VERSION = "live_paper_v2_2026-12-31"   # the trades it judges
START = date(2027, 1, 4)
LOOKS = (40, 80, 160, 240)      # counted sessions; the first can only stop
FIRST_PASS_LOOK = 80
BOUNDARY = 2.289                # Pocock, three looks, two-sided 5%
MIN_COVERAGE = 0.80             # bars received in time, per session
MIN_PRICED = 0.80               # usable signals that had a live price
MAX_BAR_DELAY = 5               # minutes after the bar's close
STRICT_USD = 2.0                # one cent per share, each side
FIRST_BAR = 9 * 60 + 45         # starts; it closes at 09:50 ET
MISSING = ("no_live_option", "no_price")
UTC = timezone.utc


def _read(path, query, args=()):
    conn = sqlite3.connect(f"file:{urllib.parse.quote(path)}?mode=ro",
                           uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(query, args)]
    finally:
        conn.close()


def slots(day):
    """Bar starts whose close is 09:50 to 30 minutes before the close."""
    last = lf.session_close_minutes(day) - 30 - lf.BAR_MINUTES
    return range(FIRST_BAR, last + 1, lf.BAR_MINUTES)


def received(rows):
    """{session: {bar start: ETFs whose bar was received in time}}."""
    got = {}
    for row in rows:
        if row["symbol"] not in lp.TRADED or row["status"] == "error" \
                or not row["last_bar_ts"]:
            continue
        bar = datetime.fromisoformat(row["last_bar_ts"]).astimezone(lf.ET)
        closed = bar + timedelta(minutes=lf.BAR_MINUTES)
        if datetime.fromisoformat(row["run_at"]) - closed \
                <= timedelta(minutes=MAX_BAR_DELAY):
            got.setdefault(bar.date(), {}).setdefault(
                bar.hour * 60 + bar.minute, set()).add(row["symbol"])
    return got


def coverage(rows):
    """{session: share of its bars received in time for SPY and QQQ}."""
    return {day: sum(len(bars.get(slot, ())) == len(lp.TRADED)
                     for slot in slots(day)) / len(slots(day))
            for day, bars in received(rows).items()}


def usd(trade):
    """Result as recorded; without an exit price the cost is lost."""
    return trade["pnl_usd"] if trade["status"] == "closed" \
        else lp.result(trade["entry_ask"], 0)[0]


def strict_usd(trade):
    """The same trade under the strict count."""
    age = trade["exit_age_s"]
    priced = trade["status"] == "closed" and age is not None \
        and age <= lp.MAX_QUOTE_AGE
    return (usd(trade) if priced
            else lp.result(trade["entry_ask"], 0)[0]) - STRICT_USD


def look(size, counted, trades, signals):
    """One look at the first `size` counted sessions."""
    days = counted[:size]
    chosen = set(days)
    daily = dict.fromkeys(days, 0.0)
    strict = dict.fromkeys(days, 0.0)
    for trade in trades:
        day = trade["day"]
        if day in chosen:
            daily[day] += usd(trade)
        if day <= days[-1]:          # sessions not counted are added here
            strict[day] = strict.get(day, 0.0) + strict_usd(trade)
    kinds = [s["timing"] if s["timing"] == "no_price" else s["decision"]
             for s in signals if s["day"] in chosen]
    opened = kinds.count("opened")
    wanted = opened + sum(kinds.count(m) for m in MISSING)
    total, spread = sum(daily.values()), statistics.stdev(daily.values())
    t = statistics.fmean(daily.values()) / (spread / math.sqrt(size)) \
        if spread else None
    left = sum(sorted(strict.values())[:-2])
    if wanted and opened / wanted < MIN_PRICED:
        result = "INVALID"
    elif round(total, 2) <= 0:
        result = "STOP"
    elif size >= FIRST_PASS_LOOK and t is not None and t >= BOUNDARY \
            and round(left, 2) > 0:
        result = "PASS"
    else:
        result = "INCONCLUSIVE" if size == LOOKS[-1] else "CONTINUE"
    return {"sessions": size, "last_session": days[-1].isoformat(),
            "result": result,
            "trades": sum(trade["day"] in chosen for trade in trades),
            "total_usd": round(total, 2),
            "t": None if t is None else round(t, 3),
            "strict_total_usd": round(left, 2),
            "priced_share": round(opened / wanted, 3) if wanted else None}


def evaluate(ledger, paper, today):
    """Verdict so far. Only finished sessions before `today` are used."""
    since = START.isoformat()
    signals = [s for s in _read(
        paper, "SELECT symbol,signal_ts,definition_version,timing,decision "
        "FROM signals WHERE signal_ts>=?", (since,))
        if s["symbol"] in lp.TRADED]
    trades = _read(paper, "SELECT * FROM positions WHERE signal_ts>=?",
                   (since,))
    for row in signals + trades:
        row["day"] = datetime.fromisoformat(row["signal_ts"]).date()
    # Other rules in the data end this count where they begin.
    changed = min((s["day"] for s in signals
                   if s["definition_version"] != PAPER_VERSION),
                  default=None)
    end = min(today, changed) if changed else today
    shares = {day: share for day, share in coverage(_read(
        ledger, "SELECT run_at,symbol,status,last_bar_ts FROM data_quality "
        "WHERE last_bar_ts>=?", (since,))).items() if START <= day < end}
    counted = sorted(d for d, s in shares.items() if s >= MIN_COVERAGE)
    past, day = [], START
    while day < end:
        if lf._is_session_day(day):
            past.append(day)
        day += timedelta(days=1)
    out = {"rule": RULE_VERSION, "verdict": "COLLECTING",
           "counted_sessions": len(counted),
           "not_counted": [d.isoformat() for d in past
                           if d not in set(counted)],
           "next_look": None, "waiting_for_open_trade": False,
           "rules_changed_on": changed.isoformat() if changed else None,
           "looks": []}
    for size in LOOKS:
        if len(counted) < size:
            out["next_look"] = size
            break
        if any(t["status"] == "open" and t["day"] <= counted[size - 1]
               for t in trades):
            out["next_look"], out["waiting_for_open_trade"] = size, True
            break
        out["looks"].append(look(size, counted, trades, signals))
        out["verdict"] = out["looks"][-1]["result"]
        if out["verdict"] != "CONTINUE":
            break
    return out


MEANING = {
    "COLLECTING": "No look has been reached yet.",
    "CONTINUE": "Positive but not clear. Wait for the next look.",
    "PASS": "Real money may be considered, one contract per trade, once "
            "size, daily-loss limit and exits are written down.",
    "STOP": "The total is zero or negative. End the test; no real money.",
    "INCONCLUSIVE": "No demonstrated edge after 240 sessions. No real money.",
    "INVALID": "Too many live prices were missing. No verdict; fix the data "
               "and start again with a new version."}


def text(out):
    lines = [f"{out['verdict']}: {MEANING[out['verdict']]}",
             f"Rule:             {out['rule']}, from {START}",
             f"Counted sessions: {out['counted_sessions']}"
             + (f", next look at {out['next_look']}"
                if out["next_look"] else "")]
    if out["not_counted"]:
        lines.append(f"Not counted:      {len(out['not_counted'])} "
                     f"({', '.join(out['not_counted'][-5:])})")
    if out["waiting_for_open_trade"]:
        lines.append("Waiting for an open paper trade to be closed.")
    if out["rules_changed_on"]:
        lines.append(f"The paper rules changed on "
                     f"{out['rules_changed_on']}; this count ended there.")
    for n in out["looks"]:
        t = "none" if n["t"] is None else f"{n['t']:.2f}"
        share = "none" if n["priced_share"] is None \
            else f"{n['priced_share']:.0%}"
        lines.append(
            f"Look at {n['sessions']} ({n['last_session']}): {n['result']}, "
            f"{n['trades']} trades, {n['total_usd']:+.2f} USD, t {t}, "
            f"strict {n['strict_total_usd']:+.2f} USD, "
            f"live prices {share}")
    return "\n".join(lines)
