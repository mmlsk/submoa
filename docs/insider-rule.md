# Insider ledger: pass/fail rule

**Status:** written on 2027-01-01, before any forward entry exists. The
owner approved the forward paper ledger on 2027-01-01 and approves this
rule by merging it. The first filing date that can count is Monday
2027-01-04; the first counted month is April 2027.

Definition: `insider_rule_v1_2027-01-04`, judging trades recorded under
`insider_v1_2027-01-04` (`docs/insider.md`).

## Question

After costs, does buying a mid or small cap at the next open after an
officer or director reports an open-market purchase of at least USD
100,000, and holding it 60 sessions, beat holding the Russell 2000 fund
IWM over the same time?

The measure is the **monthly excess return on paper**: each day the
equal-weight mean return of all open counted positions, less costs (10
bp a round trip, 20 bp under USD 5, half at entry and half on the
scheduled exit date), compounded over the calendar month, minus IWM's
return for that month. A day with no open position earns IWM.

## What counts

- **Trade:** a signal counts when it was recorded before its entry
  open, its company was in the universe and eligible on the filing
  date, and an entry price was found. Every counted trade stays in,
  whatever it did. Late, unpriced, outside-universe and ineligible
  signals are recorded and shown, never counted.
- **Start:** filing dates from 2027-01-04. Anything recorded for an
  earlier date is a trial and never counts.
- **Warm-up:** January, February and March 2027 are recorded and shown
  but not counted. A position is held 60 sessions, so the portfolio is
  thin until then and its monthly figure is mostly noise.
- **Month:** a calendar month from April 2027 on counts when at least
  20 counted positions were open on an average day. A thinner month is
  recorded and skipped.
- **Benchmarks:** IWM decides. The S&P small-cap fund IJR and the
  equal-weight universe are recorded beside it and decide nothing.

## Decisions

Results are judged only after 12, 24, 36, 48 and 60 counted months.
With no month skipped those looks fall at the end of March 2028, 2029,
2030, 2031 and 2032. The running figures can be read at any time; they
decide nothing.

Check in this order at each look:

| Result | When | What happens |
|---|---|---|
| **INVALID** | Fewer than 90% of the signals that should have counted did count: the rest were late, unpriced, or found only by a later cross-check or the SEC's quarterly data set | No verdict. Fix the detection or the prices and start again with a new version |
| **PASS** | Both conditions below hold | The signal is accepted as real on paper. Real money may be considered under its own written rule |
| **STOP** | At 24, 36 or 48 months: the average monthly excess is zero or negative | End the test. No real money |
| **CONTINUE** | None of the above | Wait for the next look |
| **INCONCLUSIVE** | No PASS after 60 months | Treat it as no demonstrated edge. No real money |

**PASS needs both:**

1. **Clear of luck:** the t-value of the counted monthly excesses
   (average divided by its standard error) is at least the value for
   that look:

   | Look, months | 12 | 24 | 36 | 48 | 60 |
   |---|---|---|---|---|---|
   | t at least | 4.56 | 3.22 | 2.63 | 2.28 | 2.04 |

2. **Survives double costs:** the average stays above zero with 20 bp
   a round trip (40 bp under USD 5).

The values are 2.038 times the square root of 5 over the look's
number, the
[O'Brien-Fleming boundary](https://online.stat.psu.edu/stat509/lesson/9/9.5)
for five looks at a one-sided 2.5% level: early looks need an
overwhelming result, the last one nearly the ordinary 2.0.

## Why these choices

The rule was chosen from a simulation on the research months (2016 to
2023, hindsight removed, 95 months, +69 bp a month over IWM with a
standard deviation of 248 bp), drawn again in blocks of three months,
50,000 times each, before any forward month existed.

| If the true excess is | PASS | STOP | INCONCLUSIVE | Months to a decision |
|---|---|---|---|---|
| Zero | 1.3% (3.0% if months were bell-shaped) | 65% | 33% | 39 |
| Half the research figure, +35 bp | 15% | 29% | 55% | 49 |
| The research figure, +69 bp | 58% | 7% | 35% | 51 |

- **The test is weak, and that is stated, not hidden.** Even a real
  effect of the research size passes only about six times in ten in
  five years. At half that size, which the one earlier look at 2024-25
  suggests is more likely, it passes about one time in seven. The monthly
  excess swings five times its own average.
- **O'Brien-Fleming over a flat bar:** a flat t of 2.0 at five looks
  passes 4 to 8% of the time with no edge at all. This boundary keeps
  that near 1 to 3% and still has more power than a flat Pocock bar
  (58% against 48%).
- **STOP from month 24 only:** with no edge it ends the test after
  about three years instead of five, at the cost of ending a real
  research-size effect 7% of the time. A stop at 12 months was left
  out: one bad year is ordinary here (the worst research 12 months
  lost 5.5%).
- **"Positive without the three best months" was dropped:** with a t
  of 2 or more it is always true, by arithmetic.
- **IWM, not the equal-weight universe:** it is what the owner could
  hold instead, its price is always available, and the research excess
  over it (+69 bp) was at least as large as over the equal-weight
  basket (+55 bp), so the choice does not make the test easier.

Figures and code: the research folder `insider/VERDICT-SIM.md`.

## What a PASS does not mean

It is not proof of future profit, and paper entries at the opening
price are not fills. The research portfolio held well over 100
positions at once; a small account holding 15 of them ends behind the fund in about
one year in three even if the effect is real. Before any real order
the number of positions, their size and the broker's costs must be
written down, and that stage needs its own rule.

## Changes

- Any change to the signal, the universe, eligibility, entry, exit,
  costs or the deciding benchmark ends this count. The new version
  starts at zero on later filings. Display and detector changes that
  leave recorded signals alone do not.
- After STOP or INCONCLUSIVE, an adjusted idea is a new test on new
  filings. Nothing from this one is reused.
- The sealed period (2025-06-02 to 2026-09-30) is not part of this
  test and stays unopened. Whether to spend it on this rule is a
  separate decision of the owner.
- Do not stop the ledger because of its results.
