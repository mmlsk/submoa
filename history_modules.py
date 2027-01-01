#!/usr/bin/env python3
"""The module ledger on past sessions. Rule and results: docs/modules.md

    python3 history_modules.py A      # 2024-02-05 to 2025-05-30
    python3 history_modules.py C      # 2026-10-07 to 2026-12-30

Part B is sealed (docs/history-test.md): no session of it is scanned.
Bars come from the same kept downloads as history_replay.py; the entries
and results come from module_ledger.py, unchanged, so the table can be
set beside the one `submoa modules` prints from live sessions.
"""
import bisect
import sys
from datetime import datetime, timedelta

import history_replay as hr
import live_paper as lp
import module_ledger as ml

OPEN_PARTS = ("A", "C")


def entries(bars, days):
    """Closed module entries of these sessions, each scanned as live:
    with the month before it and nothing after it."""
    stamps, out = [bar.ts for bar in bars], []
    for day in days:
        close = hr.close_of(day)
        since = datetime(day.year, day.month, day.day, tzinfo=hr.ET) \
            - timedelta(days=31)
        window = bars[bisect.bisect_left(stamps, since):
                      bisect.bisect_left(stamps, close)]
        session = [bar for bar in window if bar.ts.date() == day]
        for fire in ml.fires(window, day):
            told = ml.outcome(fire, session, close.hour * 60 + close.minute)
            if told["status"] == "closed":
                out.append({**fire, **told, "regime": fire["regime"]["label"]})
    return out


def part(name):
    """Every closed entry of one part, both ETFs."""
    start, end = hr.PARTS[name]
    out = []
    for symbol in lp.TRADED:
        bars = hr.etf_bars(symbol, "5Min", start - timedelta(days=40), end)
        days = sorted({b.ts.date() for b in bars
                       if start <= b.ts.date() <= end})
        out += [{**row, "symbol": symbol} for row in entries(bars, days)]
    return sorted(out, key=lambda row: row["signal_ts"])


def main(argv):
    if len(argv) != 1 or argv[0] not in OPEN_PARTS:
        print(__doc__)
        if argv == ["B"]:
            print("Part B is sealed.", file=sys.stderr)
        return 2
    start, end = hr.PARTS[argv[0]]
    print(ml.text(part(argv[0]), f"Part {argv[0]}, {start} to {end}"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
