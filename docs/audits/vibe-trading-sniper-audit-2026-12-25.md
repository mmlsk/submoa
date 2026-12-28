# HKUDS/Vibe-Trading — value for the Sniper signal alerter

Date: 2026-12-25. Repo inspected at commit 47e1b89 (2026-12-25), v0.1.21, MIT.
Read-only inspection; no code installed or run.

## Verdict

Do not adopt the repo, install it as a dependency of the live alerter, or put
its agent/broker layer anywhere near signal generation. Borrow three ideas as
small, original, stdlib-only additions to the existing scanner, in this order:

1. **Data-provenance / health discipline** (highest value, no strategy change)
2. **Correlation-regime annotation as shadow I** (only after F/G/H are judged,
   or explicitly instead of waiting — see below)
3. **Options-cost realism in the ledger** (premium/spread/theta-aware R as a
   parallel column, never replacing underlying R)

Everything else either duplicates what Sniper + Muse already do better for
this use case, or is aimed at a different problem (daily multi-market
research, A-share/crypto, portfolio/broker management).

## What the repo is

- "Your Personal Trading Agent": LLM agent + FastAPI/React web app + CLI + MCP
  server, natural-language research, backtests, paper/shadow accounts,
  20 broker connectors, scheduled briefs, multi-agent "Desk".
- Scale: ~124 MB checkout, 4,064 files, 4,808 commits, created 2026-04-01,
  43,716 stars at inspection. Beta (Development Status :: 4 - Beta).
- Heavy base dependencies: langchain, FastAPI/uvicorn, pandas, numpy, scipy,
  scikit-learn, duckdb, akshare, tushare, ccxt, yfinance, weasyprint, etc.
  Sniper's scanner is deliberately stdlib-only; importing this stack into the
  5-minute live path trades a small auditable program for a large moving one.
- Release cadence is very fast (daily news entries through 2026-12-25).
  That is good for a research product and bad for a frozen forward-test
  instrument: the ledger's value depends on the instrument not changing
  under it.

## Fit against the actual Sniper alerter

Current alerter: deterministic 13-component confluence score on free Yahoo
5m bars, 12 US tickers, score >= 9/13, SQLite forward ledger (182 signals to
2026-12-24 close, +0.117R expectancy before options costs, profitability
unestablished), shadows A-H, cluster-collapsed visual alert cards, Signal
Desk Space rendering scanner state. XTB options for Polish clients are
buy-only, so only long calls/puts are executable.

Mismatches that kill direct adoption:

- **No XTB connector.** Broker table (20 brokers) has Trading 212 read-only,
  IBKR read-only, eToro/Alpaca/etc. live — none is Mateusz's executable
  venue, and live-order capability is exactly what the forward test must not
  have.
- **5-minute paper trading is A-share only.** Saved 5m accounts require a CNY
  account, Shanghai/Shenzhen stocks and Tushare minute access; US paper is
  daily. It cannot paper-trade the Sniper's US 5m signals.
- **US intraday data is still Yahoo.** 25 sources with smart fallback sounds
  like resilience, but for US equities the chain is Yahoo -> Sina, and the
  Sina loader is daily-only. For 5m US bars there is no second free source
  in the repo either. The fallback machinery is worth copying; the chain
  itself does not fix the single-source risk.
- **SMC skill duplicates existing components.** BOS/ChoCH/FVG/order blocks
  via the optional `smartmoneyconcepts` extra — Sniper already scores
  structure, BOS/MSS, sweep, FVG and supply/demand with its own definitions.
  Swapping definitions mid-forward-test would invalidate comparability.
- **Alpha Zoo / factor bench** (478 alphas, daily cross-sectional) answers a
  different question from intraday confluence timing; adding daily factors
  to a 5m score is a new strategy, not an upgrade, and would need its own
  forward test.
- **Agent/Desk/scheduled briefs/notifications** duplicate Muse itself
  (daily briefing, hooks, alert cards already exist and are wired).

## Components worth borrowing (as ideas, reimplemented small)

### 1. Data gateway discipline — adopt the patterns, not the gateway

`agent/src/data_gateway/` and `backtest/loader_health.py` are the most
transferable parts:

- Provenance on every read: source identity, acquisition time vs quote
  time kept distinct, stale/delayed labelled, never "realtime" by default.
  Options snapshots route Cboe -> Yahoo, both labelled delayed/unknown
  latency; missing delta stays missing.
- Coverage proof: missing/duplicate/unexpected bars fail visibly instead of
  silently shortening the series; a nonempty response is not proof of
  completeness; calendar-verified vs unverified stated per symbol.
- Circuit breaker: failing source cools down exponentially, one half-open
  probe, partial results never cached as complete.
- Loader health canary: isolated probe per source with sanitized evidence.

For Sniper this becomes: per-pass data-quality record in the ledger/state
(bars expected vs received per ticker, last bar age, gaps, source), an
explicit "degraded" flag on alert cards and Signal Desk when Yahoo is
stale/partial, and a pre-session canary. No signal-rule change, so the
forward test stays comparable. This is reliability work the alerter
actually needs — late-recorded signals already revised a day once
(2026-12-22/23).

### 2. Correlation-regime edge density — candidate shadow I, with discipline

`backtest/regime.py` + `correlation-regime` skill: rolling pairwise
correlations of the 12 tickers reduced to edge density (fraction of pairs
with |rho| >= 0.5), trailing smoothing, hysteresis enter/exit thresholds
(0.65/0.45) labelling FUSED vs not. Causal by construction; the skill
itself warns regime state is risk context, not a timing signal, and that
regime exits lost to a plain stop in its validation.

Relevance: the 2026-12-25 audit already found Sniper's 12 tickers are
mainly one intraday factor (avg 5m pair correlation 0.54, PC1 ~59%,
effective bets ~2.7/12) and shadow H now annotates cluster exposure.
Edge-density FUSED state is the time-varying version of that static
finding. As shadow I: annotate each signal with density + FUSED at entry
(computed from bars strictly before the signal bar), hypothesis stated in
advance — flagged (FUSED) signals have worse expectancy per cluster-day
than unflagged — judged after >= 30 sessions / >= 50 flagged, grouped by
day. Annotation only; nothing blocked; ledger and shadows A-H untouched.

Caution: shadows F, G and H only start accruing from 2026-12-28. Adding I
now means four unjudged annotations at once. It is cheap (one number per
signal, data already fetched) and the input expires if not recorded live,
which argues for recording now and judging later — but the judging queue
must stay ordered: F/G/H first.

### 3. Options payoff / cost realism — parallel column, buy-only subset

`backtest/options_payoff.py` (analytic breakevens/extrema for multi-leg
European strategies, spot x IV scenario grids, IV-surface slice
diagnostics) and the options-chain tool (bid/ask, OI, IV per contract,
near-spot paging) point at Sniper's biggest accounting gap: R is
underlying-price R before premium, spread, slippage and theta. The
forward ledger can look positive while the executable long-option version
loses to decay and spread, especially 0DTE.

Borrowable subset, XTB-shaped: at signal time, snapshot the suggested
contract's bid/ask/IV (Yahoo chain already used for IV history; Cboe as
second source), record mid, spread % and an estimated theta/day, and
report a parallel "premium-adjusted R" estimate in the daily summary.
Long-only legs only; spreads/condors in their Options Lab are
reference-only at XTB and stay out. This changes accounting, not signals.

### 4. Validation statistics — borrow for the judging step, not the alerter

`backtest/validation.py`: Monte Carlo permutation, bootstrap Sharpe CI,
walk-forward windows. Useful when shadows F/G/H/I reach judging size —
but with clustered intraday signals the resampling unit must be the
day/cluster, not the trade, or the p-values will flatter. Their
implementation shuffles trade PnL order, which tests path luck, not edge;
a day-block bootstrap of expectancy is the right adaptation. Offline
analysis only; nothing in the live path.

## Explicitly not worth it

- Whole-repo install / MCP server / web UI: duplicates Muse + Signal
  Desk, adds LLM-in-the-loop nondeterminism to a deterministic instrument.
- Broker connectors and live mandate/kill-switch machinery: no XTB,
  and automation of orders is out of scope for the forward test.
- Paper/shadow account engine: US is daily-only; Sniper's own ledger is
  the paper account, with intraday resolution theirs lacks for US.
- Alpha Zoo, Desk teams, scheduled research, notifications, memory/theses:
  already covered by the briefing and Muse, or off-mission.
- Their Pine export: Sniper already has its own Pine recreation
  (not yet compiler-verified — verifying that is worth more than a
  generated alternative).

## Recommended sequence

1. Data-quality/provenance record + degraded flag (no strategy change).
2. Premium-adjusted parallel R column (accounting change, labelled).
3. Shadow I correlation-regime annotation, recorded from the next session
   if chosen, judged after F/G/H.
4. Day-block bootstrap added to the shadow-judging toolkit when the first
   shadow reaches sample size.

Each step is independently choosable; none requires installing
Vibe-Trading. MIT licence permits borrowing code with attribution, but
small original implementations fit the stdlib-only scanner better than
vendoring pandas-based modules.
