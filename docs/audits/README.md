# Audit reports

Dated reasoning trail behind SubMOA's design decisions. Each report
is a snapshot of what was known and decided on its date; later
reports supersede earlier ones where they conflict. The 2026-12-15
full-data audit lives at the repo root (`AUDIT-2026-12-15.md`).

| Date | Report | Outcome |
|---|---|---|
| 2026-12-24 | `unc-trader-sweep-bos-fvg-fib-audit-2026-12-24.md` | Golden pocket = rarity filter; became shadow G |
| 2026-12-25 | `vibe-trading-sniper-audit-2026-12-25.md` | Borrowed data-quality flag + premium R; shadow I reserved |
| 2026-12-25 | `free-trading-apis-opentape-audit-2026-12-25.md` | Do not adopt (crypto-only) |
| 2026-12-25 | `quant-science-uncorrelated-returns-audit-2026-12-25.md` | Cluster exposure reasoning; shadow H |
| 2026-12-26 | `openbar-sniper-audit-2026-12-26.md` | Do not adopt; borrowed Sina comparison + Pine parity audit |
| 2026-12-26 | `sniper-pine-parity-audit-2026-12-26.md` | Python/Pine divergences; alignment deferred, never retro-apply |
| 2026-12-26 | `outlier-threads-sniper-audit-2026-12-26.md` | Pulse participation became shadow J |
| 2026-12-26 | `desk2quant-free-data-sniper-audit-2026-12-26.md` | No new live inputs; borrowed Treasury rate, provenance, IV skew recording |
| 2026-12-28 | `sniper-full-project-audit-2026-12-28.md` | GO verdict; 13 freeze-safe bugs fixed before F/G/H/J go-live |
| 2026-12-30 | `index-etf-test-2026-12-30.md` | Separate SPY/QQQ/IWM test pre-registered from 2027-01-04; same-day premium R IV problem recorded, not patched |
| 2026-12-31 | `strategy-review-2026-12-31.md` | Score has no predictive value on SPY/QQQ past sessions; do not re-weight. Built record-only regime reading + module ledger (`docs/modules.md`) |
| 2027-01-01 | `../strategy-search.md`, ideas 23 and 24 | The opening-range candidate tested on 2016 to 2023 under a rule fixed beforehand: not confirmed (−0.90 bp, t −0.61, 3,227 trades). Off the watch list in 2.3.1. 22 rearrangements on those years: leads only |
| 2027-01-01 | `../strategy-search.md`, ideas 5 to 22 | 1- and 15-minute bars, three context modules and ten questions fixed beforehand: one passed at ETF level (opening-range break on 15-minute bars held to the close), missed its bar priced with options (t 1.89). Not proposed for part B; followed in live entries |
| 2027-01-01 | `self-review-2027-01-01.md` | Holes in the research so far: the opening-range candidate was not found blind, depended on the scanner's bars, and its option profit rests on 29 trades priced from old prints. Part A is used up; ideas now develop on 2016 to 2023 |
| 2027-01-01 | `../strategy-search.md`, ideas 25 to 27 | Small stop with no target, the scanner's nine stocks on unusual volume, dealer gamma as a trend label: none holds |
| 2027-01-01 | `pine-reviews-audit-2027-01-01.md` | Ideas 28 to 39: none goes to part B. Three original tests ruled out a useful effect; eight were too weak to tell. Unusual option volume ruled out a gain of 2 bp |
| 2027-01-01 | `round4-search-2027-01-01.md`, `../strategy-search.md` ideas 40 to 61 | Round 4: 99 rules on 2016 to 2023 across daily effects, option premium, other markets, single stocks and company filings: none clears its bar. Insider buying positive in every sample and on its one look at part A (t 0.9) but unproven; development pass lost to a hindsight guard. Proposed: record-only forward ledger; part B left to the owner |
| 2027-01-01 | `insider-ledger-2027-01-01.md` | Insider buying built as a record-only paper ledger (`docs/insider.md`), forward from 2027-01-04, judged against IWM by a rule fixed beforehand (`docs/insider-rule.md`). Unproven in research; no claim of edge |
| 2027-01-02 | [B01 offline research](b01-offline-research-2027-01-02.md) | No demonstrated edge: three equity rules rejected, S04 inconclusive, six options data-blocked. No validation or activation. Synthetic preview only. |
