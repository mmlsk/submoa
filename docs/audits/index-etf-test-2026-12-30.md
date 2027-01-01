# Index ETF test: rules fixed on 2026-12-30

**Decision:** judge SPY, QQQ and IWM signals separately from the other
nine symbols, on new data only, from Monday 2027-01-04. Signal
generation, the 9.0 threshold, the shadows and the ledger do not
change, and all 12 symbols keep recording. `index_test.py` reads the
ledger and reports; the scan pass does not import it.

Definition: `index_etf_v1_2027-01-04`. Changing any rule below needs a
new version string and a new start date.

## Questions, in order

1. **Move:** does the ETF price move pay after a fixed cost of 1 basis
   point (0.01% of price) per round trip?
2. **Option:** does buying the suggested same-day contract pay after
   spread and USD 0.65 commission per contract and side?

The option question is judged only after the move question passes.
A move PASS says nothing about options.

The 1 bp cost is an estimate for a micro index future. Micro E-mini
S&P 500 commission is USD 0.25 per side
([IBKR futures commissions](https://www.interactivebrokers.com/en/pricing/commissions-futures.php)),
plus USD 0.35 exchange and USD 0.01 regulatory fees
([IBKR CME fees](https://investors.interactivebrokers.com/en/accounts/fees/CME.php)).
With one tick of spread that is about 0.7 bp. The Russell 2000 micro
contract is smaller, so IWM may cost more than 1 bp. A PASS must
therefore also survive 2 bp.

## What counts as a trade

- Forward signal, score at least 9.0, SPY, QQQ or IWM.
- In the ledger and quoted within 5 minutes of the signal bar's close.
- Entry at the ETF price in that snapshot, not at the bar close.
- Skipped if that price is already through the stop or first target.
- One position at a time across the three ETFs. On the same bar, SPY
  goes before QQQ, and QQQ before IWM.
- Exit from the ledger's own outcome (first target, stop, session end).
- 1R is the planned distance from entry to stop. Option results are
  divided by that distance times the option's delta.

A trade with no usable option quote still counts for the move question.

## Sessions and decisions

A session counts when at least 80% of its 5-minute scan slots, from
09:50 to 30 minutes before the close, fetched all three ETFs. Results
are judged only on the first 80, 160 and 240 counted sessions. With
full coverage those end on 2027-04-28, 2027-08-23 and 2027-12-15.

| Result at a look | Meaning |
|---|---|
| PASS | t of daily totals is at least 2.289, and the total stays positive without the best two days and at double cost (double spread for options) |
| STOP | Move total is zero or negative. Drop the idea; do not adjust and retry on this data |
| CONTINUE | Positive but not clear. Wait for the next look |
| INCONCLUSIVE | Still not clear after 240 sessions. Treat as no demonstrated edge |
| INVALID | Fewer than 80% of the needed prices exist. Fix the data feed; no verdict |
| NOT_SHOWN | Move passed, option did not |

2.289 is the Pocock boundary for three equally spaced looks at a
two-sided 5% level. Running the report more often cannot change a
verdict, because only those three samples are judged.

    python3 index_test.py                  # status and verdicts
    python3 index_test.py --show-running   # interim figures, no verdict

The [live rule](../live-space-rule.md) alone decides whether to consider
real money, but an index-test STOP puts a live PASS on hold; because
`live_rule.py` does not read this test, the operator must run
`python3 index_test.py` and check manually for STOP before acting on a live PASS.

## Why these three, and why it is not proof

The frozen scanner was replayed on Yahoo 5-minute bars for 59 sessions,
2026-10-06 to 2026-12-29. The three ETFs were chosen **after** seeing
this result, and the replay overlaps the ledger's own period. It is a
reason to test, not evidence of an edge.

One position at a time, average per trade:

| | Entry about 1 min after the bar (237 trades) | Entry 5 min after (201 trades) |
|---|---|---|
| ETF move, no costs | +0.158R | +0.125R |
| ETF move, 1 bp cost | +0.078R | +0.046R |
| Same-day at-the-money option, after costs | +0.035R | -0.013R |

None of the after-cost results can be told apart from zero. With the
5-minute entry, the option's daily average was +0.07R in October,
+0.26R in November and -0.46R in December.

## How often this test gives an answer

Simulated by resampling the 59 replay days, 4,000 runs per row:

| True edge after costs | Entry | Move PASS by 240 sessions | Move STOP |
|---|---|---|---|
| None | 1 min | 2% | 68% |
| Half the replay's | 1 min | 16% | 31% |
| Same as the replay's | 1 min | 55% | 8% |
| Same as the replay's | 5 min | 22% | 22% |

If the replay's edge is fully real, the option question passes in
about 15% of runs with 1-minute entry and 1% with 5-minute entry. The
test is built to avoid a false PASS, and an edge this small can stay
unproven for a year. These figures assume days are independent and
that the future resembles the replay.

## Problem found in existing premium R

On 2026-12-30 at 15:16 ET, Yahoo's `impliedVolatility` for same-day
at-the-money SPY, QQQ and IWM options was about 5%, while the quoted
prices implied about 27-37%. The SPY call's mid was 0.705; at Yahoo's
IV the model gives 0.063. Chain quotes also trailed the ETF price by
about 15 minutes.

`premium_r` uses that field, so its same-day ETF results are probably
unreliable. This was seen on one afternoon; mornings were not checked.
Nothing is changed here, because `premium_r` is a versioned
definition. This test solves IV from the quoted mid instead, at the
ETF price implied by put-call parity 15 minutes before the fetch.

Note added 2027-01-01 at merge: The legacy headline `premium_r` is unchanged.
From 2027-01-04, release 2.6.0 records `premium_r_solved_iv` (definition
`solved_iv_v1_2027-01-04`) beside it as a parallel annotation, never pooled
with it. This test's option model is separate from both.

## Limits

- Option results are model estimates: constant IV from entry to exit,
  and a spread taken from a delayed quote. They are not fills.
- An exit is known to a 5-minute bar, so its time is taken as the bar's
  end. A level touched between the signal bar's close and the entry
  still decides the trade if price had come back by the entry.
- The ledger's 1R outcome is measured on ETF prices; futures and CFDs
  can differ slightly.
- The 15-minute quote delay was measured once and is assumed constant.
- The replay scripts and data are not in this repository. Yahoo serves
  only about 60 days of 5-minute bars, so the replay cannot be repeated
  exactly later.
