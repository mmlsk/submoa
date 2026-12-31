# Live space: pass/fail rule

**Status: approved by the owner on 2026-12-31,** before the first counted
session (Monday 2027-01-04, 09:30 New York time) and before any signal
was recorded.

Definition: `live_rule_v1_2027-01-04`, judging trades recorded under
`live_paper_v1_2026-12-31` (`docs/live-space.md`).

## Question

After spread and commission, does buying one same-day SPY or QQQ
contract on each on-time signal make money?

The measure is **USD per session for one contract**: buy at the ask,
sell at the bid, USD 0.65 per side, one position at a time. Commission
and prices are those already recorded with each paper trade.

## What counts

- **Start:** 2027-01-04. The session on 2026-12-31 is a trial run to
  prove the option quotes are live. Its trades never count, whatever
  they show.
- **Session:** counts if at least 80% of its 5-minute bars, from the one
  closing at 09:50 to the one closing 30 minutes before the close, were
  received for both SPY and QQQ within 5 minutes. A counted session
  without trades counts as zero.
- **Trade:** every paper position opened in a counted session. None is
  removed because of how it ended.
- **No exit price found:** the whole cost is counted as lost.
- **IWM** is recorded but not judged.

## Decisions

![Looks at 40, 80, 160 and 240 sessions, and how often the rule passes, stops or stays inconclusive](img/pass-fail-rule.svg)

Results are judged only after 40, 80, 160 and 240 counted sessions. With
no session lost, those end on 2027-03-02, 2027-04-28, 2027-08-23 and
2027-12-15. You can watch the running figures at any time; they decide
nothing.

Check in this order at each look:

| Result | When | What happens |
|---|---|---|
| **INVALID** | A position was opened on fewer than 80% of the on-time SPY and QQQ signals that had a free slot, because a live price was missing | No verdict. Fix the data and start again with a new version |
| **STOP** | The total is zero or negative | End the test. No real money |
| **PASS** | From 80 sessions on, both conditions below hold | Real money may be considered, one contract per trade |
| **CONTINUE** | None of the above | Wait for the next look |
| **INCONCLUSIVE** | Still no PASS after 240 sessions | Treat it as no demonstrated edge. No real money |

**PASS needs both:**

1. **Clear of luck:** the t-value of the session totals (average divided
   by its standard error) is at least 2.289.
2. **Survives a strict count:** the total stays above zero after all of
   these at once:
   - every trade is USD 2 worse, one cent per share on each side;
   - exits that used a quote over 60 seconds old are counted as zero;
   - trades from sessions that were not counted are added;
   - the two best sessions are removed.

2.289 is the
[Pocock value for three looks](https://online.stat.psu.edu/stat509/Lesson10)
at a two-sided 5% level. The look at 40 sessions can only stop the test,
so it does not add to the chance of a false PASS.

## What a PASS does not mean

It is not proof of future profit, and paper trades are not fills. Before
the first real order, the position size, daily-loss limit and exit
routine must be written down. The real-money stage needs its own rule.

The index ETF test ([PR #1](https://github.com/mmlsk/submoa/pull/1))
uses many of the same signals, so two passes are not two confirmations.
This rule decides on real money. A PASS here is on hold if that test
says STOP.

## Changes

- Any change to scoring, signal timing, contract choice, quote source,
  entries, exits or costs ends this count. The new version starts at
  zero on a later session. Display changes do not.
- After STOP or INCONCLUSIVE, an adjusted idea is a new test on new
  sessions. Nothing from this one is reused.
- Do not stop the space because of its results. If the option quotes are
  not live by 2027-01-04, the start moves to the first session after
  they are.

## What to expect

The unchanged scanner was replayed on Yahoo 5-minute bars for 60
sessions, 2026-10-06 to 2026-12-30, with this space's one-position rule:
188 trades, about 3 per session, in 47 of the 60 sessions.

Option prices were modelled, not observed. Volatility was set to a
multiple of VIX, with QQQ 1.3 times SPY. One SPY quote on 2026-12-30
implied about 1.7 times VIX.

| Volatility assumed | Average per trade, after costs |
|---|---|
| 1.4 x VIX | +USD 2.4 |
| 1.6 x VIX | -USD 0.2 |
| 1.8 x VIX | -USD 2.6 |

**None of these can be told apart from zero.** The replay gives no
evidence that these trades make money.

Session totals moved by about USD 126 (one standard deviation) around
their average. If live results swing as much, a PASS needs roughly:

| Look | Trades | Total, one contract | Average per trade |
|---|---|---|---|
| 80 sessions | 250 | +USD 2,580 | +USD 10 |
| 160 sessions | 500 | +USD 3,650 | +USD 7 |
| 240 sessions | 750 | +USD 4,470 | +USD 6 |

How often the rule gives each answer, from 20,000 simulated tests per
row that resample the replay's sessions:

| True average per trade | PASS | STOP | INCONCLUSIVE | Average length |
|---|---|---|---|---|
| -USD 5 | 0% | 99% | 1% | 57 sessions |
| 0 | 2% | 77% | 22% | 108 sessions |
| +USD 5 | 33% | 29% | 38% | 162 sessions |
| +USD 10 | 88% | 7% | 4% | 133 sessions |
| +USD 15 | 99% | 1% | 0% | 96 sessions |

The average contract in the replay cost about USD 190, so USD 10 is
about 5% of the price paid. Smaller real edges will often be missed. The
simulation assumes that sessions are independent and that the future
swings like the replay. It covers the USD 2 charge and the two best
sessions, but not missing or old prices.

## Where each figure comes from

| Needed | Stored in |
|---|---|
| Bars received, and when | `ledger.db`, `data_quality`: `run_at`, `last_bar_ts` |
| On-time signals and missing prices | `paper.db`, `signals`: `timing`, `decision` |
| Trade results | `paper.db`, `positions`: `pnl_usd`, `entry_ask`, `exit_bid`, `exit_age_s`, `status` |

Missing prices are SPY and QQQ signals marked `no_live_option` or
`no_price`. The share is opened / (opened + missing).

`submoa verdict` applies the rule (`live_rule.py`). It opens both files
read-only and shows no totals between looks.
