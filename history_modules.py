#!/usr/bin/env python3
"""The module ledger on past sessions. Rule and results: docs/modules.md

    python3 history_modules.py A       # 2024-02-05 to 2025-05-30
    python3 history_modules.py C       # 2026-10-07 to 2026-12-30
    python3 history_modules.py A 15    # one timeframe: 1, 5 or 15 minutes

Part B is sealed (docs/history-test.md): no session of it is scanned.
Bars come from the same kept downloads as history_replay.py; the entries
and results come from module_ledger.py, unchanged, so the tables can be
set beside the ones `submoa modules` prints from live sessions.
"""
import bisect
import sys
from datetime import datetime, timedelta

import context
import history_replay as hr
import live_paper as lp
import module_ledger as ml

OPEN_PARTS = ("A", "C")
MONTH = timedelta(days=31)      # behind a session on 5 and 15 minutes
BEHIND = 4                      # sessions behind one on 1 minute: what
#                                 Yahoo gives the live space


def _cut(bars, stamps, since, until):
    return bars[bisect.bisect_left(stamps, since):
                bisect.bisect_left(stamps, until)]


def entries(five, days, minutes=5, ones=None, others=()):
    """Closed module entries of these sessions, each scanned as live:
    with what the live space has behind it and nothing after it.

    `five` are the ETF's 5-minute bars, `ones` its 1-minute bars when
    `minutes` is 1, `others` the other ETFs' 5-minute bars.
    """
    stamps = [bar.ts for bar in five]
    theirs = [(bars, [bar.ts for bar in bars]) for bars in others]
    fine = [bar.ts for bar in ones or ()]
    known = sorted({bar.ts.date() for bar in five})
    out = []
    for day in days:
        close = hr.close_of(day)
        since = datetime(day.year, day.month, day.day, tzinfo=hr.ET) - MONTH
        window = _cut(five, stamps, since, close)
        if minutes == 1:
            at = known.index(day)
            if at < BEHIND:
                continue
            first = known[at - BEHIND]
            bars = _cut(ones, fine, datetime(
                first.year, first.month, first.day, tzinfo=hr.ET), close)
        else:
            bars = window if minutes == 5 else context.wider(window, minutes)
        session = [bar for bar in bars if bar.ts.date() == day]
        for fire in ml.fires(bars, day, minutes, window, [
                _cut(b, s, since, close) for b, s in theirs]):
            told = ml.outcome(fire, session, close.hour * 60 + close.minute)
            if told["status"] == "closed":
                out.append({**fire, **told})
    return out


def part(name, minutes=5):
    """Every closed entry of one part and timeframe, both ETFs."""
    start, end = hr.PARTS[name]
    five = {symbol: hr.etf_bars(symbol, "5Min", start - timedelta(days=40),
                                end) for symbol in lp.TRADED}
    out = []
    for symbol in lp.TRADED:
        days = sorted({b.ts.date() for b in five[symbol]
                       if start <= b.ts.date() <= end})
        ones = hr.etf_bars(symbol, "1Min", start.replace(day=1), end) \
            if minutes == 1 else None
        out += [ml.flat(row, symbol) for row in entries(
            five[symbol], days, minutes, ones,
            [bars for other, bars in five.items() if other != symbol])]
    return sorted(out, key=lambda row: row["signal_ts"])


def main(argv):
    frames = [int(arg) for arg in argv[1:] if arg.isdigit()]
    if not argv or argv[0] not in OPEN_PARTS or len(frames) != len(argv) - 1 \
            or set(frames) - set(ml.TIMEFRAMES):
        print(__doc__)
        if argv[:1] == ["B"]:
            print("Part B is sealed.", file=sys.stderr)
        return 2
    start, end = hr.PARTS[argv[0]]
    rows = [row for minutes in frames or ml.TIMEFRAMES
            for row in part(argv[0], minutes)]
    print(ml.text(rows, f"Part {argv[0]}, {start} to {end}"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
