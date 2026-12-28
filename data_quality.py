"""Data-quality / provenance record for each live scan pass (2026-12-25).

Borrowed pattern (not code) from HKUDS/Vibe-Trading's data gateway:
every read carries its source, freshness and coverage, and a partial
or stale series is labelled degraded instead of silently posing as
complete. This module is annotation only — it never changes signal
generation, thresholds or shadows, so the forward test stays
comparable. A degraded flag means "distrust this pass's completeness"
(e.g. a signal may surface late), not "suppress signals".

Status per symbol:
  ok       latest session has every expected completed bar
  lagging  tail is exactly one completed bar behind (Yahoo publish
           lag inside a 5-minute poll is normal)
  degraded tail >= 2 bars behind, >= 2 interior bars missing,
           duplicate bars, or no bars at all for a session that
           should have started
  error    fetch failed (recorded by the caller, never fabricated)
"""
from datetime import datetime, timedelta

BAR_MINUTES = 5
OPEN_MINUTES = 9 * 60 + 30


def _grid(session_date, close_minutes, upto_minutes=None):
    """Expected regular-session bar starts (minutes after midnight)."""
    end = close_minutes if upto_minutes is None else min(
        close_minutes, upto_minutes)
    return list(range(OPEN_MINUTES, end, BAR_MINUTES))


def assess_bars(symbol, bars, now_et, close_minutes_for, is_session_day):
    """Quality record for one symbol's fetched regular-session bars.

    bars: scanner Bar objects (ET timestamps, bar starts), any order.
    now_et: aware ET datetime of the scan pass.
    close_minutes_for(date) -> session close in minutes after midnight.
    is_session_day(date) -> bool (weekday and not a market holiday).
    """
    today = now_et.date()
    now_minutes = now_et.hour * 60 + now_et.minute
    # Which session should the tail belong to? Today's, once the
    # first bar could have completed; otherwise the latest bar's day.
    if is_session_day(today) and now_minutes >= OPEN_MINUTES + BAR_MINUTES:
        session_date = today
        # Last bar start that has fully completed by now.
        upto = OPEN_MINUTES + BAR_MINUTES * (
            (now_minutes - BAR_MINUTES - OPEN_MINUTES) // BAR_MINUTES + 1)
    elif bars:
        session_date = max(b.ts.date() for b in bars)
        upto = None  # a finished session: expect the whole grid
    else:
        session_date = today
        upto = None
    expected = _grid(session_date, close_minutes_for(session_date), upto)
    expected_set = set(expected)

    session_bars = [b for b in bars if b.ts.date() == session_date]
    received_minutes = [b.ts.hour * 60 + b.ts.minute
                        for b in session_bars]
    received_set = set(received_minutes) & expected_set
    duplicates = len(received_minutes) - len(set(received_minutes))
    missing = sorted(expected_set - received_set)
    # Tail lag: expected bars after the newest received one. Interior
    # gaps are missing bars that are not part of the tail.
    if received_set:
        newest = max(received_set)
        tail_missing = [m for m in missing if m > newest]
        interior_missing = [m for m in missing if m < newest]
    else:
        tail_missing, interior_missing = missing, []
    lag_bars = len(tail_missing)
    zero_volume = sum(1 for b in session_bars if not b.volume)
    last_bar_ts = max((b.ts for b in bars), default=None)
    age_minutes = None
    if last_bar_ts is not None:
        age_minutes = round(
            (now_et - (last_bar_ts + timedelta(minutes=BAR_MINUTES))
             ).total_seconds() / 60.0, 1)

    issues = []
    if duplicates:
        issues.append(f"{duplicates} duplicate bar(s)")
    if interior_missing:
        issues.append(f"{len(interior_missing)} interior bar(s) missing")
    if lag_bars:
        issues.append(f"tail {lag_bars} completed bar(s) behind")
    if not session_bars and expected:
        issues.append("no bars for session")

    if duplicates or len(interior_missing) >= 2 or lag_bars >= 2 \
            or (not session_bars and expected):
        status = "degraded"
    elif lag_bars == 1 or interior_missing:
        status = "lagging"
    else:
        status = "ok"
    return {
        "symbol": symbol,
        "source": "yahoo_5m",
        "session_date": session_date.isoformat(),
        "status": status,
        "expected_bars": len(expected),
        "received_bars": len(received_set),
        "missing_bars": len(missing),
        "interior_missing_bars": len(interior_missing),
        "lag_bars": lag_bars,
        "duplicate_bars": duplicates,
        "zero_volume_bars": zero_volume,
        "total_bars_fetched": len(bars),
        "last_bar_ts": last_bar_ts.isoformat() if last_bar_ts else None,
        "last_bar_age_minutes": age_minutes,
        "issues": issues,
    }


def error_record(symbol, error, now_et):
    return {
        "symbol": symbol, "source": "yahoo_5m",
        "session_date": now_et.date().isoformat(),
        "status": "error", "expected_bars": None, "received_bars": 0,
        "missing_bars": None, "interior_missing_bars": None,
        "lag_bars": None, "duplicate_bars": 0, "zero_volume_bars": 0,
        "total_bars_fetched": 0, "last_bar_ts": None,
        "last_bar_age_minutes": None, "issues": [str(error)],
    }


def summarise(records):
    """Pass-level roll-up: degraded if any symbol is degraded/error."""
    degraded = [r["symbol"] for r in records
                if r["status"] in ("degraded", "error")]
    lagging = [r["symbol"] for r in records if r["status"] == "lagging"]
    return {
        "status": "degraded" if degraded else
                  "lagging" if lagging else "ok",
        "degraded_symbols": degraded,
        "lagging_symbols": lagging,
        "symbols": {r["symbol"]: r for r in records},
    }
