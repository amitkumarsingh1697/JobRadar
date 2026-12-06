# Module Design

Status: **Proposed**. Every module named in the [TRACEABILITY_MATRIX](../09-quality/TRACEABILITY_MATRIX.md) "Backend modules" column is defined here. Package paths are under `backend/src/jobradar/`. "Existing" means the module or an ancestor exists today ([CURRENT_ARCHITECTURE](CURRENT_ARCHITECTURE.md)); "New" means it is proposed.

Rules for every module:

- Public interface = the functions/classes listed; other modules import nothing else from it.
- Tables are written only by the owning module (others read through its repository or a query service).
- User-owned data is accessed only through `UserScope` repositories (TDD §15).
- Each module ships unit tests for its domain parts and integration tests for its repositories.

## 1. Platform and cross-cutting

| Module | Package | Status | Responsibility | Public interface | Owns tables |
|---|---|---|---|---|---|
| config | `config.py` | Existing → changed | Settings from `JR_*` env and `.env`; adds `JR_MODE`, provider settings, flags | `Settings`, `get_settings()` | — |
| bootstrap | `bootstrap.py` | Existing → changed | Compose ports per mode (TARGET_ARCHITECTURE §6) | `build_container(settings)` | — |
| db | `infrastructure/db` | Existing → changed | Engine, sessions, `SET LOCAL app.user_id` for RLS, repositories base | `session_scope()`, `UserScope`, `GlobalRepo` | — |
| migrations | `migrations/` (Alembic) | Existing | Revisions 0011–0022 ([DATABASE_MIGRATIONS](../03-data/DATABASE_MIGRATIONS.md)); `db verify-v2` | `jobradar db upgrade/downgrade/verify-v2` | `alembic_version` |
| net | `infrastructure/net` | Existing | `SafeFetcher` (SSRF guard, size/time limits, robots awareness), host rate slots | `SafeFetcher.get()`, `acquire_host_slot()` (TDD §18) | `host_rate` |
| storage | `infrastructure/storage` | New | File store port: local encrypted disk or object storage; envelope encryption | `FileStore.put/get/delete/signed_get` | — |
| llm | `infrastructure/llm` | Existing → changed | Provider port (Ollama, hosted, disabled), PII scrub hook, cache, budget | `LlmClient.complete_json()` | `llm_call`, `llm_cache` |
| tasks | `application/tasks` + `infrastructure/queue` | New | Durable PG task queue: enqueue (transactional), claim, heartbeat, retry, dead-letter | `enqueue()`, `TaskRegistry`, `@task(kind, queue, retry)` | `task` |
| scheduler | `application/scheduler` | Existing → changed | Leader loop; enqueues due collections, digests, maintenance | `SchedulerLoop` | `schedule`, `schedule_event` |
| schedules | `application/schedules` | Existing → changed | Platform schedules (self-hosted cron-like) and user `search_schedule` | `ScheduleService` | `search_schedule` |
| worker | `application/worker` | Existing → changed | Worker loop per queue; concurrency; graceful shutdown | `WorkerPool.run(queues)` | — |
| audit | `application/audit` | Existing → changed | Append-only audit events | `audit.record(actor, action, target, meta)` | `audit_event` |
| observability | `infrastructure/observability` | Existing → changed | structlog redaction, metrics registry, tracing, health/readiness, cost report and budget alerts (OBSERVABILITY §8) | `metrics`, `trace_span()`, `/healthz`, `/readyz`, `CostReport` | `cost_entry` |
| retention | `application/retention` | Existing → changed | Purge and anonymise per [DATA_RETENTION](../03-data/DATA_RETENTION.md) | `RetentionService.run()` | — |
| backups | `application/backups` | Existing | Self-hosted encrypted dumps; SaaS restore drills | `BackupService` | — (recorded as `run` rows of kind backup) |
| capabilities | `application/capabilities` | New | Per-mode/plan feature registry used by API, SPA and bot (parity) | `capabilities_for(user)` | — |
| api | `api/v2` | New (v1 kept) | Routers, auth dependency, error envelope, idempotency keys, rate limits | FastAPI app factory | `api_idempotency` |
| frontend | `frontend/` | Existing → changed | React SPA served by FastAPI; routes in [INFORMATION_ARCHITECTURE](../01-product/INFORMATION_ARCHITECTURE.md) §3 | Routes | — |
| frontend.shell | `frontend/src/components/shell` | Existing → changed | Navigation (≤ 6 items), layout, freshness indicator, shortcuts | `AppShell`, `nav.ts` | — |
| frontend.onboarding | `frontend/src/features/onboarding` | New | Onboarding steps SCR-03..SCR-08 with saved progress | Routes `/start/*` | — |
| frontend.landing | `landing/` (static site) | New (SaaS) | Public landing, pricing, privacy pages (SCR-01) | Static build | — |
| ci | `.github/workflows` | Existing → changed | Both modes, migration round trip, contract tests, scans | — | — |
| qa | `backend/tests`, `frontend/e2e` | Existing → changed | Fixtures, golden sets, load scripts | — | — |
| ops | `cli/ops.py`, `application/ops` | Existing → changed | `doctor`, purge, maintenance commands, runbook hooks | CLI | — |
| support | `application/support` | New (Beta) | Job-report triage; the contact form (PRD-UX-008) forwards to the support mailbox with the request id (no table at launch) | `SupportService` | — (reads `job_report`) |
| legal | `docs/legal`, `application/legal` | New | Terms/Privacy text and version numbers (versions live in settings; acceptance in `user_consent`) | `current_versions()` | — |

## 2. Identity and accounts

| Module | Package | Status | Responsibility | Public interface | Owns tables |
|---|---|---|---|---|---|
| identity | `application/identity` | Existing (`owner_account`) → replaced | Register, verify, sign-in, reset, sessions, TOTP (Beta), Google (Beta); credentials checked through the `IdentityProvider` port (in-house implementation now, external IdP possible later, DEC-02) | `IdentityService`, `IdentityProvider` | `app_user`, `user_identity`, `user_session`, `email_token` |
| accounts | `application/accounts` | New | Profile settings, consents, export, deletion | `AccountService`, `ExportService`, `DeletionService` | `user_consent`, `data_export_request`, `account_deletion_request` |
| entitlements | `application/entitlements` | New | Plan limits (one free `beta` plan during alpha/beta, DEC-07), usage metering, checks (`allow(user, metric)`), monthly AI/email caps from the cost ceiling | `Entitlements.check/consume` | `plan`, `subscription`, `usage_record`, `usage_counter` |
| billing | `application/billing` | New (Later) | Payment provider adapter; webhooks → subscription status | `BillingPort` | — |
| admin | `application/admin` + `api/v2/admin` | New | Admin console use cases; admin = `app_user.role` in (`support`, `admin`), granted only by CLI; break-glass access with reason + audit | `AdminService` | — |

## 3. Candidate intelligence

| Module | Package | Status | Responsibility | Public interface | Owns tables |
|---|---|---|---|---|---|
| resume | `application/resume` + `domain/resume` | New | Upload validation, scan, text extraction, section detection, PII scrub, structured extraction | `ResumeService.upload/extract/delete` | `resume`, `resume_extraction` |
| profile | `application/profile` | Existing (`profile`, claims) → changed | Candidate profile from extraction + user edits; versioning; claims for materials | `ProfileService.confirm/edit` | `candidate_profile`, `candidate_*`, `profile_revision`, `claim` |
| roles | `application/roles` + `domain/taxonomy` | New | Role-family inference, approval, per-family strategy | `RoleService.suggest/approve` | `candidate_role`, taxonomy tables (admin-curated) |
| preferences | `application/preferences` | Existing → changed | Location, salary, remote, employer, search preferences; revisions | `PreferenceService` | `preference_revision`, `user_*_preference` |
| materials | `application/materials` | Existing | Claim-cited tailored resume/cover letter (self-hosted only) | `MaterialService` | `material`, `material_claim_ref`, `artifact`, `export` |

## 4. Discovery and ingestion (global)

| Module | Package | Status | Responsibility | Public interface | Owns tables |
|---|---|---|---|---|---|
| employers | `application/employers` | Existing (`company`) → changed | Employer registry, aliases, domains, merge, suggestions | `EmployerService` | `employer*`, `employer_suggestion` |
| discovery | `application/discovery` | Existing (Phase 2B) | Find employers and career portals; board lookup verification | `DiscoveryService.run()` | `discovery_signal` |
| sources | `application/sources` | Existing → changed | Provider registry, permission reviews, health, scheduling cadence | `SourceService` | `source_provider`, `employer_source`, `source_permission_review`, `source_health_event` |
| sources.adapters | `infrastructure/sources` | Existing | Greenhouse, Lever, Ashby, SmartRecruiters, Workable, HN, remote feeds; `fetch → parse` contract | `SourceAdapter` protocol | `raw_payload` |
| ingestion | `application/ingestion` | Existing (pipeline) → changed | Collect task, process task, source runs, completeness tracking | `collect(employer_source)`, `process(source_run)` | `source_run`, `run*` |
| jobs | `application/jobs` | Existing → changed | Canonical job write path; sub-parts below | `JobService` | `job`, `job_source_*`, `job_event` |
| jobs.normalize | `domain/normalize` | Existing → changed | Title, location, arrangement, employment type, seniority, text cleanup ([DATA_NORMALIZATION](../03-data/DATA_NORMALIZATION.md)) | pure functions | `job_location`, `job_remote_eligibility` (via jobs) |
| jobs.classify | `domain/taxonomy` | New | Job → role families and skills | `classify(job)` | `job_role_mapping`, `job_skill` (via jobs) |
| jobs.lifecycle | `domain/lifecycle` | New | State machine and invariants J-1/J-2 | `apply_run(job, run_outcome)` | — |
| dedupe | `domain/dedupe` + `application/dedupe` | Existing → changed | Deterministic keys and candidates ([DEDUPLICATION](../06-discovery/DEDUPLICATION.md)) | `dedupe_keys(job)`, `DedupeService` | `dedupe_candidate` |
| salary | `domain/salary` | Existing (partial) → changed | Parse ranges, periods, components, currency | `parse_compensation(text, structured)` | `job_compensation` (via jobs) |
| salary.fx | `application/fx` | New | Daily ECB fetch, pegs, conversions with dated rate | `FxService.convert(amount, ccy, on)` | `fx_rate` |

## 5. Matching and delivery (per user)

| Module | Package | Status | Responsibility | Public interface | Owns tables |
|---|---|---|---|---|---|
| matching | `application/matching` + `domain/scoring` | Existing (scoring) → changed | Candidate selection, eligibility, relevance, preference fit, rank ([JOB_MATCHING_ENGINE](../05-intelligence/JOB_MATCHING_ENGINE.md)) | `match_jobs(job_ids)`, `rescore_user(user)` | `job_match`, `job_match_score`, `scoring_config` |
| matching.geo | `domain/geo` | New | Geographic eligibility ladder ([GEOGRAPHIC_INTELLIGENCE](../05-intelligence/GEOGRAPHIC_INTELLIGENCE.md)) | `geo_eligibility(job, prefs)` | — |
| matching.salary | `domain/salary_match` | New | Salary classification vs user floor | `salary_fit(comp, prefs, fx)` | — |
| matching.explain | `domain/explain` | Existing (explanations) → changed | Human-readable reasons, coverage, missing items | `explain(match)` | — |
| feed | `application/feed` | New | Role sections, grouping, facets, saved/hidden state | `FeedService.page(filter)` | — |
| search | `application/search` | New | JobFilterV1, FTS + trigram, saved searches | `SearchService` | `saved_search` |
| notifications | `application/notifications` | Existing → changed | Outbox, digests, instant alerts, caps, quiet hours ([NOTIFICATION_SYSTEM](../07-integrations/NOTIFICATION_SYSTEM.md)) | `NotificationService` | `notification`, `notification_item`, `notification_preference` |
| notifications.email | `infrastructure/mail` | New (SaaS) | Transactional email adapter; bounce/complaint webhooks | `MailPort.send()` | — |
| telegram | `telegram/` | Existing → changed | Dispatcher, transports, linking, parity registry ([TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md)) | `Dispatcher`, `PollingTransport`, `WebhookTransport` | `telegram_bot`, `telegram_account`, `telegram_link_token`, `telegram_update` |
| applications | `application/applications` | Existing (tracker) → changed | Stages, outcomes, events, follow-ups | `ApplicationService` | `application`, `application_event` |
| gmail | `application/gmail` | Existing | Read-only Gmail sync and suggestions (self-hosted only) | `GmailService` | `gmail_account`, `email_message` |
| apply_assist | `application/apply_assist` | Existing | Owner-driven form fill, never submits (self-hosted only) | `ApplyAssistService` | `apply_assist_run` |

## 6. Dependency rules

```mermaid
flowchart TD
    api --> application
    telegram --> application
    application --> domain
    application --> infrastructure
    infrastructure --> domain
    matching -. forbidden .-> entitlements
    ingestion -. forbidden .-> entitlements
    discovery -. forbidden .-> billing
```

Dotted arrows labelled "forbidden" are imports that must not exist (enforced by import-linter). Entitlement checks happen in the interface or application entry points (`api`, `telegram`, `feed`, `search`) so global pipelines never depend on plan logic.
