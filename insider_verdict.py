"""The insider ledger's pass/fail rule. Reads only; records nothing.

Rule, reasons and limits: docs/insider-rule.md, fixed on 2027-01-01 before
any forward entry existed. Changing a number here means a new version and
a new start date.
"""
import math
import statistics
from datetime import date, datetime

import insider_ledger as ledger
import insider_rule as rule

RULE_VERSION = "insider_rule_v1_2027-01-04"
LEDGER_DEFINITION = rule.DEFINITION
START = rule.START
FIRST_COUNTED_MONTH = "2027-04"     # Jan-Mar 2027 are warm-up, not counted
LOOKS = (12, 24, 36, 48, 60)        # counted calendar months
BOUNDARIES = {
    12: 4.56,
    24: 3.22,
    36: 2.63,
    48: 2.28,
    60: 2.04,
}   # O'Brien-Fleming, K=5, one-sided 2.5% (2.038 * sqrt(5 / k))
STOP_LOOKS = (24, 36, 48)
MIN_POSITIONS = 20.0                # average daily open counted positions
MIN_COVERAGE = 0.90                 # counted / should-have-counted signals

MEANING = {
    "COLLECTING": "No look has been reached yet.",
    "CONTINUE": "Not clear yet. Wait for the next look.",
    "PASS": "The signal is accepted as real on paper. Real money may be "
            "considered under its own written rule.",
    "STOP": "Average monthly excess is zero or negative. End the test; "
            "no real money.",
    "INCONCLUSIVE": "No PASS after 60 counted months. Treat as no "
                    "demonstrated edge; no real money.",
    "INVALID": "Signal coverage is below 90%. No verdict; fix detection "
               "or prices and start again with a new version.",
}


def _as_date(today):
    if today is None:
        return datetime.now(rule.ET).date()
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, str):
        return date.fromisoformat(today)
    return today


def _add_months(ym, delta):
    year, month = map(int, ym.split("-"))
    total = year * 12 + (month - 1) + delta
    return f"{total // 12:04d}-{total % 12 + 1:02d}"


def _double_bp(item):
    val = item.get("double_bp")
    return item.get("excess_2x_bp") if val is None else val


def _coverage(signals, checks, last_month, changed):
    """Share of signals that should have counted through `last_month`."""
    since = START.isoformat()
    counted, missed = set(), set()

    def in_window(filed):
        if not filed or filed < since or filed[:7] > last_month:
            return False
        return not changed or filed < changed

    for row in signals:
        if row.get("mode") != "forward":
            continue
        filed = row.get("filed")
        if not in_window(filed):
            continue
        key = (filed, row.get("issuer_cik"))
        if row.get("definition") == LEDGER_DEFINITION and row.get("counted"):
            counted.add(key)
            continue
        if (row.get("in_universe") is not False
                and row.get("eligible") is not False
                and row.get("status") != "open"):
            missed.add(key)

    for item in checks:
        src = item.get("source")
        comp = item.get("comparison") or {}
        if src == "late_signal":
            filed = comp.get("filed")
            if (in_window(filed)
                    and comp.get("in_universe") is not False
                    and comp.get("eligible") is not False):
                missed.add((filed, comp.get("issuer_cik")))
        elif src == "quarterly_audit":
            for bucket in ("would_count", "unknown"):
                for entry in comp.get(bucket) or ():
                    filed = entry.get("filed")
                    if in_window(filed):
                        missed.add((filed, entry.get("issuer_cik")))

    missed -= counted
    expected = len(counted) + len(missed)
    share = len(counted) / expected if expected else None
    return {
        "counted": len(counted),
        "missed": len(missed),
        "expected": expected,
        "share": None if share is None else round(share, 4),
    }


def _running(counted_rows):
    """Running figures across counted months; displayed only, never decide."""
    n = len(counted_rows)
    if not n:
        return {"counted_months": 0, "mean_excess_bp": None,
                "sd_excess_bp": None, "t": None, "mean_double_bp": None}
    excesses = [m["excess_bp"] for m in counted_rows]
    doubles = [_double_bp(m) for m in counted_rows]
    mean_bp = statistics.fmean(excesses)
    sd_bp = statistics.stdev(excesses) if n >= 2 else None
    t_val = (mean_bp / (sd_bp / math.sqrt(n))
             if sd_bp is not None and sd_bp > 0 else None)
    mean_2x = (statistics.fmean(doubles)
               if all(v is not None for v in doubles) else None)
    return {
        "counted_months": n,
        "mean_excess_bp": round(mean_bp, 2),
        "sd_excess_bp": None if sd_bp is None else round(sd_bp, 2),
        "t": None if t_val is None else round(t_val, 3),
        "mean_double_bp": None if mean_2x is None else round(mean_2x, 2),
    }


def _look(size, counted_rows, signals, checks, changed):
    """One scheduled look at the first `size` counted months."""
    window = counted_rows[:size]
    last_month = window[-1]["month"]
    excesses = [m["excess_bp"] for m in window]
    doubles = [_double_bp(m) for m in window]
    mean_bp = statistics.fmean(excesses)
    sd_bp = statistics.stdev(excesses)
    t_val = mean_bp / (sd_bp / math.sqrt(size)) if sd_bp > 0 else None
    mean_2x = (statistics.fmean(doubles)
               if all(v is not None for v in doubles) else None)
    cov = _coverage(signals, checks, last_month, changed)
    boundary = BOUNDARIES[size]

    if cov["expected"] > 0 and cov["share"] < MIN_COVERAGE:
        result = "INVALID"
    elif (t_val is not None and t_val >= boundary
          and mean_2x is not None and mean_2x > 0):
        result = "PASS"
    elif size in STOP_LOOKS and mean_bp <= 0:
        result = "STOP"
    elif size == LOOKS[-1]:
        result = "INCONCLUSIVE"
    else:
        result = "CONTINUE"

    return {
        "months": size,
        "last_month": last_month,
        "result": result,
        "boundary": boundary,
        "mean_excess_bp": round(mean_bp, 2),
        "sd_excess_bp": round(sd_bp, 2),
        "t": None if t_val is None else round(t_val, 3),
        "mean_double_bp": None if mean_2x is None else round(mean_2x, 2),
        "coverage": cov["share"],
        "coverage_counted": cov["counted"],
        "coverage_expected": cov["expected"],
    }


def evaluate_data(data, today=None):
    """Evaluate the verdict rule on a `insider_ledger.read()` snapshot."""
    day = _as_date(today)
    today_month = day.isoformat()[:7]
    start_month = START.isoformat()[:7]
    signals = data.get("signals") or []
    checks = data.get("source_checks") or []
    monthly = data.get("monthly") or []

    changed = min(
        (r["filed"] for r in signals
         if r.get("mode") == "forward"
         and r.get("filed", "") >= START.isoformat()
         and r.get("definition") != LEDGER_DEFINITION),
        default=None,
    )
    end_month = min(today_month, changed[:7]) if changed else today_month

    warmup, counted, skipped, pending = [], [], [], []
    for item in sorted(monthly, key=lambda m: m["month"]):
        ym = item["month"]
        if ym < start_month or ym >= end_month:
            continue
        if not item.get("complete"):
            if ym >= FIRST_COUNTED_MONTH:
                pending.append(ym)
            continue
        if ym < FIRST_COUNTED_MONTH:
            warmup.append(ym)
            continue
        mean_pos = item.get("mean_positions")
        if mean_pos is None:
            mean_pos = item.get("mean_open") or 0.0
        if (not item.get("missing")
                and item.get("excess_bp") is not None
                and mean_pos >= MIN_POSITIONS):
            counted.append(item)
        else:
            skipped.append(ym)

    last_closed = _add_months(end_month, -1)
    cov_now = _coverage(signals, checks, last_closed, changed)
    out = {
        "rule": RULE_VERSION,
        "ledger_definition": LEDGER_DEFINITION,
        "as_of": day.isoformat(),
        "verdict": "COLLECTING",
        "counted_months": len(counted),
        "warmup_months": warmup,
        "skipped_months": skipped,
        "pending_months": pending,
        "next_look": None,
        "next_look_month": None,
        "rules_changed_on": changed,
        "running": _running(counted),
        "coverage": cov_now,
        "looks": [],
    }

    first_pending = min(pending) if pending else None
    for size in LOOKS:
        if len(counted) < size:
            out["next_look"] = size
            anchor = max(last_closed, _add_months(FIRST_COUNTED_MONTH, -1))
            out["next_look_month"] = _add_months(anchor, size - len(counted))
            break
        if first_pending and first_pending <= counted[size - 1]["month"]:
            out["next_look"] = size
            out["next_look_month"] = counted[size - 1]["month"]
            break
        entry = _look(size, counted, signals, checks, changed)
        out["looks"].append(entry)
        out["verdict"] = entry["result"]
        if out["verdict"] != "CONTINUE":
            break
    return out


def evaluate(path, today=None):
    """Verdict so far, read-only through `insider_ledger.read(path)`."""
    return evaluate_data(ledger.read(path), today=today)


def _fmt_bp(val):
    return "none" if val is None else f"{val:+.1f} bp"


def _fmt_pct(val):
    return "none" if val is None else f"{val:.1%}"


def text(out):
    """Plain-text summary of the verdict, next look, and running figures."""
    verdict = out["verdict"]
    lines = [
        f"{verdict}: {MEANING[verdict]}",
        f"Rule:           {out['rule']}, from {START} "
        f"(counted from {FIRST_COUNTED_MONTH})",
    ]
    nxt = ""
    if out["next_look"]:
        nxt = (f", next look at {out['next_look']} "
               f"(earliest {out['next_look_month']})")
    lines.append(f"Counted months: {out['counted_months']}{nxt}")
    if out["warmup_months"]:
        lines.append(f"Warm-up:        {len(out['warmup_months'])} "
                     f"({', '.join(out['warmup_months'])}, not counted)")
    if out["skipped_months"]:
        tail = ", ".join(out["skipped_months"][-6:])
        lines.append(f"Skipped months: {len(out['skipped_months'])} "
                     f"({tail}, <{int(MIN_POSITIONS)} open or missing)")
    if out.get("pending_months"):
        tail = ", ".join(out["pending_months"][-6:])
        lines.append(f"Pending months: {len(out['pending_months'])} "
                     f"({tail}, awaiting settlement)")
    if out["rules_changed_on"]:
        lines.append(f"Ledger definition changed on "
                     f"{out['rules_changed_on']}; count ended there.")
    cov = out["coverage"]
    if cov["expected"]:
        lines.append(f"Coverage:       {_fmt_pct(cov['share'])} "
                     f"({cov['counted']}/{cov['expected']} signals)")
    run = out["running"]
    t_str = "none" if run["t"] is None else f"{run['t']:+.2f}"
    lines.append(
        f"Running figures (decide nothing): {run['counted_months']} mo, "
        f"mean {_fmt_bp(run['mean_excess_bp'])}, t {t_str}, "
        f"2x-cost {_fmt_bp(run['mean_double_bp'])}")
    for item in out["looks"]:
        lt = "none" if item["t"] is None else f"{item['t']:+.2f}"
        lines.append(
            f"Look at {item['months']} ({item['last_month']}): "
            f"{item['result']}, mean {_fmt_bp(item['mean_excess_bp'])}, "
            f"t {lt} (bar {item['boundary']:.2f}), "
            f"2x-cost {_fmt_bp(item['mean_double_bp'])}, "
            f"coverage {_fmt_pct(item['coverage'])}")
    return "\n".join(lines)
