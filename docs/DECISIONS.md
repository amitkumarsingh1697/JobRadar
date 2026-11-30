# JobRadar — Decision Record

Format: a decision table first, then short ADRs. "Approval?" means the owner should explicitly accept or change the decision before Phase 1. Every other decision follows the spec's locked default or is an implementation detail; it is listed for transparency and can still be overridden.

## Decision table

| ID | Decision | Spec default? | Rationale | Trade-offs | Evidence | Approval? |
|---|---|---|---|---|---|---|
| ADR-001 | Modular monolith; one Python image runs api / worker / scheduler / bot | Yes | Spec §3; simplest operable shape | Process roles share dependencies (bigger image) | — | No |
| ADR-002 | PostgreSQL authoritative; Redis only as Celery broker | Yes | Spec | Redis loss = re-enqueue from PG | — | No |
| ADR-003 | **Scheduler: small in-house PG scheduler** (schedules table + croniter + advisory-lock leader + `FOR UPDATE SKIP LOCKED`), not Celery beat | Spec says "choose one" | Single source of truth in PG; overlap guard via partial unique index; timezone per schedule; no second job store | ~200 lines of code we own and must test | sqlalchemy-celery-beat: 1 maintainer, "3 - Alpha", documented lag in picking up changes (PyPI page, verified). RedBeat is Redis-backed (contradicts spec). APScheduler 4 is still alpha (4.0.0a6 on PyPI) | **Yes** |
| ADR-004 | PostgreSQL **16** | Yes | Spec-locked; supported to 2028 | 17/18 are newer (18.7 and 19.0 on Docker Hub) | Docker Hub tags | Optional: say "use 18" to change |
| ADR-005 | Redis 8 (Valkey 9 as a drop-in alternative) | Yes (Redis) | Spec | Redis 8 licence includes AGPLv3 (no effect for private use); Valkey is BSD | Docker Hub tags; licence ASSUMED | No |
| ADR-006 | Telegram bot and CLI call application services in-process; web uses HTTP | Refines spec | Same domain logic + authz without a second credential | Bot container needs DB access | — | No |
| ADR-007 | Auth: single owner created by CLI; argon2id; server-side sessions; SameSite=Strict + double-submit CSRF; optional TOTP | Yes | Spec §11 | No password reset by email (CLI reset instead) | — | No |
| ADR-008 | **Telegram pairing: 128-bit deep-link code (10 min, single use) + mandatory confirmation in authenticated UI/CLI with check phrase**; CLI flow ships first (Phase 4) | Spec allows web or CLI | Possession + authenticated confirmation; no username trust | One extra click | Telegram deep-link rules verified (≤64 chars, base64url) | **Yes** |
| ADR-009 | Typeface **Geist** (self-hosted), Geist Mono for data | Spec "Geist preferred" | Tabular numerals, compact | — | npm `@fontsource-variable/geist` 5.3.0 | No |
| ADR-010 | Dark-only MVP; light mode deferred | Spec allows | Avoids delaying MVP; tokens ready | No light theme initially | — | No |
| ADR-011 | **TypeScript 5.9.3 (not 7.0) and TanStack Table 8.21.3 (not 9.x)** | Deviation from "latest" | typescript-eslint 8.74 peers TS <6.1; shadcn data-table recipe targets v8 (ASSUMED) | Not on newest majors | npm peerDependencies (verified) | **Yes (FYI)** |
| ADR-012 | Fitness = weighted mean over **known** components re-normalized, with coverage shown; Priority = bounded additive (0.45 Fit, 0.20 tier, 0.10 comp, 0.10 freshness, 0.10 eligibility certainty, 0.05 company pref) | Spec requires bounded/normalized | Unknown never 0; explainable | Re-normalization can overstate low-coverage jobs → "low evidence" badge below 60% coverage | — | **Yes** (weights) |
| ADR-013 | SPA served by the FastAPI container; no separate web server container | Refines spec ("web frontend" service "as needed") | One origin, no CORS, one less container | API image includes static assets | — | No |
| ADR-014 | Polling for run progress (2–5 s); SSE deferred | — | One user; simpler | Slight latency | — | No |
| ADR-015 | Kanban drag-and-drop deferred; status menus required | Spec says optional | Accessibility + scope | Less tactile | — | No |
| ADR-016 | LLM: thin in-house adapter (anthropic, openai-compatible incl. Ollama, google-genai), **no LiteLLM**; LLM optional; **default provider local Ollama; paid caps default $0** (owner rule 1 Dec 2026); models configurable in DB | Yes | Small dependency surface; full control of budget/validation | We maintain 3 adapters | PyPI versions verified; prices verified | **Yes** (caps) |
| ADR-017 | Type checker: mypy (strict) | Spec "mypy or pyright" | Ecosystem plugin support | Slower than pyright | PyPI mypy 2.4.1 | No |
| ADR-018 | Single DB driver psycopg 3 | — | One driver for sync/async | — | PyPI | No |
| ADR-019 | One active pipeline run at a time (configurable) | Refines spec | Avoids source over-fetching and race conditions | Manual run while a scheduled run is active gets 409 with link | — | No |
| ADR-020 | Artifacts on local Docker volume, metadata in PG; no object storage | Yes | Spec | Backup must include volume | — | No |
| ADR-021 | Gmail via Google Cloud **Personal** user type (or Internal for Workspace) | Refines spec | Avoids 7-day refresh-token expiry of Testing mode | One-time irreversible project setting | Google "Manage App Audience" (verified) | Phase 6 |
| ADR-022 | MVP sources: Greenhouse, Ashby, Lever (if probe passes), Himalayas, RemoteOK, Remotive, WWR, manual intake; HN + Workable + Adzuna in Phase 2 | Refines spec | Only GO sources | Limited Indian coverage until Gmail | SOURCE_FEASIBILITY | **Yes** |
| ADR-023 | Company discovery is a separate workflow (own runs/schedules/tables) on the same worker; never auto-approves | Owner's new requirement | Separation + safety | — | COMPANY_DISCOVERY | **Yes** |
| ADR-024 | Currency normalization uses owner-editable FX table (rate + date + source); optional daily reference-rate fetch evaluated in Phase 2 | Spec requires rate/date retained | Deterministic, auditable | Manual rates go stale (warning after 30 d) | ASSUMED source TBD | No |
| ADR-025 | Tooling: uv (Python), pnpm (web), Ruff, ESLint+Prettier | — | Fast, lockfiles | — | — | No |
| ADR-026 | Python 3.12 kept (3.13 possible later) | Yes | Spec | Security-only branch | Library support verified | No |
| ADR-027 | Phase order adjusted: Telegram pairing ships CLI-first in Phase 4; new Phase 2B for company discovery | Refines spec | Spec puts Telegram (4) before Web UI (5) | — | PLAN.md | **Yes** |
| ADR-028 | Backups: nightly `pg_dump` + artifacts tar, encrypted with `age`, GFS retention, monthly automated restore test | Spec requires | Simple, verifiable | Off-host copy is owner's choice | — | No |
| ADR-030 | **Telegram token entered in Settings → Integrations → Telegram**, validated with `getMe`, stored AES-256-GCM-encrypted in PG (key in a host secret file), decrypted only by the bot process, hot-reloaded without a restart; worker sends via a notification outbox; JobRadar never creates bots | Owner requirement (1 Dec 2026), replaces the earlier "token in a secret file" proposal | Matches the owner's workflow; no file editing on the host; rotation and disconnect from the UI | The token passes through the browser once (HTTPS, re-auth, write-only); DB holds ciphertext | TELEGRAM_SETUP §2 | Accepted per owner instruction |
| ADR-031 | Telegram is a first-class interface with full feature parity to the web UI (TELEGRAM_INTERFACE.md): capability registry + CI parity test, NL intents (deterministic first, local LLM to a closed schema, echo + confirm), async tasks with edited progress messages, documents as file attachments, web link only where Telegram can't | Owner requirement 1 Dec 2026 | Owner can run JobRadar entirely from the phone | More handler work in Phase 4 and every later phase | Owner instruction | Decided by owner |
| ADR-032 | Hosting: the owner's Mac (Apple silicon, Docker Desktop), kept plugged in with sleep disabled; Ollama runs natively on macOS (GPU), containers reach it at host.docker.internal | Owner choice 1 Dec 2026 | Local and $0 | Nothing runs while the Mac is fully off; Telegram keeps updates ≤ 24 h; schedules apply the misfire policy on wake | Owner decision card | Decided by owner |
| ADR-029 | Paid services (JSearch, SerpApi, Sentry, any paid LLM usage above caps) disabled until approved | Spec rule 10 | Cost control | — | Pricing verified for JSearch/SerpApi | Per service |

## ADR-003 — Scheduler implementation (detail)
**Context.** The spec requires PostgreSQL-backed persistent scheduling and forbids competing scheduler backends.
**Options.** (a) Celery beat + `sqlalchemy-celery-beat` 0.9.1; (b) Celery beat + RedBeat; (c) APScheduler 3 with SQLAlchemyJobStore; (d) in-house loop on our `schedules` table.
**Decision.** (d).
**Why.** (a) has a single maintainer, "3 - Alpha" status, no async driver support, and its README says changes are not picked up immediately; beat's own state would also sit alongside our run-concurrency rules. (b) stores schedules in Redis, which contradicts the spec. (c) introduces a second job store and executor model next to Celery; 3.x pickles jobs, and 4.x is still alpha. (d) keeps one table, applies our overlap constraint, and runs leader election with `pg_try_advisory_lock`.
**Consequences.** We write and test cron next-fire (croniter 7.0.0 + zoneinfo), misfire handling, leader lock and pause/resume. Tests are in TEST_STRATEGY §3.

## ADR-008 — Telegram pairing (detail)
**Alternatives considered.**
- Hard-coded `TELEGRAM_ALLOWED_USER_ID` in `.env`. Rejected: the spec says not to trust a user-supplied ID, and the owner would have to find their numeric ID by other means.
- First person to `/start` becomes owner. Rejected: a stranger could race the owner.
- Code typed **into** the web UI from the bot. Workable, but the code would then travel through Telegram first. Showing the code in the authenticated channel and confirming there is stronger.
**Decision.** As in TELEGRAM_SETUP §D. The check phrase protects against a leaked or shoulder-surfed link being claimed by someone else, because the owner sees the claimer's name and ID before confirming.

## ADR-012 — Scoring formulas (detail)
- `Fitness = 100 · Σ_{i∈K} wᵢ·sᵢ / Σ_{i∈K} wᵢ`, where K is the set of known components and sᵢ ∈ [0,1]; `coverage = Σ_{i∈K} wᵢ / Σ_all wᵢ`.
- `Priority = Σ vⱼ·pⱼ` with pⱼ ∈ [0,100] and Σ vⱼ = 1. Location tier map: T1 100, T2 85, T3 75, T4 70, T5 60, T6 45, T7 35, unknown 40. Comp: below floor 20, unknown 50, at floor 70, ≥1.3×floor 100 (linear between). Freshness: ≤48 h 100, decaying linearly to 40 at 30 d, 20 at 60 d. Eligibility certainty: confirmed 100, likely 70, unknown 30. Company pref: priority 100, approved 60, watch 60, none 50.
- All maps are part of `preference_revision.body` and versioned (`scoring_version`).

## Open decisions for the owner (summary)
**Phase 0 approved by the owner on 1 Dec 2026 (00:39 IST), together with all defaults below unless marked otherwise.**
1. Approve ADR-003 (in-house PG scheduler).
2. Approve ADR-008 (pairing flow).
3. Approve the scoring weights and maps in ADR-012, or adjust them.
4. ~~LLM caps and providers~~ Answered 1 Dec 2026: local Ollama only, $0. Still open: which Ollama models are pulled and how much RAM the machine has.
5. Approve the MVP source list (ADR-022).
6. Approve the company-discovery plan (ADR-023) and the new Phase 2B (ADR-027).
7. PostgreSQL 16 (spec) or 18.
8. ~~Profile facts~~ Answered 1 Dec 2026. Profile content comes from the owner's resume and cover letter. Notice period, compensation target and current CTC were supplied privately; they are entered into the profile database at setup and are never committed to Git (the repository is public).
