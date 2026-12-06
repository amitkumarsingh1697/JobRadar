# Baseline Report

| | |
|---|---|
| Date | 6 Dec 2026 |
| Code baseline | `main` at `5d7b31f` (PR #35, interim "other postings", deployed on Amit's Mac) |
| Environment | Cloud Linux container: Python 3.12 (uv, locked dependencies), PostgreSQL 16 (local service), Node 22.23, Playwright Chromium (headless) |
| Approved plan | [docs/product-v2](../product-v2/README.md): PRD, TDD, ADR-V2-001..023, ENGINEERING_BACKLOG, RELEASE_GATES, OWNER_DECISIONS (DEC-01..12, DEC-10.x) |

Everything marked **Executed** below was run in this environment and its output observed. Anything that could not be run here is listed under [Limitations](#6-limitations-of-this-baseline).

## 1. Repository and environment summary

| Area | What exists (verified against the code) |
|---|---|
| Layout | `backend/` (Python package `jobradar`), `frontend/` (React SPA, build committed into `backend/src/jobradar/interfaces/api/static/`), `docs/` (v1 phase docs, `product-v2/` plan), `tools/validate_docs.py`, `.github/workflows/ci.yml` |
| Git | Working tree clean; 39 commits; all merged through PRs #1–#35 |
| Backend | Python 3.12, FastAPI 0.165, SQLAlchemy 2.1, Alembic 1.20, psycopg 3, pydantic-settings, structlog, Typer CLI, httpx, python-telegram-bot-compatible client, Playwright (apply assist) |
| Architecture | Layered modular monolith: `domain` (pure) → `application` (services) → `infrastructure` (DB, sources, Telegram, Gmail, LLM, browser) → `interfaces` (API, CLI, Telegram bot). Four import-linter contracts enforce the layers and that sources reach the network only through `SafeFetcher` |
| Database | PostgreSQL 16, 45 tables, 10 Alembic migrations (`0001`…`0010`), single owner (`owner_account`), no `user_id` anywhere |
| Process model | One process (`jobradar api`): web API + SPA, in-process scheduler/worker threads with PG advisory-lock leadership, Telegram long polling; launchd on the Mac |
| Sources | 9 adapters: Greenhouse, Ashby, Lever, Workable (ATS); Remotive, Himalayas, RemoteOK, We Work Remotely (feeds); Hacker News "Who is hiring". Lever, Workable and HN stay off until a live probe passes |
| Auth | Single owner, username + password (hash), HttpOnly SameSite=Strict session cookie, CSRF header + same-origin check, failure rate limiter |
| Frontend | React 19, TypeScript strict, Vite 8, Tailwind 4, Radix, TanStack Query/Table, React Router 8; 14 Vitest tests |
| CI | One workflow: backend (ruff, ruff format, mypy strict, import-linter, pytest with coverage on PG 16, `alembic check`, pip-audit) and frontend (tsc, eslint, vitest, build, committed-build freshness) |
| Configuration | `Settings` (pydantic-settings, `JR_*` env vars or `.env`), secrets as `SecretStr`, data key file or `JR_DATA_KEY` |
| Health | `/healthz` (liveness), `/readyz` (database ping only), `jobradar doctor` (9 checks) |

## 2. Existing capabilities (must not regress)

Self-hosted personal edition, used daily by Amit (PRD-MODE-001, EDITIONS.md):

1. Discovery runs across the 9 sources, normalisation, dedupe (company + title grouping and URL hashing), listing-based verification where failures never close jobs, absence-based closure only after two complete fetches ≥ 12 h apart.
2. Eligibility (India ladder) and explainable 0–100 Match score with per-factor evidence and low-evidence warnings; versioned preferences.
3. Company catalog and company discovery (seeds, board detection, scoring, owner approval).
4. Application tracker (12 statuses, events, follow-ups, notes, idempotency keys).
5. Tailored materials (resume IN/US, cover letter) from approved claims via local Ollama with a provenance check; DOCX output.
6. Apply assist (Greenhouse/Lever/Ashby form fill, owner submits).
7. Gmail sync (alert parsing, application-status suggestions), Telegram bot with full command set incl. `/others` (DEC-10.10), schedules, nightly encrypted backups with restore test, retention purge, exports.
8. Web app at `127.0.0.1:8765` (Discover, Applications, Companies, Automation, Settings, Resume Studio, command palette).

## 3. Test and build results (Executed, 6 Dec 2026, before any change)

| Check | Command | Result |
|---|---|---|
| Lint | `uv run ruff check src tests migrations` | Pass (0 findings) |
| Format | `uv run ruff format --check src tests migrations` | Pass (155 files formatted) |
| Types | `uv run mypy` (strict) | Pass (104 source files, 0 issues) |
| Module boundaries | `uv run lint-imports` | Pass (4 contracts kept, 0 broken) |
| Backend tests | `uv run pytest --cov=jobradar` on PostgreSQL 16 | **1,120 passed**, 0 failed, 0 skipped, 1 warning; 230 s; line coverage 90 % |
| Migrations | `alembic upgrade head`; `alembic check`; `downgrade base`; `upgrade head` | Pass; no pending model changes; full round trip clean |
| Python dependency audit | `pip-audit --strict` on the locked runtime set | No known vulnerabilities |
| Frontend types | `npx tsc -b` | Pass |
| Frontend lint | `npx eslint .` | Pass |
| Frontend tests | `npx vitest run` | 14 passed (2 files) |
| Frontend build | `npx vite build` | Pass; committed static build is byte-identical (no diff) |
| npm audit | `npm audit` (all and `--omit=dev`) | 0 vulnerabilities |
| Docs | `python3 tools/validate_docs.py` | PASS: 0 errors, 0 warnings (57 files, 210 PRD requirements all traced to tests) |
| App start | `jobradar api --port 8799` (Telegram and LLM off) | Starts; `/healthz` 200; `/readyz` ready; SPA served (200) |

Known pre-existing warnings (not failures): Starlette's TestClient deprecation (`httpx2`), and the container's `UV_NATIVE_TLS` environment warning.

## 4. Technical risks and debt (from code inspection)

| # | Risk or debt | Impact on v2 | Where it is addressed |
|---|---|---|---|
| B-1 | No user model: singletons and owner-specific columns on shared `job`/`company` rows | Blocks SaaS entirely | V2-1 (0011–0014), V2-2 (0016 job split) |
| B-2 | India-specific eligibility and owner defaults in code | Wrong for other users | V2-2/V2-3 (EB-024, EB-043) |
| B-3 | In-process worker with in-memory task state | No horizontal scaling, lost work on crash | V2-2 (EB-022 PG task queue) |
| B-4 | Search and filtering in Python memory | Latency at SaaS scale | V2-4 (EB-048) |
| B-5 | CLI coverage 59 %, launchd helper 39 % | Regressions in rarely used commands | Raise as those commands change; not blocking |
| B-6 | Single 803 kB JS bundle (warning limit raised to 900 kB) | Slower first load on phones | V2-4 shell rebuild (code splitting) |
| B-7 | `/readyz` checked only the database | A server could report ready on an old schema after a partial upgrade | **Fixed in M0** |
| B-8 | No `JR_MODE`/`JR_ENV`; no configuration validation | SaaS work had no switch; misconfiguration found only at runtime | **Fixed in M0** (start-up checks, `jobradar config check`) |
| B-9 | The integration suite truncates every table of `JR_TEST_DATABASE_URL` with no guard | Pointing it at a real database would erase it | **Fixed in M0** (refuses names without `test`) |
| B-10 | No realistic dataset for migration rehearsal | v2 migrations could fail on real-shaped data | **Fixed in M0** (EB-002 builder) |

## 5. Documentation reconciliation

The orchestrator prompt uses generic file names; they map to the approved set as follows: `PRD.md` → [01-product/PRD](../product-v2/01-product/PRD.md); `TDD.md` → [02-architecture/TDD](../product-v2/02-architecture/TDD.md); `CURRENT_ARCHITECTURE`, `TARGET_ARCHITECTURE`, `DATA_MODEL`, `API_SPECIFICATION`, `TELEGRAM_BOT_SPECIFICATION`, `QA_STRATEGY`, `RELEASE_GATES`, `IMPLEMENTATION_ROADMAP`, `ENGINEERING_BACKLOG` and the ADRs exist under the same names in `docs/product-v2/`.

| # | Difference | Impact | Resolution (smallest safe) |
|---|---|---|---|
| R-1 | The prompt's milestone order (M1 auth + resume upload + export/deletion, M2 resume, M3–M5 discovery) differs from the approved roadmap (V2-1 identity, V2-2 discovery engine, V2-3 resume + matching, V2-4 experience, V2-5 bot/notifications/admin/export/deletion, V2-6 hardening) | Different delivery order | Follow the approved roadmap, whose critical path (identity → job/job_match split → resume → matching) is the dependency order the prompt allows. Each phase is delivered as several gated milestones. Mapping in [IMPLEMENTATION_STATUS §2](IMPLEMENTATION_STATUS.md#2-milestone-map). No doc change needed |
| R-2 | Prompt lifecycle names (New, Active, Updated, Possibly Closed, Closed, Reopened, Unverified) vs CANONICAL_DEFINITIONS §3 (`discovered`, `open_unverified`, `open_verified`, `stale`, `removed_from_source`, `closed`, `expired`; reopened is an event) | Naming only | Use the canonical states; CANONICAL §3 already maps "Unverified", "Verified" and "Reopened". No change |
| R-3 | Prompt application statuses include "Interested"; CANONICAL §9 uses stage (`saved`…`offer`) + outcome | Naming only | "Interested" = stage `saved`. No change unless Amit wants a separate stage |
| R-4 | Prompt says one official bot | Applies to SaaS only; self-hosted keeps Amit's own bot (EDITIONS, coordinator note) | No change |
| R-5 | Prompt default countries (IN, US, DE, UK, NL, CH, IE, CA, AU, SG, Nordics) | PRD-GEO-006 priority 1 = IN, US, DE, GB, NL, CH, IE, CA, AU, SG; Nordics (SE, DK, NO, FI) are priority 2; BD/PK not defaults | Consistent. No change |
| R-6 | The repository is public; DEC-09.2/09.4 say make it private before SaaS-specific code, no later than V2-4 | M0–M3 may stay public; M4 needs Amit's approval first | Tracked as EB-046 (Blocked: approval). Secret scanning added in M0 regardless (DEC-09.1) |

No conflict required an ADR change for M0.

## 6. Limitations of this baseline

- **Amit's Mac was not exercised.** launchd service, Docker Desktop PostgreSQL, his real data, his Telegram bot, Gmail OAuth and local Ollama cannot be reached from this environment. The Mac was last verified on 6 Dec 2026 after PR #35 (`/healthz` 200, doctor OK except a Gmail warning, per project notes).
- **No live network calls.** Source adapters were tested with recorded fixtures and in-memory transports only (`-m 'not live'`). No Telegram, Gmail or job-board request was made.
- **Apply assist** ran against served fixture pages in headless Chromium, not against Amit's installed Chrome.
- **SaaS mode does not exist yet**, so there is no SaaS baseline beyond the suite passing with `JR_MODE=saas` set.

## 7. Recommended implementation sequence

1. **M0 (V2-0):** repository readiness (this milestone).
2. **M1 (V2-1) identity and isolation**, in four gated steps: M1.1 auth security review (EB-010) + mode composition and edition boundary (EB-012..014); M1.2 identity tables and owner migration (0011, 0012); M1.3 `UserScope` + RLS and renames (0013, 0014, `db verify-v2`), rehearsed on the synthetic 20k database, then the Mac upgrade (EB-018); M1.4 SaaS registration/verification/reset behind `JR_MODE=saas` (EB-017).
3. **M2 (V2-2)** discovery engine; **M3 (V2-3)** candidate intelligence; **M4 (V2-4)** discovery experience (repository visibility and hosting approvals first); **M5 (V2-5)** official bot, notifications, admin; **M6 (V2-6)** public-beta readiness.
