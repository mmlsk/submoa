"""What the score cannot see: the other ETFs, unusual volume, the calendar.

Three modules of their own, on 5-minute bars, and two notes stored with
every module entry. Rules and results: docs/modules.md. Records only.

    rvol_orb   the first bar of the session on unusual volume
    all_agree  every ETF turns to the same side of its open and its VWAP
    event_orb  the first bar after a scheduled release reaches the session

Everything uses completed bars up to its own bar and nothing after it.
"""
import statistics
from datetime import timedelta

import events
import scanner

DEFINITION = "context_v1_2027-01-01"
MODULES = ("rvol_orb", "all_agree", "event_orb")
OPEN = 9 * 60 + 30
BASE = 5                # minutes of the bars everything here is read from
RVOL_DAYS = 14          # sessions behind the usual first-bar volume
MIN_DAYS = 10           # fewer earlier sessions: the module stays silent
UNUSUAL = 1.0           # first-bar volume / its usual, as published


def _minute(ts):
    return ts.hour * 60 + ts.minute


def wider(bars, minutes, base=BASE):
    """Completed bars of `minutes`, built from bars of `base` minutes.

    Buckets start at 09:30. A bucket that lacks one of its bars, because
    it is still forming or a bar never arrived, is left out.
    """
    groups = {}
    for bar in bars:
        start = bar.ts - timedelta(minutes=(_minute(bar.ts) - OPEN) % minutes)
        groups.setdefault(start, []).append(bar)
    return [scanner.Bar(start, group[0].open, max(b.high for b in group),
                        min(b.low for b in group), group[-1].close,
                        sum(b.volume for b in group))
            for start, group in groups.items()
            if len(group) == minutes // base]


def known_at(ts, minutes):
    """Start of the newest 5-minute bar complete when this bar closed."""
    end = ts + timedelta(minutes=minutes)
    return end - timedelta(minutes=_minute(end) % BASE + BASE)


def sides(bars, day):
    """{bar start: +1, -1 or 0} for one session of 5-minute bars.

    +1 when the bar closes above both the session's open and its VWAP,
    -1 when below both, 0 otherwise.
    """
    vwap = scanner.vwap_series(bars)[0]
    out, first = {}, None
    for bar, average in zip(bars, vwap):
        if bar.ts.date() != day:
            continue
        first = bar.open if first is None else first
        out[bar.ts] = 1 if bar.close > max(first, average) else \
            -1 if bar.close < min(first, average) else 0
    return out


def together(own, others, day):
    """{bar start: side all ETFs share, or 0} and the others' sides.

    An ETF without a bar at that time has no say, and with no other ETF
    there is nothing to agree with.
    """
    mine = sides(own, day)
    theirs = [sides(bars, day) for bars in others]
    shared = {}
    for ts, side in mine.items():
        seen = [other[ts] for other in theirs if ts in other]
        shared[ts] = side if side and seen and all(
            s == side for s in seen) else 0
    return shared, theirs


def note(ts, minutes, direction, theirs):
    """What is stored with an entry: the calendar and the other ETFs."""
    at = known_at(ts, minutes)
    end = ts + timedelta(minutes=minutes)
    sign = 1 if direction == "CALL" else -1
    seen = [other[at] for other in theirs if at in other]
    return {"definition": DEFINITION,
            "agree": sum(side == sign for side in seen), "of": len(seen),
            **{k: v for k, v in events.read(
                ts.date(), _minute(end)).items() if k != "definition"}}


def fires(bars, day, others=()):
    """Entries of the three context modules in one session, in order.

    `bars` are 5-minute bars up to the session's newest; `others` are the
    other ETFs' 5-minute bars.
    """
    atr = scanner.atr_series(bars)
    session = [(i, bar) for i, bar in enumerate(bars)
               if bar.ts.date() == day]
    if not session:
        return []
    shared = together(bars, others, day)[0]
    names = events.on(day) or []
    out, before = [], None

    def add(name, i, bar, sign, **more):
        out.append({"module": name, "signal_ts": bar.ts.isoformat(),
                    "direction": "CALL" if sign > 0 else "PUT",
                    "price": bar.close, "atr": atr[i], **more})

    for i, bar in session:
        candle = (bar.close > bar.open) - (bar.close < bar.open)
        opening = _minute(bar.ts) == OPEN
        if opening and candle:
            usual = [b.volume for b in bars[:i] if _minute(b.ts) == OPEN
                     ][-RVOL_DAYS:]
            if len(usual) >= MIN_DAYS and statistics.fmean(usual) > 0 \
                    and bar.volume >= UNUSUAL * statistics.fmean(usual):
                add("rvol_orb", i, bar, candle)
        if candle and any(
                _minute(bar.ts) == max(events.AT[name], OPEN)
                for name in names if name in events.AT):
            add("event_orb", i, bar, candle)
        if before is not None and shared[bar.ts] and \
                shared[bar.ts] != before:
            add("all_agree", i, bar, shared[bar.ts])
        before = shared[bar.ts]
    return sorted(out, key=lambda f: f["signal_ts"])
