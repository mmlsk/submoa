# Module ledger and regime reading

**Status:** records only. Nothing here changes a signal, a paper trade or
the pass/fail rule. Definitions: `modules_v3_2027-01-01`,
`regime_v1_2027-01-01`, `context_v1_2027-01-01` and `events_v1_2027-01-01`.
Code: `module_ledger.py`, `regime.py`, `context.py`, `events.py`,
`live_modules.py`, `history_modules.py`.

    ./submoa modules                 # live sessions so far
    python3 history_modules.py A     # the same table on past sessions
    python3 history_modules.py A 15  # on 15-minute bars; also 1

The live page shows the same tables under **Each setup on its own**.

## Why

The score adds 13 components into one number, and on 331 past sessions
that number did not tell a good trade from a bad one
([review](audits/strategy-review-2026-12-31.md)). Adding hides which part
does what. This ledger takes the score apart: every component is followed
as its own small strategy, with its own entry, stop, target and results.
Beside each entry it stores what kind of day it was.

It is a measuring instrument. It cannot make the score better. It shows
which setups deserve to be built into a strategy and which do not, from
entries recorded at the time they happened.

## Module entries

The scanner runs a second time on the bars the scan pass already fetched,
with a threshold no bar can reach. So no signal fires, and the 15-minute
pause after a signal hides nothing.

A module fires on a scored bar when its component is at 80% of its
maximum or more for one side only, and was below that on the scored bar
before. The first scored bar of a session fires nothing. Bars the
scanner skips, in the opening range and in chop, are not scored, so
nothing fires on them.

| Module | Fires when |
|---|---|
| The 13 components of `scanner.COMPONENT_MAX` | The component switches on for calls only or puts only |
| `noise_area` | The regime label turns into `trend_up` (call) or `trend_down` (put) |
| `rvol_orb` | The first 5-minute bar trades at least its usual volume (mean of the last 14 sessions' first bars, 10 needed); side of the candle |
| `all_agree` | Every ETF closes on the same side of its own open and its own session VWAP, and did not on the bar before |
| `event_orb` | The first 5-minute bar after a scheduled release reaches the session: the 09:30 bar on CPI and jobs days, the 14:00 bar on Fed days; side of the candle |

The last three use what the score cannot see: volume against its own
habit, the other ETFs, and the calendar. `rvol_orb` follows
[Zarattini, Barbon and Aziz](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4729284),
who apply it to single stocks; here it is on index ETFs.

## Three bar lengths

The 13 scanner modules run on 1-minute, 5-minute and 15-minute bars, each
with its own entries, stops and results. The score itself stays on
5-minute bars.

| Bars | Where they come from | Opening range | An hour is |
|---|---|---|---|
| 1 min | One more Yahoo request for each ETF and scan | 15 bars | 60 bars |
| 5 min | The bars the scan already fetched | 3 bars | 12 bars |
| 15 min | Built from three 5-minute bars, complete ones only, counted from 09:30 | 1 bar | 4 bars |

The opening range is 15 minutes whatever the bars. `noise_area` and the
three context modules are read from 5-minute bars and appear in that
table only. An entry on 1-minute or 15-minute bars gets the regime and
context of the last 5-minute bar that had closed by then.

**What a tick of cost weighs.** The stop is one ATR, and the ATR shrinks
with the bar:

| Bars | Median ATR | 1 bp each way round costs |
|---|---|---|
| 1 min | 4.7 bp | 0.21 R |
| 5 min | 12.0 bp | 0.083 R |
| 15 min | 22.4 bp | 0.045 R |

A setup on 1-minute bars must win five times as much, in R, as the same
setup on 15-minute bars to pay the same cost.

## What is stored beside an entry

| Field | Meaning |
|---|---|
| Regime | The reading below, as before |
| `agree` of `of` | How many of the other ETFs were on the entry's side (their own open and VWAP), of how many seen |
| `events` | Scheduled releases that day: `cpi`, `jobs`, `fomc`, and `opex` on the third Friday |
| `out` | The ones already published at the entry |

Dates are the published ones, 2024 to 2027: the
[Federal Reserve's calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)
and the Bureau of Labor Statistics schedules for
[CPI](https://www.bls.gov/schedule/news_release/cpi.htm) and
[the jobs report](https://www.bls.gov/schedule/news_release/empsit.htm).
Outside those years the field is unknown and says where the calendar
ends, never "no event". The list in `events.py` has to be extended once a
year, when the next schedules are published.

Only SPY and QQQ have past bars here, so "the other ETFs" is one ETF in
past sessions and two live. It is a weak stand-in for market breadth,
which needs the sector ETFs.

## Result of an entry

| Rule | Value |
|---|---|
| Entry | Open of the next bar of the same length. No such bar, or a missing one: `no_entry` |
| Stop and target | One ATR from the entry, ATR as the scanner had it on the firing bar |
| Both touched in one bar | Counts as the stop |
| Gap through the stop | Filled at that bar's open, so a loss can exceed 1 R |
| End | The bar that closes 10 minutes before the session does, early closes included |

Four results are stored for each entry, because the review found that
the exit decides more than the entry:

| Column | Meaning |
|---|---|
| `r` | Stop or target, whichever came first, in ATR; at the end if neither |
| `bp_60` | Move in the entry's direction after one hour of bars, in bp; to the end if the session ends sooner |
| `bp_close` | The same to the end of the session |
| `bp_run` | Small stop, no target: a stop half an ATR against the entry (a bar that opens beyond it fills at its open), otherwise held to the end of the session, in bp |

All four are before costs; the table above says what a bp weighs.
`worst_bp` is stored beside them: the largest move against the entry
before the end, whatever the stop did. Entries closed before release
2.5.0 have neither figure, and none is worked out for them afterwards.

**How to read the small stop.** It loses often and small and wins seldom
and large: on past sessions 14% of 5-minute entries and 24% of
15-minute entries end in profit. Its win rate says nothing; only its
average does, and a stop cannot create an average. On a price with no
drift, a plan that risks 1 to make 3 wins one time in four and earns
nothing. The figure to beat is therefore `bp_close` of the same entries.
On 2016 to 2023 and on part A no module's small-stop average passed the
bars set beforehand ([idea 25](strategy-search.md)).

## Regime reading

For every bar, from completed bars up to that bar only:

| Field | Meaning |
|---|---|
| `label` | `trend_up`, `trend_down`, `range` or `unknown` |
| `noise` | Today's move from the open, divided by the usual move by this minute (mean of the last 14 sessions) |
| `straight` | Net move divided by distance travelled since the open, 0 to 1 |
| `volume` | Volume so far divided by its median by this minute, last 20 sessions |
| `opening_range` | First 30 minutes' range divided by its 14-session mean |
| `gap` | Overnight gap divided by its 14-session mean |

The label is the noise area of
[Zarattini, Aziz and Barbon](https://papers.ssrn.com/sol3/papers.cfm?abstract_id=4824172):
`trend_up` when the bar closes above `max(open, previous close) × (1 +
usual move)`, `trend_down` below `min(open, previous close) × (1 − usual
move)`, otherwise `range`. With fewer than 10 earlier sessions that have
this bar the label is `unknown` and the reason is stored. If the reading
fails altogether, every setup is still recorded, as `unknown`.

The label is **unproven**; see below. The four measurements are stored so
that other definitions can be judged later from what was recorded at the
time, instead of being recomputed with hindsight.

## What the live space does

After the scan of all three ETFs, and after the signal ledger is closed,
`live_space.py` hands the fetched bars to `live_modules.run`. It writes
to `live_data/modules.db`, a database of its own, and then
`live_data/modules.json` for the page. A fault in it, in one ETF or one
bar length, is printed to the log and costs nothing else: the signal,
the paper trade and the chart are already done.

- **1-minute bars are seen once in five minutes.** The scan runs every
  five minutes, so only the newest 1-minute bar is recorded in time. The
  four before it are late. Live 1-minute figures therefore grow from one
  bar in five; past sessions use all of them.
- **If Yahoo refuses the 1-minute bars,** that ledger waits an hour. The
  scan is not slowed or paused.
- **1-minute bars are off unless asked for.** From release 2.5.0 they
  are fetched only with `MINUTE_BARS=on` in `live_data/settings.env`.
  On past sessions they added noise and nothing else, and live they see
  one bar in five.

- **Late entries.** An entry is marked late when a newer bar of its
  length already existed, or when its bar had closed more than five
  minutes before. It
  was not seen when it happened, so it is kept and left out of the
  figures. After a restart the earlier entries of that session are late.
- **Closed rows are final.** Only open rows are updated. An entry whose
  bars are no longer in the fetched month stays open and is never guessed.
- **Earlier entries.** The first version's table is kept as `fires_v1`
  and its rows are carried over as 5-minute entries.
- **Backup.** `modules.db` is copied with the other two databases when it
  exists. If it cannot be copied the manifest says so under `left_out`,
  and the copy of the ledger and the paper trades still counts.

## Reading the table

`submoa modules` prints, for each bar length, one row per module: entries,
wins, a cautious win rate, and the four results with a t-value in
brackets.

- **t counts a session as one piece of news.** Entries of one day, in
  either ETF, rise and fall together. Treated as separate they would
  overstate every t several times over.
- **Cautious win rate.** The win rate with 50 coin-flip trades mixed in.
  Twelve wins in fifteen reads 80%; cautiously it reads 57%.
- **The star.** The 5-minute table has 17 modules times 4 results, 68
  cells, and about three of any 68 pass t = 2 by luck. A star marks the
  cells that survive
  [Benjamini and Hochberg's](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x)
  rule at a false-discovery rate of 10%, counted within one table.
- **How many entries are enough.** An edge of 0.10 R needs about 800
  entries to show; 0.05 R about 3,200. The table is a running figure and
  never a verdict.

The second table pools the score's 13 modules and splits them by what was
known at the entry: with or against the trend label, other ETFs agreeing
or not, release day or ordinary day, volume above or below its usual.

**Under watch** lists the cells from past sessions that are being
followed in live entries, with where each stands and how many entries it
needs. They are listed in `module_ledger.WATCH` and explained in
[the ideas log](strategy-search.md). The opening-range break on
15-minute bars was on the list in 2.3.0 and left it when it failed on
2016 to 2023.

## Past sessions

`history_modules.py` runs the same code on the kept downloads of the
[history test](history-test.md). Each session is scanned with the month
before it and nothing after it. It refuses part B, which stays sealed;
as in the history test, the weeks before part C only warm the
indicators up and no session of them is scanned.

### Part A, 5-minute bars: 2024-02-05 to 2025-05-30, 331 sessions

42,397 entries of the first 14 modules, exactly as in the first version,
and 3,671 of the three context modules.

| Module | Entries | Wins | 1-ATR exits, R (t) | After 60 min, bp (t) | To the close, bp (t) |
|---|---|---|---|---|---|
| structure | 2,047 | 48.8% | −0.023 (−1.0) | −2.01 (−2.2) | −2.09 (−1.8) |
| bos_mss | 3,479 | 46.6% | −0.067 (−3.0) ★ | 0.20 (0.2) | 0.42 (0.3) |
| ema_cross | 1,696 | 48.0% | −0.039 (−1.4) | 0.30 (0.4) | −0.55 (−0.4) |
| vwap | 4,714 | 49.7% | −0.007 (−0.4) | 0.44 (0.6) | 0.39 (0.3) |
| orb | 2,117 | 49.7% | −0.006 (−0.2) | 4.19 (2.9) ★ | 5.07 (2.1) |
| momentum_flip | 3,588 | 48.6% | −0.029 (−1.3) | −0.10 (−0.1) | −0.90 (−0.9) |
| liquidity_sweep | 3,594 | 51.0% | 0.021 (1.0) | 1.30 (1.7) | 0.26 (0.2) |
| fvg | 7,423 | 50.7% | 0.012 (0.9) | 0.10 (0.2) | 0.29 (0.2) |
| supply_demand | 3,670 | 51.3% | 0.026 (1.4) | 0.93 (1.4) | 2.31 (2.1) |
| volume_profile | 5,390 | 49.2% | −0.014 (−1.1) | 0.04 (0.1) | −0.19 (−0.5) |
| pdh_pdl | 1,071 | 48.3% | −0.032 (−1.0) | 0.51 (0.4) | −0.39 (−0.1) |
| open_price | 1,526 | 47.2% | −0.057 (−1.8) | −0.12 (−0.1) | −4.30 (−1.5) |
| htf_mtf_bias | 1,086 | 48.5% | −0.034 (−1.0) | −0.91 (−0.7) | −1.89 (−0.9) |
| noise_area | 996 | 51.5% | 0.031 (0.8) | 1.04 (0.4) | 4.75 (0.8) |
| rvol_orb | 265 | 50.2% | 0.004 (0.1) | 4.37 (1.0) | 4.56 (0.4) |
| all_agree | 3,324 | 48.5% | −0.029 (−1.1) | 2.08 (2.4) | 5.09 (1.6) |
| event_orb | 82 | 42.7% | −0.146 (−1.1) | 11.17 (1.2) | 0.95 (0.1) |

What it says:

- **No module wins with a tight stop.** Every win rate is between 46.6%
  and 51.5%. None clears the cost of 0.09 R.
- **Two stars, neither a strategy.** The break-of-structure module loses
  with 1-ATR exits in both halves (−0.080 R, then −0.053 R): it enters
  after the move. The opening-range break gains 4.19 bp in an hour, but
  0.98 bp (t 0.8) in the first half and 7.84 bp (t 2.9) in the second.
  A result that lives in one half is a lead.
- **The trend label adds nothing on its own.** Its entries, 996 of them,
  gain 4.75 bp to the close with t 0.8.
- **None of the three context modules is a strategy.** The first bar on
  high volume gains 4.56 bp to the close with t 0.4. All ETFs agreeing
  gains 5.09 bp (t 1.6), −3.03 bp in the first half and +14.45 bp in the
  second. Release days give 82 entries, far too few.

Part C (2026-10-07 to 2026-12-30, 59 sessions) looks better in most rows
and proves nothing: those months were already used to choose the live
rules. `python3 history_modules.py C` prints it.

### Part A, 1-minute bars: 193,139 entries

| Module | Entries | Wins | 1-ATR exits, R (t) | After 60 min, bp (t) | To the close, bp (t) |
|---|---|---|---|---|---|
| structure | 10,526 | 51.0% | 0.020 (1.9) | 0.74 (2.3) | 0.88 (1.5) |
| bos_mss | 19,705 | 50.0% | 0.000 (0.0) | 0.59 (1.2) | 0.15 (0.2) |
| ema_cross | 10,116 | 51.3% | 0.027 (2.4) | 0.41 (1.7) | 0.29 (1.2) |
| vwap | 12,369 | 49.7% | −0.006 (−0.5) | −0.25 (−0.5) | −0.39 (−0.4) |
| orb | 4,904 | 51.4% | 0.028 (1.6) | 3.43 (2.5) | 4.79 (1.8) |
| momentum_flip | 21,828 | 50.3% | 0.005 (0.7) | 0.22 (0.8) | 0.44 (1.4) |
| liquidity_sweep | 20,511 | 50.0% | −0.000 (−0.1) | 0.03 (0.1) | 0.00 (0.0) |
| fvg | 46,128 | 50.0% | 0.000 (0.1) | −0.04 (−0.1) | 0.41 (0.6) |
| supply_demand | 25,542 | 49.1% | −0.018 (−2.5) | 0.13 (0.5) | 1.07 (1.7) |
| volume_profile | 14,593 | 50.8% | 0.016 (2.1) | 0.17 (1.5) | 0.09 (0.6) |
| pdh_pdl | 2,387 | 49.8% | −0.002 (−0.1) | 0.07 (0.1) | −0.03 (−0.0) |
| open_price | 3,403 | 47.8% | −0.044 (−2.2) | −0.62 (−0.6) | −3.65 (−1.4) |
| htf_mtf_bias | 1,127 | 48.4% | −0.031 (−1.0) | −0.74 (−0.6) | −1.73 (−0.8) |

All 13 together: +0.001 R (t 0.5). The best row is +0.028 R against a
cost of 0.21 R for a single bp. No star. Faster bars give more entries
and no more edge.

### Part A, 15-minute bars: 14,546 entries

| Module | Entries | Wins | 1-ATR exits, R (t) | After 60 min, bp (t) | To the close, bp (t) |
|---|---|---|---|---|---|
| structure | 674 | 44.0% | −0.096 (−2.6) | −1.98 (−1.4) | −8.47 (−2.1) |
| bos_mss | 860 | 49.1% | −0.030 (−0.7) | 1.19 (0.6) | 2.09 (0.8) |
| ema_cross | 459 | 49.1% | −0.036 (−0.8) | −0.14 (−0.0) | 0.06 (0.0) |
| vwap | 1,946 | 47.9% | −0.038 (−1.3) | −0.60 (−0.5) | −1.78 (−0.6) |
| orb | 1,045 | 51.8% | 0.028 (0.7) | 4.17 (2.3) | 8.28 (2.9) |
| momentum_flip | 921 | 48.8% | −0.043 (−1.1) | −1.02 (−0.5) | −2.58 (−0.9) |
| liquidity_sweep | 813 | 50.8% | 0.017 (0.4) | −0.63 (−0.3) | −0.56 (−0.2) |
| fvg | 2,144 | 50.2% | 0.001 (0.0) | 0.75 (0.7) | 1.05 (0.6) |
| supply_demand | 992 | 53.3% | 0.073 (2.2) | 0.47 (0.3) | 2.81 (1.1) |
| volume_profile | 2,381 | 49.2% | −0.026 (−1.5) | −0.36 (−0.6) | −0.14 (−0.1) |
| pdh_pdl | 581 | 42.8% | −0.117 (−2.3) | 0.02 (0.0) | 0.86 (0.2) |
| open_price | 825 | 46.2% | −0.075 (−1.8) | 0.29 (0.2) | −6.53 (−1.2) |
| htf_mtf_bias | 905 | 47.7% | −0.039 (−1.1) | −0.58 (−0.4) | −2.02 (−0.8) |

All 13 together: −0.023 R (t −1.7). No star within the table. One row
was asked about before the table was made, and it is the one that
stands out: the opening-range break held to the close. It did not hold
on 2016 to 2023; see [the ideas log](strategy-search.md).

### What was known at the entry, 5-minute bars

The score's 13 modules together, part A:

| Known at the entry | Entries | Wins | 1-ATR exits, R (t) | To the close, bp (t) |
|---|---|---|---|---|
| Other ETF agrees | 21,875 | 49.9% | −0.004 (−0.2) | 2.73 (1.1) |
| Other ETF differs | 19,526 | 48.9% | −0.020 (−1.8) | −2.69 (−1.3) |
| Release day | 5,058 | 47.7% | −0.048 (−1.7) | −0.94 (−0.5) |
| Ordinary day | 36,343 | 49.7% | −0.006 (−0.8) | 0.33 (0.6) |
| Volume above usual | 18,621 | 50.0% | −0.000 (−0.0) | 0.59 (0.6) |
| Volume below usual | 22,780 | 49.0% | −0.021 (−2.1) | −0.17 (−0.3) |

Every difference points the way one would guess, and none is large
enough to act on: agree minus differ +0.017 R (t 0.7), release minus
ordinary −0.041 R (t −1.5), busy minus quiet +0.021 R (t 1.4). The bar
was t 2.8 with the same sign in both halves.

### Setups with and against the trend label

All 13 scanner modules together, part A:

| Regime at the entry | Entries | Wins | 1-ATR exits, R (t) | To the close, bp (t) |
|---|---|---|---|---|
| With the trend | 6,224 | 51.7% | 0.032 (1.3) | 4.88 (0.8) |
| Against the trend | 3,246 | 48.6% | −0.024 (−0.8) | −0.51 (−0.1) |
| Range | 31,931 | 49.1% | −0.019 (−2.2) | −0.68 (−1.1) |

With the trend minus the rest: +0.051 R, t 1.9; +0.041 R in the first
half and +0.059 R in the second. The sign holds, the size does not reach
the bar set below, and 0.03 R is a third of the cost. The largest single
cell is the fair-value-gap module with the trend: 1,736 entries, 55.1%
wins, +0.098 R (t 3.0), about +0.10 R in each half. It is one of 42
cells looked at after the fact, and part C gives it +0.022 R. It is the
cell to watch in live entries, and nothing more yet.

## Which definition of a trend day

The question was fixed before any result: at a half-hour mark, is there a
label, known at that moment, under which following the day's move pays
and outside which it does not? 6,936 decision points in the 317
sessions of part A that had a reading, every half hour from 10:00 to
15:00, SPY and QQQ. (Until release 2.5.0 this page said 8,214, which is
the count with part C added; every figure in the table was always part A
alone.) The result is the move in the day's
direction from the next bar to 10 minutes before the close.

**Acceptance rule, also fixed before:** the difference between yes and no
must have the same sign in both halves of part A and a t of at least 2.7
(5% over seven tries).

| Definition | Yes | Yes minus no, bp | t | First half | Second half | Adopted |
|---|---|---|---|---|---|---|
| Outside the noise area | 28% | −1.71 | −0.4 | −4.22 | 0.13 | No |
| Straighter than the 60-session median | 51% | −1.81 | −0.7 | −0.24 | −3.32 | No |
| Volume above its 20-session median | 49% | 4.46 | 0.8 | −3.93 | 10.83 | No |
| First half hour wider than usual | 44% | 1.79 | 0.3 | −8.07 | 10.40 | No |
| Gap larger than usual | 40% | 3.83 | 0.7 | 1.67 | 5.16 | No |
| VIX above its one-year median | 71% | 4.74 | 1.1 | −0.95 | 3.31 | No |
| High-volatility state of a two-state hidden Markov model on VIX, fitted on 2010 to 2023 | 35% | 11.52 | 1.6 | −8.42 | 14.80 | No |

None passed. Four of seven change sign between the halves, including the
largest. Following the day's move at all points made 3.96 bp (t 1.4).

So the label that ships is the published one, marked unproven, and the
plain measurements are stored beside it. A regime switch that decides
anything needs its own pre-registered test first.

## Counted honestly

This work looked at 7 regime definitions, 129 module cells on part A
over three bar lengths, four splits by what was known at the entry, and
ten questions written down beforehand, of which one passed. The review
before it looked at about 24 more. All of it is listed in
[the ideas log](strategy-search.md). Anything taken from these tables
into a strategy
has to be tested on sessions none of them saw: live entries from here on,
or part B, once, for one candidate.

## Limits

- SPY and QQQ only in the past sessions; the live ledger also has IWM.
- Past 1-minute sessions see the session and the four before it, which
  is what Yahoo gives live. Indicators that need a longer memory start
  each window cold.
- Entries are the next bar's open and exits are bar prices. No spread, no
  option. A module that looks good here still has to survive both.
- Modules overlap. Several often fire on the same bar, so rows of the
  table are not independent bets and their results cannot be added.
- Past bars are Alpaca's; live bars are Yahoo's. The two sources differ
  slightly, and so will a few entries.
