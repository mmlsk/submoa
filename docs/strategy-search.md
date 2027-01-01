# Strategy search: every idea tried

`docs/history-test.md` ended AGAINST and allows one changed strategy to be
tested on part B. This page lists every idea tried on part A (2024-02-05 to
2025-05-30, 331 sessions, SPY and QQQ), also the failed ones. The more ideas
are tried, the likelier one of them looks good by luck, so the count matters.

**Ideas tried: 24. Ideas good enough for part B: 0. Part B is still
sealed.** One idea, the opening-range break held to the close, passed
its bar on part A at ETF level, missed it narrowly when priced with
options, and then **failed on 2016 to 2023**, years no idea had been
chosen on. It has left the watch list.

Ideas 1 to 11, 13 to 22 and 23 had their rule and their bar written down
before the result was seen, and none was adjusted afterwards. Ideas 12
and 24 are tables that were read without a rule; what they suggested is
listed as hypotheses, not as results.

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
- Noise area: Zarattini, Aziz, Barbon,
  https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4824172
- Counting cells: Benjamini, Hochberg,
  https://doi.org/10.1111/j.2517-6161.1995.tb02031.x
- Overnight option prices: Muravyev, Ni,
  https://ideas.repec.org/a/eee/jfinec/v136y2020i1p219-238.html

## Limits

Option prices are past trades with an assumed spread, not quotes. Prices are
not adjusted for dividends. Ideas 5 to 24 use SPY and QQQ only, so "the
other ETF" is one ETF and not market breadth. The research scripts are
not part of the live space and are kept outside this repository.
