# Strategy review: what the score sees and what it misses

**Outcome:** the confluence score is not re-weighted. A regime reading
and a per-module ledger were built instead, recording only
([modules.md](../modules.md), version 2.2.0).

31 December 2026. Covers the scoring logic in `scanner.py` (version 2.1.0, commit `2b60c2f`), tested on SPY and QQQ.

## Bottom line

The confluence score has no predictive value on SPY and QQQ, and no change of weights or threshold can fix that. Over 331 sessions (February 2024 to May 2025) its signals won 49.8% of the time and averaged +0.008 R before costs. The thirteen components are mostly one measurement repeated: how far price already is from VWAP.

Three things follow:

- **Do not re-weight or prune the current score.** No component, alone or combined, separates winners from losers in a way that repeats across periods.
- **The inputs are the limit, not the model.** Two standard models trained on everything the scanner sees could not beat a coin flip on unseen months.
- **The next version needs different information and a longer holding time,** tested as separate modules on history before anything runs live.

Terms used below: *R* is the distance from entry to stop, so +1 R is a gain equal to the amount risked. *bp* is a basis point, 0.01% of price. *ATR* is the average range of a 5-minute bar, about 11 bp here. *t* is the result divided by its uncertainty: below 2 is indistinguishable from chance, and after many comparisons the bar rises to about 3.

## What was tested

I rebuilt every 5-minute bar of SPY and QQQ with all thirteen component values for both directions, using the unmodified scanner: 60,480 bars, 780 ETF-sessions, 1,742 real signals. Trades enter at the open of the next bar and end 10 minutes before the close, as in the live space.

| Period | Sessions | Role |
|---|---|---|
| A1: Feb–Sep 2024 | 165 | Development |
| A2: Oct 2024–May 2025 | 166 | Development, used to check that A1 findings repeat |
| C: Oct–Dec 2026 | 59 | The months the forward test saw; a third check |
| B: Jun 2025–Sep 2026 | — | Sealed. Not read |

Limits: only SPY and QQQ are in the local archive, so the nine single stocks and IWM are untested here. The original 182-signal forward ledger sits on Muse and was not available; the replay of the same scanner stands in for it.

## Finding 1: the forward test saw a good stretch, not an edge

| Period | Signals | Wins | Average result | t |
|---|---|---|---|---|
| A (16 months) | 1,364 | 49.8% | +0.008 R | 0.2 |
| C (Oct–Dec 2026) | 292 | 55.7% | +0.125 R | 1.9 |

The forward ledger's +0.117 R came from the same three months as period C. Sixteen earlier months show nothing. After a 1 bp cost on the ETF, period A averages −0.85 bp per trade.

## Finding 2: a higher score is not a better trade

Chart: "SubMOA review, figure 1" (file `out/fig1-winners-and-score.png`).

Bars scoring 9–10 average −0.003 R. Bars scoring 10–11 average −0.127 R. The rank correlation between score and result is −0.005.

## Finding 3: winners and losers are built from the same components

Looking only at winning trades, as you suggested, shows which components repeat: nearly all of them. That is because they also repeat in the losers. Winners have 10.31 of 13 components switched on; losers have 10.30.

Seven components are on in 91–100% of all signals (VWAP side, open price, EMA, opening range, volume profile, 15m/1h bias, structure). A component that is always present cannot tell a good signal from a bad one.

Three components looked different at first: signals with a liquidity sweep or a supply/demand zone did worse, and signals above the prior day's high did better. None repeated. The supply/demand effect was −0.26 R in A1, zero in A2 and slightly positive in C.

## Finding 4: thirteen components, about 4.5 independent inputs

Chart: "SubMOA review, figure 2" (file `out/fig2-modules-and-overlap.png`).

One factor explains 42% of all component movement: price is above (or below) its reference levels. The net score correlates 0.82 with a single number, the distance from VWAP in ATRs. Up to 9.5 of the 13 points come from this one factor, so a signal can fire with no sweep, gap or zone at all.

The result is a late entry. At the median signal, price has already moved 59 bp from the open and stands 2.7 ATRs from VWAP. The score gives a bonus for being within 1.5 ATRs of VWAP, but only 25% of signals earn it.

## Finding 5: no component works as its own module

I ran each component as a separate strategy: enter when it switches on, exit at +1 ATR, −1 ATR or 10 minutes before the close. With equal distances, 50% wins means no edge; 54.5% is needed to cover a 1 bp cost.

Every component sits between 45% and 52% in A1 and A2 (left chart above). The best readings in period C (prior day high/low 60%, open price 59%) were at 46–51% and 45–49% in the two earlier periods.

So, to your question on mini-modules: yes, record each module's own entries, stops and targets, but test a module on history first. Running the current thirteen live would take months to show what the replay shows in seconds. Thirteen modules, two directions and three tickers make 78 series, and about four of them will look good by chance alone.

## Finding 6: the trade is too small for its costs

| Measure | Value |
|---|---|
| Median stop distance | 11 bp |
| Median holding time | 15 minutes |
| Target-to-stop ratio | 1.0 |
| Option trade, average gain or loss before costs | USD 35 |
| Spread and commission per option trade | USD 4.25 |
| Win rate needed to break even with options | 56.7% |
| Win rate observed in the option replay | 49.3% |

Costs fall as the holding time grows. A 1 bp cost is 14% of the typical 15-minute move and 5% of the typical move to the close.

## What the scanner uses, sees and misses

| Component | Points | Type | What it actually measures | On in all scored bars | Verdict |
|---|---|---|---|---|---|
| VWAP side | 1.5 | Technical, price and volume | Price above session VWAP | 93% | Same factor; always on |
| Volume profile | 0.75 | Technical, price and volume | Price above the session's busiest price | 82% | Same factor |
| EMA 9/20 | 0.5 | Technical, trend | Short average above long average | 87% | Same factor |
| Open price | 0.5 | Technical, level | Price above today's and yesterday's open | 86% | Same factor |
| Opening range | 1.0 | Technical, level | Price above the first 15 minutes' high | 71% | Same factor; a state, not a breakout event |
| 15m/1h bias | 0.5 | Technical, trend | Longer bars closing above their average | 65% | Same factor; the "1h" bar starts as a 30-minute bar |
| Break of structure | 1.0 | Technical, structure | Close above the last swing high | 59% | Scored as a state: full points on 34% of bars |
| Momentum | 1.5 | Technical, oscillator | RSI and MACD, both from the same closes | 56% | Same factor, delayed |
| Structure | 1.5 | Technical, structure | Higher highs and higher lows | 49% | Confirmed 15 minutes late |
| Prior day high/low | 0.75 | Technical, level | Price beyond yesterday's high | 46% | Same factor |
| Fair value gap | 1.0 | Technical, pattern | Price near an unfilled 3-bar gap | 30% | Independent; no edge alone |
| Supply/demand zone | 1.0 | Technical, pattern | Price back at the base of a large candle | 14% | Independent; a reversal setup inside a trend score |
| Liquidity sweep | 1.5 | Technical, pattern | Wick through a swing level, close back inside | 8% | Independent; a reversal setup inside a trend score |
| **Fundamentals** | 0 | — | None are used | — | — |

Recorded but never part of the score: option prices and implied volatility (Premium R), IV rank, dealer gamma walls (shadow F), cluster exposure (shadow H), participation (shadow J), VIX.

Not seen at all: relative volume, volatility regime, time of day, the other ETF, market breadth, bonds and the dollar, the overnight gap, scheduled events (Fed, CPI, monthly option expiry), and daily trend. For an index ETF held for minutes, company fundamentals do not apply; the equivalents are scheduled macro events and option positioning.

## Pitfalls and errors

**In the scoring**

1. One factor is counted about ten times, which makes agreement look like confirmation.
2. States are scored as events. "Break of structure" and "opening range breakout" stay switched on for hours after the break.
3. Trend setups and reversal setups are added into one sum, although they call for opposite trades.
4. Signals sit on a knife edge: 47% are within 0.25 points of the 9.0 line, and 2,389 bars scored 8.5–9.0 against 2,494 at 9 or more. Yahoo's and Alpaca's bars agree on only 92.7% of signals.
5. Stops and targets are at the scale of noise, so costs take 9% of the risk in the ETF and far more in options.
6. Signals cluster: up to 10 per ETF per session, and 52% have a same-direction signal in the other ETF within 15 minutes, which is the same bet twice.

**In the evidence**

7. The forward test's three months were unusually favourable (Finding 1).
8. The three ETFs were chosen after seeing their replay results.
9. 182 signals were never enough. Detecting a true edge of 0.10 R takes about 800 trades; 0.05 R takes about 3,200.
10. A lookahead trap, found during this review: signals fired after a stopped trade looked much worse (−0.16 R, t = −2.8). Once only results already known at the time were used, the difference shrank to 0.08 R (t = 1.25). The first figure used outcomes of trades that were still open.

## Slippage, data and oversights

| Check | Result |
|---|---|
| Bar archive | Clean: no gaps, no impossible prices, no zero-volume bars in 60,480 bars |
| Entering at the next bar's open instead of the signal bar's close | Costs 0.04 bp on average. ETF slippage is not the problem |
| Option spread in the replay | Assumed (USD 0.01 SPY, 0.02 QQQ per side), not measured. Prices are trades, not quotes |
| Live exits | Freedom24 takes no stop orders on options, so live exits will be later than the replay's |
| Premium R on ETFs | Uses about 5% volatility where the market implied 27–37%. Known, unfixed; treat those figures as unusable |
| Scanner's own simulator | Fills at the signal bar's close and can hold overnight. Do not quote its statistics |
| Yahoo bars | Unofficial; the latest bar can be incomplete, and 7% of signals differ from the exchange feed |

No fabricated or misdated data turned up. The oversights are in what was measured and how, not in the feed.

## Fear and greed, VIX and other context

I tested 24 context variables on the signals, using only values known beforehand (previous day's close for daily series).

| Variable | Source | Effect on signal results |
|---|---|---|
| Fear & Greed index | CNN | None (t = 0.6) |
| VIX level, change, 5-day trend | Cboe | None (t between −0.6 and 0.3) |
| VIX against 3-month VIX | Cboe | None (t = 0.2) |
| Put/call ratio, junk bond demand | CNN | None |
| Volatility, relative volume, gap size, trend strength | Bars | None that repeats |
| Time of day | Bars | Signals before 13:00 New York time beat later ones in all three periods, but in A they only reach about break-even after a 1 bp cost (−0.03 R) |
| Gap between call and put scores | Scanner | Largest effect (t = 2.7), same sign in all three periods; below the bar of about 3.1 for 24 comparisons |

Sentiment gauges do not rescue this signal. They may still matter as a switch between a trend strategy and a reversal strategy, which is a different test.

Worth testing next, none of it yet in the archive: dealer gamma (positive gamma dampens moves, negative gamma extends them, as [Baltussen and co-authors](https://doi.org/10.1016/j.jfineco.2021.04.029) show for the last half hour), market breadth, relative volume by time of day, event days, and overnight range.

## Mathematical models

| Model | Use | Status |
|---|---|---|
| Logistic regression, boosted trees | Combine inputs into a probability | Tried here on 60 inputs, walk-forward. Out-of-sample score 0.47–0.52, where 0.50 is a coin flip. No value on current inputs |
| Triple-barrier labels and meta-labelling ([López de Prado](https://mlfinpy.readthedocs.io/en/latest/Labelling.html)) | A second model decides whether to take a signal and how large | Only helps once the first signal has an edge |
| Hidden Markov or volatility-state model | Classify the day as trending or ranging | Tried on 2027-01-01 as one of seven trend-day definitions; none passed ([modules.md](../modules.md)) |
| Day-clustered errors, false-discovery control, deflated Sharpe ratio ([Bailey and López de Prado](https://doi.org/10.3905/jpm.2014.40.5.094)) | Stop chance results passing as findings | Used throughout this review; should be standard |
| Shrinkage of per-module win rates | Stop small samples looking like winners | Needed as soon as modules are tracked separately |
| Fractional Kelly sizing | Position size from a measured edge | Premature until an edge exists |
| Option pricing with real implied volatility | Translate an ETF move into option profit | Needed; the current Premium R is wrong for ETFs |

## Ideas

1. **Split the score into four layers.** Regime (trend day or range day), setup modules (each with its own entry, stop and target), exit policy, and a filter that can veto. Log each module separately.
2. **Hold longer and trade less.** The only reading above t = 2 in this review was an opening-range break held for an hour (+4.2 bp, t = 2.9) or to the close (+5.1 bp, t = 2.1), against nothing with the 1-ATR exits. It came mostly from A2 and from a few large days, so it is a lead, not a result.
3. **Accept the trade-off between accuracy and profit.** Trend strategies of this kind win about 42% of the time and earn from a few large days: the breakout idea from [Zarattini, Aziz and Barbon](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4824172), tested in the parallel session, made +9 bp per session (t = 1.7) and turned negative without its ten best days. High win rates come from selling options, with rare large losses. One strategy will not give both.
4. **Add information the score lacks** before adding more price patterns: dealer gamma, breadth, event calendar, relative volume.
5. **Keep period B for one candidate.** It can test one changed strategy once. A re-weighted confluence score should not be that candidate.
6. **Test single stocks separately.** They were not covered here, and stock-specific catalysts are where fundamentals could enter.

## Reproducing this

The analysis scripts use numpy, pandas and scikit-learn, so they are kept outside this repository, which is standard library only. They read the kept downloads of the history test and change nothing. The module table in Finding 5 can be reproduced from the repository alone: `python3 history_modules.py A`.

## Sources

- Zarattini, Aziz, Barbon. Beat the Market: An Effective Intraday Momentum Strategy for S&P500 ETF (SPY). https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4824172
- Baltussen, Da, Lammers, Martens. Hedging demand and market intraday momentum. Journal of Financial Economics, 2021. https://doi.org/10.1016/j.jfineco.2021.04.029
- Bailey, López de Prado. The Deflated Sharpe Ratio. Journal of Portfolio Management, 2014. https://doi.org/10.3905/jpm.2014.40.5.094
- López de Prado. Advances in Financial Machine Learning, chapter 3 (triple-barrier method, meta-labelling), summarised at https://mlfinpy.readthedocs.io/en/latest/Labelling.html
- Cboe VIX history. https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv
- CNN Fear & Greed index history. https://production.dataviz.cnn.io/index/fearandgreed/graphdata/2024-01-02
