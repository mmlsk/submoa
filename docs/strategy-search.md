# Strategy search: every idea tried

`docs/history-test.md` ended AGAINST and allows one changed strategy to be
tested on part B. This page lists every idea tried on part A (2024-02-05 to
2025-05-30, 331 sessions, SPY and QQQ), also the failed ones. The more ideas
are tried, the likelier one of them looks good by luck, so the count matters.

**Ideas tried: 61. Ideas good enough for part B: 0. Part B is still
sealed.** Ideas 1 to 39 were tried on SPY and QQQ. One of them, the
opening-range break held to the close, passed its bar on part A at ETF
level, missed it narrowly when priced with options, and then **failed
on 2016 to 2023**, years no idea had been chosen on. It has left the
watch list. Ideas 40 to 61 (round 4, 99 fixed rules) widened the
search to daily effects, option premium, other markets, single stocks
and company filings. **None cleared its bar.** One, buying after an
officer or director buys, stayed positive through every check and on
its one look at part A, and is unproven.

Ideas 1 to 11, 13 to 23, 25 to 39 and every round-4 rule except
idea 53 had their rule and their bar written down before the result
was seen, and none was adjusted afterwards. Ideas 12 and 24 are tables
that were read without a rule; what they suggested is listed as
hypotheses, not as results.

**New ideas are developed on 2016 to 2023 and checked on part A.**
Part A has been looked at too often to find anything on it again:
39 ideas, including the 11 [Pine tries](audits/pine-reviews-audit-2027-01-01.md)
made before this rule, and about 130 table cells. An idea must now pass
on the old years first and on part A second. Idea 39 had no old years,
so even a yes could only make it a candidate. Part B is not touched.

## 1 to 3: does the ETF move the right way?

Average move in the direction of the trade, in basis points, before costs.

| Idea | SPY | QQQ | Result |
|---|---|---|---|
| **Breakout.** Every half hour: buy above, sell below the normal range of the last 14 sessions and the day's average price; leave when back inside, or 10 minutes before the close | +2.6 (t 1.1) | +8.1 (t 1.7) | Weak, priced below |
| **Day to last half hour.** Follow the move from the previous close until 30 minutes before the close | -1.5 (t -1.4) | -2.8 (t -2.3) | Out |
| **First to last half hour.** Follow the move from the previous close to 10:00 | 0.0 (t 0.0) | -0.1 (t 0.0) | Out |

**Breakout with options.** Next-day contract at the money, prices, spread and
commission as in the history test: 567 trades, USD +2,640, or 4.66 per trade,
t = 0.48. One session, 2025-04-09, made USD 3,890. Without the two best
sessions the total is USD -2,701.

It does not go to part B:

- It fails the rule on the data it was tried on.
- If its average were real, part B would still have about a 6% chance of
  showing it. The seal would be spent for nothing.
- A public replication reports a Sharpe ratio of 0.03 for this version on SPY
  from May 2024, which covers most of part B:
  https://github.com/EmilOhligs/Case-Study-Intraday-Momentum-Strategy

A contract 1% in the money was priced too. 53 trades had no exit price, so
that result cannot be used.

## 4: selling options overnight

Fifteen minutes before the close, sell the next session's call and put at the
money, buy a call 1.5% above and a put 1.5% below, and close all four at 10:00.
It needs no forecast.

636 trades, 24 more without prices. **Before costs USD -4,146** (t = -1.2),
**after costs USD -15,125** (t = -4.3). Four contracts cost about USD 17 per
trade in spread and commission. Out.

## 5 to 11: which days trend?

Seven definitions of a trend day, each known at the moment of decision:
outside the noise area, a straight path, high volume, a wide first half
hour, a large gap, VIX above its median, and the high-volatility state of
a hidden Markov model. The question and the bar (same sign in both halves
of part A, t of at least 2.7) were fixed first. **None passed;** four of
seven change sign between the halves. Table: [modules.md](modules.md).

## 12: each part of the score on its own

The 13 components of the score, the trend label and three modules built
on volume, the other ETF and the release calendar, each followed as its
own strategy with a stop and a target one ATR away, on 1-, 5- and
15-minute bars: 129 cells. **No module wins with tight exits** on any bar
length; win rates run from 42.7% to 53.3%. Tables:
[modules.md](modules.md).

## 13 to 22: ten questions written down first

Written on 2027-01-01 before any result. Bar: same sign in both halves of
part A and a t of at least 2.8 (5% over ten tries), a session counted as
one piece of news.

| # | Question | Entries | Result | t | Passed |
|---|---|---|---|---|---|
| 13 | Do the score's 13 setups pay on 1-minute bars? | 193,139 | +0.001 R | 0.5 | No |
| 14 | On 15-minute bars? | 14,546 | −0.023 R | −1.7 | No |
| 15 | First 5-minute bar on high volume, held to the close | 265 | +4.56 bp | 0.4 | No |
| 16 | Both ETFs turn to the same side of open and VWAP, held to the close | 3,324 | +5.09 bp | 1.6 | No |
| 17 | First bar after a CPI, jobs or Fed release, held to the close | 82 | +0.95 bp | 0.1 | No |
| 18 | Setups when the other ETF agrees, minus the rest | 41,401 | +0.017 R | 0.7 | No |
| 19 | Setups on release days, minus ordinary days | 41,401 | −0.041 R | −1.5 | No |
| 20 | Setups on high volume, minus low | 41,401 | +0.021 R | 1.4 | No |
| 21 | Any cell of the 1- or 15-minute tables that survives the count of cells | 78 cells | none | | No |
| 22 | Opening-range break on 15-minute bars, held to the close | 1,045 | +8.28 bp | 2.86 | **Yes** |

Question 16 is −3.03 bp in the first half and +14.45 bp in the second.
The first-bar-on-high-volume rule comes from a study of single stocks
and does not carry over to the two index ETFs.

## The one candidate: the opening-range break, held to the close

*It later failed on 2016 to 2023: see idea 23. This section is kept as
it was written.*

**The rule.** The first 15 minutes set a range. When a 15-minute bar
closes beyond it and the scored bar before did not, enter at the next
bar's open in that direction and leave 10 minutes before the close. No
stop, no target. Bars the scanner skips as chop are not scored, as in
the module ledger.

| | Entries | bp to the close | t |
|---|---|---|---|
| All entries, part A | 1,045 on 290 days | +8.28 | 2.86 |
| First half | | +3.41 | 1.1 |
| Second half | | +13.61 | 2.7 |
| SPY | | +5.17 | 2.1 |
| QQQ | | +11.93 | 2.7 |
| First entry of each ETF and session | 521 | +10.63 | 2.72 |
| After 1 bp of cost | 1,045 | +7.28 | 2.5 |
| After 2 bp of cost | 1,045 | +6.28 | 2.2 |
| Without the 2 best days | | +6.10 | 2.6 |
| Without the 5 best days | | +4.68 | 2.1 |
| Without the 10 best days | | +2.80 | 1.4 |

The same setup shows on all three bar lengths (to the close: +4.79 bp on
1-minute, +5.07 bp on 5-minute bars), which a fluke in one table would
not.

**Its weak points, in order of weight.**

1. **It was chosen after a look.** The 5-minute table had already shown
   this setup ahead (+5.07 bp, t 2.1), which is why question 22 was
   asked. The 2.8 bar counts ten tries, and this try was not blind.
2. **A few days carry it.** The ten best of 290 days make 5,816 of 8,653
   bp, and 8 to 10 April 2025 alone make 2,943. The median entry gains
   2.94 bp; 54.1% gain anything. That is how trend-following looks when
   it works, and also how luck looks.
3. **The first half is weak.** +3.41 bp with t 1.1. The sign holds; the
   size is a quarter of the second half's.
4. **With a stop and a target it is nothing:** +0.028 R (t 0.7).
5. **Part C, which decides nothing,** shows +14.46 bp (t 1.6) in 153
   entries.

**Priced with options, as the history test judges.** The rule was written
before any option price was downloaded: the first entry of each ETF and
session (521 trades, +10.63 bp, t 2.72 at ETF level), one contract,
prices, spread and commission as in the history test. It counts as
supported when t is at least 2 and the total stays above zero with USD 2
more cost per trade and without the two best sessions.

| Contract | Priced | Total, USD | Per trade | t | Wins | With USD 2 more | Without 2 best sessions | Supported |
|---|---|---|---|---|---|---|---|---|
| Next session's, at the money (the live space's contract) | 518 of 521 | +12,465 | +24.06 | 1.89 | 44% | +11,429 | +6,793 | **No: t below 2** |
| Same session's, at the money | 519 of 521 | +10,591 | +20.41 | 1.39 | 38% | +9,553 | +3,531 | No |
| Next session's, 1% in the money | 452 of 521 | | | | | | | Cannot be used: 68 trades had no exit price |

The next-session contract keeps the edge after costs: USD 24 per trade
on about USD 265 paid, the average win USD 186 against an average loss
of USD 101. It passes two of the three conditions and misses the third.
The first half made USD 2,083 and the second USD 10,382; 8 to 10 April
2025 made USD 6,675; the deepest fall from a peak was USD 3,457; 10 of
16 months were positive.

**So it does not go to part B.** It is not supported on the data it was
found on, and if its part A average were exactly true, part B would
show it at t 2 with a chance of about 46%; if the truth is half of it,
about 15%. The seal is worth more than that.

## 23: the candidate on 2016 to 2023

Part A starts in February 2024 only because option prices start there.
ETF bars go back to 2016, so the ETF-level rule could be tested on 1,993
sessions that no idea had been chosen on. The rule was written down
before a bar of those years was downloaded: the same code, the first
entry of each ETF and session, confirmed when t is at least 2, both
halves are positive, and the total after 1 bp of cost stays above zero
without the 12 best days.

| First entry of each ETF and session | Trades | bp to the close | t |
|---|---|---|---|
| **2016-02 to 2023-12** | 3,227 on 1,799 days | **−0.90** | **−0.61** |
| 2016-02 to 2019 | 1,612 | −1.79 | −1.1 |
| 2020 to 2023 | 1,615 | −0.01 | −0.0 |
| After 1 bp of cost | 3,227 | −1.90 | −1.3 |
| SPY | 1,624 | −0.54 | −0.4 |
| QQQ | 1,603 | −1.26 | −0.7 |
| Part A, for comparison | 521 | +10.63 | 2.72 |

By year: 2016 −2.24, 2017 −0.24, 2018 −4.57, 2019 −0.07, 2020 −9.61,
2021 +1.38, 2022 +2.69, 2023 +5.77 bp. No year reaches t 2.

**Not confirmed.** All three conditions fail. The part A result is
treated as a product of 2024 and 2025, and the setup has left the watch
list (release 2.3.1), as written down before the test. Its entries are
still recorded with every other module's.

## 24: twenty-two rearrangements of the opening-range break

After idea 23 the old years became development data. A plain version of
the rule, without the scanner, was run with other range lengths, bar
lengths, exits and filters: 22 cells on 2016 to 2023, so about one of
them reaches t 2 by luck.

| Variant, first break of each ETF and session | 2016-2023, bp (t) | Part A, bp (t) |
|---|---|---|
| Range 5, 15, 30 or 60 minutes, signal on 5- or 15-minute bars, held to the close (8 cells) | −0.55 to +1.76 (−0.3 to 1.1) | −1.56 to +8.47 (−0.4 to 1.7) |
| Range 15, signal 15, held to the close | +1.09 (0.7) | +3.55 (0.9) |
| The same, out at 15:30 | +1.46 (0.9) | +2.89 (0.8) |
| The same, stop at the far side of the range | +2.41 (1.7) | +6.23 (2.0) |
| The same, stop at the middle of the range | +2.59 (2.1) | +5.21 (1.9) |
| The same, out when a bar closes across VWAP | +1.84 (1.9) | +3.41 (1.4) |
| The same, only breaks in the direction of the first candle | +3.63 (1.8) | +9.68 (2.0) |
| The same, only breaks against the first candle | −3.28 (−1.2) | −6.87 (−0.8) |
| First candle's direction and stop at the middle | +3.21 (2.1) | +6.63 (1.7) |
| First candle's direction and out across VWAP | +2.80 (2.3) | +5.25 (1.5) |

What it says:

- **The plain rule gives +3.55 bp (t 0.9) on part A,** where the
  scanner's version gave +10.63 bp (t 2.72) on the same sessions. The
  pass in idea 22 depended on which bars the scanner happens to score.
- **Cutting losers early and following the first candle point the same
  way in both periods,** and in all four half-periods. The rule for
  this check was written before part A was run: a lead holds when its t
  there is at least 2. None does. They are leads, and small ones: 3 bp
  a trade before costs.
- **The yardstick.** Simply holding the ETF from the open to the close
  earned +2.45 bp a session on SPY and +3.82 bp on QQQ in 2016 to 2023.
  The best rearrangement is no larger than that.

A stop and a target one ATR away, the exit the score uses, cuts winners
as early as losers. Every variant that helps here does the opposite.

## 25: a small stop and no target

Idea 24 suggested that cutting the loss early and setting no target
helps. The module ledger now stores that result for every entry
(`bp_run`: stop half an ATR away, no target, held to the end). Rule
written first: a module holds when its average on 2016 to 2023 has the
same sign in both halves and |t| of at least 3.2 (5% over about forty
cells), and the same sign with |t| of at least 2 on part A.

| 5-minute bars | 2016 to 2023, to the close | 2016 to 2023, small stop | Part A, small stop |
|---|---|---|---|
| The score's 13 setups together (251,591 and 41,401 entries) | +0.20 (t 0.8) | +0.43 (t 2.4) | −0.03 (t −0.1) |
| Best single module, `volume_profile` | −0.03 (t −0.2) | +0.66 (t 3.2) | +0.30 (t 0.6) |
| Trend-day label, `noise_area` | +3.04 (t 1.7) | +1.75 (t 2.9) | −0.21 (t −0.2) |
| Fair value gap | +0.87 (t 2.2) | +0.48 (t 2.3) | −0.26 (t −0.6) |

On 15-minute bars the 13 setups together make +0.55 bp (t 1.7) and
+0.48 bp (t 0.5). **No module holds, on either bar length.**

- The stop changes the shape and not the average. On 5-minute bars 85%
  of entries are stopped; 14% end in profit, with +46 bp against −7 bp.
  That is what a price without drift gives for the same plan.
- The largest pooled figure is 0.4 bp a trade. One bp of cost is more.
- On part A the stop took the opening-range break on 15-minute bars
  from +8.28 bp (t 2.9) to +2.73 bp (t 1.3). The stop of idea 24 sat
  at the far side of the opening range, not half an ATR from the
  entry. A stop inside the noise of the bars is a cost, not a
  protection.

## 26: the scanner's nine stocks on unusual volume

The published opening-range rule earns its return on "stocks in play":
of more than 7,000 US stocks, the 20 with the most unusual volume each
day ([Zarattini, Barbon, Aziz](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284)).
Here it is tried on the nine single stocks the scanner already watches
(AAPL, MSFT, NVDA, AMZN, GOOGL, META, TSLA, AMD, MU), split-adjusted
5-minute bars, 2016 to May 2025. Rule written first: the first bar's
volume at least twice its 14-session mean; direction of the first
candle; in after a 5-minute bar closes beyond the first bar's range;
stop at its far side; out 10 minutes before the close. It holds with
t of at least 2.8 and one sign in both halves on 2016 to 2023, then t of
at least 2 on part A.

| bp a trade, before costs | 2016 to 2023 | to 2019 | from 2020 | Part A |
|---|---|---|---|---|
| **In play** (854 and 130 trades) | +14.01 (t 1.8) | +21.25 (t 2.2) | +4.22 (t 0.3) | +7.46 (t 0.5) |
| Volume 1 to 2 times usual | +9.66 (t 2.8) | +9.31 (t 2.1) | +9.95 (t 1.9) | +3.34 (t 0.4) |
| Volume below usual | +3.17 (t 1.6) | +5.38 (t 2.2) | +1.04 (t 0.3) | +3.66 (t 0.8) |
| In play minus the rest | +8.99 (t 1.2) | +14.81 (t 1.5) | +0.51 (t 0.0) | +3.90 (t 0.2) |
| Every day, no volume rule (13,646 and 2,295 trades) | +5.59 (t 2.9) | +7.54 (t 3.2) | +3.74 (t 1.2) | +3.79 (t 0.8) |

**It does not hold.** The sign is the published one in every cell and
the order is right (more volume, more follow-through), but:

- In-play days are 6% of stock-days for nine large stocks, 854 trades in
  eight years. The uncertainty is 8 bp; an effect of 14 bp cannot be
  told from none. By year: 2016 to 2018 about +27 bp, 2019 to 2025
  between −3 and +13.
- The nine names are today's winners, chosen with hindsight. Long trades
  carry the result (+19 bp against +8 bp short), as that would predict.
- The published effect needs the whole market each morning. Nine names
  are the wrong universe, and this test cannot speak for the right one.

## 27: dealer gamma as a trend-day label

The Tradytics connector has a daily series of modelled dealer net gamma
for SPY and QQQ from mid 2021. The common reading: below zero, dealers
trade with the move and days trend. Rule written first: label = the
previous session's net gamma is below zero; following the day's move at
each half hour (as in ideas 5 to 11) must pay more on labelled days, t
of at least 2 on the development years and on part A.

The series has a break on 2022-03-07, seen before any price was joined
to it: earlier values are negative nearly every day and ten times
larger, because the vendor's model changed when its option flow gained a
signed side. The development window that counts therefore starts there,
and this was written down before the result.

| Following the day's move, bp | After negative gamma | After positive | Difference |
|---|---|---|---|
| 2022-03-08 to 2023 (914 ETF-sessions) | +7.78 (t 2.7) | +2.00 (t 0.8) | +5.78 (t 1.8) |
| Part A (662 ETF-sessions) | +2.70 (t 1.0) | +5.26 (t 1.5) | −2.57 (t −0.9) |

**It does not hold:** below the bar on the development years and the
other sign on part A. The check of the data itself fails too. If the
label meant what it says, days after negative gamma would be wider. On
QQQ they are (164 against 140 bp on part A), on SPY they are narrower
(101 against 156 bp, t −3.1). The sign of one ETF's own total is not a
usable regime label. Not tried, and the only open variant: the S&P 500
index options' gamma, where most of the hedging is, as the label for
SPY.

## 28 to 32: Student-t Adaptive Trend

QuantAlgo's trend reading points the same way as the 9/20 moving
averages on 90.9% of scored bars. Its correlation with the net score
is 0.72. Does it add anything?

All three Pine reviews below used part A before costs. One session
counts as one observation for t. Here the bar was the same sign in
both halves and |t| of at least 2.6. None passed.

| Idea | Try | Count | Result | t |
|---|---|---|---|---|
| 28 | Enter when the reading turns, hold to the close | 1,344 entries | −0.24 bp | −0.2 |
| 29 | Leave an opening-range trade when the reading turns against it, minus holding to the close | 2,117 entries | −2.68 bp | −1.3 |
| 30 | The same exit on all 13 modules | 41,401 entries | −0.69 bp | −0.9 |
| 31 | Call it a trend day when the reading agrees with the day's direction, yes minus no | 7,244 half-hour points | −7.06 bp | −1.7 |
| 32 | Entries on bars the filter treats as outliers (2,364, or 6%) minus the rest | 41,401 entries | +0.010 R | 0.3 |

## 33 to 37: five tries from thirteen scripts

The sign had to agree in both halves, with |t| of at least 3.2 for a
yes and 2.0 for a lead. None reached even the lower bar.

| Idea | Try | Trades or entries | R | t |
|---|---|---|---|---|
| 33 | V. Back into the previous session's value area | 194 | +0.012 | 0.1 |
| 34 | F. A trap at the last hourly candle's range | 748 | +0.007 | 0.1 |
| 35 | M. A burst of volume on a 1-minute bar | 4,234 | −0.022 | −1.3 |
| 36 | A. The scanner's zone entries with absorption minus the rest | 14,687 | −0.017 | −0.8 |
| 37 | S. A confirmed sweep of a major swing | 663 | +0.040 | 0.9 |

## 38: ATR Z Regime + 15m Bias + VWAP/9-21 Entry

The owner's Pine strategy lost in both halves, −0.118 and −0.107 R.
It missed the same bar as ideas 33 to 37. Fixing the exits reduced
the loss. That second run was a check, not another try.

| Version | Trades | R | t |
|---|---|---|---|
| As written | 216 | −0.111 | −1.09 |
| With the exits repaired | 235 | −0.028 | −0.43 |

**None of the eleven goes to part B.** Only three tests ruled out a
move of 0.10 R either way: outlier bars, volume bursts and absorption.
See the [check of all three reviews](audits/pine-reviews-audit-2027-01-01.md)
for what the other eight could have missed.

## 39: unusual option volume

Does unusually high near-money call volume relative to put volume in
the nearest expiry, after allowing for the ETF's own move over the last
30 minutes, predict a rise over the next 30 minutes?

Alpaca 5-minute option trade bars, every half hour from 10:00 to 15:00
(to noon on early closes). Go long in the top third of readings, short
in the bottom third, hold for 30 minutes. This is neither stock volume
on the scanner's nine stocks (idea 26) nor dealer gamma (idea 27).

Option bars start in February 2024, so there was no development set.
As written down before any data for this test were read, only part A
decided the answer. Part B was never requested. Both halves had to be
positive, with t at least 3.2 for a yes and 2.0 for a lead.

| Entries | Sessions | bp before costs | t | First half, bp | Second half, bp | 95% interval, bp |
|---|---|---|---|---|---|---|
| 4,590 | 310 | −0.55 | −1.22 | −0.62 | −0.49 | −1.44 to +0.34 |

The first run read bars after the close on three early-close days
(−0.52 bp, t −1.14); using the exchange calendar instead gave the
figures above and the same answer.

**No.** This rules out a gain of 2 bp or more in the stated direction
before costs. It says nothing about signed volume, quotes or other
holding times.

## Round 4: rules written before the result

Development ran from 2016-02-01 to 2023-12-29, split at the end of 2019.
Earlier data could suggest a rule. January 2024 did not count. Of 99 cells,
including the Monday check on earlier data, none cleared all the rules. The
bar: positive after costs, same sign in both halves, |t| at least 3, and not
just a few good days. Count a session once; for overlapping holds use separate
blocks or Newey-West errors. One rule got one look on part A (2024-02-05 to
2025-05-30), by exception. It needed the same sign and t of at least 2 after
costs. D1 only explained an old result. Later dates stay sealed. (RULES.md,
CELLS.md, TICKETS.md)

| Round trip, once per hold | Cost |
|---|---:|
| SPY and QQQ | 2 bp |
| Other liquid ETFs and the first 100 stocks by dollar volume | 5 bp |
| Other stocks | 10 bp |
| Stocks below $5 | 20 bp |

Figures below are net unless marked otherwise. File names are relative to
`round4/`. A cell is one fixed rule, not one numbered heading.

## 40: can a combination pick the good entries?

Give two models the scanner's entries, scores, votes, market conditions and
time of day. Fit through 2020, pick on 2021 and 2022, then freeze the winner
for 2023. Try both the ordinary exit and the small stop of idea 25, with and
without annual refits. Eight cells. (ml_meta_model_researcher/result.md)

The linear model beat the trees on the selection years: +4.82 bp a trade (t
1.83) against +4.15 (t 1.21). In 2023 it made +1.22 (t 0.52) on 1,414 trades,
or −0.90 (t −0.95) with the stop. Its predictions correlated 0.013 with the
returns. **No improvement we can rely on.** Take out the best three days and
+1.22 becomes −0.61.

## 41: one forecast every half hour

Several modules can vote on the same move. Give each ETF one vote at a fixed
time instead. Predict either its own return or QQQ less SPY, holding for half
an hour or nearly to the close. Test a fixed fit and yearly refits again. The
spread costs 4 bp for both legs. (ml_meta_model_researcher/result2.md)

| Selected rule, bp | 2021 and 2022 | Frozen, 2023 |
|---|---:|---:|
| ETF, half an hour | +1.79 (t 1.48) | −3.01 (t −1.96) |
| Spread, to near the close | −0.87 (t −0.37) | −3.10 (t −1.03) |

**Neither holds.** The ETF forecast's correlation was −0.004 in 2023. Both
selected rules lost in both halves with annual refits.

## 42: take the other side of the option premium

Sell a monthly at-the-money S&P 500 put against Treasury bills (Cboe PUT), or
own the covered-call fund PBP. Allow 2 bp a roll on the index; the fund's
prices already carry its fees. Does anything remain after
taking out the return for carrying market risk?
(option_premium_researcher/result.md)

| Return per year | Development |
|---|---:|
| PUT less Treasury bills | +6.0% (t 1.46) |
| PUT after hedging market exposure | −2.0% (t −1.07) |
| PBP after hedging market exposure | −4.5% (t −2.31) |

Selling only above the past year's median VIX cost 32 bp a cycle against
always selling (t −2.38). Requiring VIX below three-month VIX cost 20 bp (t
−1.83). Implied volatility beat realised by 3.7 points monthly and 2.9 on the
shorter test. In variance units the t values were only 0.87 and 0.69. **A
typical premium is not the average profit.** The crash weeks count too. No
bounded series was available for the defined-risk indices.

## 43: follow the trend across markets

Once a month, hold the assets in trend and put unused money in bills. Compare
with the corresponding passive portfolio. The broad versions use 12 ETFs.
(option_premium_researcher/result2.md)

| Excess per month | Development |
|---|---:|
| Past year, more money in quieter assets | −0.18% (t −1.01) |
| Above the ten-month average | −0.21% (t −0.87) |
| Switch between US stocks, foreign stocks and bonds | −0.16% (t −0.60) |
| Best three over six months, subject to a trend test | +0.09% (t 0.32) |
| Past year, SPY alone | −0.51% (t −1.70) |

The first two cut the worst drawdown from about 19% to 6%, with 36% to 39% in
cash. The only positive excess changes sign between halves. **Less risk, no
demonstrated gain in return.**

## 44: own the announcement days

Buy at the prior close and sell at the close on a scheduled Fed decision,
inflation release or jobs report. Also try the whole session before a Fed
decision. (option_premium_researcher/result3.md)

| bp an event | Events | Development |
|---|---:|---:|
| SPY, any of the three | 247 | +9.4 (t 1.28) |
| SPY, Fed day | 63 | +10.5 (t 0.76) |
| SPY, prior session | 62 | +10.8 (t 1.13) |
| QQQ, Fed day | 63 | +29.4 (t 1.58) |

SPY on Fed days fell from +30.7 bp (t 3.44) in discovery to a loss in the
first development half and a gain in the second. **Too few events to tell.**

## 45: buy a dip, an overnight or the turn of the month

Buy when two-day RSI falls below 10, on SPY only above the 200-day average, on
QQQ without that limit. Enter next open and sell on recovery or the time
limit. The results were +6.10 bp (t 0.25) and +5.27 (t 0.18) a trade.
(index_daily_swing_researcher/result.md)

SPY overnight after a down day and QQQ every night both lagged the return for
the same average exposure (t −1.14 and −2.48). The SPY month turn made +27.23
bp an episode (t 1.36). **None beats the bar.**

## 46: risk limits and the hours before a Fed decision

Scale SPY down when its recent volatility is high, or hold it only when VIX is
below 95% of three-month VIX. The returns were +4.87 and +4.43 bp a day (t
2.72 and 2.59). Against simply holding the same average exposure they were
−0.26 and −0.24 (t −0.33 and −0.17).

From the previous close to 14:00 on Fed day, SPY made +18.92 bp (t 2.19) on 62
occasions. The best five accounted for 78%. This is a different window from
idea 44. **Positive, but below the bar.**
(index_daily_swing_researcher/result.md)

## 47: buy the weakest sectors or the strongest?

Rank 24 sector and industry ETFs. Buy the bottom three for a reversal, the top
three for momentum. Compare long positions with all 24 at equal weights.
(index_daily_swing_researcher/result2.md)

| Net excess, bp over the hold | Development |
|---|---:|
| Yesterday's losers, one day | +0.89 (t 0.38) |
| Same, short the winners too | +4.05 (t 1.03) |
| Five-day losers less winners, five days | −1.19 (t −0.06) |
| Last month's losers, one month | −22.57 (t −0.45) |
| Past year less the latest month, one month | +20.37 (t 0.48) |
| Intraday losers overnight | −6.00 (t −4.75) |

The one-day spread was +12.07 bp before costs. Turnover took 8.02 bp and
omitting the best 1% of days took the rest. **No rule holds.**

## 48: the same questions on individual S&P 500 stocks

Use membership on each date, including stocks later removed. There were bars
for 750 of 762 tickers. Buy the selected tenth, or all the qualifying gaps.
Subtract the equal-weight return of the eligible stocks over the same hold.
(stock_daily_anomaly_researcher/result.md)

| Net excess, bp | Development |
|---|---:|
| Five-day losers, five days | +3.03 (t 0.39) |
| One-day losers, open to next open | −6.00 (t −3.01) |
| Best recent overnight returns, close to open | −7.23 (t −7.00) |
| Gap down at least 3%, buy next open for five days | −1.40 (t −0.12) |
| Near the year's high, monthly | −32.60 (t −0.97) |
| Past year excluding the last month, monthly | −15.12 (t −0.52) |
| Five-day losers among the 100 most liquid | +9.37 (t 1.12) |

**No pass.** Of the five-day reversal's 12 bp gross advantage, costs took 9.
Even among the liquid names the result was −3.11 without the best 1% of entry
days.

## 49: does the rest of the market agree?

Follow the day's move each half hour if at least eight of nine sectors agree.
SPY made −2.25 bp a trade measured from the open (t −1.13) and −1.17 from
volume-weighted price (t −0.82). QQQ from the open made −1.07 (t −0.45). All
nine agreeing at 10:00 gave SPY +0.61 (t 0.07).
(breadth_crossasset_researcher/result.md)

Betting against SPY when at most four sectors agreed lost 6.11 bp (t −4.53).
Confirmation from high-yield bonds and Treasuries gave −1.48 (t −1.09).
Following HYG or IWM into the next half hour on SPY gave −1.09 and −1.92 (t
−2.05 and −6.65). **None holds.** Reversing a losing rule after seeing the
result is another test.

## 50: does the scanner work at a particular hour?

Split entries before 10:30, from 10:30 to before 14:00 and from 14:00 on. Hold
to the usual exit near the close. Replay reproduced all 251,591 five-minute
and 88,561 fifteen-minute entries of the 13 scored setups.
(scanner_filter_auditor/result.md)

| Net bp a trade | Early | Middle | Late |
|---|---:|---:|---:|
| All 13, 5 min | −1.44 (t −1.6) | −1.84 (t −5.6) | −1.86 (t −8.9) |
| Range break, 15 min | −2.80 (t −0.8) | −2.78 (t −2.2) | −2.97 (t −2.2) |

**No hour pays.** Before costs even the best group made only 0.56 bp. The
score's minimum edge rejected no bar that cleared the score threshold.

## 51: what did the scanner add to the plain break?

D1 was permission to explain an already reported gap, not to try another rule.
Rebuild the first break, allow more breaks, require a prior scored bar, then
skip choppy bars. Use the same near-close exit throughout.
(scanner_filter_auditor/result.md, TICKETS.md)

| Gross bp, 15 minutes | Development | Part A |
|---|---:|---:|
| First break | +1.30 (t 0.79) | +3.96 (t 0.98) |
| Every transition | +0.36 (t 0.37) | +4.91 (t 2.13) |
| Require a prior score | −0.44 (t −0.44) | +5.46 (t 2.02) |
| Also skip chop | −0.68 (t −0.68) | +8.28 (t 2.86) |

The old plain script is missing. Its +3.55 on part A becomes +3.96 with this
exit. All 1,045 scanner entries matched on part A. The development
reconstruction misses ten halt-day entries. The gap went from −1.98 to +4.32
bp. The latter's 95% interval is −4.3 to +14.8. Remove the five days
contributing most to it and it is −2.83. **The selection is different. A
lasting advantage is not established.**

## 52: gaps, pre-market trading and the last hour

On SPY and QQQ require an opening gap at least one recent standard deviation
wide. At 09:35 follow it to near the close or bet against it to 10:30. The
first made +4.61 bp (t 1.20), the second −6.20 (t −3.52). **The clear sign is
the wrong one for the rule written down.** (scanner_filter_auditor/result2.md)

Following the pre-market trend to those two exits made −0.50 and −1.83 bp (t
−0.27 and −1.99). Following the first candle on high pre-market volume made
+1.55 (t 0.28). Fading the last hour overnight made +1.91 (t 1.23), less than
simply going long over those windows.

## 53: Monday night

Monday stood out among five weekdays on development: +14.46 bp gross (t 3.85)
from 15:55 to 09:35. **Not blind.** Test Monday close to Tuesday open on older
daily bars, SPY from 1993 and QQQ from 1999 through 2015.
(scanner_filter_auditor/prereg3.md, scanner_filter_auditor/result2.md)

The 1,867 trades made +4.35 bp net (t 2.09). The difference against other
nights was +1.95 bp (t 0.90). Neither reached its stated bar, 2.5 and 2
respectively. **No separate Monday effect established.**

## 54: gaps on volume in mid and small stocks

Use dated IJH and IJR holdings. Require a gap of at least 5% and three times
the prior 20 days' median volume. Buy next open. Count each signal day equally
and subtract the same-window eligible basket.
(index_daily_swing_researcher/result3.md)

| Net excess, bp | Development, Newey-West t |
|---|---:|
| Gap up, five days | −43.1 (t −1.94) |
| Gap up, twenty days | −103.0 (t −3.40) |
| Gap down, five days | +54.7 (t 2.54) |
| Small stocks only, one-day losers | −9.9 (t −4.55) |
| Small stocks only, five-day losers | +2.6 (t 0.29) |
| New yearly high on double volume, twenty days | −74.8 (t −2.40) |

**The down gap came closest.** On 3,400 trades, the halves gave +61.0 and
+48.1 bp. Without the best 1% of signal days it was +12.7. The negative result
on twenty-day up gaps had t −0.89 on separate blocks.

## 55: does the down-gap bounce repeat?

A second calculation found +55.0 bp (t 2.55) on 3,399 trades. The median trade
lost 8.2 bp against the basket. Without the 15 largest winners the average by
signal day was +12.0 (t 0.78). (scanner_filter_auditor/ms3/ms3_result.md)

Apply the same rule to Russell 2000 holdings outside IJH, IJR and the S&P 500
that year. The 2,607 trades gave −26.4 bp (t −1.05). Together the two samples
gave +23.4 (t 1.24), or +2.4 without the 15 largest winners. **The calculation
repeats. The effect does not.** (index_daily_swing_researcher/result4.md)

## 56: buy after an officer or director buys

Take Form 4 purchases marked P for at least $100,000. Buy at the first open
after the filing date, not after the insider's trade. Compare with all
eligible stocks at equal weights. Measure both the average return per
filing-day group and the monthly return of the portfolio actually outstanding.
The smaller t counts. (breadth_crossasset_researcher/result2.md)

| S&P stocks, net excess bp | Per group | Per month |
|---|---:|---:|
| All 1,500, 20 sessions | +39.7 (t 1.79) | +55.9 (t 2.35) |
| All 1,500, 60 sessions | +113.0 (t 2.76) | +28.3 (t 1.87) |
| Three buyers in 30 days, any sum, 60 | +119.4 (t 1.42) | +42.3 (t 1.39) |
| IJH and IJR only, hold 60 | +132.2 (t 2.93) | +50.2 (t 2.67) |
| After a fall of 20%, hold 60 | +86.5 (t 0.50) | +52.5 (t 0.71) |

**All positive, none high enough.** A separate filing parser found +134.0 bp
(t 2.93) on 3,401 IJH and IJR trades and +49.9 bp a month (t 2.42). Its 2018
was negative, and per group 2017 and 2023 were negative in both calculations.
"Positive in all eight years" held for one monthly series only.
(scanner_filter_auditor/i4/i4_result.md)

## 57: the same purchases in other small stocks

Use the Russell names outside the three S&P funds, as in idea 55. The
60-session rule made +148.7 bp per group (t 1.91) and +64.6 a month (t 2.42).
The median trade lagged by 90.7 bp. A separate attempt to exclude routine buys
in IJH and IJR kept almost everything. The lower t was 2.71.
(breadth_crossasset_researcher/result3.md)

Pooling the sets gave 5,559 trades, +158.3 bp per group (t 3.12) and +57.7 bp
a month (t 3.13). The monthly halves were +56.3 and +59.2. **These are the
figures that prompted a look, not the corrected result.**

A check after the look found that the code sold at the last clean close before
seeing a bad bar. Of 28 priced cases, 26 were real moves. The auditor counted
29 further cases where the bars ended, overlapping one priced case. In the
independent calculation:

| Treatment | bp per group | bp per month |
|---|---:|---:|
| As written | +159.5 (t 3.14) | +55.0 (t 2.63) |
| Hold through real moves | +146.7 (t 2.78) | +52.5 (t 2.49) |
| Also correct the group benchmark | +132.9 (t 2.54) | +52.5 (t 2.49) |

The monthly benchmark still screened on the next bar. Only the portfolio side
was corrected there. **The development pass depended on hindsight.**
(scanner_filter_auditor/check_guard.md, TICKETS.md, 18:25 correction)

## 58: the one validation look, insider buying

V1 was an exception. The separate sample needed a lower t of 2 and had 1.91.
The pooled result appeared to meet 3 before the correction. Require both
measures to reach 2 on part A. Allow only entries whose full hold ends by
2025-05-30. (TICKETS.md, breadth_crossasset_researcher/val_V1_result.md)

| Part A, 16 months | Original | Independent check |
|---|---:|---:|
| Trades | 647 | 649 |
| Excess bp per group | +33.7 (t 0.32) | +25.6 (t 0.26) |
| Excess bp per month | +43.7 (t 0.91) | +42.5 (t 0.93) |
| Group mean without the 15 largest winners | −88.4 | −96.6 |

The calculations differ on repeated buys in one name, eligibility and two
benchmark-only days before the start. Here the guard ended two holds before
real jumps of +51% and +67% (GME and JANX). Per group the IJH and IJR part
made +138.4 bp (t 1.35) and the other Russell names lost 61.4 (t −0.79); per
month they made +67.3 (t 1.83) and +50.0 (t 0.39). These are breakdowns of the
same look. **Consistent but unproven. No second try.**
(scanner_filter_auditor/check_V1.md)

### Would the insider portfolio fit a small account?

Descriptive only, on development with the original guard. Allow for small
stocks, value and momentum with four ETF measures. The portfolio had a value
tilt. The return left over was +56.7 bp a month (t 3.69) for the portfolio
and +49.4 (t 3.87) for its excess over the basket. Both inherit the same
hindsight. (ml_meta_model_researcher/result3.md)

Filling 10, 20 or 40 slots as signals arrived gave no reliable excess.
Randomly taking a fraction instead, without a hard cap, held about 14, 27 or
50 names. Median monthly excess was +65, +57 and +57 bp. The share of losing
twelve-month windows against the basket was 36%, 30% and 23%. At $1 an order
on $10,000, entries and exits alone would take another 10, 18 or 33 bp a
month. **Thinning is not the same as a tradable account with a fixed limit.**

## 59: stocks in play on fifteen-minute bars

Repeat idea 26 on the 120 most liquid S&P stocks selected afresh each year
from the previous quarter, using January for the first year. There were 203
tickers. Take up to 20 with the highest opening volume relative to their prior
14 sessions, at least average. Follow the first candle after a close outside
its range, enter next open, stop at the far side and sell or cover 15 minutes
before the close. (stock_universe_builder/result.md)

| bp a trade | Trades | Gross | Net |
|---|---:|---:|---:|
| In play | 23,806 | −0.45 | −6.37 (t −5.24) |
| Outside that set | 132,510 | −0.37 | −6.22 (t −7.30) |
| In play, enter after the first candle | 36,999 | +1.30 | −4.63 (t −4.44) |
| In play, first candle rejects a 2% gap | 3,027 | −1.33 | −7.21 (t −1.41) |

**No gross advantage for the break.** Long trades lost 5.16 bp net, shorts
7.74. This is wider than nine stocks, still not the whole US market.

## 60: Schedule 13D stakes

Take initial Schedule 13D filings (excluding amendments and 13G) from SEC
EDGAR, verified to the subject company header, on the pooled mid and small
universe of idea 55 (4,440 of 4,592 tickers mapped, 96.7%). Because the
announcement jump is uncapturable once public, enter at the first open after
the filing date and hold 20 or 60 sessions against the equal-weight eligible
basket. The smaller of Newey-West and non-overlapping t counts.
(index_daily_swing_researcher/result5.md)

| Net excess, bp (lower t) | Registered guard | Hindsight-free |
|---|---:|---:|
| Pooled, 20 sessions (723 trades) | +29.1 (t 0.55) | +32.0 (t 0.58) |
| Pooled, 60 sessions (723 trades) | +13.7 (t −1.06) | +42.5 (t −1.11) |
| Small only, 60 sessions (580 trades) | +26.5 (t 0.30) | +59.7 (t 0.46) |

The registered guard touched 24 trades at 20 sessions (22 bar stops, 2 priced
real moves: 1 up, 1 down) and 90 at 60 sessions (82 bar stops, 8 priced real
moves: 4 up, 4 down; 0 data faults). Holding real buyout jumps through raised
the 60-session means, yet **none passes.** Across all three hindsight-free
cells the median trade lagged (−39.1, −180.9 and −184.7 bp), the second half
was negative (−62.1, −115.9 and −113.9 bp), and removing the 15 largest
winners turned excess deeply negative (−74.6, −200.8 and −232.1 bp).

## 61: earnings drift

After a strong earnings reaction, does a stock keep rising? Take S&P 500
members on each date and 15,795 reports dated from SEC 8-K filings (Item
2.02), with the time of day. The surprise is the report day's return less
the equal-weight basket, ranked against the prior 250 sessions. Buy at the
next open. Any data guard looks back only. Four cells.
(option_premium_researcher/result4.md,
stock_daily_anomaly_researcher/edgar/earnings_dates.csv)

| Net excess over the basket, bp | Events | Development |
|---|---:|---:|
| Strongest tenth, hold 20 sessions | 1,574 | −36.2 (t −1.41) |
| Strongest tenth, hold 5 sessions | 1,574 | −13.9 (t −1.04) |
| Weakest tenth, avoid for 20 sessions | 1,611 | +15.2 (t 0.51) |
| Strongest tenth with a confirming gap, 20 | 1,503 | −32.3 (t −1.22) |

**No drift.** The strongest reactions lagged the basket in both halves and in
six of eight years. The weakest tenth's small gain came from five days. In
large stocks the reaction is complete by the next open.

## Data traps found in round 4

- Alpaca's adjusted bars can join different companies or miss a spin-off. DD
  showed a false 57% fall. A rename can also break a valid series. Check
  identity and raw prices before using a gap.
  (stock_daily_anomaly_researcher/result.md)
- In March 2020 some daily SPY returns differed by 80 to 270 bp between feeds.
  Yahoo tracked the index better there. Yahoo's PUT series itself showed a
  false 35% rise on March 13. The premium study also disclosed one current
  quote in metadata and one absolute part-A move seen in a range check, not a
  validation test. (option_premium_researcher/result3.md,
  option_premium_researcher/result.md)
- A guard cannot exit at yesterday's close on today's news. The gap tests also
  used the prior-clean-close convention. Their figures are not a clean trading
  simulation either. (index_daily_swing_researcher/prereg3.md,
  scanner_filter_auditor/check_guard.md)
- Shuffling labels within a session keeps that day's mean return. A model
  trading more on good days can still score well on shuffled data. It is not a
  test against zero predictability. (ml_meta_model_researcher/result.md)
- A module needs a prior score to fire. That removes every 09:45 range break
  on fifteen-minute bars. A missing five-minute bar can drop the whole opening
  bucket and shift the range, as on March 9 and 12, 2020.
  (scanner_filter_auditor/result.md)

## What round 4 rules out

Neither a different hour nor the tested combinations of the scanner's votes
established a return after costs. The plain range break did no better on the
wider stock list. Daily effects on the index funds, option premium, trend
across markets and sector rotation earned no more than their market exposure.
Price rules on single stocks, activist stakes and earnings drift left nothing
after costs. The down-gap bounce failed on other stocks. Insider buying
was positive on part A, but missed the bar there and lost its development pass
on review. **None of these results warrants calling a strategy profitable.**

## A candidate that waits for a forward ledger

Insider buying (ideas 56 to 58) is the only rule with a positive
result in every sample. It did not clear the development bar once a
hindsight error was removed (t 2.5, not 3.1) and its look at part A
was positive but far from proof (t 0.9). It is not a result. The
proposal in `audits/round4-search-2027-01-01.md` is a record-only
ledger with a verdict rule written before the first entry.

## Hypotheses that wait for live entries

These were found on part A after the fact. Part A cannot test them again,
so they are followed in entries recorded from now on and decide nothing
until then.

| Hypothesis | Seen on part A | Against it | Needs |
|---|---|---|---|
| **Fair-value-gap setup with the trend label**, 5-minute bars, stop and target one ATR away | 1,736 entries, 55.1% wins, +0.098 R (t 3.0), about +0.10 R in each half | One of 42 cells looked at afterwards; part C gives +0.022 R (t 0.3) in 374 entries | About 800 live entries |

## Sources

- Breakout: Zarattini, Aziz, Barbon,
  https://concretumgroup.com/wp-content/uploads/2026/02/Beat-the-Market.pdf
- Day to last half hour: Baltussen, Da, Lammers, Martens,
  https://www.sciencedirect.com/science/article/abs/pii/S0304405X21001598
- First to last half hour: Gao, Han, Li, Zhou,
  https://www.sciencedirect.com/science/article/abs/pii/S0304405X18301351
- First bar on high volume: Zarattini, Barbon, Aziz,
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284
- Dealer gamma: Tradytics, daily history of modelled dealer exposure,
  https://tradytics.com/learn/what-is-gamma-exposure-gex
- Noise area: Zarattini, Aziz, Barbon,
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4824172
- Counting cells: Benjamini, Hochberg,
  https://doi.org/10.1111/j.2517-6161.1995.tb02031.x
- Overnight option prices: Muravyev, Ni,
  https://ideas.repec.org/a/eee/jfinec/v136y2020i1p219-238.html
- Insider purchases: Cohen, Malloy, Pomorski,
  https://www.nber.org/papers/w16454
- Insider purchases on 2008 to 2024 filings: Wu,
  https://aaltodoc.aalto.fi/server/api/core/bitstreams/e9b5fd54-1bf3-4d21-8a64-bb8a3f47cc7e/content
- Insider filings: SEC Insider Transactions Data Sets,
  https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets

## Limits

Option prices are past trades with an assumed spread, not quotes. Prices
are not adjusted for dividends. Ideas 5 to 25 and 27 to 39 use SPY and
QQQ only, so "the other ETF" is one ETF and not market breadth. Idea 26
uses nine stocks chosen with hindsight. Idea 27 rests on a vendor's
model whose method changed in March 2022. Round 4 (ideas 40 to 61) rests
on one bar vendor from 2016, assumed costs and dated fund holdings as
the stock lists; file names given there are relative to the research
folder `round4/`. The research scripts are not part of the live space
and are kept outside this repository.
