#!/usr/bin/env python3
"""
scanner.py — Original confluence-score day-trading scanner (educational prototype).

Inspired by public descriptions of confluence-score indicators (VWAP, ORB,
structure, liquidity sweeps, FVGs, volume profile). This is an independent
implementation written from scratch; it contains no proprietary code and makes
no performance claims. Not financial advice.

Stdlib only. Usage:
    python3 scanner.py --demo
    python3 scanner.py --csv bars.csv --min-score 8 --out ledger.csv
    python3 scanner.py --csv bars.csv --webhook   # only sends if
                                                  # DISCORD_WEBHOOK_URL is set

CSV format (header required, case-insensitive):
    timestamp,open,high,low,close,volume
    2026-01-05 09:30,600.1,600.8,599.9,600.5,123456
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import statistics
import sys
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta

# --------------------------------------------------------------------------- #
# Data model
# --------------------------------------------------------------------------- #

@dataclass
class Bar:
    ts: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


@dataclass
class Signal:
    index: int
    ts: datetime
    direction: str            # "CALL" (long bias) or "PUT" (short bias)
    score: float
    components: dict
    entry: float
    stop: float
    tp1: float
    tp2: float
    tp3: float
    atr: float
    last_sweep: str = "none"
    liq_bsl: int = 0          # unswept swing highs above price (BSL pools)
    liq_ssl: int = 0          # unswept swing lows below price (SSL pools)
    outcome: str = "open"     # TP1 / SL / timeout / open
    r_multiple: float = 0.0
    max_tp: int = 0
    bars_held: int = 0

    @property
    def risk(self) -> float:
        return abs(self.entry - self.stop)

    @property
    def rr_tp1(self) -> float:
        return abs(self.tp1 - self.entry) / self.risk if self.risk else 0.0


# --------------------------------------------------------------------------- #
# Indicators (all causal: value at i uses bars[0..i] only)
# --------------------------------------------------------------------------- #

def ema_series(values, length):
    k = 2.0 / (length + 1)
    out, cur = [], None
    for v in values:
        cur = v if cur is None else v * k + cur * (1 - k)
        out.append(cur)
    return out


def rsi_series(closes, length=14):
    out = [50.0] * len(closes)
    if len(closes) <= length:
        return out
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, length + 1)]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, length + 1)]
    avg_g, avg_l = statistics.fmean(gains), statistics.fmean(losses)
    out[length] = 100.0 if avg_l == 0 else 100 - 100 / (1 + avg_g / avg_l)
    for i in range(length + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        avg_g = (avg_g * (length - 1) + max(d, 0.0)) / length
        avg_l = (avg_l * (length - 1) + max(-d, 0.0)) / length
        out[i] = 100.0 if avg_l == 0 else 100 - 100 / (1 + avg_g / avg_l)
    return out


def atr_series(bars, length=14):
    out, cur = [], None
    for i, b in enumerate(bars):
        if i == 0:
            tr = b.high - b.low
        else:
            pc = bars[i - 1].close
            tr = max(b.high - b.low, abs(b.high - pc), abs(b.low - pc))
        cur = tr if cur is None else (cur * (length - 1) + tr) / length
        out.append(cur)
    return out


def macd_hist_series(closes, fast=12, slow=26, signal=9):
    ef, es = ema_series(closes, fast), ema_series(closes, slow)
    macd = [a - b for a, b in zip(ef, es)]
    sig = ema_series(macd, signal)
    return [a - b for a, b in zip(macd, sig)]


def session_keys(bars):
    return [b.ts.date() for b in bars]


def vwap_series(bars):
    """Session VWAP + volume-weighted stdev bands (causal, resets daily)."""
    keys = session_keys(bars)
    vwap, upper, lower = [], [], []
    cum_pv = cum_v = cum_pv2 = 0.0
    cur_day = None
    for b, day in zip(bars, keys):
        if day != cur_day:
            cum_pv = cum_v = cum_pv2 = 0.0
            cur_day = day
        tp = (b.high + b.low + b.close) / 3.0
        vol = b.volume if b.volume > 0 else 1.0
        cum_pv += tp * vol
        cum_pv2 += tp * tp * vol
        cum_v += vol
        mean = cum_pv / cum_v
        var = max(cum_pv2 / cum_v - mean * mean, 0.0)
        sd = math.sqrt(var)
        vwap.append(mean)
        upper.append(mean + sd)
        lower.append(mean - sd)
    return vwap, upper, lower


def confirmed_pivots(bars, left=3, right=3):
    """Return list of (confirm_index, pivot_index, price, kind).

    A pivot at p is only *known* at p+right, which is what makes signals
    non-repainting: we never act on a pivot before its confirmation bar.
    """
    pivots = []
    n = len(bars)
    for p in range(left, n - right):
        window_h = [bars[j].high for j in range(p - left, p + right + 1)]
        window_l = [bars[j].low for j in range(p - left, p + right + 1)]
        if bars[p].high == max(window_h) and window_h.count(bars[p].high) == 1:
            pivots.append((p + right, p, bars[p].high, "H"))
        if bars[p].low == min(window_l) and window_l.count(bars[p].low) == 1:
            pivots.append((p + right, p, bars[p].low, "L"))
    return sorted(pivots)


def efficiency_ratio(closes, i, length=20):
    if i < length:
        return 0.0
    path = sum(abs(closes[j] - closes[j - 1]) for j in range(i - length + 1, i + 1))
    return abs(closes[i] - closes[i - length]) / path if path else 0.0


def htf_bias_series(bars, minutes):
    """+1/-1/0 bias from completed HTF bars only (close vs EMA20 of HTF closes).

    The current, still-forming HTF bucket is never used: bias at bar i comes
    from HTF buckets that ended before bar i's bucket started (non-repainting).
    """
    buckets = []          # (bucket_key, close) in order
    out = [0] * len(bars)
    ema = None
    cur_key = None
    cur_close = None
    bias = 0
    for i, b in enumerate(bars):
        key = (b.ts.date(), (b.ts.hour * 60 + b.ts.minute) // minutes)
        if cur_key is not None and key != cur_key:
            # previous bucket just completed
            k = 2.0 / 21
            ema = cur_close if ema is None else cur_close * k + ema * (1 - k)
            bias = 1 if cur_close > ema else -1 if cur_close < ema else 0
            buckets.append(cur_key)
        cur_key, cur_close = key, b.close
        out[i] = bias
    return out


def volume_profile(bars, start, end, bins=24):
    """Binned-volume POC/VAH/VAL over bars[start:end+1] (causal approximation).

    Each bar's volume is spread uniformly across the bins its range spans.
    Returns (poc, vah, val) or (None, None, None).
    """
    if end < start:
        return None, None, None
    lo = min(b.low for b in bars[start:end + 1])
    hi = max(b.high for b in bars[start:end + 1])
    if hi <= lo:
        return lo, hi, lo
    width = (hi - lo) / bins
    vols = [0.0] * bins
    for b in bars[start:end + 1]:
        b0 = max(0, min(bins - 1, int((b.low - lo) / width)))
        b1 = max(0, min(bins - 1, int((b.high - lo) / width)))
        share = (b.volume if b.volume > 0 else 1.0) / (b1 - b0 + 1)
        for k in range(b0, b1 + 1):
            vols[k] += share
    poc_bin = max(range(bins), key=lambda k: vols[k])
    total = sum(vols)
    lo_bin = hi_bin = poc_bin
    covered = vols[poc_bin]
    while covered < 0.70 * total and (lo_bin > 0 or hi_bin < bins - 1):
        below = vols[lo_bin - 1] if lo_bin > 0 else -1
        above = vols[hi_bin + 1] if hi_bin < bins - 1 else -1
        if above >= below:
            hi_bin += 1
            covered += vols[hi_bin]
        else:
            lo_bin -= 1
            covered += vols[lo_bin]
    center = lambda k: lo + (k + 0.5) * width
    return center(poc_bin), lo + (hi_bin + 1) * width, lo + lo_bin * width


# --------------------------------------------------------------------------- #
# Target / stop construction
# --------------------------------------------------------------------------- #

def dedupe_levels(levels, tolerance):
    """Sort and merge levels closer than `tolerance` (keeps the first)."""
    out = []
    for lv in sorted(lv for lv in levels if lv is not None and math.isfinite(lv)):
        if not out or abs(lv - out[-1]) > tolerance:
            out.append(lv)
    return out


def build_targets(entry, direction, structural_levels, atr, risk):
    """TP1/2/3 from structural levels beyond entry, ATR fallback, min-RR aware.

    Levels must sit at least 0.35*ATR beyond entry and TP1 must offer
    >= 0.8R; otherwise ATR multiples (1.0 / 1.8 / 2.8) fill the gaps.
    Returns (tp1, tp2, tp3) strictly ordered away from entry.
    """
    sign = 1.0 if direction == "CALL" else -1.0
    min_dist = 0.35 * atr
    candidates = [lv for lv in structural_levels
                  if lv is not None and sign * (lv - entry) >= min_dist]
    candidates = dedupe_levels(candidates, 0.25 * atr)
    if direction == "PUT":
        candidates = sorted(candidates, reverse=True)
    # Enforce min RR on TP1 by dropping too-close first levels.
    while candidates and abs(candidates[0] - entry) < 0.8 * risk:
        candidates.pop(0)
    fallbacks = [entry + sign * m * atr for m in (1.0, 1.8, 2.8)]
    targets = []
    for fb in fallbacks:
        floor = targets[-1] if targets else entry
        pick = None
        for lv in candidates:
            if sign * (lv - floor) >= 0.3 * atr:
                # Structural level only if not absurdly far past fallback.
                if sign * (lv - fb) <= 0.6 * atr:
                    pick = lv
                break
        targets.append(pick if pick is not None else fb)
        candidates = [c for c in candidates if sign * (c - targets[-1]) > 0.25 * atr]
    # Guarantee strict ordering / spacing.
    for i in range(1, 3):
        if sign * (targets[i] - targets[i - 1]) < 0.3 * atr:
            targets[i] = targets[i - 1] + sign * 0.5 * atr
    return tuple(targets)


def build_stop(entry, direction, structural_level, atr):
    """Stop beyond structure when sensible, clamped to [0.5, 1.6] x ATR."""
    sign = 1.0 if direction == "CALL" else -1.0
    dist = 1.0 * atr
    if structural_level is not None:
        d = sign * (entry - structural_level) + 0.1 * atr
        if 0.4 * atr <= d <= 1.8 * atr:
            dist = d
    dist = min(max(dist, 0.5 * atr), 1.6 * atr)
    return entry - sign * dist


# --------------------------------------------------------------------------- #
# Core scoring
# --------------------------------------------------------------------------- #
# 13 named components (sum = 13), mirroring the seller's public feature list:
#   structure 1.5 | bos_mss 1.0 | ema_cross 0.5 (EMA 9/20, one condition)
#   vwap 1.5 | orb 1.0 | momentum_flip 1.5 | liquidity_sweep 1.5 | fvg 1.0
#   supply_demand 1.0 | volume_profile 0.75 | pdh_pdl 0.75
#   open_price 0.5 (OP + prior-day OP) | htf_mtf_bias 0.5 (1H + 15m)
COMPONENT_MAX = {
    "structure": 1.5, "bos_mss": 1.0, "ema_cross": 0.5, "vwap": 1.5,
    "orb": 1.0, "momentum_flip": 1.5, "liquidity_sweep": 1.5, "fvg": 1.0,
    "supply_demand": 1.0, "volume_profile": 0.75, "pdh_pdl": 0.75,
    "open_price": 0.5, "htf_mtf_bias": 0.5,
}  # 13 components, sum = 13.0


@dataclass
class Config:
    min_score: float = 9.0
    orb_bars: int = 3            # 3 x 5m = 15m opening range
    pivot_len: int = 3
    cooldown_minutes: int = 15   # throttle: min minutes between signals
    max_hold: int = 78           # bars to simulate outcome
    chop_er: float = 0.15        # efficiency-ratio chop threshold
    use_chop_filter: bool = True


def scan(bars, cfg: Config, state_out=None, *, chart_out=None):
    """Return list[Signal]. Signals fire on bar close; no look-ahead.

    If state_out is a list, one dashboard state entry is appended per
    bar from bar 30 on: evaluated bars carry both-side scores, the 13
    components per side, key levels and a hypothetical plan for the
    leading side; bars the engine skips (opening range, throttle,
    chop) carry evaluated=False and the gate name, with no scores, so
    a dashboard can show "last evaluated state, currently gated"
    instead of inventing a score the engine never computed. Appending
    state never changes signal generation. An optional chart_out dict
    receives the bounds of the actual zones and confirmed pivots visible
    on each bar of the newest session, including bars without a score.
    """
    n = len(bars)
    if n < 60:
        return []
    closes = [b.close for b in bars]
    ema9, ema20 = ema_series(closes, 9), ema_series(closes, 20)
    htf15 = htf_bias_series(bars, 15)
    htf60 = htf_bias_series(bars, 60)
    rsi = rsi_series(closes)
    hist = macd_hist_series(closes)
    atr = atr_series(bars)
    vwap, vwap_up, vwap_lo = vwap_series(bars)
    keys = session_keys(bars)
    pivots = confirmed_pivots(bars, cfg.pivot_len, cfg.pivot_len)

    # Per-session helpers: start index, ORB high/low, PDH/PDL.
    session_start, orb_hi, orb_lo, pdh, pdl = {}, {}, {}, {}, {}
    op, prior_op = {}, {}
    day_order = []
    for i, day in enumerate(keys):
        if day not in session_start:
            session_start[day] = i
            day_order.append(day)
    for pos, day in enumerate(day_order):
        s = session_start[day]
        e = session_start[day_order[pos + 1]] if pos + 1 < len(day_order) else n
        orb_hi[day] = max(b.high for b in bars[s:min(s + cfg.orb_bars, e)])
        orb_lo[day] = min(b.low for b in bars[s:min(s + cfg.orb_bars, e)])
        # OP = close of first 1m candle; on coarser bars the first bar's
        # close is the approximation. Prior-day OP acts as a magnet level.
        op[day] = bars[s].close
        prior_op[day] = bars[session_start[day_order[pos - 1]]].close if pos > 0 else None
        if pos > 0:
            ps = session_start[day_order[pos - 1]]
            pdh[day] = max(b.high for b in bars[ps:s])
            pdl[day] = min(b.low for b in bars[ps:s])
        else:
            pdh[day] = pdl[day] = None

    signals: list[Signal] = []
    last_signal_i = -10 ** 9
    last_signal_ts = None
    last_sweep_txt = "none"
    last_bos = {"CALL": -10 ** 9, "PUT": -10 ** 9}
    last_ema_cross = {"CALL": -10 ** 9, "PUT": -10 ** 9}
    pivot_ptr = 0
    swing_highs: list[float] = []   # confirmed, in confirmation order
    swing_lows: list[float] = []
    # Active FVGs: (kind, top, bottom, created_i, mitigated)
    fvgs: list[list] = []
    sd_zones: list[list] = []  # [kind, top, bottom, created_i, mitigated]

    for i in range(30, n):
        # Ingest pivots confirmed by bar i.
        while pivot_ptr < len(pivots) and pivots[pivot_ptr][0] <= i:
            _, _, price, kind = pivots[pivot_ptr]
            (swing_highs if kind == "H" else swing_lows).append(price)
            pivot_ptr += 1
        # FVG creation (3-bar pattern ending at i) + mitigation.
        if i >= 2:
            if bars[i].low > bars[i - 2].high:
                fvgs.append(["bull", bars[i].low, bars[i - 2].high, i, False])
            elif bars[i].high < bars[i - 2].low:
                fvgs.append(["bear", bars[i - 2].low, bars[i].high, i, False])
        for f in fvgs:
            if not f[4] and i > f[3]:
                if f[0] == "bull" and bars[i].low <= f[2]:
                    f[4] = True
                elif f[0] == "bear" and bars[i].high >= f[1]:
                    f[4] = True
        fvgs = [f for f in fvgs if not f[4] and i - f[3] <= 100][-20:]
        # Displacement-origin supply/demand zones (body > 1 ATR, base candle).
        if i >= 1 and atr[i] > 0:
            body = bars[i].close - bars[i].open
            if body > atr[i]:
                sd_zones.append(["demand", max(bars[i-1].open, bars[i-1].close),
                                 bars[i-1].low, i, False])
            elif body < -atr[i]:
                sd_zones.append(["supply", bars[i-1].high,
                                 min(bars[i-1].open, bars[i-1].close), i, False])
        for z in sd_zones:
            if not z[4] and i > z[3]:
                if z[0] == "demand" and bars[i].close < z[2]:
                    z[4] = True
                elif z[0] == "supply" and bars[i].close > z[1]:
                    z[4] = True
        sd_zones = [z for z in sd_zones if not z[4] and i - z[3] <= 100][-20:]

        b, day = bars[i], keys[i]
        if chart_out is not None and day == keys[-1]:
            # Copy prices, not the scanner's mutable mitigation flags. A
            # later touch must not erase what was visible on an earlier bar.
            chart_out[b.ts.isoformat()] = {
                "high": swing_highs[-1] if swing_highs else None,
                "low": swing_lows[-1] if swing_lows else None,
                "zones": [(kind, top, bottom, bars[born].ts.isoformat())
                          for kind, top, bottom, born, _ in fvgs + sd_zones]}
        # Bug fix 2026-12-25: this used the previous bar's `day`, so
        # the 09:30 bar escaped the opening-range gate and was scored
        # against an ORB range containing future bars. No forward
        # signal ever fired at 09:30 (checked the ledger), so the
        # fix changes no recorded history; it restores the documented
        # 15-minute opening-range exclusion.
        in_orb = i - session_start[day] < cfg.orb_bars
        a = atr[i] if atr[i] > 0 else 1e-9
        throttled = (last_signal_ts is not None and
                     (b.ts - last_signal_ts).total_seconds() < cfg.cooldown_minutes * 60)
        if in_orb or throttled:
            if state_out is not None:
                state_out.append({
                    "ts": b.ts.isoformat(), "price": b.close,
                    "evaluated": False,
                    "gate": "opening_range" if in_orb else "throttle",
                    "throttle_until": (
                        (last_signal_ts + timedelta(
                            minutes=cfg.cooldown_minutes)).isoformat()
                        if throttled else None),
                })
            continue

        # --- regime / chop filter ------------------------------------- #
        er = efficiency_ratio(closes, i)
        vwap_dist_atr = abs(b.close - vwap[i]) / a
        choppy = er < cfg.chop_er and vwap_dist_atr < 0.30
        if cfg.use_chop_filter and choppy:
            if state_out is not None:
                state_out.append({
                    "ts": b.ts.isoformat(), "price": b.close,
                    "evaluated": False, "gate": "chop",
                    "efficiency_ratio": round(er, 4),
                    "vwap_dist_atr": round(vwap_dist_atr, 4),
                })
            continue

        # --- structure state ------------------------------------------ #
        hh = len(swing_highs) >= 2 and swing_highs[-1] > swing_highs[-2]
        hl = len(swing_lows) >= 2 and swing_lows[-1] > swing_lows[-2]
        lh = len(swing_highs) >= 2 and swing_highs[-1] < swing_highs[-2]
        ll = len(swing_lows) >= 2 and swing_lows[-1] < swing_lows[-2]
        bos_up = bool(swing_highs) and b.close > swing_highs[-1]
        bos_dn = bool(swing_lows) and b.close < swing_lows[-1]

        # --- sweeps: wick beyond last swing, close back inside -------- #
        sweep_ssl = bool(swing_lows) and b.low < swing_lows[-1] and b.close > swing_lows[-1]
        sweep_bsl = bool(swing_highs) and b.high > swing_highs[-1] and b.close < swing_highs[-1]
        # Also credit a sweep in the last 3 bars (reclaim already happened).
        recent_ssl = recent_bsl = False
        for j in range(max(0, i - 3), i):
            if swing_lows and bars[j].low < swing_lows[-1] and bars[j].close > swing_lows[-1]:
                recent_ssl = True
            if swing_highs and bars[j].high > swing_highs[-1] and bars[j].close < swing_highs[-1]:
                recent_bsl = True

        if sweep_ssl:
            last_sweep_txt = f"SSL @ {swing_lows[-1]:.2f}"
        if sweep_bsl:
            last_sweep_txt = f"BSL @ {swing_highs[-1]:.2f}"
        if bos_up:
            last_bos["CALL"] = i
        if bos_dn:
            last_bos["PUT"] = i
        if i > 0 and ema9[i - 1] <= ema20[i - 1] and ema9[i] > ema20[i]:
            last_ema_cross["CALL"] = i
        if i > 0 and ema9[i - 1] >= ema20[i - 1] and ema9[i] < ema20[i]:
            last_ema_cross["PUT"] = i
        liq_bsl = len(dedupe_levels([h for h in swing_highs if h > b.close], 0.25 * a))
        liq_ssl = len(dedupe_levels([l for l in swing_lows if l < b.close], 0.25 * a))
        poc, vah, val = volume_profile(bars, session_start[day], i)

        def score(direction):
            s = 1 if direction == "CALL" else -1
            comp = {}
            # Market structure 0-1.5: HH/HL (or LH/LL) + regime alignment.
            both = (hh and hl) if s > 0 else (lh and ll)
            one = (hh or hl) if s > 0 else (lh or ll)
            comp["structure"] = (0.9 if both else 0.45 if one else 0.0) + \
                (0.6 if (s > 0 and hh and hl) or (s < 0 and lh and ll) else 0.0)
            # BOS/MSS 0-1: break of last swing, decaying over 5 bars.
            age = i - last_bos[direction]
            comp["bos_mss"] = 1.0 if age == 0 else 0.6 if age <= 5 else 0.0
            # EMA 9/20 cross 0-0.5: alignment + fresh cross (one condition).
            comp["ema_cross"] = (0.35 if s * (ema9[i] - ema20[i]) > 0 else 0.0) + \
                (0.15 if i - last_ema_cross[direction] <= 3 else 0.0)
            # VWAP bias 0-1.5.
            vw = 0.0
            if s * (b.close - vwap[i]) > 0:
                vw += 0.9
                if i >= 5 and s * (vwap[i] - vwap[i - 5]) > 0:
                    vw += 0.3
                if vwap_dist_atr <= 1.5:
                    vw += 0.3
            comp["vwap"] = min(vw, 1.5)
            # ORB 0-1.
            comp["orb"] = 1.0 if (b.close > orb_hi[day] if s > 0
                                  else b.close < orb_lo[day]) else 0.0
            # Momentum flip 0-1.5: RSI zone, MACD hist sign/slope, flip event
            # (hist sign change or RSI crossing 50 within 3 bars).
            mo = 0.0
            if (50 <= rsi[i] <= 72) if s > 0 else (28 <= rsi[i] <= 50):
                mo += 0.5
            elif (rsi[i] > 72) if s > 0 else (rsi[i] < 28):
                mo += 0.15
            if s * hist[i] > 0:
                mo += 0.4
            if i >= 1 and s * (hist[i] - hist[i - 1]) > 0:
                mo += 0.3
            flip = any(
                (s * hist[j] > 0 >= s * hist[j - 1]) or
                (s > 0 and rsi[j - 1] < 50 <= rsi[j]) or
                (s < 0 and rsi[j - 1] > 50 >= rsi[j])
                for j in range(max(1, i - 2), i + 1))
            if flip:
                mo += 0.3
            comp["momentum_flip"] = min(mo, 1.5)
            # Liquidity sweep / pools 0-1.5.
            if sweep_ssl if s > 0 else sweep_bsl:
                comp["liquidity_sweep"] = 1.5
            elif recent_ssl if s > 0 else recent_bsl:
                comp["liquidity_sweep"] = 0.9
            else:
                comp["liquidity_sweep"] = 0.0
            # FVG 0-1 and Supply/Demand 0-1 (separate components).
            fz = sd = 0.0
            for kind, top, bottom, _, _ in fvgs:
                if s > 0 and kind == "bull" and bottom - 0.2 * a <= b.close <= top + 0.5 * a:
                    fz = 1.0
                if s < 0 and kind == "bear" and bottom - 0.5 * a <= b.close <= top + 0.2 * a:
                    fz = 1.0
            for kind, top, bottom, _, _ in sd_zones:
                if s > 0 and kind == "demand" and bottom - 0.2 * a <= b.close <= top + 0.5 * a:
                    sd = 1.0
                if s < 0 and kind == "supply" and bottom - 0.5 * a <= b.close <= top + 0.2 * a:
                    sd = 1.0
            comp["fvg"] = fz
            comp["supply_demand"] = sd
            # Volume profile 0-0.75.
            vp = 0.0
            if poc is not None:
                if s * (b.close - poc) > 0:
                    vp += 0.45
                if s > 0 and val is not None and b.close > val:
                    vp += 0.3
                if s < 0 and vah is not None and b.close < vah:
                    vp += 0.3
            comp["volume_profile"] = min(vp, 0.75)
            # PDH/PDL 0-0.75.
            pd = 0.0
            lvl = pdh[day] if s > 0 else pdl[day]
            if lvl is not None:
                if s * (b.close - lvl) > 0:
                    pd = 0.75
                elif abs(b.close - lvl) <= 0.5 * a:
                    pd = 0.35
            comp["pdh_pdl"] = pd
            # Open Price 0-0.5: side of today's OP + side of prior-day OP.
            comp["open_price"] = (0.3 if s * (b.close - op[day]) > 0 else 0.0) + \
                (0.2 if prior_op[day] is not None and s * (b.close - prior_op[day]) > 0 else 0.0)
            # HTF/MTF bias 0-0.5: completed 1H and 15m bars, 0.25 each.
            comp["htf_mtf_bias"] = (0.25 if htf60[i] == s else 0.0) + \
                (0.25 if htf15[i] == s else 0.0)
            return comp, sum(comp.values())

        bull_comp, bull_score = score("CALL")
        bear_comp, bear_score = score("PUT")
        direction = "CALL" if bull_score >= bear_score else "PUT"
        comp, total = (bull_comp, bull_score) if direction == "CALL" else (bear_comp, bear_score)

        # Hypothetical plan for the leading side, computed for every
        # evaluated bar so the dashboard can draw the ladder before a
        # signal exists. Pure arithmetic: computing it earlier does
        # not change which bars emit signals.
        entry = b.close
        s = 1 if direction == "CALL" else -1
        struct_stop = (swing_lows[-1] if swing_lows else None) if s > 0 else \
                      (swing_highs[-1] if swing_highs else None)
        if direction == "CALL" and sweep_ssl:
            struct_stop = b.low
        if direction == "PUT" and sweep_bsl:
            struct_stop = b.high
        stop = build_stop(entry, direction, struct_stop, a)
        risk = abs(entry - stop)
        levels = [orb_hi[day], orb_lo[day], pdh[day], pdl[day], op[day], prior_op[day], poc, vah, val,
                  vwap_up[i], vwap_lo[i]]
        levels += swing_highs[-4:] + swing_lows[-4:]
        levels += [f[1] for f in fvgs] + [f[2] for f in fvgs]
        tp1, tp2, tp3 = build_targets(entry, direction, levels, a, risk)
        rr_tp1 = abs(tp1 - entry) / risk if risk else 0.0

        if state_out is not None:
            state_out.append({
                "ts": b.ts.isoformat(), "price": b.close,
                "evaluated": True, "gate": None,
                "call_score": round(bull_score, 2),
                "put_score": round(bear_score, 2),
                "best_direction": direction,
                "best_score": round(total, 2),
                "edge": round(abs(bull_score - bear_score), 2),
                "call_components": {k: round(v, 2)
                                    for k, v in bull_comp.items()},
                "put_components": {k: round(v, 2)
                                   for k, v in bear_comp.items()},
                "component_max": dict(COMPONENT_MAX),
                "plan": {"direction": direction, "entry": entry,
                         "stop": stop, "tp1": tp1, "tp2": tp2, "tp3": tp3,
                         "rr_tp1": round(rr_tp1, 3), "atr": a},
                "levels": {"vwap": vwap[i], "vwap_upper": vwap_up[i],
                           "vwap_lower": vwap_lo[i],
                           "orb_high": orb_hi[day], "orb_low": orb_lo[day],
                           "pdh": pdh[day], "pdl": pdl[day],
                           "open_price": op[day],
                           "prior_open_price": prior_op[day],
                           "poc": poc, "vah": vah, "val": val},
                "detail": {
                    "hh": hh, "hl": hl, "lh": lh, "ll": ll,
                    "bos_up": bos_up, "bos_down": bos_dn,
                    "ema9": ema9[i], "ema20": ema20[i],
                    "rsi": round(rsi[i], 2),
                    "macd_hist": hist[i],
                    "sweep_ssl": sweep_ssl, "sweep_bsl": sweep_bsl,
                    "recent_sweep_ssl": recent_ssl,
                    "recent_sweep_bsl": recent_bsl,
                    "last_sweep": last_sweep_txt,
                    "liq_bsl": liq_bsl, "liq_ssl": liq_ssl,
                    "fvg_bull": sum(1 for f in fvgs if f[0] == "bull"),
                    "fvg_bear": sum(1 for f in fvgs if f[0] == "bear"),
                    "zones_demand": sum(1 for z in sd_zones
                                        if z[0] == "demand"),
                    "zones_supply": sum(1 for z in sd_zones
                                        if z[0] == "supply"),
                    "htf_15m": htf15[i], "htf_1h": htf60[i],
                    "efficiency_ratio": round(er, 4),
                    "vwap_dist_atr": round(vwap_dist_atr, 4),
                    "atr": a,
                },
                "closes": [round(c, 4) for c in closes[max(0, i - 47):i + 1]],
            })

        if total < cfg.min_score:
            continue
        # Require a directional edge, not a coin-flip tie in chop.
        if abs(bull_score - bear_score) < 0.75:
            continue
        if abs(tp1 - entry) < 0.8 * risk:
            continue  # min-RR filter
        sig = Signal(i, b.ts, direction, round(total, 2),
                     {k: round(v, 2) for k, v in comp.items()},
                     entry, stop, tp1, tp2, tp3, a,
                     last_sweep=last_sweep_txt, liq_bsl=liq_bsl, liq_ssl=liq_ssl)
        signals.append(sig)
        last_signal_i = i
        last_signal_ts = b.ts

    for sig in signals:
        simulate_outcome(bars, sig, cfg.max_hold)
    return signals


def simulate_outcome(bars, sig: Signal, max_hold=78):
    """Conservative: if SL and TP1 both print in one bar, SL wins.

    Model = full exit at TP1 (partials would change R; see README).
    """
    s = 1 if sig.direction == "CALL" else -1
    end = min(len(bars), sig.index + 1 + max_hold)
    for j in range(sig.index + 1, end):
        b = bars[j]
        hit_sl = b.low <= sig.stop if s > 0 else b.high >= sig.stop
        hit_tp1 = b.high >= sig.tp1 if s > 0 else b.low <= sig.tp1
        if hit_sl:  # checked first: conservative same-bar handling
            # Gap through stop: fill at bar open, worse than -1R, never at stop.
            gap_r = s * (b.open - sig.entry) / sig.risk if sig.risk else -1.0
            sig.outcome = "SL"
            sig.r_multiple = min(-1.0, gap_r)
            sig.bars_held = j - sig.index
            return sig
        if hit_tp1:
            sig.max_tp = 1
            if (b.high >= sig.tp2) if s > 0 else (b.low <= sig.tp2):
                sig.max_tp = 2
            if (b.high >= sig.tp3) if s > 0 else (b.low <= sig.tp3):
                sig.max_tp = 3
            sig.outcome = "TP1"
            sig.r_multiple = sig.rr_tp1
            sig.bars_held = j - sig.index
            return sig
    if end > sig.index + 1:
        last = bars[end - 1]
        sig.outcome = "timeout" if end - 1 < len(bars) - 1 or end == sig.index + 1 + max_hold else "open"
        sig.r_multiple = s * (last.close - sig.entry) / sig.risk if sig.risk else 0.0
        sig.bars_held = end - 1 - sig.index
    return sig


def summary_stats(signals):
    closed = [s for s in signals if s.outcome in ("TP1", "SL", "timeout")]
    wins = [s for s in closed if s.outcome == "TP1"]
    gross_win = sum(s.r_multiple for s in closed if s.r_multiple > 0)
    gross_loss = -sum(s.r_multiple for s in closed if s.r_multiple < 0)
    return {
        "signals": len(signals),
        "closed": len(closed),
        "tp1_wins": len(wins),
        "sl_losses": sum(1 for s in closed if s.outcome == "SL"),
        "timeouts": sum(1 for s in closed if s.outcome == "timeout"),
        "winrate_tp1": (len(wins) / len(closed)) if closed else 0.0,
        "expectancy_r": (statistics.fmean([s.r_multiple for s in closed])
                         if closed else 0.0),
        "profit_factor": (gross_win / gross_loss) if gross_loss else float("inf"),
        "total_r": sum(s.r_multiple for s in closed),
        "avg_score": statistics.fmean([s.score for s in signals]) if signals else 0.0,
    }


# --------------------------------------------------------------------------- #
# IO: CSV, demo data, Discord payload
# --------------------------------------------------------------------------- #

def valid_bar(o, h, l, c):
    """Sanity guard against bad prints: positive, finite, OHLC consistent."""
    import math as _m
    vals = (o, h, l, c)
    return (all(_m.isfinite(v) and v > 0 for v in vals)
            and h >= max(o, c) and l <= min(o, c) and h >= l)


def load_csv(path):
    bars = []
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh)
        fields = {f.lower().strip(): f for f in (reader.fieldnames or [])}
        need = ["open", "high", "low", "close"]
        if any(k not in fields for k in need):
            raise ValueError(f"CSV must have open/high/low/close columns, got {reader.fieldnames}")
        ts_key = next((fields[k] for k in ("timestamp", "time", "date", "datetime")
                       if k in fields), None)
        vol_key = fields.get("volume") or fields.get("vol")
        for row in reader:
            raw_ts = row[ts_key].strip() if ts_key else ""
            ts = None
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S",
                        "%Y-%m-%d", "%m/%d/%Y %H:%M"):
                try:
                    ts = datetime.strptime(raw_ts, fmt)
                    break
                except ValueError:
                    continue
            if ts is None:
                ts = datetime(2026, 1, 1) + timedelta(minutes=5 * len(bars))
            o, h, l, c = (float(row[fields[k]]) for k in ("open", "high", "low", "close"))
            if not valid_bar(o, h, l, c):
                continue  # bad print: skip, never trade on it
            bars.append(Bar(ts, o, h, l, c,
                            float(row[vol_key]) if vol_key and row[vol_key] else 0.0))
    bars.sort(key=lambda b: b.ts)
    return bars


def demo_bars(days=25, seed=42):
    """Synthetic 5-minute sessions: trending + choppy regimes, seeded."""
    rng = random.Random(seed)
    bars, price = [], 600.0
    start = datetime(2026, 1, 5, 9, 30)
    for d in range(days):
        day = start + timedelta(days=d)
        if day.weekday() >= 5:
            continue
        drift = rng.choice([0.045, -0.045, 0.02, -0.02, 0.0])  # per-bar drift
        vol_base = rng.uniform(0.5, 1.0)
        price += rng.gauss(0, 1.2)  # overnight gap
        for m in range(78):  # 09:30-16:00 in 5m bars
            shock = rng.gauss(drift, vol_base)
            o = price
            c = price + shock
            h = max(o, c) + abs(rng.gauss(0, vol_base * 0.45))
            l = min(o, c) - abs(rng.gauss(0, vol_base * 0.45))
            volume = rng.uniform(50_000, 200_000) * (1 + abs(shock))
            bars.append(Bar(day + timedelta(minutes=5 * m), o, h, l, c, volume))
            price = c
    return bars


def format_discord_payload(sig: Signal, symbol="SPY"):
    emoji = "🟢" if sig.direction == "CALL" else "🔴"
    comp = " · ".join(f"{k} {v:g}" for k, v in sig.components.items())
    return {
        "username": "Sniper Rebuild (educational)",
        "embeds": [{
            "title": f"{emoji} BUY {sig.direction} — {symbol}",
            "description": (f"Score **{sig.score:g}/13** · {sig.ts:%Y-%m-%d %H:%M}\n"
                            f"Entry {sig.entry:.2f} · SL {sig.stop:.2f} · "
                            f"TP1 {sig.tp1:.2f} · TP2 {sig.tp2:.2f} · TP3 {sig.tp3:.2f}\n"
                            f"RR(TP1) {sig.rr_tp1:.2f}R\n{comp}"),
            "footer": {"text": "Educational prototype. Not financial advice."},
        }],
    }


def maybe_send_webhook(signals, symbol="SPY"):
    """Dry-run print unless DISCORD_WEBHOOK_URL is set in the environment."""
    url = os.environ.get("DISCORD_WEBHOOK_URL", "").strip()
    for sig in signals:
        payload = format_discord_payload(sig, symbol)
        if not url:
            print("[webhook dry-run]", json.dumps(payload))
        else:
            req = urllib.request.Request(
                url, data=json.dumps(payload).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
                print(f"[webhook] {sig.ts} -> HTTP {resp.status}")


def write_ledger(signals, path):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["timestamp", "direction", "score", "entry", "stop",
                    "tp1", "tp2", "tp3", "rr_tp1", "last_sweep", "liq_bsl",
                    "liq_ssl", "outcome", "max_tp",
                    "r_multiple", "bars_held", "components"])
        for s in signals:
            w.writerow([s.ts.isoformat(sep=" "), s.direction, s.score,
                        f"{s.entry:.4f}", f"{s.stop:.4f}", f"{s.tp1:.4f}",
                        f"{s.tp2:.4f}", f"{s.tp3:.4f}", f"{s.rr_tp1:.3f}",
                        s.last_sweep, s.liq_bsl, s.liq_ssl,
                        s.outcome, s.max_tp, f"{s.r_multiple:.3f}", s.bars_held,
                        json.dumps(s.components)])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--csv", help="OHLCV CSV to scan")
    ap.add_argument("--demo", action="store_true", help="run on synthetic data")
    ap.add_argument("--min-score", type=float, default=9.0)
    ap.add_argument("--orb-bars", type=int, default=3)
    ap.add_argument("--cooldown-minutes", "--cooldown", type=int, default=15, dest="cooldown_minutes")
    ap.add_argument("--symbol", default="SPY")
    ap.add_argument("--out", default="ledger.csv")
    ap.add_argument("--webhook", action="store_true",
                    help="format Discord payloads (sends only if DISCORD_WEBHOOK_URL set)")
    args = ap.parse_args(argv)

    if args.demo:
        bars = demo_bars()
        print(f"Demo: {len(bars)} synthetic 5m bars "
              f"({bars[0].ts:%Y-%m-%d} .. {bars[-1].ts:%Y-%m-%d}), seed=42")
    elif args.csv:
        bars = load_csv(args.csv)
        print(f"Loaded {len(bars)} bars from {args.csv}")
    else:
        ap.error("pass --demo or --csv FILE")

    cfg = Config(min_score=args.min_score, orb_bars=args.orb_bars,
                 cooldown_minutes=args.cooldown_minutes)
    signals = scan(bars, cfg)
    for s in signals:
        print(f"{s.ts:%Y-%m-%d %H:%M} BUY {s.direction:4s} score={s.score:4.1f} "
              f"entry={s.entry:.2f} SL={s.stop:.2f} TP1={s.tp1:.2f} "
              f"TP2={s.tp2:.2f} TP3={s.tp3:.2f} pools BSL{s.liq_bsl}/SSL{s.liq_ssl} -> {s.outcome} "
              f"({s.r_multiple:+.2f}R, {s.bars_held} bars)")
    stats = summary_stats(signals)
    print("\nSummary (synthetic/demo or your data — not a performance claim):")
    for k, v in stats.items():
        print(f"  {k}: {v:.3f}" if isinstance(v, float) else f"  {k}: {v}")
    write_ledger(signals, args.out)
    print(f"Ledger written to {args.out}")
    if args.webhook:
        maybe_send_webhook(signals, args.symbol)
    return 0


if __name__ == "__main__":
    sys.exit(main())
