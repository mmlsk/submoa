# Round 4 of the strategy search, 2027-01-01

**Question:** the owner asked for the search to continue until a
strategy is recognised as profitable. Is there one?

**Answer in one line:** no. 99 rules were tested on 2016 to 2023
under bars written beforehand and none cleared them. One signal, buying
after an officer or director buys, stayed positive through every check
and on its one look at 2024-25, but is not proven. It is proposed for
forward paper tracking, not for trading.

Every idea and figure is in `../strategy-search.md`, ideas 40 to 61.
This report records the decisions, the errors found in the process and
what is proposed next.

## How the round was run

| Point | Rule |
|---|---|
| Who | Seven researchers on three different models, each with its own written plan; one acted as independent checker |
| Development | 2016-02-01 to 2023-12-29, halves split at the end of 2019 |
| Validation | Part A, 2024-02-05 to 2025-05-30, one look per rule, only with a ticket |
| Sealed | Nothing dated after 2025-05-30 was downloaded or opened. Part B is untouched |
| Bar | After costs: t of at least 3 counting a session once, same sign in both halves, not resting on a few days |
| Costs per round trip | SPY and QQQ 2 bp; liquid ETFs and the 100 most liquid stocks 5 bp; other stocks 10 bp; under USD 5, 20 bp |
| Rules first | Each rule and its bar were written with the local time before any outcome was computed |

## What was ruled out

| Area | Rules | Best result after costs | Verdict |
|---|---|---|---|
| Models combining the scanner's entries; half-hour forecasts; SPY against QQQ | 16 | +1.22 bp a trade (t 0.52) in the untouched year | No |
| Hour of the day for the 13 setups; pre-market, gaps, last hour; Monday night | 13 | Gap held to the close +4.61 bp (t 1.20) | No |
| Real breadth (nine sectors), credit, bonds, small caps as a lead for SPY and QQQ | 8 | +0.61 bp (t 0.07) | No |
| Daily effects on SPY and QQQ: dips, overnight, turn of the month, Fed days, volatility rules | 8 | Day before a Fed decision +18.9 bp (t 2.19, 62 events, 78% from 5) | No |
| Selling index option premium; trend across 12 markets; announcement days | 16 | Put selling +6.0% a year over bills (t 1.46); nothing left after market risk | No |
| 24 sector and industry ETFs against each other | 6 | +4.05 bp a day (t 1.03) | No |
| S&P 500 stocks day to day: reversal, overnight, gaps, momentum, highs | 7 | Reversal in the 100 most liquid +9.4 bp (t 1.12) | No |
| Mid and small caps: gaps on volume, reversal, highs | 6 + 1 | Down-gap bounce +54.7 bp (t 2.54); failed on other stocks (−26.4 bp) | No, chance |
| Schedule 13D stakes | 3 | +32 bp over 20 sessions (t 0.58); typical trade loses | No |
| Opening-range break and first candle on the 120 most liquid stocks, 15-minute bars | 4 | All negative; zero before costs | No |
| Earnings drift in S&P 500 stocks, reports dated from SEC filings | 4 | Strongest reactions −36.2 bp over 20 sessions (t −1.41) | No |
| Insider buying | 5 + 2 | See below | Unproven |

Three conclusions follow.

1. **Intraday SPY and QQQ is closed from every side tried:** own price,
   option context, breadth, other markets, pre-market, combined models
   and time of day. Before costs the edge is within 1 bp of zero.
2. **Index and ETF rules repackage market exposure.** Each long-only
   rule earned its share of the time invested times the market's return.
3. **A buyer of short-dated options starts 7 to 9 bp a day behind.**
   Implied volatility exceeded realised by 3 to 4 points throughout. A
   directional edge of under 3 bp cannot carry that.

## The one signal that survived

Rule: a Form 4 open-market purchase (code P) by an officer or director
of at least USD 100,000, in a mid or small cap (iShares IJH, IJR and
Russell 2000 holdings as dated). Buy at the first open after the filing
date, hold 60 sessions, compare with all eligible stocks at equal
weight.

| Sample, after costs | Trades | Per month over the basket | t |
|---|---:|---:|---:|
| 2016 to 2023, S&P mid and small caps | 3,384 | +50 bp | 2.4 to 2.7 |
| 2016 to 2023, other Russell 2000 names | 2,155 | +65 bp | 1.9 |
| 2016 to 2023, pooled, as first reported | 5,559 | +58 bp | 3.1 |
| 2016 to 2023, pooled, hindsight removed | 5,559 | +52 bp | 2.5 |
| 2024-02 to 2025-05, pooled (the one look) | 647 | +44 bp | 0.9 |
| The same look, recomputed independently | 649 | +42 bp | 0.9 |

For it:

- Positive in every sample, both halves, and under two independent
  implementations built from the raw filings.
- Not a style tilt: against small-cap, value and momentum ETF measures
  the excess over the basket keeps +49 bp a month.
- The size agrees with outside work. A 2025 replication on 2008 to 2024
  filings finds buy portfolios still earn about 0.3 to 0.4% a month,
  down from 1.2 to 1.6% in the original study
  ([Wu, Aalto University](https://aaltodoc.aalto.fi/server/api/core/bitstreams/e9b5fd54-1bf3-4d21-8a64-bb8a3f47cc7e/content);
  [Cohen, Malloy and Pomorski](https://www.nber.org/papers/w16454)).
- The live path works: on ten 2023 dates the daily SEC index gave the
  same 54 signals as the quarterly files. Three in four qualifying
  filings arrive after the US close; all are final by 22:15 New York.

Against it:

- It never cleared the bar honestly (see the first error below).
- On part A the result without the 15 largest winners is negative, and
  the excess is gone when entry is five days late.
- In the smallest names the typical trade loses and a few large winners
  carry the average.
- It is long-only with about 1.1 to 1.2 times the basket's swings.
- About 110 names are held at once. Random thirds and quarters of the
  signals keep the average, but a 14-name version ends behind the
  basket in 36% of twelve-month windows, a 50-name version in 23%.
- At USD 1 an order on USD 10,000, fees alone take 10 to 33 bp a month.

**Decision:** recorded as "consistent but unproven". Not tradable on
this evidence. Proposed next step: a record-only forward ledger, rule
frozen as `insider_v1`, with its pass or fail rule written before the
first entry. Whether to spend part B on it is the owner's decision; it
can be done once.

## Errors found in the process

| # | Error | Found by | Effect | Fix |
|---|---|---|---|---|
| 1 | A data guard sold at the last clean close before a missing bar or an extreme jump, which it could only know afterwards. 26 of the moves it avoided were real | The checker, after the look | Pooled development t fell from 3.1 to 2.5. **The ticket for the one look was granted on a flattered figure** | Guards may use only what is known at entry. Two tests still to run were corrected before any outcome |
| 2 | The ticket itself was an exception: the separate sample needed t 2.0 and had 1.91 | Lead, disclosed at the time | One look spent on a rule that had not earned it under the letter | Recorded; no second try |
| 3 | "Positive in all eight years" | The checker | True for one monthly series only | Dropped |
| 4 | Down-gap bounce looked like the nearest miss (t 2.54) | Replication on other stocks | −26.4 bp there: chance | A near miss gets a replication on disjoint names before anything else |
| 5 | Monday night (t 3.85) was found by looking, not written first | Test on 1993 to 2015 | Difference from other nights t 0.90 | Closed |
| 6 | Shuffling within a day was used as a null for the models | The model researcher | It keeps the day's mean, so it is not a test against zero | Not used |
| 7 | Alpaca's adjusted bars join different companies and miss spin-offs | The stock researcher | False moves up to 57% | Identity and raw prices checked before any gap is used |
| 8 | Small-account result first read as a timing artefact | The draft reviewer | Could not be isolated | Stated as unresolved |

## What the scanner audit found

The replay reproduces all 340,152 entries and uses no future bar. Four
points are design choices worth the owner's decision. None is changed
here, because signal generation is frozen.

| Finding | Effect | Proposal |
|---|---|---|
| The first scored bar of a session can never fire | Every 09:45 opening-range break is removed: 44% of the plain rule's entries | Record them in the module ledger under a new dated definition |
| Chop bars are skipped as if they came before the session | Entries after a chop bar compare with an older bar | Same definition change |
| The edge filter (call minus put of at least 0.75) | Never binds; dead code | Remove at the next definition change |
| A score of 9 rejects 94.6% of scored bars | Few entries, no better ones | No change; the score has no predictive value |
| A missing 5-minute bar shifts the 15-minute opening range | Two sessions in March 2020 | Build the range from clock time |
| 152 signals at 15:55 | Cannot be traded | Annotate |

## What is proposed next

1. Forward ledger for the insider rule, record-only, outside the
   scanner. Design and a tested reader for the daily SEC index exist in
   the research folder. Its verdict rule must be written before the
   first entry, and it must be honest about time: the monthly excess
   swings by about 200 bp around a mean of about 50, so three years of
   forward months give an expected t of only 1.5, and an 80% chance of
   a clear result needs about eight years. The ledger can stop the rule
   early (a negative running mean) much sooner than it can prove it.
2. The owner's decision on part B. Its sixteen months would double the
   out-of-sample months for the insider rule, with an expected t of
   about 1.0 on their own and about 1.4 together with part A. Part B
   cannot be reused afterwards.
3. No further intraday ideas on SPY and QQQ without new information.
   The untested sources are paid: option order flow with history,
   full-depth quotes.
4. The module-ledger definition change above.

## Limits

Stock tests rest on one bar vendor from 2016. Costs are assumed, not
measured. Daily tests that compute a signal and trade at the same close
are not executable as written and are marked in the ideas log. The
research scripts are kept outside this repository.
