# Desk2Quant free-data reel — Sniper implementation audit

Date: 2026-12-26 (Europe/Warsaw)
Source: Instagram reel by @desk2quant, posted 2026-12-25, 82.8s, AI voiceover disclosed
in the caption. Caption, transcript and on-screen text were read in full via the
Instagram connector. Nothing was installed, downloaded in bulk, or wired into the
scanner during this audit. Ledger, threshold and shadows A–H are untouched.

## Verdict

**Do not add any of the seven sources as a live signal input, score component or
gate.** The reel is a portfolio-project data catalogue, not a strategy: it makes no
performance claim, defines no entry/exit rule, and none of its five headline sources
contains US equity/options intraday data for Sniper's 12 tickers. Four of the seven
are daily macro/regime series, and Sniper's forward ledger currently spans only
**9 sessions** (182 signals, 2026-12-14 to 2026-12-24), so any daily covariate has
about 9 independent observations, two of which dominate the total. Adding several
daily regime variables now would be multiple testing on session clusters, not
evidence.

Three segments are nevertheless worth borrowing, ranked:

1. **Treasury short rate into the premium-R estimator** — a correctness fix with a
   deadline: premium R starts recording on the 2026-12-28 session with a frozen
   r=0 definition, and r=0 biases CALL and PUT premium R in opposite directions.
   Decide before that session or the series starts biased.
2. **Provenance/terms manifest with checksums** — the reel's closing rule (read the
   terms, write link + date in the README) plus Binance's `.CHECKSUM` pattern,
   applied to Yahoo/Sina/Mboum/GEX snapshots. No ledger impact.
3. **Record-only IV skew snapshot** — the NSE smile *method* applied to Sniper's own
   Yahoo chains, extending the existing daily ATM IV recording. Chain history is
   perishable; recording preserves optionality. No gate, no score, hypothesis
   pre-stated, judged only after shadows F/G/H (and the J decision).

Deferred, not rejected: a CBOE VIX term-structure regime shadow (history is
retroactively downloadable, so there is no recording urgency and no reason to stack
it on top of F/G/H's first live session), and French-factor attribution / VaR-style
risk-model breach backtesting once the ledger has roughly 50 sessions.

Rejected for Sniper: DTCC swap dissemination (rates and equity), NSE bhavcopy data
itself, ECB FX as a signal, Binance/BTC as a signal or watchlist ticker, Treasury
curve slope as a signal, French factors as a live input.

## What the reel actually is

Desk2Quant is a commercial quant-education business (paid notes/labs and 1-on-1
sessions sold through desk2quant.com; the Instagram bio claims practitioners from
UBS/GS/JPMC, which this audit did not verify). The reel's funnel is education
content, and to its credit it discloses the AI voiceover, says "education only, not
financial advice", and ends with a terms-of-use warning. There is no track record,
backtest or edge claim to test. The correct audit question is therefore not "is the
strategy real" but "does any dataset or method segment transfer to Sniper's actual
instrument, venue and data stack".

The five sources plus two extras, as stated in the caption:

1. US Treasury daily par yields (home.treasury.gov) — bootstrap the curve, price a
   10-year 4% bond: "91.87 on 24 Dec".
2. DTCC swap data repository (pddata.dtcc.com) — rebuild the dollar swap curve;
   median 10-year 4.66% on 23 Dec.
3. NSE derivatives bhavcopy (nseindia.com) — back out implied vols, draw the Nifty
   smile.
4. ECB euro reference rates since 1999 (ecb.europa.eu) — backtest 99% VaR on
   EUR/USD: 101 breaks vs 69 expected (1-day, 250-day historical).
5. Binance public data (data.binance.vision) — build 1-minute bars from tick data,
   measure volatility by hour.
Extras: CBOE VIX history since 1990; Kenneth French factor library.

### Claim checks

- **Bond price: caption reproducible, on-screen frame is not.** Treasury's official
  2026-12-24 row has the 10-year par yield at 5.04%. A 10-year 4% semiannual bond
  at 5.04% yield prices at 91.91, close to the caption's 91.87 (the small gap is
  consistent with discounting off a bootstrapped curve rather than a flat yield).
  The on-screen text, however, shows "PRICE 90.30", which implies a 5.26% yield —
  inconsistent with both the caption and the 24 Dec curve. Coupon frequency,
  settlement date and day count are not stated, so the number cannot be reproduced
  exactly as published. Minor, but it is exactly the kind of unlabelled vintage the
  reel's own README rule is meant to prevent.
- **Swap median: plausible, filter undisclosed.** 4.66% median 10-year swap vs
  5.03% 10-year Treasury on 23 Dec is a −37bp swap spread, in the normal negative
  range for USD. On-screen text shows 12,823 rates records but only 947 trades in
  the project, so a heavy filter (currency, product, tenor, action type) was
  applied and not described. The median is the right robust choice given capped
  notionals (below), but the recipe is not reproducible as stated.
- **"Every single trade" overstates DTCC.** Public dissemination caps notionals at
  category cap sizes and delays block/large-notional trades; amendments,
  corrections and terminations arrive as separate records, so row count is not
  trade count. Counterparty identity is never disseminated, and there is no
  public field identifying which side holds the directional exposure.
- **NSE smile numbers are unlabelled.** On-screen: 16.8% downside / 12.2% at the
  forward / 13.8% upside, with no expiry, moneyness or date. The shape is plausible
  for an index smile; as published it is an illustration, not a result.
- **VaR breaks: arithmetic checks out, inference needs care.** 7,165 ECB days
  minus a 250-day window gives 6,915 forecasts; 1% of that is 69.2 expected
  breaks, matching the reel. 101 breaks is a 1.46% breach rate. A naive binomial
  z-score is about +3.8, but overlapping 250-day windows make breaches cluster, so
  independence-based tests overstate significance. The honest reading is the one
  the reel implies: historical-simulation VaR on a daily fixing understates tail
  risk because volatility clusters. That is a model-validation lesson, not a
  tradable signal.
- **Binance hour-volatility is irreproducible as stated.** "125% at 15:00" gives no
  timezone (15:00 CET is 09:00 ET, the pre-open hour; 15:00 UTC is 10:00 ET) and
  no annualisation basis. The trade count (4,978,623 BTC trades on 24 Dec) is
  plausible for Binance spot aggTrades/trades, but spot vs futures and trades vs
  aggTrades are not stated.

## Sniper baseline this was judged against

- 12 tickers (SPY, QQQ, IWM, AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, AMD, MU),
  free Yahoo 5-minute bars, 13-component confluence score, signals at ≥9/13,
  suggested expiry + DTE (0DTE index, Friday weekly single names), XTB buy-only
  options for Polish clients (long calls/puts only, no writing).
- Forward ledger at the 2026-12-24 close: 182 signals over 9 sessions, all closed,
  54.4% TP1, +0.117R expectancy before options costs; profitability unestablished;
  two correlated up-trend days dominate. R is underlying-price R; premium-adjusted
  R recording starts 2026-12-28.
- Shadows: A–E reporting; F (pre-open GEX wall), G (retrace+FVG) and H
  (cluster exposure) first live session 2026-12-28; I reserved for a
  correlation-regime annotation; J (Pulse participation) proposed 2026-12-26,
  unchosen, with a before-Monday-open timing note because participation is
  annotated from Yahoo bars that roll off.
- Existing data stack: Yahoo bars + option chains, Mboum free tier (unusual
  activity/flow/insider/IV rank, 500 weighted requests/month), SEC EDGAR, CBOE/
  SquawkFlow in the screening dashboard, Sina-vs-Yahoo comparison running beside
  data-quality recording. Daily ATM IV (~30 DTE) already recorded per ticker;
  Mboum IV-rank snapshot feeds shadow D.
- Two estimator definitions matter for this audit: `premium_r.py` values the exit
  option with Black–Scholes at **r=0, q=0** under a frozen definition ("change =
  new series"), and `gex_shadow.py` computes gamma at a fixed **r=0.04**.

## Source by source

### 1. US Treasury daily par yields — borrow the rate, reject the curve signal

What it is: official daily par yield curve, 1-month to 30-year, CSV/XML per year,
no key, published after the close (24 Dec row: 1Mo 4.35%, 3Mo 4.46%, 2Yr 4.85%,
10Yr 5.04%, 30Yr 5.43%). Par yields are not zero-coupon yields; using them as
discount factors without bootstrapping is an error the reel's project correctly
avoids. US government work; redistribution is effectively open with attribution.

Transfer to Sniper:

- **Risk-free rate for premium R (valuable, time-sensitive).** The exit option is
  currently valued at r=0 while the entry ask is a market price that embeds the
  real rate (~4.35% at 1 month). At ATM, moving r from 0 to 4.35% raises a 7-day
  call value by about 3.0% (IV 25%) to 5.1% (IV 15%) and lowers the put by the
  mirror amount; at 4 days the bias is roughly 2.3–3.8%, at 1 day about 1–2%, and
  for 0DTE index contracts under 1%. Because entry is the ask, this flows almost
  one-for-one into premium R as a directional bias: CALL premium R is understated,
  PUT premium R overstated, most for Friday-weekly single names — precisely the
  comparison premium R exists to make honestly. IV change and spread will usually
  dominate any single trade, but this is a systematic bias, not noise, and it is
  free to remove with the prior-close 1-month (or 3-month) Treasury par yield.
  Premium R has not recorded a live signal yet; amending the frozen definition
  before the 2026-12-28 session keeps one clean series. Amending after means a
  parallel series forever. The rate, its vintage date and source should be stored
  in the snapshot detail; a missing/stale rate (>7 days) should record unknown for
  the rate field and fall back to a labelled constant, never silently to 0.
- **GEX gamma rate: leave alone.** Shadow F's fixed r=0.04 vs the actual ~4.35%
  changes ATM gamma by well under 0.1% at 0–7 day expiries; walls and flip do not
  move materially. F's definition was frozen on 2026-12-25 and its first snapshot
  is 2026-12-28. Discipline beats the fourth decimal.
- **Curve slope / 10-year level as a regime signal: reject.** One value per
  session, 9 sessions of ledger, and the mechanism (rates regime → intraday
  5-minute confluence follow-through on mega-cap tech) is indirect compared with
  volatility-regime variables that act directly on long-premium expectancy. If a
  daily regime family is ever tested, it should be one family, pre-stated — see
  the VIX discussion. Treasury history is retroactively downloadable, so nothing
  is lost by waiting.
- Publication lag: the curve for session T is published that evening, so only
  T−1 (or earlier) may annotate session T signals. Any join must be prior-close
  only, exactly like shadow D's IV-rank snapshot rule.

### 2. DTCC swap dissemination — reject

What it is: real-time public dissemination of reportable swaps under CFTC Part 43
(and SEC Reg SBSR for security-based swaps), as 5-minute slice files intraday and
end-of-day cumulative files per regulator/asset class (rates, credit, equity, FX,
commodities). No key. Roughly 110–116 fields per record. Rolling availability of
about two years on DTCC's own site. Terms are restrictive: public dissemination
does not mean free redistribution; treat as internal/personal use only.

Why it does not transfer:

- **Rates:** a median swap curve is a macro-regime series with the same 9-session
  problem as the Treasury curve, plus construction hazards the reel does not
  mention: filtering to standard USD fixed-vs-SOFR OIS vs legacy/forward-starting/
  cleared/uncleared trades, tenor bucketing, NEWT vs MODI/CORR/EROR/TERM action
  types (amendments are new rows, not edits), capped and rounded notionals biasing
  any notional-weighted average, and block delays. The output (swap spread vs
  Treasuries) is a financial-conditions gauge for the briefing at most, and the
  briefing already carries rates context. It is not a Sniper input.
- **Equity / single-name total-return swaps:** this is the only segment that even
  touches Sniper's names, and it fails on sign. The public file carries underlier,
  notional (capped/rounded), quantity, price and dates, but no counterparty and no
  field saying which side is long the exposure. A large NVDA TRS print is
  consistent with a hedge fund going long, a dealer hedging a client short, or an
  unwind. Unsigned institutional activity with block delays cannot confirm or veto
  a 5-minute directional signal, and building an ISIN-level parser for 12 names to
  obtain an unsigned, delayed, capped series is poor value against Mboum flow,
  which already covers unusual options activity and insider trades within budget.
- **Intraday slices** are the only genuinely low-latency segment in the reel, and
  they are low-latency data about instruments Sniper does not trade, in a form
  (unsigned, capped) that cannot be signed. Reject without a shadow.

### 3. NSE derivatives bhavcopy — reject the data, borrow the smile method

What it is: end-of-day file, one row per futures/options contract (43,279 contracts
in the reel's file): OHLC, settlement price, contracts traded, open interest,
underlying price (UDiFF format since July 2024). No IV, no Greeks, no bid/ask in
the file; IV must be backed out from settlement prices. NSE terms prohibit
systematic automated collection from the website and redistribution without an
agreement; personal/educational download is the permitted route.

Why the data does not transfer: wrong market (Nifty/Indian single names), wrong
session (IST, closes before the US open), end-of-day only, settlement prices that
are not tradable quotes and go stale on no-trade rows, and terms that forbid the
automated daily collection a scanner would need. Nothing in it prices SPY/QQQ or
any Sniper name.

What does transfer is the **method**: a daily implied-volatility smile/skew read
from a full chain. Sniper already fetches Yahoo chains daily for ATM IV (~30 DTE)
and at signal time for premium R, but records only ATM call/put IV. The put-skew
dimension — how much more downside protection costs than upside — is exactly what
a buy-only trader pays differently on PUT vs CALL signals, and shadow D's IV-rank
gate does not capture it. Yahoo chain history cannot be reconstructed later;
strikes expire and the endpoint serves current chains only. So the valuable segment
is **record-only**: extend the existing daily IV job to also store, per ticker, IV
at fixed moneyness points (e.g. ±5% and ±10% where listed) or nearest-to-25-delta
put/call IV at the same ~30 DTE expiry, plus the nearest-expiry ATM IV for term
slope. Pre-state the candidate hypothesis now (higher put skew → PUT premium R
worse relative to underlying R than CALL premium R), record evaluated/unknown
counts, add no gate and no score points, and judge it only after F/G/H have a
reading and the J decision is made. Marginal cost is near zero because the chain
is already fetched; the cost of not recording is that the history never exists.

Caveats to label in any such recording: Yahoo IV is delayed/model-derived, strikes
are discrete so moneyness points are interpolated or nearest-strike, single-name
options are American with dividends (q≠0), and earnings inside the expiry distort
skew — shadow D already blocks the earnings case in its own classification.

### 4. ECB reference rates — reject as signal; keep two lessons

What it is: daily euro reference rates for 29 currencies (including PLN and USD)
since 1999, fixed in a ~14:10 CET concertation, published around 16:00 CET on
TARGET working days, CSV/XML/SDMX, free with attribution. The ECB states the rates
are for information only and discourages transaction use. There is no intraday,
bid/ask or OHLC.

Transfer assessment:

- **EUR/USD or USD/PLN regime signal: reject.** Daily fixing, 9-session problem,
  indirect mechanism. Note the lookahead trap the reel does not mention: the fixing
  is struck at 14:10 CET but published ~16:00 CET (10:00 ET), after the US open,
  so same-day ECB values cannot annotate that day's 09:30 ET signals; only the
  prior publication may. This is the same vintage discipline as Treasury/VIX.
- **PLN conversion: minor, optional.** ECB gives EUR/PLN (4.4243 on 24 Dec) and
  EUR/USD, so USD/PLN is a derived cross (about 4.15 on 23 Dec), not an ECB
  figure. It could translate premium R into approximate PLN terms for reporting,
  but XTB's actual conversion and the 0.25% markup govern real money, and premium
  R already excludes FX by definition. Not worth a pipeline; at most a labelled
  reporting conversion later.
- **VaR breach backtesting: keep as audit method, deferred.** The transferable
  segment is expected-vs-realised breach counting applied to Sniper's own risk
  model: gap-through-stop frequency vs the −1R assumption, premium-R left tail vs
  the −1 floor, MAE distribution vs stop placement. That belongs with the
  already-proposed (unchosen) day-block bootstrap, after roughly 50 sessions, with
  clustering handled by grouping breaches by day. It is validation of the risk
  model, not a new input.

### 5. Binance public data — reject as signal; borrow the checksum

What it is: daily/monthly zipped CSVs per symbol: klines (with taker-buy volume),
trades and aggTrades (with buyer-maker flag), futures metrics/funding, each zip
with a SHA-256 `.CHECKSUM` companion. Daily files appear the next day. Spot
timestamps switched to microseconds from 2025. Terms are non-commercial
(CC BY-NC-SA style; personal backtesting/trading permitted, commercial use needs a
licence, credit required).

Transfer assessment:

- **BTC as risk-on/off covariate: deferred at best, not now.** This was already
  assessed in the 2026-12-25 free-trading-apis audit and deferred until F/G/H are
  judged. Nothing in this reel changes that: the archive is next-day, so a live
  pre-open BTC annotation would need a separate REST/websocket feed, while the
  research join (prior-night BTC return/vol vs next-session signals) is
  retroactively downloadable and loses nothing by waiting. It also competes for
  the same ~9 session clusters as every other daily regime idea.
- **Signed-flow method: already covered.** Taker-buy volume / buyer-maker flags
  give true signed flow on Binance; Yahoo equity bars have no taker side, which is
  why proposed shadow J uses a close-location proxy for participation. The reel
  confirms the value of the variable family; it does not supply it for US equities.
- **BTC as a watchlist ticker: reject.** 24/7 sessions break the ORB/VWAP/session
  structure the 13 components assume, and it is not the XTB buy-only options
  instrument the ledger is calibrated to.
- **Checksum + manifest pattern: borrow.** Every Binance file ships with a
  verifiable hash. Sniper's snapshots (Yahoo bars, chains, Mboum ranks, GEX
  snapshots, Sina comparison) currently record provenance unevenly. A small source
  registry — source, URL/endpoint, terms/redistribution note, vintage and
  publication lag, retrieval timestamp, definition version, and a hash of the raw
  payload where one is stored — is cheap insurance against the exact failure modes
  this audit kept finding (unlabelled vintage, same-day lookahead, silent
  definition drift). This is step 2.

### Extra A. CBOE VIX history — the strongest deferred candidate

What it is: official daily OHLC CSV per index from CBOE's CDN, no key: VIX since
1990 (pre-2003 back-cast under the current SPX-strip methodology; early OHLC flat),
plus siblings VIX9D (9-day), VIX3M, VVIX (vol-of-vol) and SKEW. End-of-day only;
intraday and chains are licensed products. Personal/research use; redistribution
of values requires a licence.

Why it is the best of the daily-regime family for Sniper: it prices the exact
thing a long-premium buyer is long. Shadow D gates per-ticker IV rank; it does not
capture market vol term structure (VIX9D vs VIX3M inversion = near-term event fear)
or vol-of-vol. A pre-stated candidate hypothesis writes itself: signals recorded
after a prior close with inverted term structure (VIX9D > VIX3M) or elevated VVIX
have worse premium-R expectancy than other evaluated signals, judged grouped by
session after at least 30 sessions and 50 qualifying signals, ledger unchanged.

Why not now: (a) F/G/H have their first live session on 2026-12-28 and J is
undecided — stacking a fourth new annotation family the same week destroys
attribution; (b) the ledger has 9 sessions, so the shadow could not be judged for
months regardless; (c) unlike Yahoo chains or Yahoo bars, CBOE history is
retroactively downloadable, so starting later loses no data — the join is
prior-close only and can be applied to sessions already recorded as a frequency
diagnostic (no R) whenever the design is picked. The daily briefing already uses
VIX; the new use would be strictly as a ledger covariate. Design it after F/G/H's
first reading and the J decision, as candidate shadow K (I remains reserved for
correlation regime).

### Extra B. Kenneth French factor library — audit tool later, never a live input

What it is: Fama–French 3/5 factors, momentum, reversal and sorted/industry
portfolios, daily back to 1926 (momentum daily from Nov 1926), zipped CSV, returns
in percent, RF from 1-month T-bills. Updates lag by weeks (daily factors currently
through 2026-10-31) and recent values are revised as CRSP data finalise; copyright
Fama/French, no stated reuse licence — pull, do not republish.

Transfer: none live — a series published weeks late cannot annotate signals, and
daily factor returns are the wrong horizon for 5-minute entries. Its value is
**attribution after the fact**: once the ledger spans roughly 50 sessions, regress
daily ledger R on Mkt-RF and Mom to check whether Sniper's good days are simply
market-beta/momentum days (the cluster audits already suspect this: PC1 about 59%,
effective bets about 2.7 of 12). On 9 sessions that regression is meaningless.
Retroactive download, no urgency, no recording needed.

## Cross-cutting findings

- **Session-cluster arithmetic governs every daily source.** Treasury, DTCC rates,
  ECB, Binance daily and VIX are all one-value-per-session covariates. With 9
  forward sessions and two dominant days, none can be judged now, and testing
  several against the same 9 days guarantees a spurious winner. At most one daily
  regime family should ever be pre-stated at a time; VIX term structure has the
  most direct mechanism for a long-premium book.
- **Publication lag is the lookahead trap in every "free daily" source.** Treasury
  curve: evening of T. ECB fixing: struck 14:10 CET, published ~16:00 CET (after
  the US open). CBOE VIX file: after the close. Binance daily files: next day.
  French factors: weeks late. DTCC slices are the exception and are unsigned.
  Any future join must be prior-publication only, with the vintage stored — the
  rule shadow D already follows for Mboum IV rank.
- **Retroactive vs perishable decides urgency.** Treasury, ECB, CBOE, French and
  Binance archives can be downloaded later and joined honestly, so deferring them
  costs nothing. Yahoo option chains and Yahoo 5-minute bars roll off, so
  recording decisions (shadow J participation, IV skew) are the only ones with a
  real deadline. DTCC's rolling ~2-year window would matter only if it had passed
  the relevance test; it did not.
- **Free to download is not free to redistribute — the reel's best line.** NSE
  prohibits automated collection and redistribution; Binance is non-commercial
  with attribution; CBOE values need a licence to republish; DTCC dissemination
  terms restrict use; French library states no reuse terms. Treasury and ECB are
  the open ones. Sniper is personal research, so all of these are usable as
  inputs where relevant — but raw files from the restricted sources should not be
  republished in spaces, reports or repos. The manifest in step 2 records this per
  source so it does not rely on memory.
- **Nothing here fixes Sniper's actual open questions.** The score's calibration,
  component inflation (VWAP/HTF/Open Price/Volume Profile present in effectively
  every signal), cluster correlation and premium drag are internal measurement
  problems. External daily data cannot rescue a 9-session sample; F/G/H/J readings
  and premium R can.

## Ranked implementation steps (none built; pick to build)

### Step 1 — Treasury rate in premium R, before the 2026-12-28 session

Amend `premium_r.py`'s frozen definition before its first live recording: exit
valuation uses r = prior-close 1-month Treasury par yield (fallback 3-month, then
labelled constant 0.04 if the snapshot is missing/stale >7 days, recorded as such),
q remains 0 and labelled. Store rate, vintage date and source in the snapshot
detail; theta uses the same r. Tests for CALL/PUT symmetry and stale-rate
fallback. Ledger, threshold, shadows A–H and GEX r=0.04 unchanged. If this is not
picked before Monday's open, the honest alternative is a parallel r-adjusted
premium-R series from whenever it is picked — never a silent edit of the running
series.

### Step 2 — Provenance/terms manifest with checksums

Add a source registry to the sniper-rebuild README and a manifest record per
snapshot job (Yahoo bars/chains, Sina comparison, Mboum IV rank, GEX snapshot, IV
history): source, endpoint, terms/redistribution note, publication lag/vintage
rule, retrieval timestamp, definition version, SHA-256 of stored raw payload where
applicable. No signal, ledger or reporting change. This is the reel's closing rule
made mechanical.

### Step 3 — Record-only IV skew/term snapshot

Extend the daily IV recording (same Yahoo chain fetch, same session/holiday rules)
to store per ticker: IV at ±5%/±10% moneyness or nearest 25-delta put/call IV at
the ~30 DTE expiry, nearest-expiry ATM IV, spot, expiry, DTE, and unknown reasons.
Pre-stated candidate hypothesis: high put skew → PUT premium R worse relative to
underlying R than CALL. No gate, no score, no summary claim until judged after
F/G/H (and J) with session-grouped counts. Each missed session is unrecoverable,
so starting 2026-12-28 is worth more than starting later, but it is not a
Monday-open deadline like step 1.

### Deferred by design

- VIX term-structure regime shadow (candidate K): design after F/G/H first reading
  and the J decision; history retroactive, prior-close join, ≥30 sessions / ≥50
  qualifiers, grouped by session.
- French-factor attribution and VaR-style breach backtest of the risk model: after
  roughly 50 forward sessions, alongside the unchosen day-block bootstrap.
- BTC overnight covariate: remains deferred from the free-trading-apis audit;
  competes with VIX for the single daily-regime slot and loses on mechanism.

## Bottom line

The reel is a good catalogue for quant portfolio projects and a poor fit for a
5-minute US options scanner: five daily/other-market sources, two extras, zero
intraday US equity/options inputs, and a session count that cannot judge daily
covariates yet. Borrow the rate (step 1, deadline Monday), the provenance
discipline (step 2), and the smile method on your own chains (step 3). Leave the
rest in the catalogue.
