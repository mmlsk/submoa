#!/usr/bin/env python3
"""
retrace_fvg.py — shadow G: retrace-depth + FVG location annotation.

Source idea (Instagram reel by @unc_trader, 2026-12-23, audited
2026-12-24): liquidity sweep -> break of structure -> retrace into a
fair value gap at the Fibonacci golden pocket. The audit's formalised
test found the strict golden pocket (61.8-65%) was a rarity filter
that destroyed the sample, while sweep->BOS->FVG-retrace preserved
expectancy. Shadow G therefore tests the transferable part only.

Pre-stated hypothesis (before its first signal, 2026-12-28):
  Sniper signals whose entry bar sits in a 50.0-78.6% retrace of the
  most recent same-day sweep->BOS leg AND inside an unmitigated
  same-direction FVG from that leg outperform other Sniper signals
  out-of-sample. Judge after ~50 qualifying signals, grouped by
  day/cluster; R is underlying-price R before options costs.

Operationalisation (ours; the reel defines none of it):
  - Sweep (long): bar low below min low of prior 12 same-day bars,
    close back above that low. Short mirrored.
  - BOS (long): within 12 bars after the sweep, close above max high
    of the 12 bars before the sweep. Short mirrored.
  - Leg: sweep extreme to the extreme reached from sweep bar through
    the signal bar. Retrace depth at signal close, as a fraction.
  - FVG: 3-bar gap created from sweep bar through signal bar;
    unmitigated = no bar after its creation and before the signal
    closed through its far edge. Signal bar must trade into it.
  - Only the most recent completed sweep->BOS sequence today counts;
    a close back through the sweep extreme invalidates it.
  - Missing/insufficient bars -> qualifies None (unknown), never a
    silent "no". No sequence -> qualifies False with reason.

Annotation only. Never blocks recording, never changes the main
ledger, threshold, or shadows A-F. Educational tool, not advice.
"""

RETRACE_MIN = 0.50
RETRACE_MAX = 0.786
LOOKBACK = 12
BOS_WINDOW = 12


def _mins(ts):
    return ts.hour * 60 + ts.minute


def retrace_fvg_annotation(direction, signal_ts, regular_bars):
    """Annotate one signal. qualifies True/False, or None = unknown."""
    day = signal_ts.date()
    today = [b for b in regular_bars
             if b.ts.date() == day and _mins(b.ts) >= 9 * 60 + 30
             and b.ts <= signal_ts]
    sig_idx = next((i for i, b in enumerate(today) if b.ts == signal_ts),
                   None)
    if sig_idx is None:
        return {"qualifies": None, "reason": "signal bar not in bars"}
    if sig_idx < LOOKBACK + 2:
        return {"qualifies": None,
                "reason": "insufficient same-day bars before signal"}
    s = 1 if direction == "CALL" else -1

    # Find most recent sweep->BOS sequence completed by signal bar.
    seq = None
    for i in range(LOOKBACK, sig_idx + 1):
        prior = today[i - LOOKBACK:i]
        b = today[i]
        if s > 0:
            ref_lo = min(x.low for x in prior)
            ref_hi = max(x.high for x in prior)
            swept = b.low < ref_lo and b.close > ref_lo
        else:
            ref_lo = min(x.low for x in prior)
            ref_hi = max(x.high for x in prior)
            swept = b.high > ref_hi and b.close < ref_hi
        if not swept:
            continue
        # BOS within window, before invalidation close through extreme.
        extreme = b.low if s > 0 else b.high
        for j in range(i + 1, min(sig_idx, i + BOS_WINDOW) + 1):
            bj = today[j]
            if s > 0 and bj.close < extreme:
                break
            if s < 0 and bj.close > extreme:
                break
            bos = bj.close > ref_hi if s > 0 else bj.close < ref_lo
            if bos:
                seq = {"sweep_idx": i, "bos_idx": j, "extreme": extreme}
                break
    if seq is None:
        return {"qualifies": False,
                "reason": "no sweep->BOS sequence today before signal",
                "retrace_depth": None, "in_fvg": None}
    # Invalidation after BOS: close through sweep extreme before signal.
    for k in range(seq["bos_idx"] + 1, sig_idx):
        if s > 0 and today[k].close < seq["extreme"]:
            return {"qualifies": False,
                    "reason": "sequence invalidated: close through sweep extreme",
                    "retrace_depth": None, "in_fvg": None}
        if s < 0 and today[k].close > seq["extreme"]:
            return {"qualifies": False,
                    "reason": "sequence invalidated: close through sweep extreme",
                    "retrace_depth": None, "in_fvg": None}

    leg_bars = today[seq["sweep_idx"]:sig_idx + 1]
    leg_hi = max(b.high for b in leg_bars)
    leg_lo = min(b.low for b in leg_bars)
    leg = leg_hi - leg_lo
    if leg <= 0:
        return {"qualifies": None, "reason": "degenerate leg range"}
    sig = today[sig_idx]
    depth = ((leg_hi - sig.close) / leg if s > 0
             else (sig.close - leg_lo) / leg)

    # Unmitigated same-direction FVGs from the leg; signal trades in.
    in_fvg = False
    fvg_zone = None
    for p in range(seq["sweep_idx"] + 2, sig_idx + 1):
        a, c = today[p - 2], today[p]
        if s > 0 and c.low > a.high:
            bottom, top = a.high, c.low
            mitigated = any(today[q].close < bottom
                            for q in range(p + 1, sig_idx))
            if not mitigated and sig.low <= top and sig.high >= bottom:
                in_fvg, fvg_zone = True, [bottom, top]
        if s < 0 and c.high < a.low:
            bottom, top = c.high, a.low
            mitigated = any(today[q].close > top
                            for q in range(p + 1, sig_idx))
            if not mitigated and sig.low <= top and sig.high >= bottom:
                in_fvg, fvg_zone = True, [bottom, top]

    detail = {
        "retrace_depth": round(depth, 4),
        "in_fvg": in_fvg,
        "fvg_zone": fvg_zone,
        "leg_hi": leg_hi, "leg_lo": leg_lo,
        "sweep_ts": today[seq["sweep_idx"]].ts.isoformat(),
        "bos_ts": today[seq["bos_idx"]].ts.isoformat(),
    }
    if not (RETRACE_MIN <= depth <= RETRACE_MAX):
        return {"qualifies": False,
                "reason": "retrace depth outside 50.0-78.6%", **detail}
    if not in_fvg:
        return {"qualifies": False,
                "reason": "retrace in band but not inside unmitigated FVG",
                **detail}
    return {"qualifies": True,
            "reason": "50.0-78.6% retrace inside unmitigated FVG",
            **detail}
