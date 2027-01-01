# SubMOA — multi-environment sync workflow

How work stays one project across environments: the owner's Muse
runtime (live), other AI agents, and local machines.

## Model

**One repo, one live runtime, many workbenches.**

- **GitHub repo (`mmlsk/submoa`)** is the single source of truth for
  code, tests, docs and decision records. If it is not in the repo,
  it is not part of the project.
- **The Muse runtime** is the only live runtime: scheduler
  (5-minute scan hook, evening crons), ledger databases, dashboard,
  alert delivery, credentials. It is the sole writer of live data.
- **Every other environment** (other AI agents, laptops, CI) is a
  workbench: clone, read `AGENTS.md`, work on code/tests/audits,
  propose changes. Workbenches never run a parallel live scanner
  and never hold a competing ledger.

**Exception (owner's decision, 2026-12-31):** the live space
(`docs/live-space.md`) is a second runtime with its own ledger. It never
reads or writes the main ledger, and the two are never pooled.

## Roles

| Environment | May do | May not do |
|---|---|---|
| Muse runtime | Run live scan, write ledger, push snapshot commits, merge PRs, deliver alerts/summaries | Rewrite ledger history; change signal generation without a versioned decision |
| Other AI agents | Clone, branch, PR, audit, propose shadows, run tests/backtests on exported or synthetic data | Run live scanning; commit directly to `main`; tune on forward-test data |
| Owner | Decide: shadow picks, definition changes, merges, license, runtime moves | — |

## Sync loop

1. **Start of any work session, anywhere:** pull latest `main`.
   Read `AGENTS.md` if you have not this session.
2. **Work** on a branch (`agent/<short-topic>` for AI agents,
   `feat/…`, `fix/…`, `audit/…` otherwise). One topic per branch.
3. **Before proposing:** run the full test suite
   (`python3 -m unittest discover -p 'test_*.py'`), add tests for
   new behaviour, update docs/audit trail if a decision changed.
4. **Propose via pull request** with: what changed, why, test
   results, and — for anything touching signal generation,
   shadows or outcome rules — the definition version and the
   session from which it would take effect.
5. **Merge** after owner (or Muse runtime, on owner's standing
   instruction) review. Squash or merge commit; keep the audit
   trail in `docs/audits/` for substantive decisions.
6. **Muse runtime reconciles:** before its next code change it
   checks whether `main` moved ahead of its local copy, pulls and
   merges rather than overwriting, then pushes its own changes as
   snapshot commits. Sync provenance is tracked per file so
   divergence is detected, not silently clobbered.

## Coordination

- **GitHub Issues are the task queue.** One issue per unit of work:
  hypothesis, audit, bug, decision needed. Label by kind
  (`shadow`, `audit`, `bug`, `decision`, `docs`). An agent picking
  up work comments on the issue and links its branch/PR.
- **Decisions are documents.** A picked shadow, a rejected idea, a
  definition change: land a dated report in `docs/audits/` and add
  it to the index. Chat conclusions that never reach the repo do
  not bind other environments.
- **Competing proposals coexist as shadows.** Two agents' ideas do
  not fight over the score; each becomes a versioned annotation
  judged out-of-sample. See invariants in `AGENTS.md`.

## What never syncs

- Live databases (`forward_ledger.db`, `iv_history.db`,
  `sina_compare.db`), state JSON, ledger exports. Gitignored.
- Credentials/API keys. Environment/secure store only.
- Dashboard code and scheduling definitions (hosted in the Muse
  runtime; contract in `docs/dashboard.md`, cadence in
  `docs/architecture.md` §6).
- Personal context and preferences. Operational invariants belong
  in `AGENTS.md`; the rest stays with the owner.

Agents needing current numbers use the latest audit report or ask
the owner/Muse runtime for an aggregate summary — never a raw
ledger copy in the public repo.

## Moving the live runtime (future)

If the runtime ever moves (e.g. to a VPS): copy databases once,
recreate timers from `docs/architecture.md` §6, rebuild the
dashboard from `docs/dashboard.md`, verify one full session in
parallel *without* recording (dry-run), then cut over on a
weekend. The repo and this workflow do not change; only which
environment holds the "live runtime" role.
