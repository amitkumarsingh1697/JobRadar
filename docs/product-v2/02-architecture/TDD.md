# JobRadar v2 — Technical Design Document (TDD)

| | |
|---|---|
| Status | **Draft for owner review** (5 Dec 2026); updated 6 Dec 2026 for the owner's decisions ([OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md)) |
| Implements | [PRD](../01-product/PRD.md) (206 requirements) |
| Baseline | Code on `main` at `11c1300` ([CURRENT_ARCHITECTURE](CURRENT_ARCHITECTURE.md)) |
| Decisions | [ARCHITECTURE_DECISION_RECORDS](ARCHITECTURE_DECISION_RECORDS.md) (ADR-V2-001…023) |
| Vocabularies | [CANONICAL_DEFINITIONS](../CANONICAL_DEFINITIONS.md) |

**Owner decisions that shape this design (6 Dec 2026):** paid no-training AI provider only after an approved comparison, Ollama for self-hosted (DEC-01); in-house auth behind an `IdentityProvider` port after a security review (DEC-02); hosting deferred to V2-4 (DEC-03); India-first audience on a globally extensible model (DEC-04); configurable brand and one official bot (DEC-05); ₹5,000/month cost ceiling with paid services off by default (DEC-06); free alpha/beta (DEC-07); dark-first UI (DEC-08); private repository before SaaS code, with approval (DEC-09); Gmail and apply assist only in the personal edition (DEC-12, [EDITIONS](EDITIONS.md)).

This document is the single entry point for engineers. Where a topic has its own document, this TDD states the design decisions and interfaces and links to the detail; it does not repeat tables.

---

## 1. Current architecture assessment

JobRadar is a Python 3.12 / FastAPI / SQLAlchemy / PostgreSQL 16 modular monolith with four enforced layers (domain, application, infrastructure, interfaces), a React 19 SPA served by FastAPI, a Typer CLI and a long-polling Telegram bot, all running in one process under launchd on the owner's Mac. It has 45 tables, 10 Alembic migrations, 9 source adapters, a PG-based scheduler with advisory-lock leadership, an outbox for Telegram, encrypted backups and ≈ 555 tests (599 unit cases executed and passing during this assessment).

Strengths to keep: layering and import contracts; SSRF-safe fetcher; pure, fixture-tested adapters; verification state machine where failures never close jobs; coverage-aware explainable scoring; idempotency keys and partial unique indexes for overlap prevention; encrypted secrets and backups.

Blocking gaps for SaaS: no user model (singletons, no `user_id`); user-specific columns on shared `job` and `company` rows; India-specific eligibility and Amit-specific defaults in code; no resume parsing; no taxonomy; in-process worker and in-memory task state; search in Python memory; polling single-owner bot. Full inventory and gap matrix: CURRENT_ARCHITECTURE §6, §10, and [Gap analysis](#gap-analysis) below.

### Gap analysis

| Capability | Existing state | Required state | Gap | Priority |
|---|---|---|---|---|
| Multi-user identity | Single owner row | Users, identities, sessions, verification, reset | Build identity module; migrate owner | P0 |
| Tenant isolation | N/A | App scoping + RLS | `user_id` on 40+ tables; RLS policies | P0 |
| Shared vs user data | Mixed on `job`, `company` | Global job/employer; per-user `job_match` | Split + backfill | P0 |
| Resume intake | YAML claims via CLI | PDF/DOCX upload, extraction, review | New pipeline | P0 |
| Role taxonomy & inference | Hard-coded families | Data taxonomy, inference, approval | New module + seed | P0 |
| Matching | Owner-specific fitness/priority | Per-user eligibility/relevance/preference fit | Generalize scoring, candidate selection | P0 |
| Geography | India ladder | Any-country ladder, remote scope | Generalize + gazetteer | P0 |
| Salary | INR owner FX | USD base, dated FX, components | New tables + parser | P1 |
| Employer registry | Owner-approved catalog | Global registry + review | Split status; admin | P1 |
| Source governance | Feasibility doc + enable flag | Permission records, health, per-source schedule | New tables + policy | P0 |
| Background work | In-process threads | Durable PG queue, role processes | Task table + workers | P0 |
| Telegram | Owner bot, polling | Official bot, webhook, deep-link linking | Webhook transport + linking | P1 |
| Notifications | Per-run alerts | Instant + digests + reminders, dedupe, quiet hours | Extend outbox | P1 |
| Feed UX | Discover with quick views | Role sections, 2-level grouping, facets | New feed API + UI | P1 |
| Search | In-memory substring | PG FTS + trigram | Index + query | P1 |
| Admin & ops | CLI, doctor | Admin console, metrics, alerts, SLOs | New | P1 |
| Billing readiness | None | Plans, entitlements, metering | New | P2 |
| Landing/onboarding | None | Public site + guided onboarding | New | P1 |

## 2. Architecture objectives

1. Keep self-hosted mode working unchanged and free (PRD-MODE-*).
2. Shared ingestion, per-user matching (PRD-JOB-001, PRD-MATCH-001).
3. Isolation by construction (PRD-ACCT-001, PRD-SEC-001).
4. Honest data: lifecycle invariants, explicit unknowns, provenance (PRD-JOB-008, PRD-GEO-002, PRD-SALARY-004).
5. Operable by a team of 1–4: no new stateful infrastructure beyond PostgreSQL and object storage at launch.
6. Evolutionary: each phase ships a working system; reversible migrations.

## 3. Architectural principles

- **Domain stays pure.** New rules (salary parsing, geo ladder, taxonomy matching, lifecycle) live in `domain/` without I/O (existing import contract).
- **Ports and adapters at the edges.** Mode differences are composed in `bootstrap.py` (ADR-V2-002).
- **PostgreSQL is the system of record and the queue.** Every durable fact and every task is a row; enqueue happens in the same transaction as the change (transactional outbox).
- **Deterministic first, AI optional.** LLMs assist extraction behind validation and never decide scores (ADR-V2-006).
- **Idempotent everything.** Tasks, notifications, webhook updates, application events, API retries.
- **Unknown is a value.** Never coerce missing data to zero, false, worldwide or closed.
- **One vocabulary.** CANONICAL_DEFINITIONS is authoritative.
- **Three functional layers.** Every capability is tagged Everyday, Operations or Advanced (ADR-V2-023); navigation, admin permissions and Telegram parity are derived from the tag, so operations never leak into everyday screens and nothing is lost.

## 4. Proposed system architecture

```mermaid
flowchart TB
    subgraph Clients
        WEB[React SPA<br/>web app + admin]
        LAND[Static landing site]
        TG[Telegram users]
        CLI[CLI - self-hosted ops]
    end
    subgraph Edge
        LB[HTTPS load balancer / reverse proxy<br/>TLS, rate-limit backstop]
    end
    subgraph App["JobRadar image (one codebase)"]
        API[api role<br/>FastAPI: /api/v2, webhook, static]
        SCH[scheduler role<br/>leader via advisory lock]
        WRK[worker role<br/>queues: collect, process, match, notify, user, maintenance]
    end
    subgraph Data
        PG[(PostgreSQL 16<br/>data + task queue + RLS)]
        OBJ[(Object storage<br/>encrypted resumes, exports)]
    end
    subgraph External
        SRC[Approved job sources<br/>ATS APIs, feeds]
        TGAPI[Telegram Bot API]
        MAIL[Email provider]
        LLM[LLM provider<br/>Ollama or hosted]
        FX[ECB reference rates]
    end
    WEB --> LB --> API
    LAND --> LB
    TG --> TGAPI -->|webhook| LB
    API --> PG
    API --> OBJ
    SCH --> PG
    WRK --> PG
    WRK --> OBJ
    WRK -->|SafeFetcher| SRC
    WRK --> TGAPI
    WRK --> MAIL
    WRK --> LLM
    WRK --> FX
    CLI --> PG
```

Self-hosted: the same image runs as one `jobradar api` process (api + scheduler + worker threads + polling bot), local disk instead of object storage, Ollama on the host, no email provider (see DEPLOYMENT_ARCHITECTURE §2).

Target architecture detail and evolution steps: [TARGET_ARCHITECTURE](TARGET_ARCHITECTURE.md).

## 5. Component diagram and module boundaries

```mermaid
flowchart LR
    subgraph interfaces
        HTTP[api.v2 routers]
        BOT[telegram dispatcher]
        CMD[cli]
    end
    subgraph application
        IDN[identity / accounts]
        RES[resume + profile]
        ROL[roles]
        PRF[preferences]
        EMP[employers + discovery]
        SRCS[sources]
        ING[ingestion]
        MAT[matching]
        FEED[feed + search]
        APP[applications]
        NOT[notifications]
        TSK[tasks + scheduler]
        ADM[admin]
        ENT[entitlements]
    end
    subgraph domain
        D1[normalize / salary / geo / taxonomy / dedupe / lifecycle / scoring / explain]
    end
    subgraph infrastructure
        REPO[repositories + RLS session]
        ADP[source adapters]
        NET[SafeFetcher]
        STORE[file store]
        LLMP[LLM provider]
        TGC[Telegram client]
        MAILC[mail client]
    end
    HTTP --> application
    BOT --> application
    CMD --> application
    application --> domain
    application --> infrastructure
    ADP --> NET
```

Module responsibilities, public interfaces and owned tables: [MODULE_DESIGN](MODULE_DESIGN.md). New import-linter contracts: (a) only `infrastructure.db.repositories` imports user-owned ORM models; (b) `matching`, `ingestion`, `discovery` must not import `entitlements` or `billing`; (c) `domain` stays pure.

## 6. Service responsibilities (process roles)

| Role | Responsibilities | Scaling | Failure impact |
|---|---|---|---|
| `api` | HTTP API, auth, static assets, Telegram webhook intake (records update + enqueues), readiness | Horizontal (stateless) | Users can't use web/bot; background continues |
| `scheduler` | Ticks every 15 s: due sources → `collect` tasks; due digests → `notify` tasks; maintenance cron (FX, retention, backup checks, permission expiry, rediscovery sweep). Single leader (advisory lock), hot standby | 1 active + 1 standby | Collection and digests pause; recovers on failover (≤ 1 min) |
| `worker` | Executes tasks per queue with per-queue concurrency | Horizontal; separate deployments per queue group if needed | Queue backlog grows; leases make work resumable |

## 7. Data-flow diagrams

### 7.1 Ingestion to delivery

```mermaid
flowchart LR
    S[scheduler: employer_source due] -->|task collect.employer_source| C[collect]
    C -->|raw_payload + source_run| P[process.source_run]
    P -->|canonical job upserts + job_event| M[match.job_batch]
    M -->|job_match upserts| N{new strong match?}
    N -->|instant| NI[notification pending]
    N -->|else| DG[digest pool]
    DS[scheduler: digest due] --> ND[notify.digest]
    DG --> ND
    NI --> SEND[notify.send]
    ND --> SEND
    SEND --> TGAPI[Telegram / email]
```

### 7.2 Resume to matches

```mermaid
flowchart LR
    U[POST /resumes] --> T1[user.resume_scan]
    T1 --> T2[user.resume_extract]
    T2 --> DR[draft candidate profile + role suggestions]
    DR --> R[user reviews + confirms]
    R --> T3[match.user_rescore debounced]
    T3 --> F[feed sections ready]
```

## 8. Sequence diagrams

### 8.1 Source collection with failure safety

```mermaid
sequenceDiagram
    participant SCH as scheduler
    participant Q as task table
    participant W as worker(collect)
    participant A as adapter
    participant SF as SafeFetcher
    participant DB as PostgreSQL
    SCH->>DB: SELECT due employer_source FOR UPDATE SKIP LOCKED
    SCH->>Q: insert task collect.employer_source (idem key src:{id}:{due_at})
    W->>Q: claim (lease 10 min)
    W->>DB: insert source_run(status=running) (partial unique: one active per source)
    W->>A: fetch(target)
    A->>SF: GET pages (rate policy, retries)
    SF-->>A: payloads / error
    alt complete success
        W->>DB: raw_payload rows, source_run.status=succeeded, last_complete_success_at
        W->>Q: enqueue process.source_run
    else failure / partial / blocked / suspect_empty
        W->>DB: source_run.status=<class>, error_kind, consecutive_failures++
        W->>DB: source_health_event, maybe degrade/pause
        Note over W,DB: no absence evidence recorded, no job lifecycle change
    end
    W->>Q: complete task
```

### 8.2 Telegram webhook command

```mermaid
sequenceDiagram
    participant T as Telegram
    participant API as api (webhook)
    participant DB as PostgreSQL
    participant W as worker(user)
    T->>API: POST /api/v2/telegram/webhook/{path_secret} + secret header
    API->>API: verify secrets (constant time)
    API->>DB: INSERT telegram_update(update_id) ON CONFLICT DO NOTHING
    alt duplicate
        API-->>T: 200 {}
    else new
        API->>DB: resolve telegram_account → user scope (SET LOCAL app.user_id)
        alt fast command (≤ 2 s)
            API->>DB: application service call
            API->>T: sendMessage / answerCallbackQuery
        else slow command
            API->>DB: enqueue task (idem key tg:{update_id})
            API->>T: "Working on it…"
            W->>DB: run, then edit message via Bot API
        end
        API-->>T: 200 {}
    end
```

More sequences: account deletion (DATA_RETENTION §4), Telegram linking (TELEGRAM_BOT_SPECIFICATION §2).

## 9. Database schema (summary)

≈ 80 tables after v2: global reference & jobs, user-owned candidate/match/engagement, platform ops. Full definitions with columns, types, keys, indexes, nullability, defaults, ownership and retention: [DATA_MODEL](../03-data/DATA_MODEL.md). Key design choices:

- `job` is global and canonical; per-user state lives in `job_match` (PK `user_id, job_id`) with history in `job_match_score`.
- Compensation, locations, skills, remote eligibility and role mappings are child tables of `job` so they can be indexed and filtered.
- `employer_source` carries operational status and permission status separately (CANONICAL §4).
- `task` is the durable queue; `notification` (+ `notification_item`) is the outbox.
- Every user-owned table has `user_id` + RLS.

## 10. ERD

[ERD](../03-data/ERD.md) (four Mermaid diagrams: identity/candidate, employers/sources, jobs/matching, engagement/billing).

## 11. Indexing strategy

| Access path | Index |
|---|---|
| Feed by section and rank | `job_match (user_id, primary_role_family_id, rank_score DESC)`; `(user_id, eligibility, rank_score DESC)` |
| New for you | `job_match (user_id, first_matched_at DESC)` |
| Candidate selection | `candidate_role (role_family_id) WHERE state='approved'`; `job_role_mapping (role_family_id, job_id)`; `user_location_preference (country_code) WHERE enabled` |
| Country facet / filter | `job_location (country_code, job_id)` |
| Salary filter | `job_compensation (component, usd_annual_max)` |
| Full-text | GIN on `job.search_tsv`; GIN trigram on `job.normalized_title`, `employer.normalized_name` |
| Due work | `employer_source (next_due_at) WHERE status IN (...)`; `task (queue, priority, run_after) WHERE status IN ('queued','retrying')`; `search_schedule (next_run_at) WHERE enabled`; `notification (status, next_attempt_at)` |
| Overlap guards | partial uniques on active `source_run` per source, active task idempotency key |
| Lifecycle sweeps | `job (lifecycle_status, first_seen_at DESC)` |

Facet counts for the feed use one grouped query over `job_match ⋈ job_location/job_compensation` restricted to the user (≤ few thousand rows per user), so no materialized views are needed at the modelled load. If p95 exceeds target, add a per-user denormalized `job_match.facets jsonb` column (country codes, salary band, arrangement) with a GIN index.

## 12. Migration plan

Alembic revisions 0011–0022, expand → migrate → contract, backups enforced, reversible, validated by `db verify-v2`: [DATABASE_MIGRATIONS](../03-data/DATABASE_MIGRATIONS.md).

## 13. API contracts

`/api/v2`, cookie sessions + CSRF, cursor pagination, idempotency keys, rate-limit classes, error catalogue, 135 endpoints with ids `API-*`, JSON examples for key endpoints: [API_SPECIFICATION](../04-api/API_SPECIFICATION.md), [API_CONVENTIONS](../04-api/API_CONVENTIONS.md), [API_ERROR_CATALOG](../04-api/API_ERROR_CATALOG.md). `/api/v1` remains until the SPA migrates.

## 14. Authentication and authorization

- **First step (DEC-02.2, PRD-SEC-010):** security review of the existing auth code; high/critical findings fixed before new auth features.
- Identity sits behind an `IdentityProvider` port (in-house implementation; an external IdP can be added later without changing callers).
- Identity module: `register`, `verify_email`, `authenticate`, `start_password_reset`, `reset_password`, `change_password`, `revoke_session`. Passwords: existing scrypt format (N, r, p recorded; parameters raised over time with rehash-on-login). Sessions: 256-bit random id, sha256 stored, idle/absolute expiry, rotation.
- Authorization: handler access level (`public, user, verified_user, support, admin`) + resource scoping via `UserScope`. Admin writes require re-auth within 15 min.
- Self-hosted: `SingleUserIdentity` — the one user; login by username or email; no registration endpoints.
- Detail: [SECURITY_ARCHITECTURE](../08-security/SECURITY_ARCHITECTURE.md) §3, [ACCESS_CONTROL](../08-security/SECURITY_ARCHITECTURE.md#4-access-control).

## 15. Tenant isolation

```python
@dataclass(frozen=True)
class UserScope:
    user_id: UUID

class ApplicationRepository:
    def get(self, scope: UserScope, application_id: UUID) -> Application | None:
        return self.session.scalar(
            select(ApplicationRow).where(ApplicationRow.id == application_id,
                                         ApplicationRow.user_id == scope.user_id))

# per request / per task
with sessions.begin() as s:
    s.execute(text("SET LOCAL app.user_id = :u"), {"u": str(scope.user_id)})
    ...
```

RLS policy (migration 0013 for existing tables; the creating revision for every later U table; a guard in 0019 and a CI test verify none is missing) on every U table:

```sql
ALTER TABLE application ENABLE ROW LEVEL SECURITY;
ALTER TABLE application FORCE ROW LEVEL SECURITY;
CREATE POLICY application_owner ON application
    USING (user_id = current_setting('app.user_id', true)::uuid)
    WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
```

DB roles: `jobradar_app` (API, user-scoped tasks; subject to RLS), `jobradar_platform` (global collection/processing; no grants on U tables except `job_match` insert/update through a SECURITY DEFINER function that requires an explicit user id per row), `jobradar_migrator` (owner; migrations only). Cross-user operations (candidate selection for matching) run as `jobradar_platform` reading only `candidate_role`, `user_location_preference`, `user_employer_preference` and `app_user.status` via a read-only view `matching_interest` — the matcher never reads profiles across users except one user at a time inside a scoped transaction.

## 16. Resume-processing pipeline

Tasks `user.resume_scan` → `user.resume_extract` → `user.role_suggest`; sandboxed parsing subprocess (CPU 30 s, memory 512 MiB, no network); deterministic extractors + optional LLM assist with schema validation and source-substring grounding; draft profile with provenance; review/confirm; debounced rescore. Interfaces:

```python
class TextExtractor(Protocol):
    def extract(self, data: bytes, mime: str) -> ExtractedText: ...   # raises UnsafeDocument, NoText

class ResumeExtractor(Protocol):
    version: str
    def extract(self, text: ExtractedText, *, llm: LlmProvider | None) -> ResumeExtractionV1: ...
```

Detail: [RESUME_INTELLIGENCE](../05-intelligence/RESUME_INTELLIGENCE.md).

## 17. Employer-discovery pipeline

Existing `DiscoveryService` stages (harvest → probe → website → wikidata → score) become global tasks (`discovery.*` kinds on the `maintenance` queue) producing registry candidates and proposed sources; owner decisions become admin review; per-user employer relevance is optional. Detail: [EMPLOYER_DISCOVERY](../06-discovery/EMPLOYER_DISCOVERY.md).

## 18. Source adapter architecture

Adapter protocol with per-target fetch, `complete` flag, config schema, optional single-job check; SafeFetcher; per-host spacing across processes; error classes; last-good snapshot pointer. Detail: [SOURCE_ADAPTERS](../06-discovery/SOURCE_ADAPTERS.md).

Per-host spacing across workers:

```python
async def acquire_host_slot(conn, host: str, min_interval_s: float) -> None:
    key = stable_int64(f"host:{host}")
    await conn.execute("SELECT pg_advisory_xact_lock(:k)", {"k": key})       # serialize per host
    last = await conn.scalar("SELECT last_request_at FROM host_rate WHERE host=:h FOR UPDATE", {"h": host})
    wait = max(0.0, min_interval_s - (now() - last).total_seconds()) if last else 0.0
    if wait: await asyncio.sleep(wait)
    await conn.execute("INSERT INTO host_rate(host,last_request_at) VALUES(:h, now()) "
                       "ON CONFLICT (host) DO UPDATE SET last_request_at = now()", {"h": host})
```

(`host_rate` is a small platform table added with migration 0015.)

## 19. Job-ingestion pipeline

`process.source_run` parses retained payloads, validates, resolves employers, dedupes deterministically, normalizes, extracts, classifies, updates lifecycle, records `job_event`, and enqueues `match.job_batch` for new/changed jobs only. Detail: [DATA_NORMALIZATION](../03-data/DATA_NORMALIZATION.md).

Lifecycle update after a **succeeded** run:

```python
def apply_run(source: EmployerSource, run: SourceRun, listed_ids: set[str]) -> None:
    assert run.status == "succeeded"                         # J-1: only complete runs count
    for rec in records_for_source(source):
        if rec.source_job_id in listed_ids:
            rec.mark_listed(run)                             # last_listed_at, is_listed
            job = rec.job
            job.last_seen_at = run.finished_at
            if source.provider.kind == "ats":
                job.last_verified_at = run.finished_at
                transition(job, "open_verified", reason="listed")   # may emit 'reopened'
            elif job.lifecycle_status in ("stale", "discovered"):
                transition(job, "open_unverified", reason="listed")
        else:
            rec.absences.append(run.finished_at)
            if two_absences_12h_apart(rec.absences) and not listed_elsewhere(rec.job):
                transition(rec.job, "removed_from_source", reason="absent twice ≥12h")

def stale_sweep(now):                                        # maintenance task, hourly
    for job in open_jobs_whose_sources_failed_since(2 * refresh_interval):
        transition(job, "stale", reason="no successful observation")
```

## 20. Normalization

Field rules (title, location, arrangement, employment type, dates, compensation, skills, experience), change detection and reprocessing versions: [DATA_NORMALIZATION](../03-data/DATA_NORMALIZATION.md) §2–4.

## 21. Deduplication

Deterministic L1–L4 auto-merge; L5 fuzzy candidates for review only; never across employers; reversible merges. [DEDUPLICATION](../06-discovery/DEDUPLICATION.md).

## 22. Salary conversion

Parser → `job_compensation` rows; annualization factors; FX = latest snapshot on/before first-seen date; ECB + pegs; status per user floor. [SALARY_INTELLIGENCE](../05-intelligence/SALARY_INTELLIGENCE.md).

## 23. Geographic eligibility

Per-user country evidence ladder generalized from the India ladder; remote scope extraction; authorization/sponsorship rules. [GEOGRAPHIC_INTELLIGENCE](../05-intelligence/GEOGRAPHIC_INTELLIGENCE.md).

## 24. Matching algorithm

Candidate selection → eligibility → relevance (coverage-aware, conditional components) → preference fit → rank → template explanations; triggers and batching; write-skipping; cost model; calibration. [JOB_MATCHING_ENGINE](../05-intelligence/JOB_MATCHING_ENGINE.md).

```python
def evaluate(user: UserMatchContext, job: JobMatchView, cfg: ScoringConfig) -> MatchResult:
    elig = eligibility(user, job)                         # list of RuleResult
    comps = [c(user, job, cfg) for c in RELEVANCE_COMPONENTS]
    known = [c for c in comps if c.known]
    coverage = sum(c.weight for c in known)
    relevance = None if not known else round(100 * sum(c.weight * c.score for c in known) / coverage, 1)
    rel_adj = 50 if relevance is None else relevance * coverage + 50 * (1 - coverage)
    pref = preference_fit(user, job, cfg)
    rank = round(cfg.rank_relevance_weight * rel_adj + (1 - cfg.rank_relevance_weight) * pref.score, 1)
    return MatchResult(eligibility=combine(elig), relevance=relevance, coverage=coverage,
                       preference_fit=pref.score, rank_score=rank, band=band(relevance),
                       confidence=confidence(coverage, job.source_reliability),
                       explanation=explain(elig, comps, pref, job))
```

## 25. Scheduling

Scheduler leader loop (existing pattern) extended with: due employer sources, due digests, maintenance cron, permission-expiry checks, stale sweep, FX fetch, retention, backup verification. All enqueue tasks with idempotency keys derived from the due time. [BACKGROUND_WORKFLOWS](BACKGROUND_WORKFLOWS.md).

## 26. Background processing

Task queue claim:

```sql
WITH next AS (
  SELECT id FROM task
   WHERE queue = :queue AND status IN ('queued','retrying') AND run_after <= now()
   ORDER BY priority, run_after
   FOR UPDATE SKIP LOCKED
   LIMIT :batch)
UPDATE task t SET status = 'running', attempts = attempts + 1, started_at = now(),
                  locked_by = :worker, locked_until = now() + :lease
  FROM next WHERE t.id = next.id
RETURNING t.*;
```

Lease reclaim (scheduler, every minute): `UPDATE task SET status='retrying', run_after=now() WHERE status='running' AND locked_until < now()`. Workers heartbeat by extending `locked_until` every lease/3. Completion and the task's own side effects commit in one transaction where the side effect is a DB write; external side effects (Telegram/email sends) use the notification outbox so a retried task does not resend. Retry policy per kind (BACKGROUND_WORKFLOWS §3); after `max_attempts` → `dead` + alert.

## 27. Telegram architecture

Shared `Dispatcher`; transports `PollingTransport` (self-hosted) and `WebhookTransport` (SaaS); linking flows per mode; callback idempotency; per-chat and global send limiters; parity registry. [TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md).

## 28. Notification delivery

Outbox with dedupe keys and items; channels Telegram/email/web; quiet hours; caps; retries; suppression on block/bounce; digests per local time. [NOTIFICATION_SYSTEM](../07-integrations/NOTIFICATION_SYSTEM.md).

## 29. Error handling

| Layer | Rule |
|---|---|
| Domain | Raise typed domain errors (`ValidationFailedError`, `InvalidTransition`), never generic exceptions for expected cases |
| Application | Map to `AppError` subclasses with stable `code` (existing `application/errors.py`), extended per API_ERROR_CATALOG |
| API | Single exception handler → error envelope; 5xx logs with request id; no internals in responses |
| Tasks | Classify: retryable (network, 5xx, lock timeout, dependency unavailable) vs permanent (validation, permission, not found); permanent → `failed` immediately with reason |
| Adapters | Record-level errors become rejects; page-level errors make the run incomplete; never raise out of `parse` |
| Telegram | User-facing short message + request id; never stack traces |

## 30. Retry and idempotency

| Operation | Idempotency key | Retry |
|---|---|---|
| Collect | `collect:{source_id}:{due_at}` | 3 network retries inside fetch; task retry 2× with 5/30 min backoff |
| Process run | `process:{source_run_id}` | 3× |
| Match batch | `match:{sha256(sorted job ids)}:{scoring_version}` | 3× |
| User rescore | `rescore:{user}:{profile_version}:{prefs_revision}` | 3× |
| Notification send | `notification.dedupe_key` | NOTIFICATION_SYSTEM §4 |
| Webhook update | `update_id` | Telegram redelivers; we dedupe |
| API writes | `Idempotency-Key` header (24 h) | Client |
| Application events | `application_event.idempotency_key` (existing) | — |

## 31. Caching

- **HTTP:** static assets immutable with content hashes (existing Vite build); API responses `Cache-Control: private, no-store` for user data; public taxonomy/countries `max-age=3600`.
- **Application:** in-process LRU for taxonomy, skill aliases, country/region tables, scoring config (invalidated by version number checked every 60 s).
- **LLM:** `llm_cache` keyed by task, model, prompt version, input hash, and user id for private inputs (PRD-PRIV-002).
- **Sources:** conditional requests (`ETag`/`If-Modified-Since`) where providers support them; raw payload hash short-circuit (existing `(source_key, sha256)` unique).
- No Redis at launch; revisit if p95 feed latency needs it (SCALABILITY_AND_RELIABILITY §5).

## 32. Security

[SECURITY_ARCHITECTURE](../08-security/SECURITY_ARCHITECTURE.md) and [THREAT_MODEL](../08-security/THREAT_MODEL.md): sessions, CSRF, CORS (same-origin only; no CORS for the API), headers/CSP, SSRF (SafeFetcher), uploads, secrets, encryption, webhook verification, RLS, admin controls, supply chain.

## 33. Privacy

Data minimization in extraction; consent for AI processing; no paid AI calls until the provider is approved (PRD-PRIV-006); cost tracking and caps (OBSERVABILITY §8, ADR-V2-022); identifiers never in profile/logs; export/delete; processor DPAs; per-user LLM calls. [PRIVACY_AND_CONSENT](../08-security/PRIVACY_AND_CONSENT.md), [DATA_RETENTION](../03-data/DATA_RETENTION.md).

## 34. Compliance

Source governance and permission reviews; attribution; limited republication; counsel review; jurisdictional notes. [SOURCE_GOVERNANCE](../06-discovery/SOURCE_GOVERNANCE.md), PRIVACY_AND_CONSENT §6.

## 35. Observability

Structured logs (structlog, existing redaction), Prometheus-format metrics, error tracking with scrubbing, OpenTelemetry tracing for API → task chains (justified by multi-step async flows), dashboards and alerts, SLOs. [OBSERVABILITY](../10-operations/OBSERVABILITY.md).

## 36. Deployment

Self-hosted unchanged (launchd + Docker PostgreSQL); SaaS: starts lean (one container running all roles, smallest managed PostgreSQL, within ₹5,000/month, DEPLOYMENT_ARCHITECTURE §4 Stage A) and grows to a container platform with `api`, `scheduler`, `worker` roles, managed PostgreSQL with PITR, object storage, secret manager, CI/CD with migrations as a release step. [DEPLOYMENT_ARCHITECTURE](DEPLOYMENT_ARCHITECTURE.md).

## 37. Disaster recovery

SaaS RPO ≤ 15 min (PITR), RTO ≤ 4 h; monthly restore drills; self-hosted nightly encrypted backups with restore tests (existing). [INCIDENT_RESPONSE_AND_RECOVERY](../10-operations/INCIDENT_RESPONSE_AND_RECOVERY.md).

## 38. Performance considerations

Workload model and capacity plan in [SCALABILITY_AND_RELIABILITY](SCALABILITY_AND_RELIABILITY.md). Hot paths: feed query (indexed, per-user bounded), match upserts (write-skipping), candidate selection (index joins), ingestion parse (pure, CPU-bound; one worker handles the modelled 20k jobs/day with headroom).

## 39. Testing strategy

Both modes in CI; invariants with property tests; contract tests from OpenAPI; migration round trips; worker chaos; golden-set evaluations; security scans; load tests. [QA_STRATEGY](../09-quality/QA_STRATEGY.md), [TEST_PLAN](../09-quality/TEST_PLAN.md), [ACCEPTANCE_CRITERIA](../09-quality/ACCEPTANCE_CRITERIA.md).

## 40. Migration and rollout

1. **R0 (V2-1):** identity + isolation + renames on Amit's self-hosted instance first (he is the only production user). Upgrade rehearsal with a backup restore on the Mac before the real upgrade.
2. **R1 (V2-2…V2-4):** staging SaaS environment with invited users; self-hosted continues to get every release.
3. **R2 (V2-5):** official bot and notifications; private beta.
4. **R3 (V2-6):** public beta behind gates. Feature flags (`flags` in settings + per-user overrides) for estimated salary, LLM assist, email channel, Google sign-in.
5. `/api/v1` sunset after the SPA uses v2 (one release of overlap).

## 41. Architecture decisions and trade-offs

Twenty-three ADRs in [ARCHITECTURE_DECISION_RECORDS](ARCHITECTURE_DECISION_RECORDS.md). The three with the largest trade-offs:

| Decision | Gain | Cost |
|---|---|---|
| PG queue instead of Redis/Celery (ADR-V2-004) | No new infra; transactional enqueue | PG load; re-evaluate at ~300 tasks/s |
| Deterministic matching (ADR-V2-006) | Explainable, cheap, testable | Taxonomy maintenance; lower recall for unusual titles |
| Permission-gated sources (ADR-V2-012) | Legal safety, trust | Lower coverage of large employers on custom portals at launch |

## 42. Owner decisions and remaining approvals

The twelve questions were answered on 6 Dec 2026; see [OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md). What remains open is classed there as Deferred (hosting provider and region at V2-4, bot username and domain, plan prices) or Approval Required (paid AI provider, any paid infrastructure, repository visibility, counsel cost, payments). Engineering order is in [ENGINEERING_BACKLOG](../11-execution/ENGINEERING_BACKLOG.md). The UI walkthrough (DEC-10) was completed in writing on 6 Dec 2026; its results are in [UI_REVIEW_PREP](../01-product/UI_REVIEW_PREP.md) §6–§7.
