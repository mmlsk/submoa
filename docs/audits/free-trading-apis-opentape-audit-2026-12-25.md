# OpenTape (`nekt0/free-trading-apis`) — implementation assessment

Date: 2026-12-25. Repo created 2026-12-18, 7 commits, MIT, no releases,
319 stars / 34 forks at check time (GitTrend/GitHub). Assessed against
Mateusz's stack: Sniper forward test (12 US tickers, 5m, Yahoo), Screening
Dashboard (SEC EDGAR 13F/Form 4, CBOE/SquawkFlow, Mboum), daily briefing,
XTB buy-only options. Code was read, not executed; four provider endpoints
were spot-checked live directly.

## Verdict

**Do not adopt the repo, its MCP server, its forecasts or its strategies.
Cherry-pick at most a small crypto-context slice, and borrow one design
pattern (endpoint catalog + health check) for the existing data layer.**
Value for this stack ~4/10; as a crypto API catalog/education ~7/10;
forecast/strategy edge ~2/10.

## What it actually is

- 42 catalogued public endpoints, 12 providers, no API key: Coinbase 5,
  Binance 4, Kraken 6, OKX 7, Deribit 6, Bitstamp 2, DefiLlama 3,
  mempool.space 4, Blockstream 1, CoinPaprika 2, Alternative.me 1, ECB 1.
- Categories: Spot 21, Futures 9, On-chain 5, DeFi 3, Insights 4.
- Almost every catalog URL is hard-coded to BTC; other symbols mean
  editing the URL yourself. The 20-market part is daily candles only
  (Coinbase USD: BTC/ETH/SOL/XRP; Binance USDT: 15 alts; KuCoin: HYPE).
- Plus: browser playground, Node 20+ CLI (`tape.mjs`, zero dependencies),
  local MCP stdio server (5 tools), a well-guardrailed SKILL.md, six
  long-only daily spot strategies with backtests, nearest-neighbour
  "AI Outlook" forecasts, and bot-build prompt export.
- Live spot-checks 2026-12-25 ~18:33 UTC all returned data: Coinbase
  BTC-USD ticker $49,439.38; OKX BTC-USDT-SWAP funding +0.0030%;
  Alternative.me crypto Fear & Greed 15 (Extreme Fear); Deribit BTC
  historical volatility series. Endpoints are real; that was never the
  question.

## Fit against the current stack: near-zero overlap

Nothing here serves the open gaps: no US equities, no options chains,
no IV rank, no GEX, no unusual flow, no 13F/Form 4, no Congress, no
earnings. It does not replace Yahoo, Mboum, EDGAR, CBOE/SquawkFlow, and
does not close the Tradytics/Alpha Vantage gap. The only non-crypto
items are ECB EUR/USD (daily reference rate) and the Alternative.me
index — which is a *crypto* Fear & Greed and must never be confused
with the equity index in the briefing (15 Extreme Fear today vs equity
54 Neutral at the 24 Dec close; the divergence is itself the lesson).

## Forecasts: honest, and honestly not an edge

The repo publishes its own walk-forward errors, which is to its credit —
and they show no directional skill. Pooled mean absolute return error,
model vs flat (unchanged price) baseline, from `research/RESULTS.md`:

| Horizon | Model | Flat | 50% band coverage | 80% band coverage |
|---|---:|---:|---:|---:|
| 1d | 3.01pp | 3.01pp | 54.7% | 80.6% |
| 7d | 7.70pp | 7.73pp | 55.6% | 82.0% |
| 30d | 18.28pp | 18.29pp | 52.8% | 79.9% |
| 90d | 53.77pp | 52.53pp | 48.3% | 77.2% |
| 365d | 122.76pp | 114.81pp | 36.9% | 75.4% |

The bands are roughly calibrated volatility ranges at short horizons —
useful as "how far can this move", not as a target. Point targets tie
or lose to doing nothing, worse at 90/365 days. Evaluation periods
overlap development data (authors state this), annual samples are
2–7 windows per market, and the live release history only starts
2026-12-19, so there is effectively no out-of-sample track record yet.
"AI Outlook" is nearest-neighbour analogue matching, not a trained model.

## Strategies: clean mechanics, in-sample selection, wrong market

Six long-only daily spot rules (momentum+50d, 55d breakout, mean
reversion above 100d, 20/100 trend, 20d breakout on 1.5× volume,
10d reclaim in uptrend). Mechanics are better than most: next-open
fills, 10bp fee + 5bp slippage per side, close-based 8% stop filled
next open, partial-exit accounting kept inside one trade, best-trade
contribution reported. But:

- Each strategy is showcased on one default pair over 2023-12-20 →
  2026-12-18; trade counts are tiny (Horizon 8, Nightweave 9, Orbit 13,
  Pulse 16). The UI lets you run 6 strategies × 20 markets × risk
  settings — a large selection surface behind the six shown numbers.
- The headline partial-exit rule (sell 75% at +5%) was, by the authors'
  own statement, chosen after inspecting this history: in-sample. It
  raised win rate (61/121 vs 43/121) but lowered net P&L on all six
  runs (e.g. Pulse $2,222 vs $12,264 full exit) — classic
  win-rate-for-expectancy trade, and Pulse's full-exit number implies
  one or few large winners dominate.
- No benchmark in the results table. From the bundled candles,
  buy-and-hold over the same window at 50% allocation ≈ BTC +$406,
  ETH −$1,521, SOL −$1,048, XRP +$1,370 on $10,000 — the strategies
  mostly earn by being out of a falling market, which is a regime
  statement, not yet an edge statement.
- Daily long-only crypto spot does not transfer to the Sniper ledger
  (5m US equities/options) or to XTB buy-only options. Transferable
  concepts (breakout+volume, mean-reversion only above long trend) are
  already generic knowledge, not a reason to import the code.

## Engineering and trust

Positives: zero npm dependencies (no supply-chain surface), MIT,
allowlisted endpoint IDs, fetch timeouts, redirect refusal, response
field validation, disclosed array truncation in MCP, strict MCP
argument validation, stale-data flags, SKILL.md that explicitly says
never place orders, treat provider data as untrusted, separate
retrieval from observation time. Offline tests cover catalog, MCP
inputs, forecast combinations and backtest configurations.

Caveats: 7 days old, single author, 7 commits, no releases/tags, 43MB
mostly tour media. MIT covers code, not provider data terms, rate
limits or regional access (Binance/KuCoin browser access already needs
their hosted Vercel proxy — recorded data should come direct from
providers, never through that proxy). The exported bot prompt tells a
coding agent to clone the repo and configure its MCP server; that
prompt should not be run as-is. Installing the MCP/skill would execute
young third-party code for data Muse can already fetch directly from
the same public endpoints — cost without unique benefit.

## Ranked implementation options

1. **Cherry-pick a crypto-context slice for the briefing (recommended
   if anything).** Direct provider calls, no repo code: Coinbase
   BTC/ETH spot, OKX funding + open interest, Deribit BTC historical
   vol, Alternative.me crypto Fear & Greed explicitly labelled
   "crypto". Fills the briefing's "major crypto highlights" with
   verified numbers instead of ad-hoc search. ~4 endpoints, free,
   no key. ECB EUR/USD optional.
2. **Borrow the catalog + health-check pattern for the existing data
   layer.** A `catalog.json`-style registry (URL, expected field,
   parsing notes, last-checked) plus a `check` command for Yahoo /
   EDGAR / CBOE / SquawkFlow / Mboum would attack the dashboard's
   actual known weakness: silent staleness. Design value > data value.
3. **Crypto risk-on shadow annotation for Sniper — defer.** A pre-open
   BTC return/funding flag is a legitimate hypothesis, but shadows
   F/G/H have not even started (28 Dec); adding a ninth annotation now
   dilutes judgement across all of them. Revisit after F/G/H are read.
4. **Standalone crypto spot forward test — only if crypto becomes a
   goal.** Paper-only, own ledger, frozen rules; do not import their
   backtest numbers as expectations.
5. **Skip entirely.** Defensible: nothing here is needed for the
   current goals, and the catalog will still be there if crypto
   context is ever wanted.

Research/education only; nothing here is a recommendation to trade.
