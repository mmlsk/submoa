# History test: rule

**Status:** written on 2026-12-31, before any of the data below was
downloaded. Definition: `history_v1_2026-12-31`. Code: `history_replay.py`.

## Question

Would the live space's exact rules have made money on past sessions?

A live session gives about four trades. The history gives years of them, so
a weak idea can be found out in a day instead of a year. It cannot replace
the live test: past prices are trades, not quotes we could have hit.

## Data

Alpaca's free plan: 5-minute and 1-minute bars of SPY and QQQ from all US
exchanges, and 1-minute bars of option trades. Nothing from Alpaca is
stored in this repository.

| Part | Sessions | Use |
|---|---|---|
| **A** | 2024-02-05 to 2025-05-30 | Tested first |
| **B** | 2025-06-02 to 2026-09-30 | **Sealed.** Opened once, and only if A is SUPPORTED, or for one changed version of the strategy |
| **C** | 2026-10-07 to 2026-12-30 | Data check only. These sessions were already used to choose the expiry and the number of positions, so they prove nothing. The first month is warm-up |

History can be used up. If a strategy is adjusted until it fits all the past
there is, the past can no longer test it. That is what the seal is for.

## Replay

Scoring, targets, stops, contract, one position per ETF and commission are
those of `live_paper_v2_2026-12-31`, with nothing adjusted.

- **Signals:** `scanner.py` as it is, fed for each session with the month
  before it, as in the live space.
- **Checks:** once a minute. The ETF has reached the target or stop if the
  last minute closed beyond it, or if a finished 5-minute bar touched it;
  the stop goes first if one bar touched both. Otherwise the trade ends 10
  minutes before the close.
- **Option price:** halfway between the first and last trade in the minute
  of the check, plus half a spread when buying and minus half when selling.
  The half spread is assumed: USD 0.01 for SPY and 0.02 for QQQ. Without a
  trade in that minute, the last one up to 5 minutes earlier is used.
- **No entry price:** no trade. **No exit price:** the whole cost is lost.
- **Same-day contract:** priced beside each trade. It decides nothing.

**Checked against the live record of 2026-12-31**, with Yahoo's bars: all 7
SPY and QQQ signals were found and no others, and all 5 paper trades ended
for the same reason, four in the same minute and one a minute early.

## Decision

The measure is USD per session, one contract per trade, as in
`docs/live-space-rule.md`. Checked in this order:

| Result | When | What it means |
|---|---|---|
| **INVALID** | Fewer than 80% of the signals from Yahoo's bars in part C are found again with Alpaca's, or fewer than 95% of trades have an entry price | The replay is not the strategy. No conclusion |
| **AGAINST** | The total is zero or negative | The idea lost money on data it had never seen |
| **SUPPORTED** | The t-value of the session totals is at least 2, and the total stays above zero with USD 2 more cost per trade and without the two best sessions | Worth the live test. Not proof |
| **UNCLEAR** | Anything else | An edge, if there is one, is too small to see here |

## What follows

- **AGAINST:** the owner decides whether the live test goes on. A changed
  strategy may be developed on part A only, and gets one test on part B.
- **SUPPORTED:** part B is opened once, under the same table.
- **UNCLEAR:** the live test goes on unchanged and B stays sealed.

**What it can see.** In 59 replayed sessions the totals varied by about USD
148 per session, with 4.2 trades each. At t = 2 part A can tell an average of
about USD 4 per trade from zero; the first live look, after 40 sessions, only
about USD 11.

The live rule is not changed by any of this. It alone decides about real
money.

## Result of part A: AGAINST

Run once, on 2026-12-31 at 21:26 Warsaw time, at commit `5f55d8a`.

| | |
|---|---|
| Sessions, trades | 331, 1,196 |
| Total | **USD -6,151.80** |
| Per trade | USD -5.14 |
| Per session | USD -18.59, standard error 5.06, t = -3.67 |
| With USD 2 more cost per trade, without the two best sessions | USD -9,475.40 |
| Trades with an entry price | 99.3% |
| Signals from Yahoo's bars found again in part C | 92.7% |

Part B stays sealed.

**Where the loss comes from** (looked at after the verdict; decides nothing):

- The signals did not predict direction. From entry to exit the ETF moved
  -0.14 basis points in the direction of the trade, standard error 0.48.
  This uses ETF prices only, so option pricing cannot explain it.
- 569 trades reached the target and 586 the stop.
- Without spread and commission the average is USD -0.89 per trade, standard
  error 1.29: not different from zero. Spread and commission take USD 4.25.
- Every quarter, both ETFs, and both calls and puts lost money. The same-day
  contract lost USD 5.48 per trade.

**Before the run,** two things happened after the rule was committed. The
download was changed to ask for nothing after 2026-12-30, because the free
plan refuses the current day. Option pricing was rehearsed on 33 sessions of
part C, and nothing was changed after it.
