# Background Workflows

Status: **Proposed**. Defines every workflow id (`WF-*`) used in the [TRACEABILITY_MATRIX](../09-quality/TRACEABILITY_MATRIX.md). All workflows run as rows in the durable `task` table (ADR-V2-004, [DATA_MODEL](../03-data/DATA_MODEL.md) §13) and are claimed with `FOR UPDATE SKIP LOCKED` (TDD §26). Self-hosted mode runs the same task kinds inside the single process; its existing pipeline runs (`run`, `run_stage`) keep recording orchestration for the CLI and UI.

## 1. Catalogue

| Id | Name | Trigger | Queue | Task kinds | Writes | Idempotency key | Summary |
|---|---|---|---|---|---|---|---|
| WF-COLLECT | Source collection | Scheduler: `employer_source.next_run_at ≤ now`, only if `status = active` and permission `approved`; admin "run now" | `collect` | `collect.employer_source`, `collect.feed` | `source_run`, `raw_payload`, `source_health_event`, `employer_source.next_run_at` | `collect:{employer_source_id}:{due_at}` | Fetch every page through SafeFetcher with per-host spacing; store raw payloads; mark the run `succeeded` only if every page completed |
| WF-PROCESS | Job processing | End of a WF-COLLECT run (same transaction enqueues it) | `process` | `process.source_run` | `job`, `job_source_identity`, `job_source_record`, `job_location`, `job_remote_eligibility`, `job_compensation`, `job_skill`, `job_role_mapping`, `job_event`, `dedupe_candidate` | `process:{source_run_id}` | Parse → validate → normalize → dedupe → classify → lifecycle update (J-1/J-2: only a complete successful run can close jobs) |
| WF-MATCH | Matching | WF-PROCESS commit (changed jobs), profile confirmation, role approval, preference change, "Run discovery" | `match` | `match.job_batch`, `match.user_rescore` | `job_match`, `job_match_score` | `match:{sha256(sorted job ids)}:{scoring_version}` / `rescore:{user}:{profile_version}:{prefs_revision}` | Candidate selection by role family + geo; eligibility, relevance, preference fit, rank; write-skipping upserts |
| WF-NOTIFY | Instant alerts and sends | New eligible matches with band ≥ user minimum; any notification row due | `notify` | `notify.instant`, `notify.send` | `notification`, `notification_item`, `job_match.notified_at` | `notification.dedupe_key` | Apply caps, quiet hours, pause; send via Telegram/email; retries per NOTIFICATION_SYSTEM §4 |
| WF-DIGEST | Digests | Scheduler: `search_schedule.next_run_at ≤ now` (user local time, DST-safe) | `notify` | `notify.digest` | `notification`, `notification_item`, `search_schedule.next_run_at` | `digest:{user}:{channel}:{period_start}` | Collect undelivered matches since the last digest, group by role section, send once |
| WF-USER | User-initiated work | API or bot action | `user` | `user.resume_scan`, `user.resume_extract`, `user.role_suggest`, `user.export`, `user.delete`, `user.telegram_link_cleanup`, `user.email_send` | `resume`, `resume_extraction`, `candidate_*`, `candidate_role`, `data_export_request`, `account_deletion_request` | `{kind}:{user}:{object_id}:{version}` | Asynchronous, user-visible status; never blocks HTTP requests |
| WF-DISCOVERY | Employer and portal discovery | Weekly scheduler (Sun 07:00 platform time, today's default); admin trigger; accepted `employer_suggestion` | `maintenance` | `discovery.run`, `discovery.board_lookup`, `discovery.verify_suggestion` | `employer*`, `employer_source` (status `proposed`), `discovery_signal` | `discovery:{week}` / `board_lookup:{employer_id}:{provider}` | Find employers and boards; verification by matching job titles (existing Phase 2B logic); new sources always start `proposed` and need a permission review |
| WF-FX | FX rates | Daily after ECB publication (16:30 CET + margin, working days) | `maintenance` | `maintenance.fx_fetch` | `fx_rate`, `source_health_event` (on staleness) | `fx:{date}` | Fetch reference rates, derive USD base, apply pegs; re-convert open jobs whose USD value changed by > 1 % |
| WF-RETENTION | Retention and purge | Daily 03:00 platform time; hourly for `api_idempotency` and expired tokens | `maintenance` | `maintenance.retention`, `maintenance.token_purge` | Deletes/anonymises per [DATA_RETENTION](../03-data/DATA_RETENTION.md) | `retention:{date}` | Batched deletes (5,000 rows) with metrics; never touches rows under legal hold |
| WF-BACKUP | Backups and restore checks | Self-hosted: nightly 02:30 IST (existing). SaaS: managed PITR plus weekly logical export and monthly restore drill | `maintenance` | `maintenance.backup`, `maintenance.backup_verify` | `run` (kind backup) | `backup:{date}` | Encrypted dump + verify (existing `BackupService`); SaaS drill restores into a throwaway database and runs `db verify-v2` |

Supporting maintenance kinds (no separate WF id; grouped under WF-COLLECT for traceability): `maintenance.lease_reclaim` (every minute), `maintenance.stale_sweep` (hourly: jobs not observed for `2 × refresh_interval` because collection failed → `stale`, never `closed`), `maintenance.permission_expiry` (daily: reviews past `review_due_at` → source paused), `maintenance.source_health_rollup` (every 15 min).

## 2. End-to-end sequence

```mermaid
sequenceDiagram
    participant SCH as scheduler
    participant Q as task table
    participant W as worker
    participant SRC as job source
    participant DB as PostgreSQL
    participant TG as Telegram
    SCH->>Q: enqueue collect.employer_source (key collect:id:due)
    W->>Q: claim (SKIP LOCKED)
    W->>SRC: fetch pages (SafeFetcher, host slot)
    W->>DB: source_run + raw_payload, enqueue process.source_run (same tx)
    W->>Q: claim process
    W->>DB: upsert jobs, lifecycle, job_event, enqueue match.job_batch (same tx)
    W->>Q: claim match
    W->>DB: upsert job_match for candidate users, create notification rows
    W->>Q: claim notify.send
    W->>TG: sendMessage
    W->>DB: notification sent, job_match.notified_at
```

## 3. Retry policy

| Kind group | Max attempts | Backoff | Retryable errors | Permanent errors → `failed` |
|---|---|---|---|---|
| `collect.*` | 3 (fetch also retries 3× per page inside the attempt, SOURCE_ADAPTERS §2) | 5 min, 30 min (full jitter) | network, timeout, 5xx, 429, lock timeout | permission revoked, source disabled, adapter config invalid |
| `process.*` | 3 | 1 min, 5 min | DB deadlock/serialization, lock timeout | parser crash on a payload (payload quarantined, run marked incomplete, alert) |
| `match.*` | 3 | 30 s, 2 min | DB errors | scoring config missing (alert) |
| `notify.send` | 6 | NOTIFICATION_SYSTEM §4 (30 s → 6 h) | network, 5xx, 429 (`retry_after` not counted) | 400, 403 blocked, hard bounce |
| `notify.digest` / `notify.instant` | 3 | 1 min, 10 min | DB errors | — |
| `user.resume_*` | 3 | 30 s, 5 min | LLM unavailable, storage errors, timeout | invalid file, malware, consent withdrawn |
| `user.export` / `user.delete` | 5 | 5 min, 30 min, 2 h, 6 h | storage, DB | — (always alert after the last attempt; deletion must finish within 7 days) |
| `discovery.*` | 2 | 1 h | network | — |
| `maintenance.*` | 3 | 10 min, 1 h | any | — |

After the last attempt a task becomes `dead`, raises an alert (OBSERVABILITY §5) and shows in the admin task console (SCR-28), where an admin can retry it with a new idempotency key suffix (audited).

## 4. Concurrency and safety rules

1. **Leases.** A running task holds `locked_until = now() + lease` (collect 10 min, others 2 min) and heartbeats every lease/3. The scheduler reclaims expired leases each minute (AT-29).
2. **One active collection per employer source.** The idempotency key plus a partial unique index on running `source_run (employer_source_id)` prevent overlapping runs (AT-30; extends today's `ux_single_active_pipeline` idea).
3. **Transactional enqueue.** A task that triggers the next step enqueues it in the same transaction as its writes (outbox), so a crash never loses or duplicates a hand-off.
4. **Write-skipping.** Match upserts compare a content hash and skip unchanged rows, keeping rescoring cheap and avoiding spurious "new match" alerts.
5. **Fairness.** Per-queue concurrency limits (defaults: collect 8, process 2, match 2, notify 4, user 2, maintenance 1) and per-user caps on `user` tasks (2 running) stop one user or one provider from starving others.
6. **Graceful shutdown.** Workers stop claiming on SIGTERM, finish or release current tasks within 30 s.
7. **Self-hosted.** Same kinds with concurrency 1–2 per queue inside the `jobradar api` process; the existing advisory-lock scheduler leadership is kept.

## 5. Observability per workflow

Each task records `kind`, `queue`, attempts, duration and outcome as metrics; each WF has a dashboard row and the alerts in [OBSERVABILITY](../10-operations/OBSERVABILITY.md) §5 (queue age, dead tasks, source failures, digest lateness).
