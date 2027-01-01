"""Frozen Form 4 rule. Dates and times are New York exchange dates.

The only price screen is on the session known when the filing arrived.
An extreme move during a hold is not a reason to exit the day before.
See docs/audits/round4-search-2027-01-01.md, error 1. The entry open,
not that day's eventual close, determines whether we could enter.
"""
import math
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from zoneinfo import ZoneInfo

DEFINITION = "insider_v1_2027-01-04"
START = date(2027, 1, 4)
MIN_USD = 100_000
HOLD = 60
MIN_PRICE = 5
MIN_DOLLAR_VOLUME = 5_000_000
COST_BP = 10
COST_BP_CHEAP = 20
ET = ZoneInfo("America/New_York")
DAY = timedelta(days=1)


def _yes(value):
    return str(value).lower() in ("1", "true", "yes")


def _any(flags):
    """Missing tags are unknown, not negative findings."""
    return True if any(flags) else None if None in flags else False


def purchases(parsed):
    """All positive purchases, even if one filing alone is below $100k."""
    if not parsed or parsed.get("form") != "4":
        return []
    owner = next((o for o in parsed["owners"]
                  if _yes(o.get("officer")) or _yes(o.get("director"))),
                 None)
    if not owner or not owner.get("cik"):
        return []
    role = "/".join(r for r in ("Officer", "Director")
                    if _yes(owner.get(r.lower())))
    out = []
    for i, item in enumerate(parsed["trades"]):
        if item.get("code") != "P" or item.get("acquired") not in ("A", True):
            continue
        try:
            shares = Decimal(str(item.get("shares")))
            price = Decimal(str(item.get("price")))
            if not all(x.is_finite() and x > 0 for x in (shares, price)):
                continue
            usd = shares * price
            if not math.isfinite(float(usd)):
                continue
        except (InvalidOperation, OverflowError):
            continue
        direct = item.get("direct")
        indirect = None if direct in (None, "") else direct in ("I", False)
        out.append({
            "accession": parsed["accession"], "line": i,
            "filed": parsed["filed"], "accepted": parsed.get("accepted"),
            "issuer_cik": parsed["issuer_cik"], "issuer": parsed.get("issuer"),
            "symbol": (parsed.get("symbol") or "").strip().upper() or None,
            "symbol_raw": parsed.get("symbol_raw", parsed.get("symbol")),
            "owner_cik": str(owner["cik"]).zfill(10),
            "buyer": owner.get("name"), "role": role,
            "title": owner.get("title"), "indirect": indirect,
            "plan": parsed.get("plan"), "usd": float(usd),
            "shares": str(shares), "price": str(price),
            "day": item.get("day"), "security": item.get("security"),
        })
    return out


def signals(purchases):
    """Sum by buyer. Ties go to the lower owner CIK, then accession."""
    groups = defaultdict(lambda: defaultdict(dict))
    for p in purchases:
        issuer = p["issuer_cik"] or p["symbol"]
        rows = groups[p["filed"], issuer, p["symbol"]][p["owner_cik"]]
        rows[p["accession"], p["line"]] = p
    result = {}
    best = {}
    for (day, issuer, symbol), owners in groups.items():
        for owner in sorted(owners):
            rows = list(owners[owner].values())
            value = sum(Decimal(r["price"]) * Decimal(r["shares"])
                        for r in rows)
            if value < MIN_USD:
                continue
            key = day, issuer
            p = min(rows, key=lambda r: (r["accession"], r["line"]))
            # Rank on the exact total, not a rounded display float.
            rank = -value, owner, p["accession"], p["line"]
            if key in best and best[key] <= rank:
                continue
            best[key] = rank
            times = [r.get("accepted") for r in rows]
            result[key] = dict(
                p, usd=float(value), transactions=len(rows),
                accepted=max(times) if all(times) else None,
                indirect=_any([r.get("indirect") for r in rows]),
                plan=_any([r.get("plan") for r in rows]),
                accessions=sorted({r["accession"] for r in rows}))
    return list(result.values())


def _observed(day):
    if day.weekday() == 5:
        return day - DAY
    return day + DAY if day.weekday() == 6 else day


@lru_cache(maxsize=64)
def _holidays(year):
    """NYSE regular holidays, including Good Friday (Gregorian Easter)."""
    a, century = year % 19, year // 100
    b = (century - (century + 8) // 25 + 1) // 3
    h = (19 * a + century - century // 4 - b + 15) % 30
    y = year % 100
    k = (32 + 2 * (century % 4) + 2 * (y // 4) - h - y % 4) % 7
    easter = h + k - 7 * ((a + 11 * h + 22 * k) // 451) + 114
    friday = date(year, easter // 31, easter % 31 + 1) - 2 * DAY
    fixed = {(7, 4), (12, 25)}
    if year >= 2022:
        fixed.add((6, 19))
    closed = {_observed(date(year, m, d)) for m, d in fixed}
    # The NYSE does not close on Dec 31 for a Saturday Jan 1.
    closed.update({date(2018, 12, 5), date(2025, 1, 9), friday,
                   _observed(date(year, 1, 1))})
    for m, d, weekday in ((1, 15, 0), (2, 15, 0), (5, 25, 0),
                          (9, 1, 0), (11, 22, 3)):
        first = date(year, m, d)
        closed.add(first + DAY * ((weekday - first.weekday()) % 7))
    return closed


def is_session(day):
    return day.weekday() < 5 and day not in _holidays(day.year)


def at_open(day):
    return datetime(day.year, day.month, day.day, 9, 30, tzinfo=ET)


def at_close(day):
    early = ((day.month, day.day) in ((7, 3), (12, 24)) or
             (day.month == 11 and day.weekday() == 4 and
              23 <= day.day <= 29))
    return at_open(day).replace(hour=13 if early else 16, minute=0)


def session_on(day):
    """Last trading day on or before a filing or calendar date."""
    while not is_session(day):
        day -= DAY
    return day


def entry_day(filed, is_session=is_session):
    day = filed + DAY
    while not is_session(day):
        day += DAY
    return day


def exit_day(entry, is_session=is_session):
    day = entry
    for _ in range(HOLD - 1):
        day = entry_day(day, is_session)
    return day


def eligible(bars, day):
    """Require the 20 sessions through D, not merely the last 20 prints."""
    through = session_on(day)
    detail = {"through": through.isoformat()}
    try:
        by_day = {b.day: b for b in bars if b.day <= through}
        days = [through]
        for _ in range(19):
            days.append(session_on(days[-1] - DAY))
        window = [by_day[d] for d in days]
        last, prev = window[:2]
        if not all(math.isfinite(v) and v > 0 for b in window
                   for v in (b.close, b.volume)):
            return None, dict(detail, reason="invalid price or volume")
        if not all(math.isfinite(v) and v > 0
                   for v in (last.open, last.factor, prev.factor)):
            return None, dict(detail, reason="invalid open or adjustment")
        median = statistics.median(b.close * b.volume for b in window)
        base = prev.close * prev.factor
        gap = last.open * last.factor / base
        move = last.close * last.factor / base
    except (KeyError, AttributeError, TypeError, ValueError, ArithmeticError):
        return None, dict(detail, reason="need 20 complete sessions")
    guard = .5 <= gap <= 1.5 and .5 <= move <= 1.8
    ok = last.close >= MIN_PRICE and median >= MIN_DOLLAR_VOLUME and guard
    return ok, dict(detail, close=last.close, median=median, guard=guard)


def cost_bp(raw_entry_price):
    if raw_entry_price is not None and raw_entry_price < MIN_PRICE:
        return COST_BP_CHEAP
    return COST_BP


def trade_return(entry_bar, exit_bar):
    """Gross and net in basis points. Costs use the unadjusted open."""
    entry = entry_bar.open * entry_bar.factor
    gross = (exit_bar.close * exit_bar.factor / entry - 1) * 10_000
    return gross, gross - cost_bp(entry_bar.open)
