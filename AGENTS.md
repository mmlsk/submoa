# AGENTS.md — working on SubMOA

Guidance for AI agents (and humans) modifying this repository.
SubMOA is an original confluence-score signal scanner being
forward-tested on free data. Research only, not financial advice,
no performance claim. Read `docs/architecture.md` first, `docs/dashboard.md` for the
display-layer contract, and `docs/workflow.md` for how work syncs
across environments (one repo, one live runtime, many workbenches).

## The one thing that matters most

This project is a **forward test with an immutable ledger**. The
scientific value is that signals were recorded live, before outcomes
were known, under frozen rules. Any change that rewrites history,
tunes on the judging data, or quietly alters signal generation
destroys that value. When in doubt, annotate alongside — never
modify in place.

## Invariants — do not break these

1. **Ledger integrity.** Forward signals are never deleted,
   backfilled, or reclassified by later logic. Backfill and forward
   records never pool. Past rows keep the annotations computed at
   recording time.
2. **Annotation, never suppression.** Shadows, gates and quality
   flags annotate alongside the untouched main ledger. Nothing
   blocks recording a signal. A failure in any annotation degrades
   to `unknown` with a reason — never a silent "no", never an
   aborted scan pass. Unknown ≠ no, everywhere.
3. **No lookahead.** Completed bars only, confirmed pivots,
   completed higher-timeframe bars, prior-session joins for IV
   rank / options flow / Treasury rate / GEX open interest.
4. **No tuning on judging data.** Hypotheses are shadow-tested
   out-of-sample from a stated start date, judged grouped by
   day/cluster. Cumulative filtered totals are never labelled
   out-of-sample. Retrospective frequency is not a result.
5. **Signal generation changes are versioned and prospective.**
   Score weights, thresholds, gates and outcome rules change only
   with an explicit decision, a new definition version string, and
   effect from a future session — never retro-applied. As of
   2026-12-28 signal generation is **frozen** while shadows F/G/H/J
   and premium R accumulate their first readings.
6. **Honest labelling.** Stale, degraded, estimated and unknown
   states are first-class outputs. Premium R is a model estimate
   (buy at ask, Black-Scholes exit at entry IV, minus half spread;
   headline excludes broker commissions/markup/FX/IV change; from
   2026-12-30 snapshots, labelled Freedom24-commission-adjusted
   (main broker from 2026-12-29: Freedom24 Smart, USD account,
   USD 0.65/contract), XTB-markup-comparison and IV-shock parallels
   sit in their own columns, entry Greeks/required-move/parity
   fields record alongside, and nearest-expiry skew records in
   `iv_skew_history` — Tier-1 measurement, definitions
   `premium_r_tier1_v3_2026-12-30` /
   `nearest_skew_v1_2026-12-30`) and renders as unknown, not
   zero, when no timely snapshot exists. From its start session
   (`solved_iv_v1_2027-01-04`) each snapshot also records the IV
   solved from the option's mid on two labelled clocks (trading
   minutes and calendar), and `premium_r_solved_iv` sits in its own
   column, never pooled with premium R. Prior-session data is
   never labelled live.
7. **Free data, labelled substitutions.** Prefer free sources.
   Respect rate limits; stop on 429/quota responses rather than
   routing around them.
8. **No secrets in the repo.** API keys come from the environment /
   secure store only. Databases, state JSON and ledger data are
   gitignored runtime state, not source.

## Map

| File | Role |
|---|---|
| `scanner.py` | Core scoring (13 components), trade plans, outcome simulation. Canonical logic |
| `live_forward.py` | Scan pass: fetch → quality → scan → record → resolve → export. Flock-serialised, idempotent |
| `submoa` `live_space.py` `live_paper.py` | Separate SPY/QQQ/IWM runtime with its own ledger, live option quotes and paper positions. The main scan pass never imports it. Rules: `docs/live-space.md` |
| `freedom24.py` | Optional signed quotes from the owner's Freedom24 account. Can send one read-only command; the key stays in the macOS Keychain |
| `live_phone.py` `live_backup.py` | The live space's ntfy messages with its outage alarm, and its checked database copies |
| `deploy/` | Installer and systemd unit for a server. Guide: `docs/server.md` |
| `live_page.py` `live_charts.py` `web/` | Live page, chart frames and provisional quotes. For new indicators or risk drawings read `docs/live-space.md` first. Never feed the preview into scoring, orders or outcomes |
| `live_rule.py` | `submoa verdict`: pre-registered pass/fail rule for the live space from 2027-01-04; read-only. Rule: `docs/live-space-rule.md` |
| `module_ledger.py` `regime.py` `context.py` `events.py` `live_modules.py` `history_modules.py` | `submoa modules`: each component followed as its own small strategy on 1-, 5- and 15-minute bars, plus three modules built on volume, the other ETFs and the release calendar. A trend-day reading and that context are stored beside each entry. Own database, records only, feeds nothing. Rules and past-session results: `docs/modules.md`; every idea tried: `docs/strategy-search.md` |
| `insider_edgar.py` `insider_rule.py` `insider_universe.py` `insider_prices.py` `insider_sources.py` `insider_ledger.py` `insider_verdict.py` `live_insider.py` | `submoa insider`: a paper ledger of purchases that officers and directors report to the SEC on Form 4, in mid and small caps, held 60 sessions and compared with IWM. The SEC document is the only source of a signal's figures; the daily index, the latest-filings feed, full-text search, per-issuer filing lists, outside lists and the SEC's quarterly data set only find filings or check that none was missed. Own database `insider.db`, records only, feeds nothing, runs outside market hours. Definition `insider_v1_2027-01-04`. Rules: `docs/insider.md`; pass/fail rule: `docs/insider-rule.md`; why: `docs/audits/insider-ledger-2027-01-01.md` |
| `break_retest.py` `gex_shadow.py` `retrace_fvg.py` `cluster_exposure.py` `pulse_participation.py` | Shadows E/F/G/H/J |
| `premium.py` `premium_r.py` | Shadow D gate; premium-adjusted parallel R |
| `iv_history.py` `mboum_iv.py` | Daily ATM IV, record-only skew/term, IV-rank snapshots |
| `data_quality.py` `provenance.py` `treasury_rate.py` | Quality flags, provenance manifest, risk-free rate |
| `sina_compare.py` | Bar-source comparison, diagnostic only, feeds nothing |
| `index_test.py` | Pre-registered SPY/QQQ/IWM test from 2027-01-04; reads the ledger, feeds nothing. Rules: `docs/audits/index-etf-test-2026-12-30.md` |
| `alert_card.py` | Cluster-collapsed alert card renderer |
| `sniper_rebuild.pine` | Independent TradingView Pine v6 study. For differences and the scope of compiler verification see `docs/scanner.md` |
| `test_*.py` | unittest suite |
| `docs/` | Architecture blueprint, dashboard contract |

Runtime state (not in repo): `forward_ledger.db`, `iv_history.db`,
`sina_compare.db`, `sniper_state.json`. Scheduling and the live
dashboard are hosted outside this repo; see `docs/`.

## Working rules

- **Stdlib only.** No new dependencies without a strong reason;
  the scanner must run anywhere Python 3.11+ runs.
- **Run the tests** before and after any change:
  `python3 -m unittest discover -p 'test_*.py'`
  Add tests for new behaviour, especially edge cases: 0DTE expiry,
  early-close sessions, missing history, annotation failure,
  rerun idempotency.
- **Verify wiring, not just code.** A module plus passing tests is
  not a live effect. Trace the live path in `live_forward.py` and
  confirm the scan pass actually calls your change.
- **Error isolation.** One symbol's failure never kills the pass;
  one annotation's failure never loses the signal or its alert.
- **Software version.** A change worth releasing raises `VERSION` and
  adds a `CHANGELOG.md` entry; merging it to `main` makes the release.
- **Definition versions.** New or changed shadow/gate definitions
  carry a version string (e.g. `pulse_j_v1_2026-12-27`) stored with
  each annotation.
- **Outcome rules are settled:** same-bar TP/SL tie = SL wins;
  gap-through-stop fills at the bar open; entry at signal-bar close
  (known residual optimism); R is underlying-price R before options
  costs. Do not "fix" these without a versioned decision.
- **Known flaws, documented, not bugs to silently patch:** score
  component inflation (~half the 13 points near-constant), no
  measurable edge at the 9.0 threshold in the 2026-12-15 audit,
  Python/Pine divergences (BOS/MSS persistence, chop gate,
  volume-profile binning, zone lifetime). See `AUDIT-2026-12-15.md`
  and `docs/architecture.md` §8–9.

## Evidence status (2026-12-24 close)

182 forward signals, 54.4% TP1, +0.117R expectancy, PF 1.256,
+21.357R before options costs; backfill −0.20R/155 separate. Two
correlated trend days dominate; profitability unestablished. Do not
present the logic, or any shadow's reading, as profitable or
finished.
