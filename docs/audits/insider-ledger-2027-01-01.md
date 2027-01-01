# Insider buying: a forward paper ledger

Date: 2027-01-01. Approved by the owner the same day ("Approve the
forward paper ledger for the insider buying rule").

## Decision

Build the insider buying rule from the strategy search as a module of
its own, `submoa insider`, and let it record forward from filings
dated 2027-01-04. It records only. It is judged by a rule written
before the first entry ([`../insider-rule.md`](../insider-rule.md)),
against IWM, at five fixed looks between March 2028 and March 2032.

Nothing about the scanner, its signals, the paper trades or their
pass/fail rule changes. The sealed months stay sealed.

## Why this rule and why forward only

Of 99 rules tested in round 4 under one protocol, none met the bar.
Insider buying was the only one with support from more than one
direction, and it is still unproven:

| Evidence | Figure |
|---|---|
| 2016 to 2023, 5,559 trades, against IWM | +52.5 bp a month, t 2.5 |
| 2024 to May 2025, 647 trades | +43.7 bp a month, t 0.91 |
| Same, recomputed independently, 649 trades | +42.5 bp a month, t 0.93 |
| Same without its 15 largest winners | −88.4 bp a month |

The monthly spread (about 200 to 250 bp) is several times the mean,
so the past cannot settle it and neither can a year of new data.
Three years forward give an expected t of about 1.5. A forward
ledger is the only honest next step: it costs nothing, it cannot be
tuned, and it is exactly what a person would have seen.

## What was built

| Part | File | Does |
|---|---|---|
| SEC reader | `insider_edgar.py` | Lists Form 4 filings four ways, reads the document, audits a quarter against the SEC's data set |
| Rule | `insider_rule.py` | Purchases and signals from a parsed filing; definition `insider_v1_2027-01-04` |
| Universe | `insider_universe.py` | Dated iShares holdings: IJH, IJR and IWM, less IVV |
| Prices | `insider_prices.py` | Daily bars from Yahoo, or Alpaca with a key; refuses the sealed months |
| Outside lists | `insider_sources.py` | ExecBuys.com with no key; Finnhub, Financial Modeling Prep, SEC-API.io with one |
| Ledger | `insider_ledger.py` | `insider.db`: every purchase, signal, entry, exit, annotation and check |
| Verdict | `insider_verdict.py` | The fixed rule, read-only, at its looks only |
| Scheduler | `live_insider.py` | Three appointments a night in short batches; survives a restart |

`live_space.py` calls one batch per loop outside market hours, adds
the `insider` command, three `check` rows and one phone message per
new counted signal. `live_backup.py` copies `insider.db`. The page
gains one section.

## How a filing is found

The SEC document is the only source of a signal's figures. Every
other source answers one question: is there a filing we have not
read?

| Source | Key | Role | Checked |
|---|---|---|---|
| SEC daily form index | none | Full listing of a day, posted overnight | 1,949 of 1,949 accessions equal to full-text search on three 2023 dates |
| SEC full-text search | none | Full listing, available the same evening | Same test |
| SEC latest-filings feed | none | Near real time, reaches back about three trading days | Parser tested on a saved page |
| SEC per-issuer filing list | none | Fetches a filing another source says we lack | 27 of 27 on sampled issuers |
| SEC quarterly data set | none | Completeness audit, from the 15th after each quarter | Rule parity on 12 dates, see below |
| ExecBuys.com daily file (CC BY 4.0) | none | Second market-wide list | Two real days, see below |
| Finnhub | `FINNHUB_KEY` | Per-symbol check, ten symbols a night | Live on 2027-01-02, see the note below the table |
| Financial Modeling Prep | `FMP_KEY` | Latest filings page | Adapter tested on saved answers only |
| SEC-API.io | `SECAPI_KEY` | Search by filing date | Adapter tested on saved answers only |

Added 2027-01-02: the first live Finnhub answers showed that its date
filter is the trade date, not the filing date. The adapter asked only
for the filing date and so missed most purchases. Fixed in 2.8.1. No
signal could be affected: this source only cross-checks.

Not used: OpenInsider (its terms forbid copying), Alpha Vantage (no
filing date, 25 requests a day), Nasdaq pages, Quiver (paid), Zacks
(no such data). A Mboum adapter was not written: its field names
could not be read on the day.

## The outside list against the SEC, two real days

Filing dates 2026-11-17 and 2026-12-15, 1,778 Form 4 documents read
from the SEC at two requests a second, then compared with the
ExecBuys.com file as the module does each night.

| | 2026-11-17 | 2026-12-15 |
|---|---|---|
| Form 4 filings | 1,030 | 719 |
| Rule signals from the SEC path | 25 | 26 |
| ExecBuys rows, of which ignored as under USD 100,000 or ten-percent owner only | 43, 18 | 69, 38 |
| In both | 13 | 16 |
| Only in ExecBuys | 1 | 0 |
| Only in the SEC path | 12 | 10 |

- **Nothing was missed by the SEC path.** The one ExecBuys-only row
  is an amendment; the original filing was found a day earlier.
- **One signal would have been lost to a badly written ticker.** A
  director's USD 1.06 million purchase carried the ticker
  "NASDAQ:SVC". Companies are now matched by their SEC number; the
  ticker decides only when the fund list gives no number or the
  number matches no member. Research matched by ticker alone, so
  this is a deliberate difference. Replayed on July to December
  2023 it puts 587 signals in the universe where the raw ticker put
  582, which is 0.9% more.
- **Code P is wider than "open market".** Of 51 signals, ExecBuys
  confirms 29 as open-market purchases. Among the 22 it does not
  carry, two were bought in an offering or against accrued pay and
  two were probably placements. The rule stays as researched: code
  P. A footnote filter would be a new, untested rule. Each night's
  check stores the unconfirmed signals, so the two groups can be
  compared later. That comparison decides nothing.

## Decisions taken on the way

1. **Record everything, count little.** Every qualifying purchase in
   the market is stored with four flags: in the universe, eligible,
   recorded in time, priced. Only a row with all four counts.
2. **Late means after the open.** A filing first recorded at or after
   its entry open is kept and never counted. One found the next
   morning before the open counts.
3. **The hindsight guard is gone.** Research left a trade one bar
   before a bad bar, which nobody could have known. Live, a hold runs
   through any jump or halt and is settled on its scheduled 60th
   session. That guard had flattered the research figure by about 13
   to 27 bp on the affected group.
4. **Missing prices wait, then settle by a fixed convention.** No
   entry price: wait five IWM sessions, then `no_entry`. No exit
   price on the scheduled day: wait five IWM sessions, then the last
   valid bar on or before that day, with the reason stored.
5. **Unknown is not no.** Missing holdings or bars leave a flag
   empty; it may be filled later from data dated on or before the
   filing session, with the time it was filled.
6. **Finished months are frozen.** A month's figure is written once,
   when every entry, exit and screen in it is settled.
7. **IWM is the benchmark.** IJR is recorded beside it. The
   equal-weight universe is an annotation, only with bulk bars.
8. **Matched by SEC number.** See the two real days above.
9. **Delayed entries are annotations.** One and five sessions later,
   each with its own 60-session hold, to show how much of any result
   depends on acting at the first open.

## The pass/fail rule in one table

| Look | Counted months | PASS needs t of at least | STOP if mean is zero or less |
|---|---|---|---|
| March 2028 | 12 | 4.56 | no |
| March 2029 | 24 | 3.22 | yes |
| March 2030 | 36 | 2.63 | yes |
| March 2031 | 48 | 2.28 | yes |
| March 2032 | 60 | 2.04 | then INCONCLUSIVE |

PASS also needs a positive mean at double costs. A look with less
than 90% coverage is INVALID. Simulated on the 95 research months
(block bootstrap, 50,000 draws):

| True edge | PASS | STOP | INCONCLUSIVE | Months to decision |
|---|---|---|---|---|
| None | 1.3% | 65% | 33% | 39 |
| Half the research figure | 15% | 29% | 55% | 49 |
| The research figure | 58% | 7% | 35% | 51 |

## Independent checks

A verifier who wrote none of the module ran these against a list of
checks written before the code existed. The verifier stopped before
the last step of the end-to-end check; the session lead ran that
step with the verifier's script.

| Check | Result |
|---|---|
| Rule against an independent build, 12 dates in 2023 | 107 of 107 reference signals reproduced. Two more appear because the module keys by SEC number where the reference merged three issuers without a ticker |
| Full path from the SEC site (index, document, rule), same 12 dates | 10,342 filings read, none unreadable. 111 signals against 107; none missing. The four extra: the two above and two filings whose price the SEC's data set rounds to zero. 38 of 40 value differences are within 1%, all from that rounding |
| No lookahead: replay of every scheduled step, July to December 2023, 1,276 signals | Three run schedules (every slot, nightly only, 60% of days skipped at random) give identical outcomes. A skipped day changes only what must change: rows become late or their screen stays unknown |
| One pass against two (evening, then next morning) | Identical signals. Twelve signals keep the first listing's amount, as decided; the later figure is in a note |
| Lag replay: a tenth of filings appear a night late, weekends without runs | No signal lost after the fix. Before it, 19 Friday signals were lost |
| Immutability | Repeating any step at the same clock gives a byte-equal database. 11 of 11 attempts to edit or delete a final row are refused |
| Failures injected: rate limits, timeouts, broken documents, missing bars, a held lock | No crash. After the next day's run the database equals a clean run |
| Stored prices, factors and returns recomputed independently | No mismatch |
| Detectors against each other on live dates | Daily index against full-text search on the same 12 dates: 10,341 of 10,342 filings in both, one in the index only, the same 111 signals from either |
| End to end in an empty folder against the SEC site | Filing date 2023-07-20 as a trial, then every scheduled step to year end: 94 purchases, 5 signals, one in the universe and eligible, entered at the next open and closed on its 60th session. The `insider` command prints the ledger and the rule's state. Repeating the last steps leaves the database byte-equal |
| Suite and hygiene | 645 tests pass on 2.7.0 plus this change. Standard library only, lines within 79 columns, no address or key in the tree |

The verifier's must-fix findings, all fixed and re-tested by the
verifier before this report:

| Finding | Effect before the fix |
|---|---|
| Research guard left a trade one bar before a bad bar | Hindsight; not carried into the live rule |
| The entry check used the entry day's close | Lookahead of one bar; removed |
| An unfinished daily bar could be stored | A provisional price used as final; bars are now cut at the close plus 20 minutes |
| A lagging price feed made `no_entry` final on the entry day | A tradable signal dropped; now five sessions of grace |
| A halt that resumed closed differently by run schedule | The same trade could return −10 bp or +9,990 bp; exit is now decided only at the scheduled session |
| A Monday run did not re-read Friday | 19 signals lost in the lag replay |
| A ticker written "NASDAQ:SVC" | A USD 1.06 million signal unmatched; companies are matched by SEC number |


## Limits

- Financial Modeling Prep and SEC-API.io ran only against saved
  answers. No key was available.
- No outside source reaches back to 2023, so none could be compared
  with the research signals.
- Yahoo is the default price source. It gives one symbol per request
  and no bulk bars, so the equal-weight annotation stays empty
  without an Alpaca key.
- iShares publishes holdings with a lag of about a session. A member
  added or removed that day can be screened on the previous list.
- The module stays idle until `SEC_CONTACT` is set, and does nothing
  before 2027-01-04.
- One person's paper ledger of about 30 to 60 open positions is not
  the research portfolio. Thinning to 14 to 50 names kept the mean
  and made 23% to 36% of 12-month windows negative.
