# SubMOA Live Dashboard — display layer contract

The live dashboard is a hosted display layer (currently a Muse Space
named **SubMOA Live Dashboard**). Its code does not live in this repo.
This document is the contract any dashboard implementation must follow,
so the display can be rebuilt anywhere (static page, small web app)
without touching the scanner.

## Golden rule

**The scanner computes; the dashboard renders.** The dashboard never
recomputes scores, signals, outcomes or statistics. If a number is not
in the state payload, the dashboard does not show it. This keeps the
display incapable of drifting from the tested logic.

## Data flow

```
live_forward.py scan pass (every 5 min, US hours)
  → atomic write of sniper_state.json (temp file + os.replace)
  → push of the full payload to the dashboard store (ingestState)
  → dashboard renders the latest stored payload verbatim
```

- Push-based, not pull: the dashboard never reads the scanner's disk.
- A stale dashboard means check `generated_at_utc` first.
- Outside US market hours the payload simply stops advancing; the
  dashboard labels it with its as-of time rather than pretending live.

## State payload (`sniper_state.json`)

Top-level keys:

| Key | Contents |
|---|---|
| `generated_at_utc` | Payload generation time (UTC ISO) |
| `market_open` | Whether the US session was open at generation |
| `forward_start_utc` | Forward-test ledger start |
| `symbols` | Per-symbol live state (below) |
| `recent_signals` | Latest 30 signals with outcome/shadow fields |
| `latest_session` | Today's date, signal count, open count, closed R |
| `forward_stats` / `backfill_stats` | Ledger stats, always kept separate |
| `shadow_stats` | Per-shadow scoped figures (A–J) |
| `data_quality` | Overall status + degraded/lagging symbol lists |
| `premium_stats` | Premium-adjusted parallel R summary + model note |
| `notes` | Human-readable caveats shipped with the payload |

Per-symbol entry: `ts`, `price`, `evaluated`, `gate`, `call_score`,
`put_score`, `best_direction`, `best_score`, `edge`,
`call_components` / `put_components` (13 named components),
`component_max`, `plan` (entry/stop/TP1–3/RR/ATR), `levels`
(VWAP ± bands, ORB, PDH/PDL, open, POC/VAH/VAL), `detail`
(structure, EMA, RSI, MACD, sweeps, FVG counts, zones, HTF bias,
efficiency ratio), `closes` (sparkline series), `open_signal`,
`latest_signal` (with shadow E/F/G/H/J values), `data_quality`.

## Rendering rules

1. **Unknown ≠ no.** Shadow values are tri-state: qualifies /
   evaluated-no / unknown (null). Render unknown distinctly (grey,
   "—"), never as a negative.
2. **Scoped figures stay scoped.** Cumulative shadow totals are never
   labelled out-of-sample; forward and backfill stats never merge.
3. **Premium R is an estimate.** Label the model (buy at ask,
   Black-Scholes exit at entry IV, minus half spread; headline
   excl. broker commissions/markup, FX, IV change; labelled
   Freedom24-commission / XTB-markup-comparison / IV-shock
   parallels from 2026-12-30). Unknown premium R renders as "—",
   not 0.
4. **Data quality is visible.** Degraded/lagging symbols get a banner
   or badge; degraded data never hides signals.
5. **As-of always shown.** Every view carries the payload timestamp
   and market-open state.
6. **No performance claims.** Stats render with their scope and the
   payload `notes`; profitability is unestablished and the UI must
   not imply otherwise.

## Rebuilding elsewhere

Any static page or small server that (a) accepts a pushed JSON payload,
(b) stores the latest one, and (c) renders per the rules above is a
conforming dashboard. The scanner side needs only the push target
changed; `sniper_state.json` generation is already atomic and
self-contained.
