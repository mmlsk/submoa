#!/usr/bin/env python3
"""
alert_card.py — visual alert cards for the Sniper forward test.

Phase 2 of the Sniper Signal Desk (2026-12-25): the intraday hook
used to wake Muse with raw scan JSON and the worker improvised a
text report. This module renders one deterministic, cluster-collapsed
HTML card from a scan payload instead:

  - New forward signals are grouped by frozen cluster + direction
    with a 15-minute chain window (each signal within 15 minutes of
    the previous one in its group), so a correlated wave arrives as
    one card section with a count, not N separate alerts. Grouping
    is presentation only; the ledger keeps every signal.
  - Each signal row shows score/13 with the 13-segment weighted bar
    (components read back from the ledger, never recomputed), the
    entry/SL/TP ladder, expiry + DTE, and shadow A-J chips where
    unknown is visually distinct from evaluated/no.
  - Closures show outcome, R and an MFE/MAE whisker.
  - Footer carries running forward stats and the honesty labels:
    confluence is not a probability, R is before options costs,
    educational forward test, not a recommendation.

Usage:
  python3 alert_card.py --from-scan last_scan.json --out alert_card.html
  python3 alert_card.py --session 2026-12-24 --out example.html
      (renders that session's forward signals as new + closed;
       for verification/example cards, labelled as such)
"""
import argparse
import html
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cluster_exposure import CLUSTER_OF  # noqa: E402
from scanner import COMPONENT_MAX  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB = os.path.join(HERE, "forward_ledger.db")
CHAIN_MINUTES = 15

CLUSTER_LABEL = {
    "index_semis": "Index + semis",
    "mega_tech": "Mega tech",
    "aapl": "AAPL",
    "tsla": "TSLA",
}


def group_signals(signals, chain_minutes=CHAIN_MINUTES):
    """Group by (cluster, direction), chaining gaps <= chain_minutes.

    Signals are dicts with symbol, direction, signal_ts (ISO).
    Returns [{cluster, direction, signals:[...]}, ...] ordered by
    first signal time. A signal whose symbol is outside the frozen
    clusters forms its own single-symbol group.
    """
    ordered = sorted(signals, key=lambda s: s["signal_ts"])
    groups = []
    open_group = {}  # (cluster, direction) -> group dict
    for sig in ordered:
        cluster = CLUSTER_OF.get(sig["symbol"], sig["symbol"].lower())
        key = (cluster, sig["direction"])
        ts = datetime.fromisoformat(sig["signal_ts"])
        group = open_group.get(key)
        if group is not None:
            last_ts = datetime.fromisoformat(
                group["signals"][-1]["signal_ts"])
            if ts - last_ts > timedelta(minutes=chain_minutes):
                group = None
        if group is None:
            group = {"cluster": cluster, "direction": sig["direction"],
                     "signals": []}
            groups.append(group)
            open_group[key] = group
        group["signals"].append(sig)
    return groups


def _ledger_row(conn, sig):
    if sig.get("id") is not None:
        row = conn.execute("SELECT * FROM signals WHERE id=?",
                           (sig["id"],)).fetchone()
    else:
        row = conn.execute(
            "SELECT * FROM signals WHERE mode='forward' AND symbol=? "
            "AND signal_ts=? AND direction=?",
            (sig["symbol"], sig["signal_ts"], sig["direction"])).fetchone()
    return dict(row) if row else {}


def enrich(conn, signals):
    """Attach ledger components/shadows/outcome detail to payload rows."""
    out = []
    for sig in signals:
        row = _ledger_row(conn, sig)
        merged = {**row, **{k: v for k, v in sig.items()
                             if v is not None}}
        # Ledger is authoritative for components and shadow columns.
        for key in ("components", "shadow_e", "shadow_f", "shadow_g",
                    "shadow_h", "shadow_j", "mfe_r", "mae_r", "bars_held",
                    "max_tp", "outcome_ts", "premium_r",
                    "premium_detail"):
            if key in row:
                merged[key] = row[key]
        if isinstance(merged.get("components"), str):
            merged["components"] = json.loads(merged["components"])
        if isinstance(merged.get("premium_detail"), str):
            merged["premium_detail"] = json.loads(
                merged["premium_detail"])
        # Payload rows carry the snapshot as 'premium'; ledger rows
        # as premium_detail. Normalise to one key for rendering.
        if not merged.get("premium_detail") and merged.get("premium"):
            merged["premium_detail"] = merged["premium"]
        out.append(merged)
    return out


def shadow_chips(sig):
    """[(label, state)] state in {yes, no, unknown} for shadows A-J
    (I reserved for the correlation-regime candidate)."""
    ts = sig["signal_ts"]
    hour = int(ts[11:13])
    chips = [
        ("A ≥10", "yes" if sig["score"] >= 10 else "no"),
        ("B 11–13 ET", "yes" if 11 <= hour < 13 else "no"),
        ("C core", "yes" if sig["symbol"] in ("MSFT", "IWM", "SPY")
         else "no"),
    ]
    gate = sig.get("premium_gate") or {}
    if "allowed" in gate:
        chips.append(("D premium", "yes" if gate["allowed"] else "no"))
    else:
        chips.append(("D premium", "unknown"))
    for label, key in (("E break-retest", "shadow_e"),
                       ("F GEX wall", "shadow_f"),
                       ("G retrace+FVG", "shadow_g"),
                       ("H cluster", "shadow_h"),
                       ("J pulse", "shadow_j")):
        value = sig.get(key)
        chips.append((label, "unknown" if value is None
                      else "yes" if value else "no"))
    return chips


def _esc(value):
    return html.escape(str(value), quote=True)


def _segment_bar(components, direction):
    colour = "#0f766e" if direction == "CALL" else "#e11d48"
    segs = []
    for name, maximum in COMPONENT_MAX.items():
        earned = (components or {}).get(name, 0) or 0
        fill = max(0.0, min(1.0, earned / maximum)) if maximum else 0
        segs.append(
            f'<div class="seg" style="flex:{maximum}" '
            f'title="{_esc(name)} {earned:g}/{maximum:g}">'
            f'<i style="background:{colour};'
            f'transform:scaleX({fill:.3f})"></i></div>')
    return f'<div class="segs">{"".join(segs)}</div>'


def _chips_html(sig):
    parts = []
    for label, state in shadow_chips(sig):
        cls = {"yes": "chip on", "no": "chip",
               "unknown": "chip unknown"}[state]
        suffix = " ?" if state == "unknown" else ""
        parts.append(f'<span class="{cls}">{_esc(label)}{suffix}</span>')
    return f'<div class="chips">{"".join(parts)}</div>'


def _premium_line(sig):
    """Suggested-contract snapshot line; unknown stays visible."""
    detail = sig.get("premium_detail") or sig.get("premium")
    if not detail:
        return ""
    if detail.get("status") != "ok":
        return ('<div class="meta">premium snapshot: unknown'
                + (f' ({_esc(detail["reason"])})'
                   if detail.get("reason") else "") + "</div>")
    spread = detail.get("spread_pct_of_mid")
    theta = detail.get("theta_per_day")
    return (f'<div class="meta">contract {_esc(sig["direction"])} '
            f'{detail["strike"]:g} · ask {detail["ask"]:.2f} '
            f'(bid {detail["bid"]:.2f}'
            + (f', spread {spread * 100:.1f}%' if spread is not None
               else "")
            + f') · IV {detail["iv"] * 100:.0f}%'
            + (f' · θ {theta:+.2f}/day' if theta is not None else "")
            + "</div>")


def _signal_row(sig):
    direction = sig["direction"]
    colour = "#0f766e" if direction == "CALL" else "#e11d48"
    strong = sig["score"] >= 10
    risk = abs(sig["entry"] - sig["stop"]) or 1e-9
    rr1 = abs(sig["tp1"] - sig["entry"]) / risk
    dte = sig.get("dte")
    expiry = (f'exp {_esc(sig.get("expiry_date", ""))}'
              + (" · 0DTE" if dte == 0 else f" · {dte} DTE"
                 if dte is not None else ""))
    return f"""
    <div class="row{' strong' if strong else ''}">
      <div class="rowhead">
        <span class="sym">{_esc(sig['symbol'])}
          <span style="color:{colour};font-weight:700">{direction}</span>
          {'<span class="strongtag">STRONG</span>' if strong else ''}</span>
        <span class="score"><b>{sig['score']:.2f}</b><small> /13</small></span>
      </div>
      {_segment_bar(sig.get('components'), direction)}
      <div class="meta">{_esc(sig['signal_ts'][11:16])} ET · {expiry}</div>
      {_premium_line(sig)}
      <div class="ladder">
        <span><small>STOP</small>{sig['stop']:.2f}</span>
        <span><small>ENTRY</small>{sig['entry']:.2f}</span>
        <span><small>TP1 +{rr1:.2f}R</small>{sig['tp1']:.2f}</span>
        <span><small>TP2</small>{sig['tp2']:.2f}</span>
        <span><small>TP3</small>{sig['tp3']:.2f}</span>
      </div>
      {_chips_html(sig)}
    </div>"""


def _closure_row(sig):
    status = sig.get("status", "")
    r = sig.get("r_multiple")
    colour = "#0f766e" if (r or 0) > 0 else "#e11d48" if (r or 0) < 0 \
        else "var(--hatch-widget-muted)"
    # Whisker scale -1.6R .. +2.6R.
    lo, hi = -1.6, 2.6
    pos = lambda v: max(0.0, min(100.0, (v - lo) / (hi - lo) * 100))
    mfe, mae = sig.get("mfe_r"), sig.get("mae_r")
    whisker = ""
    if mfe is not None and mae is not None:
        whisker = f"""
      <div class="whisker">
        <div class="wbar" style="left:{pos(-mae):.1f}%;"
             ></div>
        <div class="wrange" style="left:{pos(-mae):.1f}%;
             width:{pos(mfe) - pos(-mae):.1f}%"></div>
        <div class="wzero" style="left:{pos(0):.1f}%"></div>
        <div class="wmark" style="left:{pos(r or 0):.1f}%;
             background:{colour}"></div>
      </div>
      <div class="meta">MFE +{mfe:.2f}R · MAE −{mae:.2f}R
        · {sig.get('bars_held') or '—'} bars</div>"""
    dte = sig.get("dte")
    expiry = (f'exp {_esc(sig.get("expiry_date", ""))}'
              + (" · 0DTE" if dte == 0 else f" · {dte} DTE"
                 if dte is not None else ""))
    return f"""
    <div class="row">
      <div class="rowhead">
        <span class="sym">{_esc(sig['symbol'])}
          <span style="font-weight:700">{_esc(sig['direction'])}</span>
          <span class="meta">{_esc(status)}</span></span>
        <span class="score" style="color:{colour}">
          <b>{r:+.2f}R</b></span>
      </div>
      <div class="meta">signal {_esc(sig['signal_ts'][11:16])} ET
        · score {sig['score']:.2f}/13 · {expiry}
        {f"· premium R {sig['premium_r']:+.2f} (est.)" if sig.get('premium_r') is not None else ''}</div>
      {whisker}
    </div>"""


CSS = """
*{box-sizing:border-box;font-family:inherit}
.wrap{color:var(--hatch-widget-text);background:var(--hatch-widget-bg);
padding:14px}
h{font-size:15px;font-weight:700}
.sub{color:var(--hatch-widget-muted);font-size:12px;margin:2px 0 10px}
.group{border:1px solid var(--hatch-widget-border);border-radius:14px;
padding:10px 12px;margin:10px 0;background:var(--hatch-widget-surface)}
.ghead{display:flex;justify-content:space-between;align-items:baseline;
font-size:12px;letter-spacing:.04em;color:var(--hatch-widget-muted);
text-transform:uppercase}
.ghead b{color:var(--hatch-widget-text);font-size:13px}
.row{padding:9px 0;border-top:1px solid var(--hatch-widget-border)}
.row:first-of-type{border-top:none}
.row.strong{border-left:3px solid #0f766e;padding-left:9px}
.rowhead{display:flex;justify-content:space-between;align-items:baseline}
.sym{font-size:16px;font-weight:600}
.strongtag{font-size:10px;font-weight:700;letter-spacing:.06em;
color:#0f766e;border:1px solid #0f766e;border-radius:999px;
padding:1px 7px;vertical-align:2px}
.score b{font-size:17px;font-variant-numeric:tabular-nums}
.score small{color:var(--hatch-widget-muted)}
.segs{display:flex;gap:2px;margin:7px 0 5px}
.seg{height:6px;border-radius:3px;position:relative;overflow:hidden;
background:var(--hatch-widget-surface-muted)}
.seg i{position:absolute;inset:0;transform-origin:left}
.meta{color:var(--hatch-widget-muted);font-size:11.5px}
.ladder{display:flex;gap:6px;margin:8px 0 2px;font-size:12.5px;
font-variant-numeric:tabular-nums}
.ladder span{flex:1;text-align:center;border:1px solid
var(--hatch-widget-border);border-radius:9px;padding:5px 2px}
.ladder small{display:block;color:var(--hatch-widget-muted);
font-size:9.5px;letter-spacing:.05em}
.chips{display:flex;flex-wrap:wrap;gap:5px;margin-top:8px}
.chip{font-size:10.5px;border:1px solid var(--hatch-widget-border);
border-radius:999px;padding:2px 8px;color:var(--hatch-widget-muted)}
.chip.on{background:#0f766e;border-color:#0f766e;color:#fff;
font-weight:600}
.chip.unknown{border-style:dashed;opacity:.75}
.whisker{position:relative;height:14px;margin:8px 0 2px}
.wrange{position:absolute;top:6px;height:3px;border-radius:2px;
background:var(--hatch-widget-surface-muted)}
.wzero{position:absolute;top:2px;width:1px;height:11px;
background:var(--hatch-widget-muted)}
.wmark{position:absolute;top:3px;width:9px;height:9px;border-radius:50%;
transform:translateX(-50%)}
.degraded{border:1px solid #d97706;color:#d97706;border-radius:10px;
padding:7px 10px;font-size:12px;margin:8px 0}
.foot{color:var(--hatch-widget-muted);font-size:11px;margin-top:10px;
line-height:1.45}
.stats{font-size:12.5px;margin-top:10px;font-variant-numeric:tabular-nums}
"""


def render_card(new_signals, closed, forward_stats=None, example=False,
                data_quality=None):
    """HTML fragment for widget.create_html_file_widget."""
    groups = group_signals(new_signals)
    parts = [f"<style>{CSS}</style><div class=\"wrap\">"]
    title = "Sniper signal alert"
    if example:
        title += " · example"
    parts.append(f'<div class="h">{title}</div>')
    wave = ""
    if len(new_signals) > 1:
        wave = (f"{len(new_signals)} new signals in "
                f"{len(groups)} cluster group"
                f"{'s' if len(groups) != 1 else ''} · ")
    parts.append(
        f'<div class="sub">{wave}confluence /13, not a probability · '
        f'educational forward test on free Yahoo 5m data</div>')
    if data_quality and data_quality.get("status") == "degraded":
        degraded = ", ".join(data_quality.get("degraded_symbols") or [])
        parts.append(
            f'<div class="degraded">⚠ Data degraded this pass'
            f'{f" ({_esc(degraded)})" if degraded else ""}: Yahoo '
            f'bars stale/missing, so this pass may be incomplete and '
            f'a signal may surface late. Signals are not suppressed.'
            f'</div>')
    for group in groups:
        label = CLUSTER_LABEL.get(group["cluster"],
                                  group["cluster"].upper())
        count = len(group["signals"])
        span = ""
        if count > 1:
            span = (f" · {group['signals'][0]['signal_ts'][11:16]}–"
                    f"{group['signals'][-1]['signal_ts'][11:16]} ET"
                    f" · one correlated wave, counted {count}× in "
                    f"the ledger")
        parts.append(
            f'<div class="group"><div class="ghead">'
            f'<span><b>{_esc(label)}</b> {group["direction"]}</span>'
            f'<span>{count} signal{"s" if count != 1 else ""}</span>'
            f'</div><div class="meta">{span}</div>'
            + "".join(_signal_row(s) for s in group["signals"])
            + "</div>")
    if closed:
        total_r = sum(s.get("r_multiple") or 0 for s in closed)
        parts.append(
            f'<div class="group"><div class="ghead">'
            f'<span><b>Closed</b></span>'
            f'<span>{len(closed)} · {total_r:+.2f}R</span></div>'
            + "".join(_closure_row(s) for s in
                      sorted(closed, key=lambda s: s["signal_ts"]))
            + "</div>")
    if forward_stats:
        fs = forward_stats
        winrate = (f"{fs['winrate_tp1'] * 100:.1f}% TP1"
                   if fs.get("winrate_tp1") is not None else "—")
        expectancy = (f"{fs['expectancy_r']:+.3f}R expectancy"
                      if fs.get("expectancy_r") is not None else "—")
        parts.append(
            f'<div class="stats">Forward ledger: {fs["signals"]} '
            f'signals · {fs["closed"]} closed · {fs["open"]} open · '
            f'{winrate} · {expectancy} · {fs["total_r"]:+.2f}R total</div>')
    parts.append(
        '<div class="foot">R is underlying-price R before options '
        'premium, spread and slippage. Premium R, when shown, is a '
        'parallel estimate (buy at ask, BS exit at entry IV minus '
        'half the entry spread; headline excl. markup/fees/FX/IV '
        'change, labelled parallels from 2026-12-30). '
        'Shadow chips: filled = '
        'qualifies, outline = evaluated/no, dashed ? = unknown '
        '(never counted as no). Not financial advice, not a trade '
        'recommendation.</div></div>')
    return "".join(parts)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sniper alert card renderer")
    ap.add_argument("--from-scan", help="scan JSON from live_forward.py")
    ap.add_argument("--session",
                    help="render a past session as an example card")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    conn = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    if args.from_scan:
        with open(args.from_scan) as fh:
            scan = json.load(fh)
        new = [s for s in scan.get("new_signals", [])
               if s.get("mode") == "forward"]
        closed = [s for s in scan.get("closed", [])
                  if s.get("mode") == "forward"]
        card = render_card(enrich(conn, new), enrich(conn, closed),
                           scan.get("forward_stats"),
                           data_quality=scan.get("data_quality"))
        summary = {"new": len(new), "closed": len(closed),
                   "groups": len(group_signals(new))}
    elif args.session:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM signals WHERE mode='forward' "
            "AND substr(signal_ts,1,10)=? ORDER BY signal_ts",
            (args.session,))]
        closed = [r for r in rows if r["status"] != "open"]
        card = render_card(enrich(conn, rows), enrich(conn, closed),
                           example=True)
        summary = {"new": len(rows), "closed": len(closed),
                   "groups": len(group_signals(rows)), "example": True}
    else:
        ap.error("one of --from-scan or --session is required")
    with open(args.out, "w") as fh:
        fh.write(card)
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
