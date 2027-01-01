"""Is this a trend day? A reading for every bar. Records only.

The label is the noise area of Zarattini, Aziz and Barbon: a bar is in a
trend when it closes further from the open than the day has usually
moved by that time over the last 14 sessions. Four plain measurements
are stored beside it, so that other definitions can be judged later
from what was recorded at the time.

Unproven. Seven definitions were tried on past sessions and none told
days on which following the move paid from days on which it did not
(docs/modules.md). Nothing reads this to decide anything.

A reading uses completed bars up to its own bar and nothing after it.
"""
import statistics

DEFINITION = "regime_v1_2027-01-01"
NOISE_DAYS = 14         # sessions behind the usual move, as published
VOLUME_DAYS = 20        # sessions behind the usual volume
MIN_DAYS = 10           # fewer earlier sessions with this bar: unknown
OPENING_BARS = 6        # the first 30 minutes
LABELS = ("trend_up", "trend_down", "range", "unknown")


def _minute(bar):
    return bar.ts.hour * 60 + bar.ts.minute


def sessions(bars):
    """[(day, its bars)] in order."""
    out = []
    for bar in bars:
        if not out or out[-1][0] != bar.ts.date():
            out.append((bar.ts.date(), []))
        out[-1][1].append(bar)
    return out


def _profile(session, previous_close):
    """What one session had done by the end of each of its bars."""
    first = session[0].open
    move, volume, straight = {}, {}, {}
    total = path = 0.0
    last = first
    for bar in session:
        total += bar.volume
        path += abs(bar.close - last)
        last = bar.close
        at = _minute(bar)
        move[at] = abs(bar.close / first - 1)
        volume[at] = total
        straight[at] = abs(bar.close - first) / path if path else 0.0
    opening = session[:OPENING_BARS]
    return {
        "open": first, "close": session[-1].close, "move": move,
        "volume": volume, "straight": straight,
        "opening": (max(b.high for b in opening)
                    - min(b.low for b in opening)) / first
        if len(opening) == OPENING_BARS else None,
        "gap": abs(first / previous_close - 1) if previous_close else None}


def _ratio(value, earlier, average=statistics.fmean):
    earlier = [x for x in earlier if x is not None]
    if value is None or len(earlier) < MIN_DAYS:
        return None
    usual = average(earlier)
    return round(value / usual, 4) if usual else None


def read(bars, day=None):
    """{bar start: reading} for one session, by default the newest.

    label          trend_up, trend_down, range or unknown
    noise          today's move from the open / the usual move by now
    straight       net move / distance travelled since the open, 0 to 1
    volume         volume so far / its median by now, last 20 sessions
    opening_range  first 30 minutes' range / its mean, last 14 sessions
    gap            overnight gap / its mean, last 14 sessions

    A ratio is None when fewer than 10 earlier sessions can give it, and
    the label is then unknown with the reason.
    """
    days = sessions(bars)
    if not days:
        return {}
    which = len(days) - 1 if day is None else \
        next((i for i, (d, _) in enumerate(days) if d == day), None)
    if which is None:
        return {}
    profiles, close = [], None
    for _, session in days[:which + 1]:
        profiles.append(_profile(session, close))
        close = profiles[-1]["close"]
    today, earlier = profiles[-1], profiles[:-1]
    previous = earlier[-1]["close"] if earlier else None
    out = {}
    for count, bar in enumerate(days[which][1], 1):
        at = _minute(bar)
        usual = [p["move"][at] for p in earlier[-NOISE_DAYS:]
                 if at in p["move"]]
        reading = {
            "definition": DEFINITION, "label": "unknown", "reason": None,
            "noise": _ratio(today["move"][at], usual),
            "straight": round(today["straight"][at], 4),
            "volume": _ratio(today["volume"][at],
                             [p["volume"].get(at)
                              for p in earlier[-VOLUME_DAYS:]],
                             statistics.median),
            "opening_range": _ratio(
                today["opening"], [p["opening"]
                                   for p in earlier[-NOISE_DAYS:]])
            if count >= OPENING_BARS else None,
            "gap": _ratio(today["gap"],
                          [p["gap"] for p in earlier[-NOISE_DAYS:]])}
        if previous is None or len(usual) < MIN_DAYS:
            reading["reason"] = (
                f"{len(usual)} earlier sessions with this bar, "
                f"{MIN_DAYS} needed")
        else:
            width = statistics.fmean(usual)
            upper = max(today["open"], previous) * (1 + width)
            lower = min(today["open"], previous) * (1 - width)
            reading.update(
                upper=round(upper, 4), lower=round(lower, 4),
                label="trend_up" if bar.close > upper else
                "trend_down" if bar.close < lower else "range")
        out[bar.ts] = reading
    return out
