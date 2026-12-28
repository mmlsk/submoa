#!/usr/bin/env python3
"""
break_retest.py — shadow E: four-level break & retest annotation.

Source idea (Instagram reel by @mrbankstrades, 2026-12-20): before the
open mark premarket high/low (PMH/PML) and prior-day high/low
(PDH/PDL). A break above BOTH highs is bullish, a break below BOTH
lows bearish; enter on the retest of the higher high / lower low.

The reel gives no numbers, so the operationalisation below is ours and
is deliberately strict and falsifiable:
  - Long level  L = max(PMH, PDH); short level L = min(PML, PDL).
  - Break: a completed regular-session 5m bar BEFORE the signal bar
    closes beyond L. A wick through L is not a break.
  - Invalidation: any later completed bar closing back through L
    before the signal cancels that break (a fresh break can re-arm).
  - Retest at the signal bar: the bar trades back to within
    0.25*ATR of L, closes back on the break side of L, and the close
    is no more than 0.5*ATR beyond L (not chasing an extended move).

Annotation only. It never blocks recording a signal and never changes
the main ledger, threshold, or shadows A-D; it is measured alongside
them out-of-sample from its start date. Educational tool, not advice.
"""

RETEST_TOL_ATR = 0.25
MAX_EXTENSION_ATR = 0.5


def _mins(ts):
    return ts.hour * 60 + ts.minute


def premarket_levels(premarket_bars, day):
    """(PMH, PML) from completed premarket bars of `day`, or (None, None).

    Premarket window is 04:00-09:30 ET. Bars at/after 09:30 and bars
    from other dates are ignored, so after-hours prints can never
    leak into the level.
    """
    pm = [b for b in premarket_bars
          if b.ts.date() == day and 4 * 60 <= _mins(b.ts) < 9 * 60 + 30]
    if not pm:
        return None, None
    return max(b.high for b in pm), min(b.low for b in pm)


def prior_session_levels(regular_bars, day):
    """(PDH, PDL) of the most recent regular session before `day`."""
    prior_days = sorted({b.ts.date() for b in regular_bars if b.ts.date() < day})
    if not prior_days:
        return None, None
    pd = prior_days[-1]
    rows = [b for b in regular_bars if b.ts.date() == pd]
    return max(b.high for b in rows), min(b.low for b in rows)


def break_retest_annotation(direction, signal_ts, atr, regular_bars,
                            premarket_bars):
    """Annotate one signal. Returns dict with `qualifies` True/False,
    or None when a level is unknown (missing data is never a 'no')."""
    day = signal_ts.date()
    pmh, pml = premarket_levels(premarket_bars, day)
    pdh, pdl = prior_session_levels(regular_bars, day)
    detail = {"pmh": pmh, "pml": pml, "pdh": pdh, "pdl": pdl}
    if direction == "CALL":
        if pmh is None or pdh is None:
            return {"qualifies": None, "level": None,
                    "reason": "missing PMH or PDH", **detail}
        level = max(pmh, pdh)
        s = 1
    else:
        if pml is None or pdl is None:
            return {"qualifies": None, "level": None,
                    "reason": "missing PML or PDL", **detail}
        level = min(pml, pdl)
        s = -1
    detail["level"] = level
    if not atr or atr <= 0:
        return {"qualifies": None, "reason": "missing ATR", **detail}

    today = [b for b in regular_bars
             if b.ts.date() == day and _mins(b.ts) >= 9 * 60 + 30]
    signal_bar = next((b for b in today if b.ts == signal_ts), None)
    if signal_bar is None:
        return {"qualifies": None, "reason": "signal bar not in bars",
                **detail}

    # State machine over completed bars strictly before the signal bar:
    # armed only while the latest close beyond L has not been undone by
    # a close back through L.
    armed = False
    break_ts = None
    for b in today:
        if b.ts >= signal_ts:
            break
        if s * (b.close - level) > 0:
            if not armed:
                armed, break_ts = True, b.ts
        elif s * (b.close - level) < 0:
            armed, break_ts = False, None
    detail["break_ts"] = break_ts.isoformat() if break_ts else None
    if not armed:
        return {"qualifies": False,
                "reason": "no confirmed break of both levels before signal",
                **detail}

    # Retest: trade back to the level, hold it on the close, and do
    # not chase a close already extended beyond it.
    touched = (signal_bar.low <= level + RETEST_TOL_ATR * atr if s > 0
               else signal_bar.high >= level - RETEST_TOL_ATR * atr)
    held = s * (signal_bar.close - level) > 0
    extension_atr = s * (signal_bar.close - level) / atr
    detail["extension_atr"] = round(extension_atr, 3)
    if not touched:
        return {"qualifies": False, "reason": "break held but no retest touch",
                **detail}
    if not held:
        return {"qualifies": False, "reason": "retest failed: close through level",
                **detail}
    if extension_atr > MAX_EXTENSION_ATR:
        return {"qualifies": False, "reason": "close too extended beyond level",
                **detail}
    return {"qualifies": True,
            "reason": "break of both levels, retest held",
            **detail}
