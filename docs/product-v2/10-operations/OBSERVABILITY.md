# Observability

Status: **Proposed**. Builds on what exists today: structlog JSON logs with token redaction, `/healthz`, `jobradar doctor`, run/stage records and Telegram run summaries ([CURRENT_ARCHITECTURE](../02-architecture/CURRENT_ARCHITECTURE.md)). Requirements PRD-OPS-001, PRD-OPS-002, PRD-NFR-001..005.

## 1. Signals

| Signal | Tooling (SaaS) | Self-hosted |
|---|---|---|
| Logs | JSON to stdout → platform log store, 30 days | `data/server.log` (existing), rotated |
| Metrics | Prometheus-format `/metrics` on a private port (not part of the public API), scraped into a managed metrics store, 13 months | `jobradar doctor` |
| Traces | OpenTelemetry for API requests → task chains (trace id stored on the task), 10 % sampling, 100 % on errors | Off by default |
| Errors | Error tracker with PII scrubbing | Logs only |
| Uptime | External HTTPS probe of `/healthz` and the landing page every minute | Not needed |

## 2. Logging rules

- Every line has `ts`, `level`, `event`, `request_id` or `task_id`, `user_id` (opaque uuid, never email), `kind`.
- Redaction (existing processor extended): passwords, tokens, cookies, Authorization headers, Telegram bot tokens, Google tokens, resume text, extracted profile fields, salary values, email addresses (masked `a***@d***`). Tested by TC-PRIV-06.
- No request or response bodies at info level; debug bodies are disabled in production.

## 3. SLOs

| SLO | SLI | Target | Window | Alert (burn rate) |
|---|---|---|---|---|
| API availability | Share of non-5xx responses to `/api/v2/*` (excluding 429) measured at the load balancer | 99.5 % (PRD-NFR-001) | 30 days | 2 % budget in 1 h or 5 % in 6 h |
| Feed latency | p95 of `GET /api/v2/feed` and `/jobs/search` | ≤ 800 ms (PRD-NFR-002) | 7 days | p95 > 800 ms for 30 min |
| Job detail latency | p95 of `GET /api/v2/jobs/{id}` | ≤ 400 ms | 7 days | p95 > 400 ms for 30 min |
| Match freshness | p95 of `job_match.first_matched_at − job.processed_at` | ≤ 30 min (PRD-NFR-003) | 7 days | p95 > 30 min for 1 h |
| Alert latency | p95 of `notification.sent_at − job_match.first_matched_at` for instant alerts | ≤ 15 min (PRD-NFR-003) | 7 days | p95 > 15 min for 1 h |
| Digest punctuality | Share of digests sent within 10 min of scheduled time | ≥ 99 % | 7 days | < 97 % in a day |
| Job freshness | Share of `open_verified` jobs from active ATS sources verified in the last 24 h | ≥ 90 % (PRD-NFR-004) | daily | < 90 % at the daily check |
| Source health (employer discovery monitoring) | Share of active employer sources whose last run succeeded | ≥ 95 % | daily | < 90 % |
| Resume processing | p95 upload → `extracted` | ≤ 2 min | 7 days | p95 > 5 min for 1 h |

Self-hosted: the same SLIs are computed by `jobradar doctor --slo` from the database, without alerting infrastructure; failures are reported in the existing Telegram run summary.

## 4. Source health

Per `employer_source`: last run status, last success time, consecutive failures, error kind distribution (CANONICAL_DEFINITIONS §13), jobs seen, parse rejects, duration, `complete` ratio. Health state:

| State | Rule | Effect |
|---|---|---|
| `healthy` | Last run succeeded and complete | — |
| `degraded` | 1–2 consecutive failures or incomplete runs, or reject rate > 20 % | Jobs not closed (J-1); admin dashboard amber |
| `failing` | ≥ 3 consecutive failures or no success in 24 h | Jobs become `stale` after `2 × refresh_interval`; admin alert; users see "updates delayed" on affected jobs (PRD-OPS-004) |
| `blocked` | 401/403/legal-notice error kinds | Source paused automatically; permission review re-opened |

Provider-level roll-up alerts when > 20 % of a provider's sources are failing (likely API change). Visible to admins in SCR-27 (AT-28).

## 5. Alerts

| Alert | Condition | Severity | Runbook |
|---|---|---|---|
| API error budget burn | §3 burn rates | SEV-2 | INCIDENT_RESPONSE_AND_RECOVERY §5.1 |
| Queue backlog | Oldest queued task in any queue > 10 min (notify > 5 min) for 15 min | SEV-3 | §5.2 |
| Dead tasks | Any task enters `dead` | SEV-3 (SEV-2 for `user.delete`) | §5.2 |
| Scheduler leaderless | No scheduler heartbeat for 2 min | SEV-2 | §5.2 |
| Source failures | Provider roll-up > 20 % failing; any `blocked` | SEV-3 | §5.3 |
| Telegram delivery | Send failure rate > 5 % in 15 min or webhook 401 spike | SEV-2 | §5.4 |
| Email bounces | Hard bounce rate > 2 % per day | SEV-3 | §5.4 |
| Security | RLS violation, admin break-glass, failed-login spike, export spike | SEV-2 | §5.5 |
| DB | CPU > 80 % 15 min, storage > 80 %, replication lag > 60 s | SEV-2 | §5.6 |
| Backups | Backup or restore drill failed | SEV-2 | §4 |
| FX | Rates stale > 5 working days | SEV-4 | §5.3 |

## 6. Dashboards

1. **Service** — request rate, errors, latency per route group, saturation.
2. **Pipeline** — tasks per queue (queued/running/age), throughput, retries, dead; per WF from [BACKGROUND_WORKFLOWS](../02-architecture/BACKGROUND_WORKFLOWS.md).
3. **Sources** — health states, runs, failures by error kind, jobs observed/closed/staled.
4. **Delivery** — notifications by channel and state, latency, suppression, duplicates suspected.
5. **Product health** — activation, matches per active user, alert actions (PRD §26), with privacy-preserving aggregation.
6. **Cost** — AI calls and tokens, email volume, storage, per weekly active user.

## 7. Health endpoints

`/healthz` (liveness: process up), `/readyz` (DB reachable, migrations at head, scheduler heartbeat fresh for scheduler role), admin summaries via API-OPS-03 (source health) and API-OPS-06 (tasks). Self-hosted `jobradar doctor` keeps its existing checks and adds v2 checks (mode, RLS enabled, task backlog, SLIs).

## 8. Cost tracking and budget (DEC-06, PRD-OPS-006)

| Item | Rule |
|---|---|
| Ceiling | Configurable `JR_COST_CEILING_INR_MONTH`, initially **₹5,000** for development, testing and early beta (excluding one-time costs). A ceiling, not a target |
| Categories | infrastructure (compute), database, storage, AI API, email, other (domain renewals, monitoring, etc.) |
| Sources | Provider invoices entered monthly into `cost_entry` (or imported from billing exports); metered usage (`usage_record`: AI tokens, emails) priced with the current unit price for a live estimate between invoices |
| Alerts | 50 %, 80 % and 100 % of the ceiling (month-to-date actual + estimate) → admin alert and owner Telegram message |
| Hard limits | Monthly caps for AI calls and emails derived from the ceiling; at the cap, AI extraction falls back to deterministic and email digests fall back to Telegram/web, with a notice (TC-OPS-07) |
| Approvals | A new paid service is enabled by configuration only after its expected monthly cost is documented and approved; exceeding the ceiling needs explicit approval (OWNER_DECISIONS DEC-06.5) |
| Report | Monthly cost report per category and per weekly active user on the admin home (SCR-25) |

Self-hosted mode has no recurring cost; the section applies to SaaS environments only.
