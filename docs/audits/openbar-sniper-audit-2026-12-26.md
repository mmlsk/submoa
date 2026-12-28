# OpenBar (margbug01/OpenBar) — Sniper audit, 2026-12-26

Inspected read-only at commit `29fa77b5bf888fe5cd10a7a1ee993df03159198e`
(v0.20.9, 2026-12-26). Nothing installed, built or run; the clone's content
failed an execution-risk check, so this is a text-only inspection plus the
GitHub page. Live endpoints were not verified (one Sina fetch attempt failed
in the text fetcher; that proves nothing about the endpoint).

## What it is

A native desktop TradingView alternative in Go + MyGo (no Electron):
charting, 38 built-in indicators/strategies, a Pine Script v5/v6 interpreter
with `strategy()` backtesting, bar replay + paper trading, price/script
alerts with webhooks, a watchlist screener, crypto L2/order-flow/footprint,
Deribit GEX, Binance/OKX/Bitget (+Exness) account trading, and an opt-in
loopback HTTP API + MCP server for local AI agents.

- Created 2026-10-26; ~2 months old, 840 commits, 53 releases, 967 stars,
  186 forks, MIT. Release cadence is roughly daily — a moving target.
- ~113k lines of Go + ~82k lines of tests (601 files, 337 test files,
  ~1,861 test functions), only 9 direct dependencies. Serious test culture
  for its age; also a lot of surface for a 2-month-old project.
- Most of the app is `package main` (GUI). Importable packages are
  `work/market`, `work/pine`, `work/signalbot`, `work/trading`, `work/deriv`.
- US stocks/ETFs come from the same Yahoo Finance chart endpoint Sniper
  already uses. No US options chain, IV, GEX, flow or tape anywhere in it:
  GEX is Deribit BTC/ETH only, order flow/footprint/CVD/liquidations are
  crypto-perp only, trading is crypto/Exness only (no XTB).

## Verdict

**Do not adopt, do not add as a dependency, do not feed the ledger from it.**
Two ideas are genuinely worth borrowing, in this order; everything else
duplicates Sniper/Signal Desk/Muse or is crypto-only.

## Borrowable, ranked

### 1. Sina fallback bars for US symbols when Yahoo fails (data resilience)

`work/market/backup.go`: when Yahoo errors (e.g. 429), US stocks fall back
to Sina's public minute endpoint (`US_MinKService.getMinK`, native
1/5/15/30/60m, OHLCV, bar-end stamps converted to opens, qfq
forward-adjustment factors applied), with a cooldown so a throttled Yahoo
is not hammered, and a `Repeats()` guard against the two sources' bars
duplicating in one cache (a real bug they fixed in v0.20.5).

Why it matters here: Sniper is single-source Yahoo 5m. The data-quality
flag (Vibe step 1) now *reports* degraded passes (SPY/IWM missing bars on
2026-12-24) but nothing *fills* them; a Yahoo outage during US hours means
missed/late signals and unresolved outcomes.

Caveats before any use:
- Unofficial endpoint, same grey status as Yahoo's; can change/throttle.
- qfq adjustment basis may differ from Yahoo's raw bars Sniper scores on;
  mixing sources inside one session can shift levels (VWAP, ORB, PDH) and
  create discontinuities. Their own duplicate-bar bug is the warning.
- 5m history depth, volume fidelity, latency and premarket coverage are
  unverified — the live spot-check did not complete.
- Therefore: measure first, never silently substitute. Proposed step:
  a parallel-fetch comparison over ~10 sessions (Yahoo vs Sina per ticker:
  bar agreement, gaps, tail lag, volume ratio), reported beside
  data-quality, ledger untouched. Only if agreement is tight, a second
  decision: fallback used solely to resolve outcomes / fill degraded
  passes, with source labelled per bar and any signal first seen on
  fallback data flagged, not pooled silently.

### 2. Pine interpreter as an offline parity check for sniper_rebuild.pine

`work/pine` is a real Pine v5/v6 compiler+runtime (~18.5k lines incl.
tests) with a generated compatibility doc (`docs/pine-compatibility.md`,
test-enforced), `request.security`/`security_lower_tf`, strategy fills with
commission/slippage/pyramiding, and a headless `cmd/pinecheck` that
compiles/runs a script on synthetic or supplied bars.

Why it matters here: `sniper_rebuild.pine` (683 lines) has never been
compiler-verified anywhere. A pinecheck pass is the cheapest syntax/semantics
smoke test available without a TradingView account session.

Caveats:
- Static cross-check says it likely does **not** compile as-is in OpenBar:
  `box.set_right(...)` (line 358) and `fill(...)` (line 588) are absent
  from OpenBar's registry. Small shims in a *copy* would be needed; the
  TradingView original stays canonical.
- OpenBar ≠ TradingView: documented differences include `request.security`
  alignment (closed-bar only; Sniper's PDH/PDL `lookahead_on` prior-day
  pattern needs checking against their semantics) and symbol naming
  (`US:SPY`). Passing pinecheck does not prove TradingView compiles it.
- Its `strategy()` backtest fills next-bar-open and models no options
  premium; Sniper entries are signal-bar close with premium-R beside.
  A strategy rewrite would be a different instrument and an in-sample
  temptation — not proposed.
- Running it means executing third-party code; that is Mateusz's call on
  his own machine (desktop app) or an explicit go-ahead here. This audit
  ran nothing.
- Proposed step: compile-check a shimmed copy, then a parity audit —
  same Yahoo 5m bars through Python scanner and Pine, compare signal
  bars/scores, report divergences. Ledger and live scanner untouched.

## Duplicates / does not transfer

- **Charting, layouts, drawings, VPVR, AVWAP, SMC, screener composite
  rating**: Signal Desk already renders scanner-computed state; a chart
  recomputing Pine would drift from the tested logic. The screener's
  composite Buy/Sell rating is another component-inflated score.
- **GEX panel**: Deribit crypto only. Its one transferable bit is
  definitional transparency (BS gamma, $ per 1%, dealers assumed long
  calls / short puts, expiry buckets, flip level) — a reference for
  stating shadow F's definition, not a data source for SPY/QQQ/IWM.
- **Footprint/CVD/order-flow/liquidation heatmap**: crypto perps only;
  no US equity tape, so it cannot supply shadow J's directional-share
  participation for the 12 tickers. BTC-context shadow remains deferred
  until F/G/H are judged, as before.
- **Alerts + webhooks, strategy live bridge, journal**: patterns are
  sound (frozen per-run config, re-arm after restart, atomic journal
  writes with dated archives) but there is no broker to bridge to
  (no XTB; buy-only options not modelled) and Sniper's alert path exists.
- **Signalbot**: personal ETHUSDC.P 5m pullback scanner + Telegram
  take/pass/wait buttons, following taken *and* not-taken signals with a
  morning review. Sniper already follows every signal; only relevant if
  discretionary takes start. Its own lab notes no rule made the setups
  pay — honest, and not a strategy to import.
- **Agent HTTP API / MCP**: loopback-only, history pagination with partial
  data + error semantics is well designed, but it serves the desktop app
  on the same machine; Muse's VM cannot reach Mateusz's desktop loopback.
  Useful only if he runs OpenBar locally and wants chart snapshots/notes.
- **TradingView scanner endpoint** (`scanner.tradingview.com`, heatmap):
  unofficial, briefing-context at most, not Sniper.
- **Twelve Data BYO key**: wired for forex + delayed non-US markets, not
  US stocks; does not improve the 12 tickers.

## Risks if adopted anyway

- Velocity: 53 releases in ~2 months; pinning a frozen forward-test
  instrument to it, or vendoring Go packages into a stdlib-only Python
  scanner, both create a second instrument to maintain.
- Unofficial endpoints throughout (Yahoo, Sina, Eastmoney/Tencent,
  TradingView scanner): ToS-grey and breakage-prone, same class as
  current Yahoo use but multiplied.
- Exchange credentials stored plaintext on disk (0600/0700, excluded from
  export/sync — disclosed in README); self-updating binary with delta
  patches (Ed25519-signed per README, unverified here).
- Marketing claims ("best", ~9 ms recompute, 5 µs tick) are self-reported
  and were not reproduced.

## Proposed next steps (pick one, none built)

1. **Sina-vs-Yahoo parallel comparison** (~10 sessions, data-quality
   report only, ledger untouched) — decides whether a labelled fallback
   is safe.
2. **Pine parity audit** — shimmed copy through pinecheck (needs explicit
   go-ahead to run third-party code) + Python-vs-Pine signal comparison.
3. **Skip** — keep OpenBar as a personal free charting app candidate only;
   nothing enters Sniper.
