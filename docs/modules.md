# Module ledger and regime reading

**Status:** records only. Nothing here changes a signal, a paper trade or
the pass/fail rule. Definitions: `modules_v1_2027-01-01` and
`regime_v1_2027-01-01`. Code: `module_ledger.py`, `regime.py`,
`history_modules.py`.

    ./submoa modules              # live sessions so far
    python3 history_modules.py A  # the same table on past sessions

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

## Result of an entry

| Rule | Value |
|---|---|
| Entry | Open of the next 5-minute bar. No such bar, or a missing one: `no_entry` |
| Stop and target | One ATR from the entry, ATR as the scanner had it on the firing bar |
| Both touched in one bar | Counts as the stop |
| Gap through the stop | Filled at that bar's open, so a loss can exceed 1 R |
| End | The bar that closes 10 minutes before the session does, early closes included |

Three results are stored for each entry, because the review found that
the exit decides more than the entry:

| Column | Meaning |
|---|---|
| `r` | Stop or target, whichever came first, in ATR; at the end if neither |
| `bp_60` | Move in the entry's direction after 12 bars, in bp; to the end if the session ends sooner |
| `bp_close` | The same to the end of the session |

All three are before costs. One bp each way round is about 0.09 R.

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

After each symbol's scan, `live_space.py` passes the same bars to
`module_ledger.run_pass`. It writes to `live_data/modules.db`, a database
of its own. A fault in it is printed to the log and costs nothing else:
the signal, the paper trade and the chart are already done.

- **Late entries.** An entry is marked late when a newer bar already
  existed, or when its bar had closed more than five minutes before. It
  was not seen when it happened, so it is kept and left out of the
  figures. After a restart the earlier entries of that session are late.
- **Closed rows are final.** Only open rows are updated. An entry whose
  bars are no longer in the fetched month stays open and is never guessed.
- **Backup.** `modules.db` is copied with the other two databases when it
  exists. If it cannot be copied the manifest says so under `left_out`,
  and the copy of the ledger and the paper trades still counts.

## Reading the table

`submoa modules` prints one row per module: entries, wins, a cautious win
rate, and the three results with a t-value in brackets.

- **t counts a session as one piece of news.** Entries of one day, in
  either ETF, rise and fall together. Treated as separate they would
  overstate every t several times over.
- **Cautious win rate.** The win rate with 50 coin-flip trades mixed in.
  Twelve wins in fifteen reads 80%; cautiously it reads 57%.
- **The star.** 14 modules times 3 results is 42 cells, and about two of
  any 42 pass t = 2 by luck. A star marks the cells that survive
  [Benjamini and Hochberg's](https://doi.org/10.1111/j.2517-6161.1995.tb02031.x)
  rule at a false-discovery rate of 10%.
- **How many entries are enough.** An edge of 0.10 R needs about 800
  entries to show; 0.05 R about 3,200. The table is a running figure and
  never a verdict.

The second table splits each module by the regime at the entry, seen from
the entry's side: with the trend, against it, range or unknown.

## Past sessions

`history_modules.py` runs the same code on the kept downloads of the
[history test](history-test.md). Each session is scanned with the month
before it and nothing after it. It refuses part B, which stays sealed;
as in the history test, the weeks before part C only warm the
indicators up and no session of them is scanned.

### Part A: 2024-02-05 to 2025-05-30, 331 sessions, 42,397 entries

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

Part C (2026-10-07 to 2026-12-30, 59 sessions, 7,120 entries) looks
better in most rows and proves nothing: those months were already used
to choose the live rules. `python3 history_modules.py C` prints it.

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
and outside which it does not? 8,214 decision points, every half hour
from 10:00 to 15:00, SPY and QQQ. The result is the move in the day's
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

This work looked at 7 regime definitions, 42 module cells on part A, the
with-or-against-trend split, and one cell inside it. The review before it
looked at about 24 more. Anything taken from these tables into a strategy
has to be tested on sessions none of them saw: live entries from here on,
or part B, once, for one candidate.

## Limits

- SPY and QQQ only in the past sessions; the live ledger also has IWM.
- Entries are the next bar's open and exits are bar prices. No spread, no
  option. A module that looks good here still has to survive both.
- Modules overlap. Several often fire on the same bar, so rows of the
  table are not independent bets and their results cannot be added.
- Past bars are Alpaca's; live bars are Yahoo's. The two sources differ
  slightly, and so will a few entries.
