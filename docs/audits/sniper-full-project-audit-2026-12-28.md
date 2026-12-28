# Sniper Project — Full Audit, 28 December 2026 (pre-session)

Requested by Mateusz 2026-12-28 03:30 Europe/Warsaw, before the US open
(15:30 Warsaw). Scope: all threads/ideas/setups, code errors, pitfalls,
functionality/API/bottleneck/dashboard testing, polish. Constraint held
throughout: **signal generation frozen** — no score/threshold/BOS-MSS
changes landing the session shadows F/G/H/J and premium R go live.

## Verdict: GO for today's session

Nothing blocks the open. Ledger intact: 182 forward signals, all closed,
54.4% TP1, +0.117R expectancy, +21.357R before options costs; backfill
155 separate at −0.20R. Profitability remains unestablished (17–18 Dec
correlated trend days dominate). Full suite after fixes: **168 tests pass**.

## What was tested

- `py_compile` all modules; full unittest suite (159 → 168 with new
  regression tests).
- DB integrity (forward/IV/Sina): ok. Shadow F/G/H/J + premium columns
  all NULL pre-start, zero pre-start non-nulls — clean not-started pattern.
- Endpoints: Yahoo chart, Sina, Treasury (4.35% 1Mo, vintage 24 Dec, no
  fallback) reachable. Mboum deliberately not called (budget arithmetic:
  ~9 weighted/day planned vs 500/month).
- Schedules: hook 5m self-gating, summary 22:15, IV 22:05, Sina 22:40 —
  enabled, sequenced, no collisions.
- Simulated full scan pass on a ledger copy: 0 new / 0 closed / 0 errors,
  stats unchanged; real ledger untouched at 182.
- Hook dry-run after edit: silent, correct (SPY last bar now 12:45 ET on
  24 Dec — early-close tail bar excluded).

## Bugs found and fixed (all freeze-safe, none touches generation)

1. **Early-close after-hours contamination** — regular bars were
   09:30–16:00 regardless of early close; 13:05+ prints on 24 Dec could
   resolve TP1/SL and pollute PDH/PDL. Reproduced synthetically. Fixed:
   `_is_regular` caps at `session_close_minutes(date)`. Regression test.
2. **Annotation failure could lose alert + premium snapshot** — shadow
   annotations and premium gate ran unguarded; an exception aborted the
   symbol pass while inserts still committed, so no alert ever fired and
   premium stayed NULL. Fixed: `_safe_annotation` / `_safe_gate` →
   unknown with reason.
3. **No concurrency control** — no WAL/busy_timeout/lockfile; hook +
   summary + manual overlap could lock the DB. Fixed: WAL +
   busy_timeout=30000 on all four DB connects, blocking `flock` around
   `run_once` (idempotent rerun).
4. **Non-atomic dashboard export** — torn JSON possible mid-write.
   Fixed: temp file + `os.replace`.
5. **Unguarded post-loop H refresh** could crash a good pass. Guarded.
6. **E/G annotations not start-date gated** — a late pre-start signal
   would carry a G chip for a session G didn't exist. Gated like F/H/J
   (E from 2026-12-22, G from 2026-12-28, forward mode only).
7. **Shadow H `same_timestamp_count` counted the signal itself.** Fixed
   self-exclusion.
8. **Overwrite-on-rerun** — Sina failed rerun replaced ok record; Mboum
   rerun re-spent budget and could discard first type's rows. Fixed:
   Sina keeps ok; Mboum already-recorded guard + commit per asset type.
9. **`iv_history` client construction unguarded** — crumb-fetch failure
   killed the whole job incl. Mboum snapshot. Now reported as error.
10. **`runs.new_signals` hardcoded 0.** Now real count.
11. **Hook silent on total outage** — all-12-symbol Yahoo failure would
    be invisible until 22:15. Hook now wakes on 12/12 symbol errors.
12. **README drift** — "0–10 score", 4 files/20 tests. Updated.
13. Index `signals(mode, signal_ts)` added.

Backups of DBs + state taken before fixes:
`workspace/goals/sniper-scanner-forward-test/hidden_files/audit-2026-12-28-backup/`

## Known, deliberately not fixed today

- **BOS/MSS persistence + chop gate** (Pine parity divergences, up to
  +1.0 score in trends): signal-generation semantics. Frozen per
  recommendation; landing today would confound F/G/H/J + premium R
  first readings. Decision still Mateusz's, for a later versioned change,
  never retro-applied.
- **Shadow F snapshot timing**: snapshot taken on first pass in
  09:00–10:30 ET window can annotate signals from earlier that morning;
  OI/spot are prior-close, IV contamination small. Kept as designed —
  changing now would systematically unknown the first signals daily.
- **H `data_complete`** judged from today's pass, applied to
  late-arriving older sessions; H annotations provisional until priors
  resolve. Needs per-session completeness storage — post-session work.
- **No 429 backoff**: Yahoo 429 surfaces as per-symbol errors, next pass
  retries full rate. Hook now wakes on total outage; backoff is polish.
- Per-signal DB churn in shadow_stats/premium_gate (0.04s today, grows
  linearly); unbounded runs/data_quality growth (~900 rows/day, no
  retention). Fine at current scale; prune later.
- Alert-card D chip unknown on closures (gate not stored). Presentation.
- Pine v6 not compiler-verified in TradingView.

## Open threads inventory (chosen vs unchosen)

Shadows: A (≥10, OOS 7 +6.840R), B (11–13 ET, OOS 46 +7.545R),
C (MSFT/IWM/SPY, OOS 38 −0.915R — edge was in-sample), D (premium gate,
107 allowed +13.048R, 5 blocked), E (break-retest, 1/37 qualifier) —
all wired; **A–E have no pre-stated judgement bars** (methodological
gap vs F–J). F/G/H/J first live today, bars ≥30 sessions/≥50 flagged
(G ~50 qualifying), grouped by day/cluster. I reserved/unchosen.
Record-only IV skew/term from tonight.

Unchosen/deferred: BOS/MSS alignment (above), shadow I, day-block
bootstrap, Mon/Wed/Fri expiry switch, Tradytics/Alpha Vantage keys
(approved 19 Dec, never entered — do not chase), score rebuild +
breakeven/partial exit, volatility-throttle recheck (overdue since
100+ closes), VIX term-structure shadow, BTC covariate, diversifier
tickers, Smart Clouds exit machine.

Reasoning pitfalls on record: component inflation (~half the 13 points
constant, score doesn't calibrate except 10+ bucket), clustering
(effective bets ~2.7/12), regime/direction dependence, late-day bleed,
underlying R before costs, XTB buy-only + theta, GEX definition
sensitivity, cumulative ≠ OOS, retrospective frequencies ≠ results,
seller claims unverified.

## Watch live today

1. First in-hours Signal Desk refresh (~15:35 Warsaw): `storedAt`
   advances with J-carrying payload, no agent-spawn storm. State file
   already regenerated with shadow_j keys by the audit pass.
2. Shadow F snapshot in 09:00–10:30 ET window; miss = unknown all day
   by design, not a bug, never backfilled.
3. Premium R unknowns from the 20-minute discovery window — em dash,
   not zero.
4. Tonight: provenance manifest + IV skew first rows land (check Tue).
5. Late-recorded signals may revise today after the 22:15 summary.

Research/education only, not financial advice.
