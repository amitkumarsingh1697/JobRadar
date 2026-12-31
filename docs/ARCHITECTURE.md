# JobRadar — Architecture

Status: Phase 0 proposal. Companion docs: DATA_MODEL.md, API_CONVENTIONS.md, SECURITY.md, DEPLOYMENT.md, DECISIONS.md.

## 1. Shape: modular monolith, four app processes, one codebase

One Python package (`jobradar`) and one SPA (`web/`). The same Python image runs four roles selected by command. There is one source of truth (PostgreSQL).

```mermaid
flowchart LR
  subgraph Owner devices
    B[Browser / phone]
    TG[Telegram app]
  end
  subgraph Tailnet["Tailscale tailnet (private)"]
    TS[tailscale serve :443 HTTPS]
  end
  subgraph Host["Docker Compose host"]
    direction LR
    API[api: FastAPI / uvicorn, also serves built SPA]
    WRK[worker: Celery]
    SCH[scheduler: PG schedule loop]
    BOT[bot: python-telegram-bot long polling]
    PG[(PostgreSQL 16)]
    RD[(Redis: broker only)]
    VOL[(artifacts volume)]
  end
  EXT[(Job sources: ATS APIs, RSS, remote boards)]
  LLM[(LLM providers, optional)]
  TAPI[(api.telegram.org)]
  GM[(Gmail API, Phase 6)]

  B --> TS -->|127.0.0.1:8000| API
  TG <--> TAPI <-->|getUpdates / send| BOT
  BOT -->|in-process service layer| PG
  BOT -->|enqueue| RD
  API --> PG
  API -->|enqueue| RD
  SCH -->|claim due schedules| PG
  SCH -->|enqueue| RD
  RD --> WRK
  WRK --> PG
  WRK --> VOL
  API --> VOL
  WRK -->|egress allowlist + SSRF guard| EXT
  WRK --> LLM
  WRK -->|notification outbox rows| PG
  WRK --> GM
```

| Process | Image/cmd | Ingress | Egress | Notes |
|---|---|---|---|---|
| `api` | `jobradar api` (uvicorn) | published to host loopback `127.0.0.1:8000` only; Tailscale Serve fronts it | PG, Redis, artifacts | Authoritative HTTP interface. Also serves the pre-built SPA (`/` static, `/api/v1` JSON) so there is one origin, no CORS, and no extra web-server container (ADR-013). Sets security headers. |
| `worker` | `jobradar worker` (Celery) | none | PG, Redis, artifacts, internet (sources, LLM) | Runs pipeline stages, materials, exports. Writes notifications to the `notification` outbox; it never holds the Telegram token. |
| `scheduler` | `jobradar scheduler` | none | PG, Redis | Single active instance enforced by PG advisory lock. |
| `bot` | `jobradar bot` | none (long polling, outbound only) | PG, Redis, api.telegram.org | Integrates with the owner's existing BotFather-created bot. It is the only process that decrypts the Telegram token, which is entered in Settings and stored encrypted in PG. Hot-reloads when the integration config changes, delivers the notification outbox, and calls the shared service layer in-process with `Actor(kind=telegram, user_id=…)`. Idle (`not_configured`) until a token is saved. |
| `postgres` | postgres:16 | internal network only | none | Not published. |
| `redis` | redis:8 (or valkey:9) | internal network only | none | Not published; `requirepass`; no persistence needed beyond AOF-off (broker is rebuildable from PG). |

Why the bot calls the service layer in-process instead of HTTP: the spec requires shared domain logic and authorization on every action. In-process calls avoid a second credential (a bot→API token) while still going through the same `application` services, the same authorization check (`Actor` must be the linked Telegram ID) and the same audit log. The web UI uses HTTP because it is a browser. The CLI also calls the service layer in-process with `Actor(kind=cli)` (shell access to the host is the owner's credential).

## 2. Module boundaries and dependency rules

```
jobradar/
  domain/          pure models, value objects, scoring math, state machines. No I/O imports.
  application/     use-case services (RunService, JobService, ScheduleService, PairingService,
                   PreferenceService, MaterialsService, ExportService). Owns transactions + authz + audit.
  infrastructure/
    db/            SQLAlchemy models, repositories, Alembic migrations
    sources/       one module per adapter + registry; HTTP via net.safe_fetch only
    llm/           provider adapters, router, budget ledger, cache
    net/           safe_fetch (SSRF guard, redirects, size/type limits), rate limiter
    docs/          docxtpl rendering, LibreOffice check, openpyxl export
    telegram/      PTB application, handlers -> application services
    gmail/         (Phase 6)
    storage/       ArtifactStore (local volume, path-safe)
  interfaces/
    api/           FastAPI routers (thin: parse -> service -> serialize)
    cli/           Typer-style CLI (thin)
    worker/        Celery app + task wrappers (thin)
    scheduler/     schedule loop
  config/          pydantic-settings, secret-file loading
  observability/   structlog setup, redaction processor, Prometheus metrics
```

Rules (enforced with `import-linter` contracts in CI):
1. `domain` imports nothing from the project except `domain`.
2. `application` may import `domain` and *ports* (Protocol interfaces) it defines; concrete `infrastructure` is injected.
3. `interfaces/*` may import `application` and `config`, never `infrastructure.db` models directly.
4. `infrastructure/sources` may only reach the network through `infrastructure/net.safe_fetch`.
5. Nothing imports `interfaces`.
6. LLM calls happen only via `infrastructure/llm.LLMRouter`, which enforces budget and schema validation.

## 3. Pipeline (one Run)

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running: worker claims (SELECT … FOR UPDATE SKIP LOCKED)
  running --> succeeded
  running --> partial: ≥1 stage/source failed, others ok
  running --> failed: unrecoverable error
  running --> cancelling: user cancel
  cancelling --> cancelled: current stage checkpoint reached
  queued --> cancelled: user cancel before start
  running --> failed: heartbeat lost > timeout (reaper)
```

Stages execute in order inside one Celery chain; each stage persists a `run_stage` row (`pending→running→succeeded|failed|skipped`) with counts, duration, errors.

| # | Stage | Idempotency key | Retry | Timeout (default) | Failure effect |
|---|---|---|---|---|---|
| 1 | create_run | `runs.id` (+ partial unique index: one active run per schedule) | n/a | — | — |
| 2 | fetch (per source, concurrent ≤4) | `(run_id, source_key)` | 3× exp. backoff 2s→30s, full jitter; 429 honours Retry-After (cap 120 s) | 60 s/request, 5 min/source | source marked failed; run continues → `partial` |
| 3 | raw_store | `(source_key, payload_sha256)` | — | — | payload TTL 30 d |
| 4 | normalize | `(source_key, source_job_id)` | none (deterministic) | — | record rejected with reason |
| 5 | dedupe | canonical URL hash, `(source_key, source_job_id)` unique; fuzzy candidates → `dedupe_candidates` for review when score in grey band | — | — | — |
| 6 | eligibility | `(job_id, prefs_revision)` | — | — | `rejected` vs `uncertain` vs `eligible` |
| 7 | enrich (LLM, optional) | cache key = sha256(prompt_version, model, input_hash) | 2× bounded | 45 s/call | field stays `unknown`; never blocks run |
| 8 | score | `(job_id, prefs_revision, scoring_version)` | — | — | — |
| 9 | verify | `(job_id, check_date)` | 2× | 20 s | state per §7 rules |
| 10 | persist | upserts within one tx per job | — | — | — |
| 11 | materials (only selected) | `(job_id, profile_rev, template_ver, prompt_ver, model)` | 1× | 3 min | failure recorded, run continues |
| 12 | export | `(run_id, format)` | 1× | 60 s | — |
| 13 | notify | `(run_id, channel, message_kind)` in `notifications` table | 3× | 30 s | recorded as delivery failure, run unaffected |
| 14 | complete | — | — | — | totals, cost, duration |

Global run timeout: 30 min (configurable). Heartbeat every 15 s on `runs.heartbeat_at`; a reaper marks runs with heartbeat older than 2 min as `failed` (reason `worker_lost`) and releases the concurrency slot. Cancellation sets `runs.cancel_requested=true`; stages check it between sources/jobs (safe points). No task is killed mid-transaction.

Celery settings: `acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`, `visibility_timeout` > max task time. Because the PG `runs`/`run_stages` rows are authoritative, a lost broker message is recovered by the reaper/reconciler (queued > 5 min with no Celery task → re-enqueue once). Failed tasks are inspectable in the UI (Runs → failed stages) — this is the "dead-letter" view; no separate DLQ infrastructure.

## 4. Scheduling (ADR-003)

One authoritative store: `schedules` table (cron expression or friendly preset → stored as cron, IANA timezone default `Asia/Kolkata`, params JSON, `enabled`, `next_run_at` UTC).

Loop (`jobradar scheduler`, tick 20 s):
1. Acquire `pg_try_advisory_lock(<const>)` on a dedicated connection; if not acquired, sleep (another instance is leader).
2. `SELECT … FROM schedules WHERE enabled AND next_run_at <= now() FOR UPDATE SKIP LOCKED`.
3. For each: insert `runs` row (`trigger=schedule`, `schedule_id`) — the partial unique index `ux_runs_active_per_schedule` makes a duplicate insert fail → recorded as `skipped_overlap` in `schedule_events`. Compute next fire with croniter in the schedule's timezone (DST-safe via zoneinfo); update `next_run_at`; commit.
4. After commit, enqueue Celery `run_pipeline(run_id)`.
Missed fires while down: on start, if `next_run_at` is in the past by more than `misfire_grace` (default 1 h), skip to the next future time and record `missed`; otherwise run once (no catch-up storms).

## 5. LLM subsystem

> As built (31 Dec 2026): one provider at a time, chosen by the owner, with no router, no fallback model and a token limit instead of a money budget. See IMPLEMENTATION_STATUS §75. The design below is the original plan.

```mermaid
flowchart LR
  T[Task: extract_fields / classify_email / tailor_resume / cover_letter] --> R[LLMRouter]
  R -->|policy lookup| P[(llm_task_routes: task -> ordered model list)]
  R --> BL{Budget ledger: run cap & month cap}
  BL -->|over| X[Skip: field stays unknown / material not generated]
  BL -->|ok| C{Cache hit?}
  C -->|yes| OUT
  C -->|no| A[Provider adapter: anthropic / openai-compatible / gemini]
  A --> V[Pydantic schema validation + grounding checks]
  V -->|invalid| RT[1 repair retry then fallback model]
  V -->|valid| OUT[Result + usage + cost recorded]
```

- Deterministic first: salary regexes, location dictionaries, YOE patterns, seniority keywords. LLM is called only for fields still `unknown` and only for jobs that passed hard filters.
- Default routing (configurable, never hard-coded in code; stored in DB, seeded from `.env`): all tasks → the local Ollama endpoint (OpenAI-compatible), per the owner's fully-local $0 rule. Paid providers are supported by the adapter but disabled by default.
- Budgets: per-run and monthly caps default to **US$0** (local models cost nothing; any paid call is refused until the owner raises the cap). Pre-call estimate from token count × configured price; post-call actuals recorded in `llm_calls`. Prices live in `llm_models` config, editable in Preferences, with a "price last confirmed" date.
- Untrusted content is passed in a delimited data block with an instruction that it is data; outputs are schema-only (no free-form instructions executed); the LLM has no tools, no network, no secrets.
- Prompt versioning: prompts are files under `jobradar/infrastructure/llm/prompts/<task>/v<N>.md`; `prompt_version` recorded with every call and every generated artifact. Eval fixtures under `tests/fixtures/llm_eval/`.

## 6. Scoring model (summary; formulas in DATA_MODEL/DECISIONS ADR-012)

- Hard filters produce `eligible | rejected(reason) | uncertain(reason)`.
- **Fitness (0–100)** = Σ wᵢ·sᵢ over components with known scores, re-normalized over the weight of known components; `coverage = Σ w_known` is reported. If coverage < 0.6, Fitness is shown with a "low evidence" badge. Unknown never becomes 0.
- **Priority (0–100)** = 0.45·Fitness + 0.20·LocationTier + 0.10·Comp + 0.10·Freshness + 0.10·EligibilityCertainty + 0.05·CompanyPref (weights configurable, normalized). Unknown compensation scores a neutral 50, not 0. Unknown remote eligibility scores certainty 30 and sets `needs_review`.
- **Confidence (low/medium/high)** from evidence completeness × source reliability tier; separate from Fitness.

## 7. Verification

States: `verified_open, likely_open, unverified, temporarily_unavailable, restricted, closed`. Source-specific signals: ATS API presence (Greenhouse/Ashby/Lever list or single-job endpoint) = strongest; Himalayas single-job endpoint; HTML page checks only on employer domains, never on restricted sites. A single 403/429/5xx/timeout never yields `closed`; `closed` requires explicit evidence (ATS 404 on single-job endpoint + absence from list on two successful fetches ≥12 h apart, or explicit "no longer accepting" text). Recheck cadence: open jobs in Shortlisted/Applied every 48 h; others every 7 d; max 1 verification request per job per day.

## 8. Threat model

See SECURITY.md (STRIDE table, trust boundaries, SSRF policy, prompt-injection policy, secrets, auth). Trust boundaries in one line: **everything fetched from the internet, from email and from Telegram message text is untrusted; only the authenticated owner (session cookie / linked Telegram numeric ID / host shell) can cause state changes.**

## 9. Dependency map (runtime)

```mermaid
flowchart TB
  api --> application
  bot --> application
  cli --> application
  worker --> application
  scheduler --> application
  application --> domain
  application --> ports((ports))
  infrastructure_db -. implements .-> ports
  infrastructure_sources -. implements .-> ports
  infrastructure_llm -. implements .-> ports
  infrastructure_docs -. implements .-> ports
  infrastructure_sources --> net_safe_fetch
  infrastructure_llm --> budget_ledger
```

## 10. Repository layout (proposed)

```
jobradar/                      # repo root
├─ backend/
│  ├─ pyproject.toml  uv.lock
│  ├─ alembic.ini
│  ├─ src/jobradar/            # package tree as in §2
│  │  ├─ domain/ {jobs.py, scoring.py, eligibility.py, verification.py, statuses.py, claims.py}
│  │  ├─ application/ {runs.py, jobs.py, schedules.py, pairing.py, preferences.py, materials.py, exports.py, companies.py, auth.py, audit.py}
│  │  ├─ infrastructure/
│  │  │  ├─ db/ {models/, repositories/, migrations/}
│  │  │  ├─ sources/ {base.py, registry.py, greenhouse.py, ashby.py, lever.py, himalayas.py, remoteok.py, remotive.py, wwr.py, hn.py, manual.py}
│  │  │  ├─ net/ {safe_fetch.py, ratelimit.py}
│  │  │  ├─ llm/ {router.py, budget.py, cache.py, providers/{anthropic.py, openai_compat.py, gemini.py}, prompts/}
│  │  │  ├─ docs/ {render.py, templates/, libreoffice.py, xlsx.py}
│  │  │  ├─ telegram/ {app.py, handlers/, keyboards.py, formatting.py}
│  │  │  └─ storage/ {artifacts.py}
│  │  ├─ interfaces/ {api/, cli/, worker/, scheduler/}
│  │  ├─ config/  observability/
│  └─ tests/ {unit/, integration/, contract/, security/, fixtures/{sources/, emails/, jds/, llm_eval/}}
├─ web/                        # see SCREEN_SPECS §Frontend structure
├─ deploy/ {compose.yaml, compose.dev.yaml, .env.example, secrets/README.md}
├─ Dockerfile                 # multi-stage: node build of web/ -> python runtime image
├─ docs/                       # these Phase 0 documents
└─ .github/workflows/ci.yml
```
