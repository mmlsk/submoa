# SubMOA — Runtime & Technology Requirements Checklist

Precisely detailed requirements for any environment hosting the live
scanner, with preferred choices, acceptable alternatives, and space
for development courses/branches. Current reference implementation:
Muse runtime (hook + crons + SQLite + Space dashboard + chat alerts).
Repo: github.com/mmlsk/submoa — read `AGENTS.md` first.

Legend: **[REQ]** required · **[PREF]** preferred · **[OPT]** optional

---

## 1. Compute / host

- [ ] **[REQ]** Always-on Linux host, ≥1 vCPU, ≥1 GB RAM, ≥10 GB disk
  (scanner is stdlib Python; footprint is tiny, headroom is for OS/logs)
- [ ] **[REQ]** Uptime during US market hours 09:30–16:00 ET
  (15:30–22:00 Europe/Warsaw winter), Mon–Fri, incl. early closes
- [ ] **[REQ]** Outbound HTTPS to Yahoo Finance, Treasury, Mboum APIs
- [ ] **[REQ]** Accurate clock (NTP); all logic is timezone-aware
  (America/New_York sessions, Europe/Warsaw delivery)
- [ ] **[PREF]** EU region VPS (Hetzner CX22 class, ~€4–6/mo)
- [ ] **[OPT]** Static IP / domain for dashboard + TLS (Caddy auto-HTTPS)

## 2. Backend — scanner engine

- [ ] **[REQ]** Python ≥3.11, standard library only (no pip deps)
- [ ] **[REQ]** Entry points: `live_forward.py` (scan pass),
  `iv_history.py` (daily IV/skew), `sina_compare.py` (diagnostic)
- [ ] **[REQ]** Scan pass every 5 min in US hours, self-gating outside
  hours/holidays; per-symbol error isolation; flock serialisation
- [ ] **[REQ]** Idempotent recording (unique constraint + INSERT OR
  IGNORE) — reruns never double-record
- [ ] **[REQ]** Annotation failure → `unknown` with reason, never
  aborts pass, never suppresses signal/alert
- [ ] **[REQ]** Atomic state export (`sniper_state.json` temp + rename)
- [ ] **[PREF]** systemd service+timer units (scan, IV 22:05,
  summary 22:15, Sina 22:40 Europe/Warsaw) with `Persistent=true`
- [ ] **[OPT]** Log rotation (journald limits), healthcheck ping
  (e.g. healthchecks.io) on missed scan pass

## 3. Data layer

- [ ] **[REQ]** Persistent disk (not ephemeral/container overlay)
- [ ] **[REQ]** SQLite ≥3.35, WAL mode, busy_timeout; three DBs:
  `forward_ledger.db`, `iv_history.db`, `sina_compare.db`
- [ ] **[REQ]** Ledger immutability enforced by process, not DB
  permissions: no UPDATE/DELETE of historical signal rows, ever
- [ ] **[REQ]** Nightly backup of DBs off-host (restic/rclone to
  object storage), retention ≥30 days, restore tested
- [ ] **[PREF]** Online backup via SQLite backup API (no downtime)
- [ ] **[OPT]** Read-only replica/export job (CSV/JSON) for analysis
  agents — never share the live DB file itself

## 4. External data sources

- [ ] **[REQ]** Yahoo Finance chart + options endpoints (unofficial,
  free): 5m bars, chains for GEX/premium/IV. Respect rate limits;
  stop on 429; degraded-data flags instead of silent gaps
- [ ] **[REQ]** US Treasury par-yield XML (risk-free rate, prior close)
- [ ] **[OPT]** Mboum API (free tier, 500 weighted req/mo): IV rank,
  unusual flow for briefing. Key via environment/secure store only
- [ ] **[OPT]** Sina Finance 5m (comparison diagnostic only, feeds nothing)
- [ ] **[REQ]** Provenance manifest rows per job (source, vintage,
  SHA-256) — already in code, host must not strip them

## 5. Frontend — live dashboard

- [ ] **[REQ]** Renders `sniper_state.json` payload verbatim;
  **never recomputes** scores/signals/stats (contract: `docs/dashboard.md`)
- [ ] **[REQ]** Push or poll refresh ≤5 min in market hours;
  as-of timestamp + market-open state always visible
- [ ] **[REQ]** Tri-state shadow rendering: qualifies / evaluated-no /
  unknown visually distinct; unknown ≠ no
- [ ] **[REQ]** Scoped stats: forward ≠ backfill, cumulative ≠ OOS,
  premium R labelled as model estimate, unknown = "—" not 0
- [ ] **[REQ]** Data-quality banner for degraded/lagging symbols
- [ ] **[PREF]** Static page + tiny JSON endpoint behind Caddy/nginx,
  or hosted Space (current). Mobile-readable, dark/light
- [ ] **[OPT]** Auth (basic auth / Cloudflare Access) if public URL
- [ ] **[OPT]** Sparkline/levels/components views per symbol (payload
  already carries closes, levels, 13 components, plan)

## 6. Alerts & delivery

- [ ] **[REQ]** Push channel reaching owner's phone within ~1 min of
  signal/closure: chat (current), Telegram bot, Discord webhook, ntfy
- [ ] **[REQ]** Cluster-collapsed alert cards (renderer in repo:
  `alert_card.py`) with shadow chips + premium-R line
- [ ] **[REQ]** Silence on routine passes; wake only on new signal,
  closure, or total data outage
- [ ] **[REQ]** Daily summary after close (~22:15 Warsaw): day result,
  shadows A–J scoped figures, data-quality notes
- [ ] **[OPT]** Weekly rollup; shadow judgement-bar progress tracker

## 7. Scheduling summary (reference cadence)

| Job | Cadence | Purpose |
|---|---|---|
| Scan pass | 5 min, US hours | Signals, resolution, state export, alerts |
| Dashboard refresh | 5 min, US hours | Push state to display |
| IV recording | Weekdays ~22:05 Warsaw | ATM IV, skew/term, Mboum snapshot |
| Daily summary | Weekdays ~22:15 Warsaw | Final scan + report |
| Sina compare | Weekdays ~22:40 Warsaw | Bar-source diagnostic |
| Backup | Nightly | DBs off-host |

## 8. Security & secrets

- [ ] **[REQ]** No secrets in repo/files/logs; env vars or secret store
- [ ] **[REQ]** SSH key-only access, firewall (only 22/80/443),
  unattended security updates
- [ ] **[REQ]** Dashboard not world-writable; ingest endpoint
  authenticated if network-exposed
- [ ] **[OPT]** Fail2ban, disk encryption, separate service user

## 9. Observability

- [ ] **[REQ]** Per-pass run log (new signals, closures, errors) —
  `runs` table + journal
- [ ] **[REQ]** Data-quality records per symbol per pass
- [ ] **[PREF]** Missed-pass alerting (dead-man's switch)
- [ ] **[OPT]** Uptime monitor on dashboard URL

## 10. Development workflow (all environments)

- [ ] **[REQ]** GitHub repo is source of truth; branch + PR for
  changes; tests green before merge
  (`python3 -m unittest discover -p 'test_*.py'`, 168 tests)
- [ ] **[REQ]** `AGENTS.md` invariants read by every agent/human
- [ ] **[REQ]** Decisions land as dated reports in `docs/audits/`
- [ ] **[REQ]** Signal-generation changes: versioned, prospective,
  owner-approved; currently frozen
- [ ] **[PREF]** Issues as task queue, labelled shadow/audit/bug/decision
- [ ] **[OPT]** CI (GitHub Actions) running tests on PR — CI yes,
  live runtime no

---

## 11. Development courses & branches — planning space

Fill in as courses/branches are chosen. One row per course of work;
status: idea → auditing → shadow → judged → adopted/rejected.

| Course / branch | Hypothesis or goal | Owner/agent | Status | Judgement bar | Notes |
|---|---|---|---|---|---|
| Shadow F (GEX wall) | Wall ahead hurts index signals | Muse runtime | Live from 2026-12-28 | ≥30 sessions, ≥50 flagged | |
| Shadow G (retrace+FVG) | Golden-pocket location quality | Muse runtime | Live from 2026-12-28 | ~50 qualifying | |
| Shadow H (cluster) | ≥3rd concurrent exposure worse | Muse runtime | Live from 2026-12-28 | ≥30 sessions, ≥50 flagged | |
| Shadow J (Pulse) | Participation confirms signals | Muse runtime | Live from 2026-12-28 | ≥30 sessions, ≥50 qualifiers | |
| Premium R | Options-cost-adjusted expectancy | Muse runtime | Recording | ≥30 sessions | Model estimate |
| IV skew/term | High skew hurts PUT premium R | Muse runtime | Recording | ≥30 sessions, ≥50 PUTs | Record-only |
| Shadow I (corr. regime) | Correlation regime filter | — | Reserved | After F/G/H judged | |
| BOS/MSS + chop alignment | Pine/Python parity | — | Decision pending | Versioned, prospective | Never retro-apply |
| A–E judgement bars | Pre-state bars for old shadows | — | Open gap | — | Methodological |
| Volatility throttle recheck | Late-day/vol bleed | — | Overdue | — | From 2026-12-15 audit |
| Pine compiler verification | TradingView compile + visual check | v2.7.0 | Checked on SPY 5m | 2027-01-01 | Historical candles; not a live-session tick test |
| Sina fallback verdict | Second bar source if Yahoo fails | Muse runtime | ~10 sessions | Agreement stats | No fallback implemented |
| Mon/Wed/Fri expiry switch | Expiry policy change | — | Unchosen | Versioned | |
| Dashboard rebuild (own host) | Caddy + static page | — | Only if moving | Contract in docs/dashboard.md | |
| Deploy kit (systemd/backup) | VPS portability | — | Offered, unchosen | Dry-run session | |
| LICENSE choice | MIT vs none | Owner | Open | — | |
|  |  |  |  |  | |
|  |  |  |  |  | |
|  |  |  |  |  | |

### Course notes (free space)

- _Add course links, branch names, agent assignments, deadlines here._
-
-
