# Current Architecture (as built, commit `11c1300`)

> Status: **Assessment of the code on `main` at commit `11c1300` (5 Dec 2026)**. Source code was the primary reference; older docs in `docs/` were compared with it and differences are listed in §9.
>
> Evidence key used in every table:
> - **V-src**: implemented and verified by reading the source.
> - **V-test**: also exercised by a test that was executed during this assessment.
> - **Partial**: partly implemented (what is missing is stated).
> - **Incomplete**: code or a table exists but the capability is not usable end to end.
> - **Not implemented**.
> - **Runtime?**: present in code but behaviour needs a running system (live network, the owner's Mac) to confirm.

## 1. What was inspected and what was executed

| Area | Inspected | Executed |
|---|---|---|
| Backend `backend/src/jobradar/**` (≈24k lines Python, 4 layers) | All module headers, all ORM models, API routes, Telegram handlers, worker, scheduler, adapters, scoring, eligibility, verification, dedupe, preferences, auth, crypto, safe fetch, retention, backups | `uv run pytest tests/unit` → **599 passed** (6.4 s). Integration tests (301 test functions, need PostgreSQL 16) were **not** run here: no database in this container. CI runs them on every PR. |
| Migrations `backend/migrations/versions/0001…0010` | File list, revision chain, 0010 contents, `env.py` | Not executed |
| Frontend `frontend/src/**` (React 19, 70 files) | Router, nav, feature folders, design tokens, `package.json` | Not executed (CI builds and runs vitest) |
| CI `.github/workflows/ci.yml` | Full | Not executed here |
| Docs `docs/*.md`, README | Headings and the parts that describe behaviour | — |

Nothing was run against Amit's live instance. Live behaviour on the Mac (launchd, Ollama, Telegram polling, Gmail) is **Runtime?** unless a test covers it.

## 2. Technology inventory

| Layer | Technology (version from lock/manifest) | Notes |
|---|---|---|
| Language | Python 3.12 (`requires-python >=3.12,<3.13`) | uv-managed, `uv.lock` committed |
| Web/API | FastAPI 0.165, Uvicorn 0.55 | Serves JSON API under `/api/v1` and the built SPA from `interfaces/api/static` |
| ORM / migrations | SQLAlchemy 2.1.9, **Alembic 1.20.1** (10 revisions, ids `0001`…`0010`) | Naming convention on `MetaData`; `alembic check` in CI |
| Database | PostgreSQL 16 (Docker container on the Mac, port 5544 bound to 127.0.0.1) | JSONB and `text[]` used heavily; no extensions required today |
| Validation | Pydantic 2.14, pydantic-settings (`JR_` env prefix) | |
| HTTP client | httpx 0.28 behind `infrastructure/net/safe_fetch.py` | SSRF-safe fetcher (public IPs only, IP pinning, redirect re-validation, byte caps, retries with jitter) |
| Parsing | feedparser, defusedxml, selectolax, rapidfuzz, tldextract | |
| Scheduling | croniter + in-house PG scheduler (advisory lock leader) | **No Celery, no Redis** (PHASE4_REPORT) |
| Background work | In-process `Worker` (thread pool) inside `jobradar api` | Durable state in PG (`run`, `schedule`, `notification` outbox) |
| Telegram | Raw Bot API client (`infrastructure/telegram/client.py`), **long polling** thread | No webhook. Single owner-created bot. |
| Gmail | OAuth (read-only scope `gmail.readonly`), REST client | Single account |
| LLM | `OllamaClient` only (host allowlist `JR_LLM_ALLOWED_HOSTS`) | Used for tailored resumes; cover letters default to owner paragraphs |
| Documents | python-docx, openpyxl; LibreOffice optional for page counts | |
| Browser automation | Playwright 1.63 (apply assist, visible window, never submits) | |
| Crypto | `cryptography` AES-256-GCM with a host key file (`data/secrets/data_key`) | Telegram token, Gmail tokens, backups |
| CLI | Typer (`jobradar …`, ~90 commands) | |
| Frontend | React 19.3, React Router 8.5, TanStack Query 5 / Table 8, Tailwind 4.3, Radix UI, Sonner, Lucide, Vite 8, TypeScript 5.9, Vitest | Built bundle committed into the backend static folder |
| Quality | Ruff, mypy strict, import-linter (4 contracts), pytest + coverage, pip-audit, ESLint, tsc, vitest | All in CI |
| Deployment | launchd agent (`jobradar service install`) on macOS; PostgreSQL in Docker | No Compose file, no container image for the app |

## 3. Module structure (verified)

```
backend/src/jobradar/
  domain/          pure rules: scoring, eligibility, verification, dedupe, preferences, claims,
                   companies, materials, email, apply_assist, provenance, text, urls
  application/     services (use cases): runs, discovery, catalog, sources, probe, preferences,
                   materials, tracker, notifications, telegram, gmail, schedules, worker, auth,
                   audit, exports, backups, retention, doctor, apply_assist, intake, evaluation
  infrastructure/  db (models, session), sources (9 adapters), net/safe_fetch, llm, telegram client,
                   gmail, browser, enrich (robots, wikidata), docs rendering, crypto, pgtools
  interfaces/      api (FastAPI app + static SPA), telegram (bot loop, handlers), cli (Typer)
  config/          Settings (env JR_*)
  observability/   structlog + redaction
```

Import contracts enforced in CI: domain imports nothing outside itself (no SQLAlchemy/httpx); nothing imports `interfaces`; interfaces do not touch ORM models directly; source adapters reach the network only through `safe_fetch`. **This layering is the main asset to keep.**

## 4. Database schema inventory (45 tables, migration head `0010`)

Ownership today: every table is implicitly owned by the single owner. **No table has a `user_id`.** Three tables enforce single-row singletons with `CHECK (id = 1)`: `owner_account`, `telegram_bot`, `gmail_account`.

| Group | Tables | Classification for SaaS |
|---|---|---|
| Sources & runs | `source`, `run`, `run_stage`, `run_source`, `raw_payload`, `run_job` | Global (platform) — but `run` mixes global collection with per-user manual runs |
| Employers | `company`, `company_alias`, `company_domain`, `company_fact`, `company_snapshot`, `company_score`, `company_decision`, `company_merge_candidate`, `company_board`, `discovery_signal` | `company.status` (approved/blocked/suggested…) is the **owner's personal decision**, mixed into the global record. `company_score`/relevance are computed against one owner's preferences. Must split. |
| Jobs | `job`, `source_job_identity`, `source_observation`, `dedupe_candidate`, `verification_check` | `job` holds **user-specific columns**: `eligibility`, `eligibility_reasons`, `india_eligibility`, `location_tier`, `priority`, `current_score_id`, `review_state`. Must move to a per-user match table. |
| Scoring & prefs | `job_score`, `preference_revision` | Per-user in SaaS |
| Tracker | `application` (PK = `job_id`), `application_event` | Per-user; PK must become per user |
| Materials & profile | `profile_revision`, `claim`, `material`, `material_claim_ref`, `artifact`, `export` | Per-user |
| LLM | `llm_call`, `llm_cache` | Per-user attribution needed; cache key must include user scope for private inputs |
| Auth | `owner_account` (singleton), `web_session` | Replace with `app_user` + `user_identity` |
| Automation | `schedule`, `schedule_event` | Split: platform schedules vs user digest/search schedules |
| Telegram | `telegram_bot` (singleton), `telegram_pairing`, `telegram_link`, `notification` | Per-user accounts; bot config per deployment |
| Gmail | `gmail_account` (singleton), `email_message` | Per-user; self-hosted only at first (see ADR-V2-018) |
| Apply assist | `apply_assist_run` | Self-hosted only (needs a browser on the user's machine) |
| Audit | `audit_event` | Add `user_id` and tenant-scoped reads |

Key existing constraints worth preserving: `ux_job_canonical_url_hash` (deterministic dedupe), `source_job_identity (source_key, source_job_id)`, `ux_single_active_pipeline` and `ux_runs_active_per_schedule` (overlap prevention via partial unique indexes), `notification.dedupe_key UNIQUE` (idempotent outbox), `application_event.idempotency_key UNIQUE`, `job_score (job_id, prefs_revision, scoring_version) UNIQUE` (versioned scores).

## 5. API inventory (implemented, `/api/v1`, cookie session + CSRF)

| Domain | Endpoints (verified in `interfaces/api/app.py`) |
|---|---|
| Health | `GET /healthz`, `GET /readyz` |
| Auth | `GET /auth/csrf`, `POST /auth/session`, `DELETE /auth/session`, `GET /auth/me` |
| Dashboard | `GET /dashboard/summary` |
| Jobs | `GET /jobs`, `GET /jobs/counts`, `GET /jobs/{id}`, `POST /jobs/{id}/status` |
| Applications | `GET /applications` |
| Runs | `GET /runs`, `GET /runs/{id}`, `POST /runs`, `POST /runs/{id}/cancel`, `POST /discovery/runs`, `GET /tasks/{id}` |
| Materials | `POST /jobs/{id}/materials`, `POST /materials/{id}/review`, `GET /materials`, `GET /materials/{id}/download` |
| Apply assist | `GET/POST /jobs/{id}/apply-assist`, `GET /apply-assist`, `GET /apply-assist/{id}`, `POST /apply-assist/{id}/stop`, `GET /apply-assist/{id}/screenshot` |
| Schedules | `GET/POST /schedules`, `POST /schedules/preview`, `GET/PATCH/DELETE /schedules/{id}`, `POST /schedules/{id}/pause|resume` |
| Preferences | `GET/PATCH /preferences` |
| Companies | `GET/POST /companies`, `GET /companies/{id}`, `POST /companies/{id}/decision` |
| Telegram | `GET/DELETE /integrations/telegram`, `POST …/token`, `POST …/pairing`, `POST …/pairing/{id}/confirm|reject`, `POST …/unlink`, `POST …/test` |
| Gmail | `GET/DELETE /integrations/gmail`, `PUT …/filters`, `POST …/sync`, `GET /emails`, `GET /emails/{id}`, `POST /emails/{id}/accept|dismiss` |
| Other | `GET /profile`, `GET /sources` |

Error envelope `{"error":{code,message,request_id,details}}` is implemented. **Gaps:** `GET /jobs` has no real pagination (`next_cursor` is always `null`) and free-text `q` filters the top 500 rows in Python; there is no registration, password reset, resume upload, export/delete-account, or admin API.

## 6. Capability classification

| Capability | State | Evidence / note |
|---|---|---|
| Job ingestion from approved sources | **V-test** | 9 adapters with fixture tests (`tests/unit/test_adapters.py`); fetch/parse split |
| Greenhouse, Ashby adapters | **V-test**, live **Runtime?** | Enabled on the Mac per PHASE reports |
| Lever, Workable, Hacker News adapters | **V-test**; live probes passed 2 Dec (project notes) | `feasibility=go_verify` until probe |
| Himalayas, RemoteOK, Remotive, We Work Remotely | **V-test** | Aggregators: listing ≠ verification (`likely_open`) |
| Workday, SmartRecruiters adapters | **Not implemented** | |
| Normalization (title, location, salary fields, posted-at meaning) | **V-test** | `posted_at_kind` distinguishes original/last-updated/unknown |
| Deterministic dedupe (source identity, canonical URL hash) | **V-src** | Unique index |
| Fuzzy dedupe | **Partial** | Proposes `dedupe_candidate` ≥ 90 similarity; never auto-merges; owner review UI minimal |
| Job lifecycle / verification | **V-test** | 6 states; closure needs 2 absences ≥ 12 h apart or explicit text; failures never close |
| Eligibility (India-centric) | **V-test** | `india_eligibility` ladder; hard filters return eligible/rejected/uncertain; missing data never rejects |
| Scoring (Fitness, Priority, Confidence) | **V-test** | Coverage-aware weighted mean; versioned `job_score`; no LLM |
| Explanations | **V-src** | Components carry evidence strings; UI "Analysis" tab and Telegram `/why` |
| Company discovery (harvest → probe → website → Wikidata → score) | **V-test** | Never auto-approves; robots.txt respected via `enrich/robots.py` |
| Career portal / ATS detection | **Partial** | Greenhouse/Lever/Ashby/Workable embeds and token guesses; no Workday/SmartRecruiters |
| Source health | **Partial** | `source.health`, `consecutive_failures`, `run_source.error_kind`; no per-employer-board health dashboard or alerting rules beyond Telegram |
| Salary normalization | **Partial** | Period factors; FX from owner-entered table to **INR**; no USD base for all currencies, no FX history table, no base/total-comp split |
| Remote eligibility | **Partial** | India-only perspective (`india_eligibility`); single-region remote handling; no per-user country model |
| Resume upload and parsing (PDF/DOCX) | **Not implemented** | The profile is a hand-written YAML "claim profile" imported by CLI |
| Candidate profile | **Partial** | `ProfileSignals` in preferences (skills, core skills, domains, leadership, education) + approved claims; no extraction, no confidence or provenance per field |
| Role families | **Partial** | Hard-coded default families in `RoleTargets` (Java-centric, Amit's track) with keyword phrases; no taxonomy, no inference, no approval workflow |
| Role-based sections in UI | **Not implemented** | Discover has quick views and filters, not role sections |
| Tailored resumes / cover letters | **V-test** | Claim-cited; provenance validator rejects unsupported sentences |
| Application tracker | **V-test** | 12 statuses, events with idempotency keys, follow-ups |
| Gmail sync (read-only) and status suggestions | **V-test**; live **Runtime?** | Testing-mode 7-day re-consent (project notes) |
| Apply assist | **V-test** (headless fixtures) | Off by default, never submits, Greenhouse/Lever/Ashby only |
| Scheduling | **V-test** | Advisory-lock leader; misfire handling; overlap events |
| Notifications | **Partial** | Telegram outbox with `dedupe_key`; 1 msg/s; no email channel, no quiet hours, no digests (alerts are per run) |
| Telegram bot | **V-test** (fake Bot API) | 24 commands (§7); polling; one linked account; strangers refused |
| Natural-language Telegram intents (ADR-031) | **Not implemented** | Planned in docs only |
| Web auth | **V-test** | Single owner, scrypt hash, server-side sessions, CSRF double submit, login rate limit |
| Multi-user / tenant isolation | **Not implemented** | No `user_id` anywhere |
| Registration, password reset, email verification | **Not implemented** | Password reset is CLI only |
| Account export / deletion | **Partial** | Job exports (XLSX/CSV) and full encrypted backups exist; no per-user export or deletion |
| Audit log | **V-src** | `audit_event` written by services |
| Backups and restore tests | **V-test** | AES-GCM encrypted `pg_dump` + artifacts; GFS retention; restore verification |
| Data retention | **V-test** | `RetentionService` purges transient data (table in §8) |
| Observability | **Partial** | structlog with redaction; `jobradar doctor`; no metrics endpoint, no tracing, no alerting beyond Telegram |
| Subscription / usage limits | **Not implemented** | |
| Admin console | **Not implemented** | Owner is the admin; CLI covers operations |
| Landing page, onboarding | **Not implemented** | |

## 7. Telegram (implemented)

Commands registered in `interfaces/telegram/handlers.py`: `/status /run /runs /top /jobs /job /why /materials /docs /reviewed /assist /applications /schedules /companies /company /addcompany /discover /prefs /sheet /emails /email /gmail /unlink /help` (+ `/start <code>` pairing). Inline keyboards are used for status changes. Pairing: one-time deep-link code (10 min) **plus** confirmation in the authenticated web UI with a check phrase (ADR-008). The bot token is entered in Settings, validated with `getMe`, stored AES-256-GCM encrypted and hot-reloaded (ADR-030).

## 8. Scheduling, workers and retention (implemented)

- Default schedules: job search every 6 h, company discovery Sundays 07:00, Gmail hourly, backup 02:30 (Asia/Kolkata).
- Overlap prevention: partial unique indexes on active runs; scheduler leader via `pg_advisory_lock`.
- Crash recovery: runs left `running` are marked failed at start; queued runs survive restarts. In-memory task status (materials generation) is lost on restart.
- Retention: raw payloads 30 d, email excerpts 30 d, LLM cache 30 d, Telegram outbox 30 d, pairing codes 7 d, schedule events 90 d, backups 7 daily / 4 weekly / 6 monthly.

## 9. Documentation drift found (older docs vs code)

| Older doc says | Code does | Action |
|---|---|---|
| DECISIONS ADR-002/005: Redis as Celery broker | No Redis, no Celery (in-process worker) | ADR-V2-004 supersedes |
| DECISIONS ADR-007: argon2id, optional TOTP | scrypt (N recorded in hash); no TOTP | Keep scrypt (stdlib, upgradeable format); TOTP is a V2 item |
| DECISIONS ADR-009/010: Geist font, dark-only | Inter Variable; light and dark themes | Design system doc updated in INFORMATION_ARCHITECTURE §6 |
| API_CONVENTIONS: committed `openapi.json` + generated TS types with CI drift check; cursor pagination on `/jobs` | No `openapi.json` in repo; TS types hand-written in `frontend/src/lib/types.ts`; no cursor | V2 makes this real (API_CONVENTIONS v2) |
| ARCHITECTURE: separate process roles in containers | One process under launchd | Target architecture restores roles for SaaS only |

## 10. Assessment: what to keep, change, replace

| Keep (works, reuse) | Modify | Replace / add |
|---|---|---|
| Layered modular monolith + import contracts | `job` table split into canonical job + per-user `job_match` | Single-owner auth → multi-user identity |
| `SafeFetcher` (SSRF-safe network) | Scoring: generalize India-specific eligibility to per-user country model | Telegram long-polling single bot → official bot via webhook (SaaS) |
| Adapter protocol (fetch/parse split, capability, rate policy, fixtures) | Preferences: from Amit-specific defaults to neutral defaults + onboarding | YAML claim profile → resume upload + extraction (claims stay as the provenance model) |
| Verification state machine (failures never close) | FX: INR-based owner table → dated FX snapshots with USD base | In-memory task status → durable task table |
| Coverage-aware, versioned, explainable scoring | Company `status` → global registry status + per-user employer preference | Hard-coded role families → role taxonomy + inference |
| Notification outbox with `dedupe_key` | Schedules: platform collection schedules vs per-user digest schedules | Add: billing/entitlements, admin console, landing/onboarding |
| Encrypted backups with restore tests; retention service | `audit_event` + `llm_call` get `user_id` | Add: object storage for resumes (SaaS) |
| Telegram capability parity principle | Discover UI → role sections + grouping | |

## 11. Risks in the current code for a SaaS evolution

1. **Personal defaults in code.** `RoleTargets.families`, `LocationTiers` (Noida, Gurugram, NCR) and INR floors encode one person's search. They must become per-user data with neutral defaults, or every SaaS user inherits Amit's targeting.
2. **User-specific columns on shared rows** (`job.priority`, `job.eligibility`, `company.status`). A naive "add user_id" migration would duplicate jobs per user, which the brief forbids.
3. **Single-process worker.** Fine for one user; for SaaS a crash takes down API, scheduler, bot and workers together, and the thread pool caps throughput.
4. **Search in Python memory** over the top 500 rows: correct for one user, wrong at SaaS scale.
5. **Gmail read-only scope** is a Google *restricted* scope; a public app needs Google verification and a recurring third-party security assessment before it can serve other users (see THIRD_PARTY_INTEGRATIONS).
6. **Apply assist** drives a browser on the user's own computer; it cannot run as a hosted SaaS feature without a desktop component.
