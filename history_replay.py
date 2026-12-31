#!/usr/bin/env python3
"""Replay the live space's rules on past prices. Rule: docs/history-test.md

    python3 history_replay.py check     # do Alpaca's bars give the signals
    python3 history_replay.py A         # part A; B refuses unless A passed

Reads Alpaca's free market data. The two key headers are added by whatever
runs this script, or read from APCA_KEY_ID and APCA_SECRET. Downloads are
kept in HISTORY_DIR, outside the repository.
"""
import bisect
import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

import live_forward as lf
import live_paper as lp
import live_rule as lr
import scanner

VERSION = "history_v1_2026-12-31"
PARTS = {"A": (date(2024, 2, 5), date(2025, 5, 30)),
         "B": (date(2025, 6, 2), date(2026, 9, 30)),
         "C": (date(2026, 10, 7), date(2026, 12, 30))}
HALF_SPREAD = {"SPY": 0.01, "QQQ": 0.02}
LOOK_BACK = 5                   # minutes to an earlier option trade
MIN_SAME, MIN_PRICED, MIN_T = 0.80, 0.95, 2.0
EARLY = lf.EARLY_CLOSE_DATES | {
    date(2024, 7, 3), date(2024, 11, 29), date(2024, 12, 24),
    date(2025, 7, 3), date(2025, 11, 28), date(2025, 12, 24)}
HOST = "https://data.alpaca.markets"
HOME = os.path.expanduser(os.environ.get(
    "HISTORY_DIR", "~/Perplexity/submoa-history"))
ET = lf.ET
MINUTE = timedelta(minutes=1)


# --------------------------------------------------------------------------- #
# Download
# --------------------------------------------------------------------------- #

def ask(path, **query):
    """Every page of one request, as {symbol: [bar]}."""
    headers = {"User-Agent": "submoa/1.0"}
    if os.environ.get("APCA_KEY_ID"):
        headers.update({"APCA-API-KEY-ID": os.environ["APCA_KEY_ID"],
                        "APCA-API-SECRET-KEY": os.environ["APCA_SECRET"]})
    out, token = {}, None
    while True:
        page = dict(query, limit=10000, **({"page_token": token}
                                           if token else {}))
        url = f"{HOST}{path}?{urllib.parse.urlencode(page)}"
        for attempt in range(5):
            time.sleep(0.35)                    # under 200 a minute
            try:
                with urllib.request.urlopen(urllib.request.Request(
                        url, headers=headers), timeout=60) as response:
                    data = json.load(response)
                break
            except urllib.error.HTTPError as exc:
                if exc.code not in (429, 500, 502, 503) or attempt == 4:
                    raise
                time.sleep(15)
        for symbol, bars in (data.get("bars") or {}).items():
            out.setdefault(symbol, []).extend(bars)
        token = data.get("next_page_token")
        if not token:
            return out


def kept(name, make):
    """A download from disk, or made once and stored."""
    path = os.path.join(HOME, name + ".json")
    if not os.path.exists(path):
        os.makedirs(HOME, exist_ok=True)
        data = make()
        with open(path + ".part", "w") as handle:
            json.dump(data, handle)
        os.replace(path + ".part", path)
    with open(path) as handle:
        return json.load(handle)


def when(bar):
    return datetime.fromisoformat(
        bar["t"].replace("Z", "+00:00")).astimezone(ET)


def month(symbol, size, first):
    """One calendar month of ETF bars, up to the last session of part C.
    The free plan refuses a request that reaches into today."""
    after = (first + timedelta(days=32)).replace(day=1)
    return kept(f"{symbol}-{size}-{first:%Y-%m}", lambda: ask(
        "/v2/stocks/bars", symbols=symbol, timeframe=size, feed="sip",
        adjustment="raw", start=first.isoformat(),
        end=min(after - timedelta(days=1), PARTS["C"][1]).isoformat(),
    ).get(symbol, []))


def etf_bars(symbol, size, start, end):
    """Regular-session bars from start to end."""
    out, first = [], start.replace(day=1)
    while first <= end:
        for raw in month(symbol, size, first):
            at = when(raw)
            if start <= at.date() <= end and regular(at):
                out.append(scanner.Bar(at, raw["o"], raw["h"], raw["l"],
                                       raw["c"], raw["v"]))
        first = (first + timedelta(days=32)).replace(day=1)
    return sorted(out, key=lambda bar: bar.ts)


def option_bars(day, names):
    """{contract: {minute start: (first, last trade)}} for one session."""
    raw = kept(f"options-{day}", lambda: ask(
        "/v1beta1/options/bars", symbols=",".join(sorted(names)),
        timeframe="1Min", start=f"{day}T13:00:00Z",
        end=f"{day}T22:00:00Z")) if names else {}
    return {name: {when(b): (b["o"], b["c"]) for b in bars}
            for name, bars in raw.items()}


# --------------------------------------------------------------------------- #
# Replay
# --------------------------------------------------------------------------- #

def close_of(day):
    hour = 13 if day in EARLY else 16
    return datetime(day.year, day.month, day.day, hour, tzinfo=ET)


def regular(at):
    return at.hour * 60 + at.minute >= 9 * 60 + 30 and at < close_of(at.date())


def signals(bars, days):
    """The scanner on each session with the month before it, as live."""
    stamps, out = [bar.ts for bar in bars], []
    for day in days:
        since = datetime(day.year, day.month, day.day, tzinfo=ET) \
            - timedelta(days=31)
        window = bars[bisect.bisect_left(stamps, since):
                      bisect.bisect_left(stamps, close_of(day))]
        out += [s for s in scanner.scan(window, scanner.Config())
                if s.ts.date() == day]
    return out


def leave(sig, minutes, opened, end):
    """(minute of the check that sells, why). `minutes`: start -> bar."""
    sign, at = 1 if sig.direction == "CALL" else -1, opened
    high = low = None
    while at + MINUTE < end:
        bar = minutes.get(at)
        if bar:
            high = max(bar.high, high if high is not None else bar.high)
            low = min(bar.low, low if low is not None else bar.low)
            if sign * (bar.close - sig.tp1) >= 0:
                return at + MINUTE, "TP1"
            if sign * (bar.close - sig.stop) <= 0:
                return at + MINUTE, "SL"
        if at.minute % 5 == 4:                  # a 5-minute bar is complete
            if high is not None:
                worst, best = (low, high) if sign > 0 else (high, low)
                if sign * (worst - sig.stop) <= 0:
                    return at + MINUTE, "SL"
                if sign * (best - sig.tp1) >= 0:
                    return at + MINUTE, "TP1"
            high = low = None
        at += MINUTE
    return end, "TIME"


def plan(symbol, found, minutes):
    """Trades the rules open, with entry and exit minutes, unpriced."""
    out, busy = [], None
    for sig in found:
        opened = sig.ts + timedelta(minutes=lf.BAR_MINUTES)
        end = close_of(sig.ts.date()) \
            - timedelta(minutes=lp.EXIT_BEFORE_CLOSE)
        if opened >= end or (busy and opened < busy):
            continue
        busy, why = leave(sig, minutes, opened, end)
        out.append({"symbol": symbol, "day": sig.ts.date(),
                    "direction": sig.direction, "strike": round(sig.entry),
                    "opened": opened, "closed": busy, "why": why})
    return out


def contract(trade, expires):
    return f"{trade['symbol']}{expires:%y%m%d}{trade['direction'][0]}" \
        f"{trade['strike'] * 1000:08d}"


def price(trades, at):
    """Mid of the minute's first and last trade, or the last one before."""
    if at in trades:
        return sum(trades[at]) / 2
    for back in range(1, LOOK_BACK + 1):
        if at - back * MINUTE in trades:
            return trades[at - back * MINUTE][1]
    return None


def settle(trade, trades):
    """USD for one contract, or None without an entry price."""
    half = HALF_SPREAD[trade["symbol"]]
    start, stop = price(trades, trade["opened"]), \
        price(trades, trade["closed"])
    if start is None:
        return None
    return lp.result(start + half,
                     0 if stop is None else max(stop - half, 0))[0]


# --------------------------------------------------------------------------- #
# Verdict
# --------------------------------------------------------------------------- #

def judge(days, trades, same):
    """The table in docs/history-test.md, in its order."""
    priced = [t for t in trades if t["usd"] is not None]
    daily = dict.fromkeys(days, 0.0)
    strict = dict.fromkeys(days, 0.0)
    for trade in priced:
        daily[trade["day"]] += trade["usd"]
        strict[trade["day"]] += trade["usd"] - lr.STRICT_USD
    total, spread = sum(daily.values()), statistics.stdev(daily.values())
    t = total / len(days) / (spread / math.sqrt(len(days))) if spread else 0
    left = sum(sorted(strict.values())[:-2])
    share = len(priced) / len(trades) if trades else 0
    if same < MIN_SAME or share < MIN_PRICED:
        result = "INVALID"
    elif round(total, 2) <= 0:
        result = "AGAINST"
    elif t >= MIN_T and round(left, 2) > 0:
        result = "SUPPORTED"
    else:
        result = "UNCLEAR"
    return {"version": VERSION, "result": result, "sessions": len(days),
            "trades": len(priced), "priced_share": round(share, 3),
            "same_signals": round(same, 3), "total_usd": round(total, 2),
            "usd_per_trade": round(total / len(priced), 2) if priced else None,
            "usd_per_session": round(total / len(days), 2),
            "session_error": round(spread / math.sqrt(len(days)), 2),
            "t": round(t, 2), "strict_total_usd": round(left, 2)}


def part(name):
    """(session days, trades with results) of one part."""
    start, end = PARTS[name]
    found, minutes, every = {}, {}, set()
    for symbol in lp.TRADED:
        bars = etf_bars(symbol, "5Min", start - timedelta(days=40),
                        end + timedelta(days=7))
        every |= {bar.ts.date() for bar in bars}
        found[symbol] = signals(bars, sorted(
            {b.ts.date() for b in bars if start <= b.ts.date() <= end}))
        minutes[symbol] = {bar.ts: bar for bar in etf_bars(
            symbol, "1Min", start, end)}
    every = sorted(every)
    days = [day for day in every if start <= day <= end]
    after = dict(zip(every, every[1:]))
    trades = [t for s in lp.TRADED for t in plan(s, found[s], minutes[s])]
    for day in days:
        todays = [t for t in trades if t["day"] == day]
        quotes = option_bars(day, {contract(t, e) for t in todays
                                   for e in (day, after[day])})
        for t in todays:
            t["usd"] = settle(t, quotes.get(contract(t, after[day]), {}))
            t["same_day_usd"] = settle(t, quotes.get(contract(t, day), {}))
    return days, trades


def same_signals():
    """Share of the signals from Yahoo's bars that Alpaca's bars repeat."""
    start, end = PARTS["C"]
    hits = total = 0
    for symbol in lp.TRADED:
        yahoo = kept(f"yahoo-{symbol}", lambda s=symbol: [
            {"t": b.ts.isoformat(), "o": b.open, "h": b.high, "l": b.low,
             "c": b.close, "v": b.volume} for b in lf._fetch_yahoo_bars(
                 s, "5m", "60d")])
        theirs = [scanner.Bar(when(b), b["o"], b["h"], b["l"], b["c"], b["v"])
                  for b in yahoo if regular(when(b))]
        # The first month is warm-up; compare the sessions after it.
        first = theirs[0].ts.date() + timedelta(days=31)
        days = sorted({b.ts.date() for b in theirs
                       if max(first, start) <= b.ts.date() <= end})
        ours = etf_bars(symbol, "5Min", start - timedelta(days=40), end)
        a, b = ({(s.ts, s.direction) for s in signals(bars, days)}
                for bars in (theirs, ours))
        hits, total = hits + len(a & b), total + len(a)
        print(f"{symbol}: {len(days)} sessions, Yahoo {len(a)} signals, "
              f"Alpaca {len(b)}, the same {len(a & b)}")
    return hits / total if total else 0


def main(argv):
    if argv == ["check"]:
        print(f"The same: {same_signals():.0%} (at least {MIN_SAME:.0%})")
        return 0
    if len(argv) != 1 or argv[0] not in ("A", "B"):
        print(__doc__)
        return 2
    name, verdict = argv[0], os.path.join(HOME, "verdict-{}.json")
    if name == "B":
        try:
            with open(verdict.format("A")) as handle:
                if json.load(handle)["result"] != "SUPPORTED":
                    raise ValueError
        except (OSError, ValueError):
            print("Part B is sealed: part A is not SUPPORTED",
                  file=sys.stderr)
            return 1
    if os.path.exists(verdict.format(name)):
        print("Already judged. A part is judged once:", file=sys.stderr)
        with open(verdict.format(name)) as handle:
            print(handle.read())
        return 1
    days, trades = part(name)
    out = judge(days, trades, same_signals())
    out["at"] = datetime.now(timezone.utc).isoformat()
    with open(os.path.join(HOME, f"trades-{name}.json"), "w") as handle:
        json.dump(trades, handle, default=str)
    with open(verdict.format(name), "w") as handle:
        json.dump(out, handle, indent=1)
    print(json.dumps(out, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
