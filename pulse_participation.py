#!/usr/bin/env python3
"""
pulse_participation.py — shadow J: Pulse participation annotation.

Source idea (@7he_reason Threads post, 2026-12-25, audited 2026-12-26):
the OUTLIER PULSE volume pane — time-of-day relative volume (volume vs
the same slot in recent sessions), a buyer/seller split estimated from
where each candle closed inside its range, and climax/absorption marks.
The audit found this the one variable family Sniper lacks: the volume
profile measures where volume traded, not whether participation at the
signal bar is abnormal for that time of day. The post's 10-minute
timeframe is NOT adopted (it would break ledger comparability); the
variable is adapted to the 5m signal bar with a trailing-15m window.
Pace projection is rejected: it uses the forming bar, incompatible with
the confirmed-only engine.

Pre-stated hypothesis (before its first signal, 2026-12-28):
  Participation-confirmed Sniper signals — trailing-15m time-of-day
  RVOL >= 1.5 AND 10-bar directional close-location share >= 0.55 —
  have higher expectancy than other evaluated Sniper signals
  out-of-sample. Mechanism: a long-premium intraday signal needs
  sponsorship to move before theta; quiet drift is what the premium
  buyer cannot afford. The rival reading (high RVOL = climax /
  exhaustion) is what the shadow settles. Judge after >=30 sessions
  AND >=50 qualifying signals, grouped by day/cluster; R is
  underlying-price R before options costs.

Operationalisation (ours; the script discloses no thresholds):
  - Window: the signal bar plus the two preceding 5m bars (trailing
    15m ending at the signal bar), same session, contiguous slots,
    every bar volume > 0.
  - Baseline: mean window volume at the same clock slots over the
    prior 10 sessions present in the fetched bars. A prior session is
    excluded when any of its three slot bars is missing or has zero
    volume (Yahoo prints zero-volume bars after early closes, which
    would otherwise dilute the baseline and inflate afternoon RVOL
    after holidays). Fewer than 5 usable baseline sessions -> unknown.
  - Directional share: volume-weighted close location
    (close-low)/(high-low) over the last up-to-10 same-session bars
    ending at the signal bar; directional = buyer share for CALL,
    1 - buyer share for PUT. This is an estimate from bar geometry,
    not order-flow delta.
  - Climax proxy (RVOL >= 2.0) and absorption proxy (RVOL >= 1.5 and
    signal range < 0.7 ATR) are stored descriptively only, with no
    second hypothesis.
  - Missing signal bar, zero-volume window or insufficient baseline
    -> qualifies None (unknown), never a silent "no".

Annotation only, stored at recording time because Yahoo 5m history
rolls off. Never blocks recording, never changes the main ledger,
threshold, sizing, or shadows A-H. Educational tool, not advice.
"""
from datetime import date, timedelta

START_DATE = date(2026, 12, 28)
RVOL_MIN = 1.5
SHARE_MIN = 0.55
BASELINE_SESSIONS = 10
MIN_BASELINE_SESSIONS = 5
WINDOW_BARS = 3          # trailing 15m on 5m bars
SHARE_BARS = 10
MIN_SHARE_BARS = 3
DEFINITION = "pulse_j_v1_2026-12-27"


def _mins(ts):
    return ts.hour * 60 + ts.minute


def _unknown(reason, **detail):
    return {"qualifies": None, "reason": reason,
            "definition": DEFINITION, **detail}


def pulse_participation_annotation(direction, signal_ts, atr, regular_bars):
    """Annotate one signal. qualifies True/False, or None = unknown."""
    day = signal_ts.date()
    slot = _mins(signal_ts)
    by_key = {}
    for b in regular_bars or []:
        if 9 * 60 + 30 <= _mins(b.ts) < 16 * 60:
            by_key[(b.ts.date(), _mins(b.ts))] = b

    window = [by_key.get((day, slot - 5 * k))
              for k in range(WINDOW_BARS - 1, -1, -1)]
    if any(b is None for b in window):
        return _unknown("signal window bars missing")
    if any(not b.volume or b.volume <= 0 for b in window):
        return _unknown("zero-volume bar in signal window")
    window_volume = sum(b.volume for b in window)

    prior_days = sorted({d for (d, _m) in by_key if d < day},
                        reverse=True)[:BASELINE_SESSIONS]
    baseline = []
    baseline_dates = []
    excluded = 0
    for d in prior_days:
        bars = [by_key.get((d, slot - 5 * k))
                for k in range(WINDOW_BARS - 1, -1, -1)]
        if any(b is None or not b.volume or b.volume <= 0 for b in bars):
            excluded += 1
            continue
        baseline.append(sum(b.volume for b in bars))
        baseline_dates.append(d.isoformat())
    if len(baseline) < MIN_BASELINE_SESSIONS:
        return _unknown(
            "insufficient usable baseline sessions",
            baseline_sessions=len(baseline),
            baseline_excluded=excluded,
            window_volume=window_volume)
    baseline_mean = sum(baseline) / len(baseline)
    rvol = window_volume / baseline_mean if baseline_mean > 0 else None
    if rvol is None:
        return _unknown("baseline mean volume not positive",
                        baseline_sessions=len(baseline),
                        baseline_excluded=excluded)

    today = sorted((b for (d, _m), b in by_key.items()
                    if d == day and b.ts <= signal_ts),
                   key=lambda b: b.ts)
    share_window = today[-SHARE_BARS:]
    if len(share_window) < MIN_SHARE_BARS:
        return _unknown("insufficient same-day bars for share",
                        rvol=round(rvol, 4),
                        baseline_sessions=len(baseline),
                        baseline_excluded=excluded)
    num = den = 0.0
    for b in share_window:
        loc = 0.5 if b.high == b.low else (b.close - b.low) / (b.high - b.low)
        loc = min(1.0, max(0.0, loc))
        num += b.volume * loc
        den += b.volume
    if den <= 0:
        return _unknown("zero volume in share window",
                        rvol=round(rvol, 4),
                        baseline_sessions=len(baseline),
                        baseline_excluded=excluded)
    buyer_share = num / den
    directional_share = buyer_share if direction == "CALL" \
        else 1.0 - buyer_share

    sig = window[-1]
    range_atr = (sig.high - sig.low) / atr if atr and atr > 0 else None
    qualifies = rvol >= RVOL_MIN and directional_share >= SHARE_MIN
    return {
        "qualifies": qualifies,
        "reason": ("participation confirmed: RVOL>=1.5 and "
                   "directional share>=0.55" if qualifies else
                   "participation not confirmed"),
        "definition": DEFINITION,
        "rvol": round(rvol, 4),
        "window_volume": window_volume,
        "baseline_mean_volume": round(baseline_mean, 2),
        "baseline_sessions": len(baseline),
        "baseline_excluded": excluded,
        "baseline_first_date": min(baseline_dates),
        "baseline_last_date": max(baseline_dates),
        "buyer_share": round(buyer_share, 4),
        "directional_share": round(directional_share, 4),
        "share_bars": len(share_window),
        "range_atr": round(range_atr, 4) if range_atr is not None else None,
        "climax_proxy": rvol >= 2.0,
        "absorption_proxy": bool(
            rvol >= RVOL_MIN and range_atr is not None and range_atr < 0.7),
    }
