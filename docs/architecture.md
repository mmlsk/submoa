# Sniper Trader — Architecture Blueprint

**As built, 28 December 2026.** Original educational recreation of the
confluence-score indicator concept, forward-tested on free data.
Research only, not financial advice, no performance claim.

---

## 1. System overview

```
                        ┌─────────────────────────────────────────────┐
  Yahoo chart API ─────►│  live_forward.py  (scan pass, every 5 min)  │
  Yahoo options ───────►│   fetch → quality → scan → record → resolve  │
  Treasury XML ────────►│   → premium snapshot → H refresh → export   │
  Mboum (daily) ───────►└──────┬──────────────────┬───────────────────┘
                               │                  │
                    forward_ledger.db      sniper_state.json (atomic)
                    iv_history.db                 │
                    sina_compare.db        Signal Desk Space (push-fed,
                               │            renders, never recomputes)
                    alert_card.py ──► visual alert card in chat
                               │
                    daily summary 22:15 · IV recording 22:05 · Sina 22:40
```

Design principles, in priority order:

1. **Ledger integrity over everything.** Every forward signal is kept,
   win or lose; nothing is backfilled into the forward record; past rows
   are never rewritten by later logic changes.
2. **Annotation, never suppression.** Shadows, gates and quality flags
   annotate alongside the untouched main ledger. Nothing blocks
   recording. A failure in any annotation degrades to `unknown` with a
   reason — never a silent "no", never an aborted pass.
3. **No lookahead.** Completed bars only, confirmed pivots, completed
   HTF bars, prior-session joins for IV rank / Mboum / Treasury / GEX OI.
4. **Free data, labelled honestly.** Yahoo unofficial endpoint, Mboum
   free tier, Treasury par yields, SEC EDGAR (dashboard). Stale,
   degraded and unknown states are first-class outputs.
5. **One source of truth.** The scanner computes; the Desk renders
   `sniper_state.json` verbatim and cannot drift from tested logic.

## 2. Universe and signal generation (`scanner.py`)

- **Universe:** SPY, QQQ, IWM, AAPL, MSFT, NVDA, AMZN, GOOGL, META,
  TSLA, AMD, MU. Fixed — same-day ranking is not applicable by design.
- **Bars:** Yahoo 5-minute, regular session only, capped at the session
  close (13:00 ET early closes), completed bars only, bad-print guard
  (`valid_bar`: OHLC consistency, positivity, finiteness).
- **Score:** 13 named components summing to 13, computed both directions
  every bar close. Structure 1.5, BOS/MSS 1.0, EMA 9/20 0.5, VWAP 1.5,
  ORB 1.0, momentum flip 1.5, liquidity sweep 1.5, FVG 1.0,
  supply/demand 1.0, volume profile 0.75, PDH/PDL 0.75, open price 0.5,
  HTF bias 0.5. Known flaw, documented: ~half the points are present in
  nearly every signal (component inflation); the score does not
  calibrate except the small 10+ bucket.
- **Signal rule:** score ≥ 9.0, ≥ 0.75 edge over the other side, regime
  filter, min-RR, 15-minute throttle, confirmed-only (bar close), no
  entries in the last 30 minutes of the session.
- **Trade plan:** entry at signal-bar close (residual optimism, noted),
  stop beyond structure clamped to [0.5, 1.6]×ATR, TP1–3 from deduped
  structural levels. Suggested options expiry: 0DTE for SPY/QQQ/IWM,
  holiday-aware Friday weekly for single names, with DTE.
- **Outcome resolution:** bar-by-bar TP1 / SL / EOD; same-bar tie =
  SL wins; gap-through-stop fills at the bar open (worse than −1R);
  MFE/MAE and bars held recorded. R is underlying-price R before
  options premium, spread and slippage.

The Pine v6 indicator (`sniper_rebuild.pine`) mirrors the concept for
TradingView; it is a faithful structural port, not a behavioural clone
(BOS/MSS persistence, chop gate, volume-profile binning, zone lifetime
diverge). The v2.7.0 script compiled and rendered on SPY 5m in
TradingView. Python is canonical.

The live space exports a chart sidecar through `live_charts.py`.
The page reuses the completed bars and optional study geometry from
the scan and module passes. Its signal and module queries use read-only
connections. The public ETF midpoint cache lives in HTTP workers and
never flows back to the scanner, paper trades, alerts or test. See
[the chart data contract](live-space.md#inspect-a-candle).

## 3. Scan pass workflow (`live_forward.run_once`)

Serialised by a blocking `flock`; SQLite in WAL mode with 30 s busy
timeout, so hook, summary and manual runs cannot race the ledger.

1. **Shadow F snapshot** (first pass in 09:00–10:30 ET window): freeze
   pre-open GEX for SPY/QQQ/IWM from Yahoo chains, OI prior close,
   r = 0.04 frozen. Failure → F unknown all day, never backfilled.
2. **Per symbol** (error-isolated; one failure never kills the pass):
   fetch regular + premarket bars in one Yahoo call → data-quality
   record (expected vs received bars, gaps, tail lag, duplicates;
   ok/lagging/degraded/error; never suppresses signals) → scan →
   record new forward signals with all shadow annotations computed at
   recording time → premium snapshot attach → resolve open signals →
   write per-symbol state snapshot.
3. **Shadow H refresh** across touched sessions (annotation depends on
   concurrent exposure, not symbol processing order).
4. **Provenance manifest** row for the pass (SHA-256 of stored summary;
   failure never breaks the job).
5. **Atomic state export** to `sniper_state.json` (temp + `os.replace`).
6. **Result JSON** to stdout: new signals, closures, errors, stats.

Idempotency: `UNIQUE(mode, symbol, signal_ts, direction)` +
`INSERT OR IGNORE`. A rerun records nothing twice.

## 4. Shadow system (measurement layer)

Each shadow is one pre-stated hypothesis, annotated at recording time
(because intraday/premarket/chain data expires), judged out-of-sample
from its start date, grouped by day/cluster. Cumulative filtered totals
are never labelled out-of-sample.

| Shadow | Hypothesis in one line | Start |
|---|---|---|
| A | Score ≥10 signals outperform | 2026-12-16 |
| B | 11:00–13:00 ET entries outperform | 2026-12-16 |
| C | MSFT/IWM/SPY outperform (reading: edge was in-sample) | 2026-12-16 |
| D | Premium gate (earnings-in-window, IV rank >70; 0DTE exempt) improves a long-premium book | 2026-12-17 |
| E | Break-and-retest of max(PMH,PDH)/min(PML,PDL) location | 2026-12-22 |
| F | Pre-open GEX wall ahead makes index signals worse | 2026-12-28 |
| G | 50–78.6% retrace + unmitigated FVG location | 2026-12-28 |
| H | ≥3rd concurrent same-cluster exposure is worse | 2026-12-28 |
| I | Reserved: correlation regime, after F/G/H judged | — |
| J | Pulse participation (RVOL ≥1.5 + directional share ≥0.55) | 2026-12-28 |

Judgement bars: F/H/J ≥30 sessions and ≥50 flagged/qualifiers; G ~50
qualifying. A–E have no pre-stated bars (known methodological gap).
Record-only beside the shadows: premium-adjusted parallel R (buy at
ask, Black-Scholes exit at entry IV, r = prior-close 1Mo Treasury
yield, minus half entry spread; headline excl. broker
commissions/markup/FX/IV change; snapshot only if discovered
≤20 min after bar close, else unknown) and IV skew/term snapshots.
Main execution venue from 2026-12-29: Freedom24 Smart, USD account
(US options USD 0.65/contract, no per-order fee, standard 100-share
contracts; Tier-1 `premium_r_freedom24_adj` parallel from
2026-12-30, XTB markup kept as comparison only). Account options
permission for short legs / same-day expiry unverified.

## 5. Storage (`forward_ledger.db`, `iv_history.db`, `sina_compare.db`)

- `signals` — one row per signal: mode (forward/backfill), symbol, ts,
  direction, score, entry/stop/TP1–3, ATR, components JSON, status,
  outcome, R, MFE/MAE, expiry/DTE, shadow E/F/G/H/J value + detail JSON,
  premium R + detail. Indexed on (mode, signal_ts).
- `state_snapshot` — latest per-symbol dashboard payload.
- `data_quality` — per-symbol per-pass coverage records.
- `runs` — pass log with real new-signal counts and errors.
- `gex_snapshot` — frozen daily F snapshots.
- `provenance_manifest` — source registry rows with SHA-256 hashes,
  vintage and definition version per job.
- `iv_history` — daily ATM IV (~30 DTE) per ticker; rank needs 20+
  prior sessions. `iv_skew_history` — record-only skew/term.
  `mboum_iv_rank` — daily 1Y weighted IV rank snapshots (interim D
  source until Yahoo rank matures; prior-day only, ≤7 days old).
- `sina_compare` — Sina-vs-Yahoo bar comparison, diagnostic only;
  Sina feeds nothing. ~10 sessions toward a fallback verdict.

## 6. Scheduling and delivery

| Job | Cadence | Role |
|---|---|---|
| `sniper-forward` hook | 5 min, US hours self-gated | Scan pass; wakes on new/closed signals or 12/12 symbol outage; renders cluster-collapsed alert card |
| Signal Desk refresh | 5 min | Push state into the Space; no-op outside hours |
| `sniper-daily-iv-recording` | Weekdays 22:05 Warsaw | Yahoo ATM IV + skew/term + Mboum snapshot (4 weighted req) |
| `sniper-forward-daily-summary` | Weekdays 22:15 Warsaw | Final scan + day report, all shadows A–J with scoped figures |
| `sniper-sina-yahoo-compare` | Weekdays 22:40 Warsaw | Bar-source comparison |
| Daily market briefing | ~11:59 Warsaw | Separate; shares Mboum budget (~5 weighted/day) |

Holiday/early-close handling is calendar-aware in code (market
holidays skip, early closes shorten, 31 Dec full session).

## 7. Dashboard integration (Signal Desk)

Server-backed Space, slug `sniper-signal-desk`. Contract: the scanner
exports `sniper_state.json`; a refresh job pushes it via `ingestState`;
the Space renders scores, 13 attributes, trade plans, shadow chips
(qualifies / evaluated-no / unknown visually distinct), premium-R line,
data-quality banner and ledger strip. It never recomputes. A stale Desk
means check the state file timestamp first — Desk ≠ scanner.

## 8. Failure modes and guards (post 2026-12-28 audit)

- Yahoo outage → per-symbol errors, degraded flags, hook wakes on
  12/12; signals may surface late and revise the day after summary.
- Annotation/gate exception → unknown with reason, alert preserved.
- Overlapping passes → flock serialises; WAL readers don't block.
- Torn dashboard JSON → atomic replace.
- Rerun overwrite → Sina keeps ok record; Mboum budget guard;
  IV client failure reported, not fatal.
- Early-close after-hours prints → capped at session close.
- Known open: no Yahoo 429 backoff yet; H completeness for
  late-arriving sessions; unbounded runs/quality table growth;
  Pine/Python BOS/MSS + chop-gate alignment pending
  Mateusz's decision (signal-generation change, never retro-applied).

## 9. Evidence status (24 Dec close)

182 forward signals, 54.4% TP1, +0.117R expectancy, PF 1.256,
+21.357R before options costs; backfill −0.20R/155 separate. Two
correlated trend days dominate; profitability unestablished. The
system's job is measurement discipline, not a claim of edge.
