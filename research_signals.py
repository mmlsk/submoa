"""Pure research definitions. A result is an observation, never an order.

Only pre-cut features go in. No broker, state, data fetching, chart or ledger.
"""
from __future__ import annotations

from datetime import datetime
from math import isfinite, prod
from statistics import median

DEFINITION = "submoa_laboratory_v1_2027-01-01"
SPECS = {
    # Minutes ET: decision, bar length, planned stop fraction, capital cap per slot.
    "S01": (855, 15, .0125, .47),
    "S02": (840, 15, .0150, .47),
    "S03": (600, 5, .0125, .47),
    "S04": (600, 15, .0450, .22),
}


def finite(x):
    return isinstance(x, (float, int)) and not isinstance(x, bool) and isfinite(x)


def score(code, rows, gate, threshold):
    """Point-in-time cross section. Input order is prior liquidity rank."""
    if code == "S03":
        if not rows or not finite(rows[0].get("relative")) or not finite(threshold):
            raise ValueError("missing lagged stock/bond spread")
        r = rows[0]
        if r["symbol"] != "SPY":
            raise ValueError("SPY only")
        take = gate and r["relative"] <= threshold
        return (["SPY"] if take else [], ["SPY"] if gate else [],
                "last-four filter; SPY minus TLT {:.4%}, training Q1 {:.4%}".format(
                    r["relative"], threshold))
    if not gate:
        return [], [], "outside fixed calendar or warm-up"
    if len(rows) < 30 or len({r["symbol"] for r in rows}) != len(rows):
        raise ValueError("incomplete or duplicated cross-section")
    if code == "S01":
        ranked = sorted(rows, key=lambda r: (-r["season"], r["symbol"]))
        best = ranked[0]
        take = best["season"] >= .001
        return ([best["symbol"]] if take else [],
                [rows[0]["symbol"]] if take else [],
                f'largest average same-clock residual {best["season"]:.4%}; minimum 0.10%')
    if code == "S02":
        mid = median(r["shock"] for r in rows)
        eligible = [r for r in rows if r["shock"]-mid <= -.015 and r["flow"] >= 2]
        if not eligible:
            return [], [], "no -1.50% relative drop at twice normal turnover"
        best = min(eligible, key=lambda r: (r["shock"], r["symbol"]))
        return ([best["symbol"]], [rows[0]["symbol"]],
                "relative shock {:.4%}; turnover {:.2f}x".format(
                    best["shock"]-mid, best["flow"]))
    if code == "S04":
        leaders = sorted((r for r in rows if r["path_return"] > 0),
                         key=lambda r: (-r["path_return"], r["symbol"]))[:10]
        smooth = sorted(leaders, key=lambda r: (
            -r["persistence"], -r["path_return"], r["symbol"]))
        return ([r["symbol"] for r in smooth[:2]],
                [r["symbol"] for r in leaders[:2]],
                "most positive minus negative days among up to ten positive 60-session leaders")
    raise ValueError("unregistered mechanism")


def decision(frame):
    """Shared entry point. Deliver a reason even if an input is unavailable."""
    unknown = dict(state="unknown", picks=[], alternative=[])
    try:
        code = frame["cell"]
        minute, interval, _, _ = SPECS[code]
        if frame.get("source") not in ("development", "fixture", "paper_offline"):
            raise ValueError("unrecognized source")
        if not frame.get("complete") or frame.get("provisional", False):
            raise ValueError("unconfirmed bar")
        start, end, seen = [datetime.fromisoformat(frame[k]) for k in
                            ("bar_start", "decision", "observed")]
        if any(x.utcoffset() is None for x in (start, end, seen)):
            raise ValueError("missing time zone")
        if ((end-start).total_seconds() != interval*60 or
                (end.hour*60+end.minute, end.second, end.microsecond) != (minute,0,0)
                or not 0 <= (seen-end).total_seconds() < interval*60):
            raise ValueError("incomplete or stale observation")
        if type(frame["gate"]) is not bool:
            raise ValueError("unknown calendar")
        rows = frame["rows"]
        keys = {"S01": ("season",), "S02": ("shock","flow"),
                "S03": ("relative",), "S04": ("path_return","persistence")}[code]
        for r in rows:
            if not all(finite(r.get(k)) for k in (*keys,"ref","vol")) or min(r["ref"],r["vol"]) <= 0:
                raise ValueError("missing price, capacity or causal feature")
        picks, alt, why = score(code, rows, frame["gate"], frame.get("threshold"))
        return dict(state="setup" if picks else "skip", picks=picks, alternative=alt,
                    reason=why, definition=DEFINITION)
    except (KeyError, TypeError, ValueError, IndexError, ArithmeticError) as exc:
        return dict(unknown, definition=DEFINITION, reason=str(exc) or "unavailable")
