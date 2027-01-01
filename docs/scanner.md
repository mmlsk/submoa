# The scanner and the 12-symbol forward test

Reference for the scoring, the Pine script and the main runtime. The
project overview is in [README.md](../README.md).

SubMOA (formerly Sniper Rebuild) is an independent, educational recreation of the *concept* behind confluence-score
day-trading indicators (session VWAP, opening-range breakout, market structure,
liquidity sweeps, FVGs, supply/demand zones, volume profile, prior-day levels,
a transparent 0–13 confluence score, and BUY CALL / BUY PUT labels with entry/SL/TP1–3).
Written from scratch from public descriptions of such tools — **no proprietary
code was used or copied**, and the score weights below are this prototype's own
design choices, not a claim about any commercial product's internals.

> **Not financial advice. No performance claim.** A confluence score is a
> summary of how many heuristics agree; it is not a probability of profit.
> Options can expire worthless. Validate everything on your own data.

## Files

| File | What it is |
|---|---|
| `sniper_rebuild.pine` | TradingView Pine Script **v6** indicator, price overlays and a separate study pane |
| `scanner.py` | Stdlib-only Python implementation of the same core logic + outcome simulation |
| `live_forward.py` | Free Yahoo 5m forward-test scanner + ledger (182 forward signals at 2026-12-24 close) |
| `break_retest.py` / `gex_shadow.py` / `retrace_fvg.py` / `cluster_exposure.py` / `pulse_participation.py` | Shadow E/F/G/H/J annotations (annotation only, never block recording) |
| `premium.py` / `premium_r.py` | Shadow D premium gate + premium-adjusted parallel R estimate |
| `iv_history.py` / `mboum_iv.py` | Daily ATM IV + record-only skew/term; Mboum IV-rank snapshots |
| `data_quality.py` / `provenance.py` / `treasury_rate.py` | Per-pass data-quality flags, provenance manifest, Treasury rate for premium R |
| `sina_compare.py` | Sina-vs-Yahoo 5m comparison (diagnostic only, feeds nothing) |
| `alert_card.py` | Cluster-collapsed visual alert card renderer |
| `test_*.py` | `unittest` suite (168 tests at 2026-12-28 audit) |

## The score (transparent, 13 components, sums to 13)

Public evidence (seller's Whop gallery dashboard + feature list) shows a score
out of **13** — e.g. CALL Score 6/13, PUT Score 3/13, Best Score 6, Event:
WAIT — built from ~15 technicals including VWAP, volume profile, market
structure, liquidity pools, FVG, ORB, OP (open price), PDH/PDL, supply &
demand, momentum flips, BOS/MSS, and an EMA 9/20 cross the seller confirmed
counts as **one** condition on the 5m. This prototype mirrors that public
feature list with its own 13 named components and its own weights (not the
seller's internals, which are not public):

Bullish (CALL) and bearish (PUT) scores are computed every bar close.
Direction = higher side ("Best Score"); a signal needs score ≥ min-score
(default **9.0/13** — note 6/13 was a WAIT in the seller's screenshot),
a ≥ 0.75 edge over the other side, regime filter pass, min-RR pass, and the
**15-minute throttle** elapsed. Signals require a confirmed bar in both
the current Pine study and the Python scanner. A forming reading is not
a signal.

| # | Component | Max | Bullish version (bearish mirrored) |
|---:|---|---:|---|
| 1 | Market structure | 1.5 | HH & HL confirmed swings (0.9; one of them 0.45) + regime alignment (0.6) |
| 2 | BOS/MSS | 1.0 | Close breaks last swing high (1.0; within 5 bars 0.6); labelled MSS when against prior regime |
| 3 | EMA 9/20 cross | 0.5 | EMA9 > EMA20 (0.35) + fresh cross ≤3 bars (0.15) — one condition, per seller |
| 4 | VWAP bias | 1.5 | Above session VWAP (0.9) + VWAP rising (0.3) + ≤1.5 ATR extended (0.3) |
| 5 | ORB | 1.0 | Above opening-range high (15 min default) |
| 6 | Momentum flip | 1.5 | RSI 50–72 (0.5; >72 only 0.15) + MACD hist > 0 (0.4) + hist rising (0.3) + flip event: hist sign change / RSI crossing 50 (0.3) |
| 7 | Liquidity sweep/pools | 1.5 | SSL sweep this bar (1.5; ≤3 bars 0.9). Dashboard also counts unswept pools: BSL n / SSL n |
| 8 | FVG | 1.0 | Price at/inside unmitigated bullish FVG |
| 9 | Supply & demand | 1.0 | Price at/inside displacement-origin demand zone |
| 10 | Volume profile | 0.75 | Above session POC (0.45) + above value-area low (0.3) |
| 11 | PDH/PDL | 0.75 | Above prior-day high (0.75; within 0.5 ATR 0.35) |
| 12 | Open Price (OP) | 0.5 | Above today's OP — close of first 1m candle (0.3) + above prior-day OP magnet (0.2) |
| 13 | HTF/MTF bias | 0.5 | Completed 1H bar bullish (0.25) + completed 15m bar bullish (0.25), close vs EMA20 |

The Pine dashboard separates the current CALL and PUT readings, RSI,
MACD histogram, ATR, VWAP and higher-timeframe direction from the last
plan and its state. **Expand all 13 scores** shows the component pairs.
The scanner ledger carries score, components, last sweep and pool counts
per signal.

**Trade plan.** Entry = signal-bar close. Stop = beyond the sweep/structure
level + 0.1 ATR, clamped to [0.5, 1.6] × ATR. TP1/TP2/TP3 = structural levels
beyond entry (ORB edges, PDH/PDL, OP/prior OP, POC/VAH/VAL, VWAP ±1σ bands, confirmed
swings, zone edges), deduplicated within 0.25 ATR, each at least 0.3 ATR past
the previous target; if structure is missing or absurdly far, ATR multiples
(1.0 / 1.8 / 2.8 × ATR) fill in. Signals with RR-to-TP1 below the minimum
(default 0.8R) are suppressed.

**Regime/chop filter.** No signals when ADX < 18 *and* efficiency ratio
(|net move| ÷ path length, 20 bars) < 0.15 *and* price is within 0.3 ATR of
VWAP. (Python scanner uses the efficiency-ratio + VWAP-distance part;
ADX is Pine-only.)

**Non-repainting.** Signals evaluate only on confirmed bar close. Pivots use
equal left/right length, so a swing is known only `pivotLen` bars after it
prints. The display places swing labels at confirmation. PDH/PDL use the
standard prior-completed-day `request.security` pattern. VWAP and volume
profile accumulate causally inside the session.

## Pine indicator (`sniper_rebuild.pine`)

1. On the live page choose **Pine → Copy Pine v6** or **Download .pine**.
   In the [Pine Editor](https://www.tradingview.com/support/solutions/43000763320-how-to-work-with-pine-editor/)
   create a new indicator, replace the entire starter template with the
   source and choose **Add to chart**. Do not append a second declaration.
   Saving a private copy requires an available script slot.
2. Use standard intraday candles, preferably 1m, 5m or 15m, regular hours.
   The default session is 09:30 to 16:00 New York, with a 15-minute opening
   range. The chart feed and its delay determine when values update.
3. In **Settings → Inputs**, choose **Confluence** or one of the 13
   individual conditions under **Setup**. Confluence enters on a confirmed
   close. A single condition must cross 80% of its weight on one side
   only; the bracket uses the next adjacent in-session open and one ATR
   each way. These are Pine studies, not the live module ledger.
4. Choose a **Lower pane**: mirrored scores, RSI, MACD histogram, ATR,
   volume, efficiency, VWAP distance, ADX or the 15m/1h bias. The price
   chart has separate switches for averages, VWAP and bands, session
   levels, the approximate profile, structure, sweeps and zones. The
   Data Window carries other values at the cursor.
5. Enable **Entry, SL and TP lines** to follow each plan separately. The first
   confirmed SL or TP1 touch ends a bracket; a tie goes to SL. A regular
   session close ends remaining plans. TP2 and TP3 are guides, not exits.
   Hover an entry label for prices. The dashboard includes the latest
   plan's time (session timezone), state and number of open plans.
6. Alert conditions are available for confluence CALL or PUT, a component,
   SL and TP1. The dynamic JSON alert is for confirmed confluence entries.
   Loading the study does not create a TradingView alert or send an order.

The study is an indicator, not a broker or a Strategy Tester backtest.
Use the Python ledger for recorded outcomes. Pine's ADX gate, BOS/MSS,
profile, zone lifetime, clocks and entry cutoffs differ from Python. The
page's **5m signals** and **Paper positions** never come from Pine.
The study retains up to 40 zones; closed plans are trimmed first, with
a hard cap of 48 plans. See TradingView's [bar states](https://www.tradingview.com/pine-script-docs/concepts/bar-states/)
and [visuals](https://www.tradingview.com/pine-script-docs/visuals/overview/).

## Python scanner (`scanner.py`)

Stdlib only (Python 3.10+). No pandas needed.

```bash
python3 scanner.py --demo                      # synthetic data, end-to-end
python3 scanner.py --csv bars.csv              # your OHLCV data
python3 scanner.py --csv bars.csv --min-score 9.5 --orb-bars 3 --cooldown-minutes 15
python3 scanner.py --demo --webhook            # Discord payloads, dry-run print
DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/... \
  python3 scanner.py --csv bars.csv --webhook  # actually sends
python3 -m unittest test_scanner -v            # 20 tests
```

CSV format (header required, case-insensitive):
`timestamp,open,high,low,close,volume` with timestamps like `2026-01-05 09:30`.
Sessions are calendar days in the timestamps; `--orb-bars` is the opening range
in bars (3 × 5m = 15m default), so match it to your bar size. Output: one line
per signal, a summary (TP1 win rate, expectancy in R, profit factor, total R),
and `ledger.csv` with score, component breakdown, plan, outcome, and R.

Outcome model: full exit at TP1; **conservative same-bar handling** — if stop
and TP1 both print inside one bar, it counts as a stop-out. `max_tp` records
the furthest target touched on the TP1 bar. Max hold 78 bars, then timeout at
close. Partials/trailing would change R materially and are not modelled.

### Demo run (synthetic data — plumbing check, not evidence of edge)

Seeded synthetic 5-minute sessions (1,482 bars, 19 trading days, trending +
choppy regimes), default settings:

```
signals: 59   closed: 59   tp1_wins: 29   sl_losses: 30
winrate_tp1: 0.492   expectancy_r: -0.006   profit_factor: 0.987
total_r: -0.383     avg_score: 9.447
```

These numbers describe a random-walk generator with injected drift, **not**
markets. They only prove the pipeline runs and the accounting is consistent.

## Known limitations

- **Pine verification scope.** The v2.7.0 script compiled and displayed
  its overlays, score pane, dashboard and historical brackets on SPY 5m
  in TradingView on 2027-01-01. This was outside market hours, not a
  live-tick or alert-delivery test. It does not establish Python parity.
- **Feed latency.** A delayed chart produces delayed readings and signals.
  The independent midpoint preview on the SubMOA page does not change
  the price feed used by Pine.
- **Volume profile is an approximation.** Session bars' volume is spread
  uniformly across fixed-width price bins (width = 0.25 × ATR at session open,
  anchored at the open). True profile needs tick or lower-timeframe data;
  POC/VAH/VAL will differ somewhat from a dedicated profile tool, especially
  on higher timeframes.
- **FVG/zone and sweep definitions are heuristic.** Mitigation = full trade
  through an FVG / close through an S/D zone; displacement = body > 1 ATR.
  Other definitions are defensible and will change scores.
- **Backtest caveats (scanner).** Bar-close entry assumes you can transact at
  the close; no slippage, spread, commissions, options premium decay/IV, or
  partial fills. Same-bar SL-first is conservative but still an assumption.
  Score weights were chosen a priori, not fitted — do not tune them on the
  same data you judge them on (overfitting), and expect live results to be
  worse than any in-sample ledger.
- **Underlying vs option.** The plan is in underlying price terms. Translating
  to a call/put contract (strike, expiry, delta, IV) is a separate decision
  this prototype deliberately does not make.
- **OP approximation on coarse bars.** OP is defined as the close of the first
  1-minute candle. On a 5m chart (Pine or scanner CSV) the first bar's close
  (09:35) approximates it; use 1m bars/data for the exact level. HTF/MTF bias
  likewise uses completed 15m/1H bars only, so it lags by design.
- Session handling assumes a single regular session per day in one timezone;
  overnight/extended-hours behaviour is out of scope.

## Live forward test (added 2026-12-14)

`live_forward.py` wires the scanner to free Yahoo Finance 5m bars
(SPY QQQ IWM AAPL MSFT NVDA AMZN GOOGL META TSLA AMD MU, ~1 month warm-up,
completed bars only, no entries after 15:30 ET) and records every signal in
SQLite `forward_ledger.db`:

- `mode='forward'` — only signals whose bar closed after the ledger's
  `forward_start_utc` (2026-12-14T02:33:31Z). The honest forward test.
- `mode='backfill'` — last-10-days historical rows for plumbing verification,
  excluded from forward stats.
- Outcomes resolve as bars arrive: TP1 / SL (same-bar tie = SL) / EOD flat.
  R is underlying-price R, before options premium/spread/slippage.

Run manually: `python3 live_forward.py` · stats: `--stats-only` ·
freshness check: `--check-only`.

Automation: hook `sniper-forward` polls every 5 min, self-gates to US market
hours (09:30–16:10 ET Mon–Fri), stays silent unless a forward signal opens or
closes; cron `sniper-forward-daily-summary` reports weekdays ~22:15 Warsaw.

**Dashboard state (2026-12-25).** `scan(..., state_out=[])` also emits a
per-bar dashboard state: evaluated bars carry both-side scores, all 13
components per side, key levels and a hypothetical plan for the leading
side; gated bars (opening range / throttle / chop) carry the gate name and
no scores. `live_forward.py` upserts the latest state per symbol into the
ledger's `state_snapshot` table (capped at the session close, so early-close
post-session prints never pose as live state) and exports
`sniper_state.json` — snapshot + recent signals + forward/shadow/backfill
stats — every pass. That file is the Sniper Signal Desk Space's only data
contract; the Space renders it and never recomputes scores. Writing state
is annotation-only and does not change signal generation (tested).

**Visual alert cards (2026-12-25, phase 2).** `alert_card.py` renders one
deterministic cluster-collapsed HTML card from a scan payload: new signals
grouped by frozen cluster + direction with a 15-minute chain window (one
correlated wave = one card section with a count), each row score/13 with
13-segment bar, entry/SL/TP ladder, expiry + DTE and shadow A–J chips
(unknown dashed, never merged with no); closures with R and MFE/MAE
whisker; forward-stats footer. The `sniper-forward` hook saves each scan
to `last_scan.json` and its worker renders + embeds the card with 2–4
text lines (wave summary, STRONG ≥10, closure net R, stats, named shadow
qualifiers), falling back to the full text report if rendering fails.
Grouping is presentation only; the ledger keeps every signal.

**Data quality + premium-adjusted R (2026-12-25, from 2026-12-28 session).**
Borrowed patterns (not code) from HKUDS/Vibe-Trading's data gateway and
options accounting; see
`~/workspace/your_files/strategy-audits/vibe-trading-sniper-audit-2026-12-25.md`.
`data_quality.py` records one provenance/coverage row per symbol per scan
pass in the ledger's `data_quality` table (expected vs received completed
bars for the latest session, interior gaps, tail lag, duplicates, last-bar
age, source). Status ok / lagging (one bar behind) / degraded (tail ≥2,
≥2 interior gaps, duplicates, no bars, fetch error). Degraded is a label,
never a suppressor: it rides in the scan payload, the alert-card banner,
`sniper_state.json` (top-level + per-symbol) and the daily summary, so a
stale/partial Yahoo pass cannot pose as complete and a late signal is
explained, not surprising. First live check already earned its keep:
Yahoo's 2026-12-24 early-close bars for SPY/IWM end at 12:45 ET (12:50 and
12:55 missing, QQQ complete), correctly flagged degraded.
`premium_r.py` snapshots the suggested long contract at signal time
(suggested expiry, strike nearest entry, Yahoo chain bid/ask/IV/spread/
theta; one chain fetch per symbol+expiry per pass; only when discovered
within 20 minutes of bar close — a late-discovered signal records unknown,
its entry quote is not recoverable) and estimates premium R at outcome:
buy at ask, Black-Scholes exit (European, q=0) at the ledger's exit
underlying price with entry IV held constant and r = prior-close
1-month Treasury par yield (`treasury_rate.py`, Desk2Quant-audit step 1
picked 2026-12-26 before the first recording; 3-month, then labelled
constant 0.04, as fallbacks — rate/tenor/vintage stored on the snapshot;
r=0 would have biased CALL premium R down and PUT up by ~3-5% of weekly
ATM premium), minus half the entry spread,
floored at −1 (risk unit = premium paid). Excluded from the headline
and labelled: broker commissions/markup, FX, IV change, American
exercise, Yahoo-vs-broker quote difference. Stored as `premium_detail` JSON + `premium_r` on the signal
row, reported in scan payload, alert card, state export and daily summary
beside — never instead of — underlying R. Recording starts 2026-12-28;
earlier signals stay NULL (not recorded, never reclassified). Neither
feature changes signal generation, thresholds or shadows A–H.

**Solved implied volatility (approved 2027-01-01).** Yahoo's IV field is
about 5% on the ETFs' short-dated contracts where the market implied
27–37%, so the headline premium R is unusable for SPY, QQQ and IWM. From
`premium_r.SOLVED_IV_START_DATE` (the first session after the merge, the
owner's decision; definition `solved_iv_v1_2027-01-04`) each snapshot
with a picked contract also stores the volatility solved back from the
option's own price: bisection on `bs_price` between 0.1% and 500%, at the
mid of bid and ask, only when both are above zero and not crossed. There
is no fallback to the last trade. Too cheap for any volatility (below
intrinsic included) records `below_floor`; too dear records
`above_ceiling`; under 15 regular-session minutes left records unknown.
The value is stored under two clocks, each named on the row:

- `solved_iv_trading`: regular-session minutes to the expiry-day close
  over 252 × 390. It counts nights and weekends as zero, so a value for a
  contract expiring tomorrow or after a weekend is overstated by it, as the
  calendar clock understates it. No overnight weight is assumed.
- `solved_iv_calendar`: time to 16:00 on expiry day over 365 days, the
  clock the headline uses.

Neither is on the scale of VIX or of Yahoo's field, and the two must not
be pooled. The bid and ask are also solved, as a range. The option's last
trade time and the spot's quote time are stored separately when Yahoo
gives them; Yahoo gives no time for the bid and ask, and its option quotes
lag. At outcome `premium_r_solved_iv` uses the headline's model with the
exit valued at the trading-clock value on the trading clock. It is an
annotation in its own column: it never replaces or pools with
`premium_r`, and earlier rows stay empty.

**Provenance / terms manifest (2026-12-26).** Desk2Quant-audit step 2:
`provenance.py` holds a source registry (endpoint template — never
credentials — terms/redistribution handling, vintage/no-lookahead rule,
use scope, definition version) for Yahoo 5m bars, Yahoo options,
Treasury par yields, Mboum IV rank and Sina 5m. Every snapshot job
writes one `provenance_manifest` row per fetch batch into its own DB
(forward ledger for scan passes, premium snapshots and shadow F GEX;
`iv_history.db` for ATM IV + Mboum; `sina_compare.db` for the
comparison): status, vintage, retrieval time and a SHA-256 of the
payload — raw XML for Treasury, the stored summary (labelled
`stored_summary`) where raw payloads are not retained. Manifest
writes never break a scan or recording job; failures surface in the
job result. Annotation only: no signal, threshold, shadow or outcome
changes. Audit:
`~/workspace/your_files/strategy-audits/desk2quant-free-data-sniper-audit-2026-12-26.md`.

**Record-only IV skew/term snapshot (from 2026-12-28 session).**
Desk2Quant-audit step 3, picked 2026-12-27: the daily IV job
(`iv_history.py`, weekdays ~22:05 Europe/Warsaw) also stores one
`iv_skew_history` row per ticker in `iv_history.db` from the same
Yahoo chains — put IV at 95%/90% moneyness, call IV at 105%/110%
(nearest strike, rejected if >3% from target), `skew_5pct` =
put95 − call105, `skew_10pct` = put90 − call110 at the ~30 DTE
expiry, plus nearest-expiry-after-session-day ATM IV and
`term_slope` = ATM30 − nearest ATM (never the 0DTE chain).
Status ok/partial/unknown with reasons; failed tickers record
unknown. Chain history is perishable, so this records now and
judges later: pre-stated candidate hypothesis in `iv_history.py`
(high prior-session skew_5pct, top tercile of ≥20 prior sessions,
→ worse PUT premium-R-minus-underlying-R), judged grouped by
session after ≥30 sessions and ≥50 evaluated PUT signals with
premium R, after shadows F/G/H's first reading and the J decision.
No gate, no score points, no shadow annotation yet; ledger,
threshold and shadows A–H unchanged.

**Tier-1 measurement upgrade (picked 2026-12-29, from 2026-12-30
session).** From the options-mathematics study notes
(`~/workspace/your_files/options-mathematics-study-notes/`).
Measurement only — signal generation, threshold, shadows and the
headline premium-R estimate are unchanged; earlier rows keep their
v1 fields, never backfilled. Definitions
`premium_r_tier1_v3_2026-12-30` / `nearest_skew_v1_2026-12-30`:
(1) ok premium snapshots also record entry Greeks
(delta/gamma/theta/vega), premium % of entry, moneyness, TP1/SL
distance in premium units, expiry breakeven, required move (price/
ATR/premium), expected move to expiry, and a put-call parity
staleness check (ok/degraded/unknown; degraded never suppresses —
American exercise/dividends can move parity legitimately);
(2) at outcome, labelled parallel estimates join the headline in
their own columns: `premium_r_freedom24_adj` (main broker from
2026-12-29: Freedom24 Smart, USD account; USD 0.65 per US-options
contract on buy and sell, no per-order fee, standard 100-share
multiplier, no FX leg), `premium_r_markup_adj` (0.25% XTB markup on
buy and sell, kept as a comparison only) and
`premium_r_iv_minus5` / `premium_r_iv_plus5` (exit IV ∓/± 5 vol
points); (3) the daily IV job also records the same moneyness skew
points at the nearest expiry (traded tenor) from the chain already
fetched for the term point — no extra Yahoo fetch. The pre-stated
high-skew PUT hypothesis stays tied to the ~30 DTE `skew_5pct`
series. `premium_stats` reports Tier-1 snapshot/parity counts and
scenario expectancies beside the headline. The Freedom24 parallel
was added later on 2026-12-29, before the first Tier-1 recording,
when Mateusz made Freedom24 Smart (USD) the main SubMOA broker;
definition v3 supersedes the same-day v2 before any Tier-1 row
existed. Listed US options there are standard 100-share contracts
(no XTB-style fractional sizing; NANOS aside), and multi-leg orders
exist in principle for all 12 watchlist tickers — account options
permission/margin for short legs and same-day-expiry availability
remain to be verified in his account, so short-premium structures
stay unimplemented and shadow D remains a long-premium gate.

**Shadow J — Pulse participation (2026-12-27, from 2026-12-28 session).**
From the @7he_reason OUTLIER audit
(`~/workspace/your_files/strategy-audits/outlier-threads-sniper-audit-2026-12-26.md`):
Smart Clouds/Levels/Earnings Casino/Sky duplicate existing components;
Pulse participation is the one new family. `pulse_participation.py`
annotates each forward signal at recording time: trailing-15m volume
ending at the signal bar vs the same clock slots over the prior 10
sessions (zero-volume/early-close baseline sessions excluded, <5 usable
= unknown), plus 10-bar volume-weighted directional close-location
share. Flag = RVOL ≥1.5 and share ≥0.55 (25/182 in the frequency
diagnostic, no R computed). Pre-stated hypothesis: flagged signals have
higher expectancy than other evaluated signals; judge after ≥30
sessions and ≥50 qualifiers grouped by day/cluster. Raw RVOL/share/
range-ATR and descriptive climax/absorption proxies stored in
`shadow_j_detail`; unknown is NULL, never a silent no. Ledger,
threshold, sizing and shadows A–H unchanged; earlier signals not
reclassified. Shadow I remains reserved for the correlation-regime
candidate.

Backfill plumbing check (2026-12-02→11, score ≥9/13): 155 signals, 39.4% TP1,
expectancy −0.20R, profit factor 0.66. That is a warning, not a result:
the forward ledger exists to measure it honestly from here. Educational only,
not financial advice.
