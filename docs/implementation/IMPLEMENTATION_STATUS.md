# Implementation Status

Where the v2 implementation stands, milestone by milestone. A milestone is complete only when all five gates below pass; otherwise it stays open with its remaining work listed.

Related: [BASELINE_REPORT](BASELINE_REPORT.md) · [REQUIREMENT_TRACEABILITY](REQUIREMENT_TRACEABILITY.md) · [TEST_EXECUTION_REPORT](TEST_EXECUTION_REPORT.md) · [KNOWN_ISSUES](KNOWN_ISSUES.md) · [DEPLOYMENT_RUNBOOK](DEPLOYMENT_RUNBOOK.md) · [CHANGELOG](CHANGELOG.md) · [DEVELOPMENT_GUIDE](DEVELOPMENT_GUIDE.md)

## 1. Summary

| Milestone | Phase | Objective | Status |
|---|---|---|---|
| M0 | V2-0 | Repository readiness and engineering foundation | **Complete** (gates A–E pass; see §3) |
| M1 | V2-1 | Identity and isolation (accounts, `user_id`, RLS, SaaS auth) → R0, Gate 1 | Built: M1.1–M1.5c (§4–§6e). Gate 1 review §8: six of eight criteria pass; G1-3 waits for 48 h of observation and Amit's sign-in check; G1-4 has one known exception (KI-10, fixed in M2.2). Mac at 0014a since 7 Dec 2026 |
| M2 | V2-2 | Discovery engine (source governance, task queue, job/job_match split, lifecycle, salary and location parsing) | In progress: M2.1 (§10), M2.2a (§11), M2.2b (§12), M2.3a (§13), M2.3b (§14), M2.3c (§15), M2.4a (§16) and M2.4b (§17) complete; plan §9 |
| M3 | V2-3 | Candidate intelligence (resume pipeline, taxonomy, per-user matching) → Gate 2 | In progress: plan §22; M3.1 role taxonomy and job classification (§23, Mac at 0017c), M3.1b tuning (§24, deployed), M3.2a resume reading (§25) |
| M4 | V2-4 | Discovery experience (new shell, feed, search, job detail, applications reshape) → R1 alpha | Not started; needs approvals EB-045, EB-046 first |
| M5 | V2-5 | Official bot, notifications, admin, export and deletion → R2 beta | In progress (M5.1 export and deletion, M5.2 inbox and delivery settings, M5.3 digests, M5.4a operator health) |
| M6 | V2-6 | Public beta readiness → R3, Gate 6 | Not started |

## 2. Milestone map

Milestones follow the approved roadmap phases ([IMPLEMENTATION_ROADMAP](../product-v2/11-execution/IMPLEMENTATION_ROADMAP.md)), because its critical path is the dependency order. The orchestrator prompt's milestones land here:

| Prompt milestone | Delivered in |
|---|---|
| 0 Repository readiness | M0 |
| 1 SaaS foundation, multi-user (auth, sessions, tenant isolation, roles, audit) | M1 |
| 1 (part) Resume upload, replacement, deletion | M3 (upload pipeline, EB-030, EB-038) |
| 1 (part) Account deletion and data export | M5 (EB-055) |
| 2 Resume intelligence and career profile | M3 |
| 3 Employer discovery and source registry | M2 (registry, governance) and M5 (employer suggestions) |
| 4 Job collection and source integrations | M2 |
| 5 Canonical jobs and deduplication | M2 (job split, lifecycle) and M4 (EB-074 duplicate postings) |
| 6 Geography, compensation, preferences | M2 (parsing, FX, EB-024) and M3 (per-user preferences) |
| 7 Personalized matching | M3 (EB-036) |
| 8 Web application | M4 |
| 9 Application tracking | M4 (stage + outcome reshape) |
| 10 Telegram companion (official bot) | M5 (self-hosted commands may land in M4, EB-072) |
| 11 Background processing and notifications | M2 (queue, EB-022) and M5 (digests, alerts) |
| 12 Administration and operations | M2 (admin source APIs) and M5 (console) |

Large phases are delivered as several gated sub-milestones (M1.1, M1.2, …), each its own pull request.

## 3. M0 — Repository readiness and engineering foundation

| | |
|---|---|
| Objective | Prepare the repository for safe, incremental v2 work without changing the product |
| Planned backlog items | EB-001 (done earlier), EB-002, EB-003, EB-004; plus prompt items M0-A..F (traceability) and early parts of EB-012 and EB-019 |
| Implemented | `JR_MODE` and `JR_ENV`; configuration validation with `jobradar config check`, a refusal before `jobradar api` starts on errors, and a doctor "Config" line; SaaS mode refused until V2-1; readiness checks the schema head; integration-suite database guard; synthetic 20k-job instance builder; CI: both modes, docs validation, migration round trip, config check, npm audit, secret scan; `.env.example`; developer guide; implementation tracking documents |
| Files changed | `backend/src/jobradar/config/settings.py`, `config/validation.py` (new), `application/doctor.py`, `bootstrap.py`, `interfaces/api/app.py`, `interfaces/cli/main.py`; tests `unit/test_config_validation.py` (new), `integration/test_synthetic_instance.py` (new), `integration/test_api.py`, `test_cli.py`, `test_doctor.py`, `conftest.py`; `tests/fixtures/synthetic_instance.py` (new); `.github/workflows/ci.yml`; `backend/.env.example` (new); `README.md`; `docs/implementation/*` (new) |
| Database changes | None (no migration) |
| API changes | `/readyz` now also returns `checks` and answers 503 `dependency_unavailable` when the schema is behind the code. `/healthz` unchanged. No `/api/v1` change |
| Tests executed | See [TEST_EXECUTION_REPORT](TEST_EXECUTION_REPORT.md) |
| Known issues | [KNOWN_ISSUES](KNOWN_ISSUES.md) KI-1..KI-4 (Medium and Low only) |
| Security | SaaS cannot start by accident (a single-owner server must never be exposed as multi-user); SaaS production rules (secure cookies, https origin, no loopback DB, data key from a secret store, no personal-edition settings, no LLM before a provider is approved) are checked now; secret scanning on every PR; config messages never echo secret values (tested) |
| Documentation | This folder; README configuration and development sections |
| Remaining work | None for M0. Tagging `v1-final` at `5d7b31f` (roadmap V2-0 task) is done after merge |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Every M0 item works end to end: `jobradar config check` and `jobradar api` refusal (CLI tests), `/readyz` schema check (API tests), synthetic builder (integration test and a 20k build) |
| B Quality | Pass | Full suite in both modes, lint, format, mypy strict, import contracts, migration round trip, frontend checks and build, docs validation (TEST_EXECUTION_REPORT) |
| C Security | Pass | No new endpoint or data path; SaaS start-up refused; secret-free messages tested; secret scanning added. No open critical or high issue |
| D Documentation | Pass | Baseline, traceability, test report, status, known issues, runbook, changelog, developer guide; README updated. PRD/TDD unchanged and still accurate |
| E Operational | Pass | Readiness reflects schema state; doctor shows configuration problems; self-hosted deployment needs no action (no migration, defaults unchanged); rollback = previous commit (DEPLOYMENT_RUNBOOK) |

## 4. M1.1 — Auth security review, identity port, edition boundary

| | |
|---|---|
| Objective | Review today's authentication before building new auth (DEC-02.2), put identity behind a port, and make the SaaS edition unable to reach personal-only features |
| Backlog items | EB-010 (Tests Passing), EB-011 (Tests Passing), EB-012 and EB-013 (In Progress: API and bot parts done) |
| Implemented | [AUTH_SECURITY_REVIEW](../product-v2/08-security/AUTH_SECURITY_REVIEW.md): no critical or high findings; fixed F-1 (scrypt N raised to 2^17 with rehash at next sign-in), F-2 (a new sign-in revokes the browser's previous session), F-3 (sign-out issues a new CSRF token). `IdentityProvider` port with `OwnerIdentity`; the API authenticates through it. Capability registry (12 capabilities with edition, layer, API routes, bot commands and buttons); the API answers personal-only routes with `404 not_available_in_mode` in SaaS before anything else runs; `/auth/me` returns `mode` and the offered capabilities; the bot's menu, `/help`, commands and buttons follow the edition |
| Files changed | `application/auth.py`, `application/capabilities.py` (new), `application/identity.py` (new), `bootstrap.py`, `interfaces/api/app.py`, `interfaces/telegram/handlers.py`, `interfaces/telegram/bot.py`; tests `integration/test_editions.py` (new), `test_api.py`, personal-edition suites marked `personal`; `tests/conftest.py`; `pyproject.toml` (marker); `docs/product-v2/08-security/AUTH_SECURITY_REVIEW.md` (new), `SECURITY_ARCHITECTURE.md` §3.1 |
| Database changes | None. The owner's stored password hash is rewritten with the stronger parameters at the next successful sign-in (no migration) |
| API changes | `/auth/me` gains `mode` and `capabilities` (additive). New error code use: `404 not_available_in_mode` (already in API_ERROR_CATALOG). Sign-out now also sets a fresh `jr_csrf` cookie |
| Tests | 1,194 passed in each mode (+46 since M0); domain + application coverage 95 % |
| Security | No open critical/high. F-4..F-7 apply to SaaS sign-in only and block it until fixed (M1.5) |
| Remaining | Brand settings and SPA navigation from capabilities (done in M1.2, §5) |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Boundary enforced on API and bot (39 tests); identity port in use by every authenticated route |
| B Quality | Pass | Full suite in both modes, lint, format, mypy strict, import contracts |
| C Security | Pass | Review done; self-hosted findings fixed with regression tests; SaaS-only findings tracked and SaaS start-up still refused |
| D Documentation | Pass | Review document, SECURITY_ARCHITECTURE update, traceability, status, test report, changelog |
| E Operational | Pass | No migration; Mac deploy is pull and restart; the owner signs in once to upgrade the hash (DEPLOYMENT_RUNBOOK) |

## 5. M1.2 — Brand settings and navigation from capabilities

| | |
|---|---|
| Objective | Make the brand configuration, not code (DEC-05.1, PRD-MODE-006), and build the web app's navigation from what the edition offers (PRD-MODE-005) |
| Backlog items | EB-014 (Tests Passing); EB-013 (Tests Passing for the API, bot and web app; the Playwright `personal` extra waits for the SaaS image in M4) |
| Implemented | `config/brand.py`: `JR_BRAND_NAME`, `_URL`, `_SUPPORT_EMAIL`, `_BOT_USERNAME`, `_LOGO_PATH`, each checked (name without markup, https URL, email, Telegram bot username, PNG/JPEG/WebP logo up to 256 KB checked by content, no SVG). A bad value falls back to the default; `config check` reports it (warning self-hosted, error SaaS). The brand reaches the tab title (escaped, server-side), sign-in page, sidebar, bot replies and `/help`, Telegram link/test messages, run reports and the OpenAPI title. Public `GET /brand` and `GET /brand/logo`; `/auth/me` returns `brand`. The SPA reads capabilities from `/auth/me`: sidebar, mobile bar, command palette, shortcuts, settings sections, Email updates tab, Resume Studio, tailored documents and apply assist appear only when offered; their queries are not even sent otherwise. Messages that needlessly named the product were reworded neutrally |
| Files changed | Backend: `config/brand.py` (new), `config/settings.py`, `config/validation.py`, `application/capabilities.py` (core routes), `application/exports.py`, wording in `apply_assist.py`, `discovery.py`, `intake.py`, `runs.py`; `bootstrap.py`, `interfaces/api/app.py`, `interfaces/telegram/handlers.py`, `interfaces/cli/main.py`. Frontend: `lib/capabilities.ts` (new), `lib/queries.ts`, `lib/types.ts`, `components/shell/*`, pages that hold personal-only parts; committed build. Tests: `unit/test_brand.py`, `integration/test_brand.py`, `src/lib/capabilities.test.ts` (new) |
| Database changes | None |
| API changes | Additive: `GET /api/v1/brand`, `GET /api/v1/brand/logo` (public, no personal data), `brand` in `/auth/me` |
| Tests | 1,222 passed in each mode (+28); frontend 19 tests (+5); browser check of both editions (below) |
| Security | Brand values are validated and escaped; logo limited to raster types checked by magic bytes and served with `nosniff` and the strict CSP; the public endpoint exposes only brand fields |
| Remaining | Mode-specific copy in Settings → Account (Mac terminal commands) is reworked with SaaS accounts in M1.5 |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-MODE-07: brand in API, page title, bot, alerts, reports (`test_brand.py`). Browser check: self-hosted shows all 7 nav items, 7 settings sections, Email updates; SaaS (served with a test build, still refused by `config check`) shows 6 nav items without Resume Studio, 5 settings sections, and redirects `/resumes`, `/settings/apply`, `/applications/inbox`, with no request to a personal-only endpoint |
| B Quality | Pass | Full suite in both modes, ruff, format, mypy strict, import contracts, tsc, eslint, vitest, build |
| C Security | Pass | Input validation and fallback for every brand value; no new private data exposed; boundary still enforced server-side |
| D Documentation | Pass | README and `.env.example` brand rows, status, traceability, test report, changelog, runbook |
| E Operational | Pass | No migration, no required setting; defaults identical to today; Mac deploy is pull and restart |

## 6. M1.3 — Identity foundation (migrations 0011, 0012)

| | |
|---|---|
| Objective | Give the schema users without changing how the personal install behaves: the owner becomes user 1 and every user-owned row can name its user (DATABASE_MIGRATIONS 0011, 0012) |
| Backlog items | EB-015 (In Progress: 0011/0012 done; 0013, 0014, `db verify-v2` in M1.4) |
| Implemented | 0011: `app_user`, `user_identity`, `email_token`, `user_consent`, `api_idempotency`; `web_session.user_id` (FK, index) and `ip_prefix`; owner backfilled as user 1 (admin, same scrypt hash, timezone from the owner's schedules). 0012: nullable `user_id` on 15 user-owned tables plus `company_decision` and `llm_call`, backfilled with the owner where it is the owner's; `audit_event` gains `user_id`, `actor_user_id`, `ip_prefix`, `request_id`. Code: `owner_account` stays the sign-in source; every change is mirrored to the user and identity in the same transaction; sessions carry `user_id`. `db upgrade` refuses an existing database past 0011 without a backup verified within 24 h (`--i-have-a-backup` overrides). Backup commands write their audit rows with schema-independent SQL so they work on the previous schema (found in the rehearsal) |
| Files changed | `migrations/versions/20261207_0011_identity_foundation.py`, `20261207_0012_user_scope_expand.py` (new); `infrastructure/db/models.py`; `application/auth.py`, `audit.py`, `backups.py`; `interfaces/cli/main.py`; `frontend/src/lib/types.ts`; tests `integration/test_migrations_v2.py` (new); docs DATABASE_MIGRATIONS §9 |
| Database changes | 0011 and 0012, expand only, reversible (downgrade restores identical data, tested) |
| API changes | Additive: `session.user_id` in `/auth/me` |
| Tests | 1,230 passed in each mode before the rehearsal fix; then the 9 migration and 11 backup tests again (20 passed); CI runs the full suite in both modes on the PR |
| Rehearsal | 20,605-job synthetic database built at 0010 with the previous release: refused without a backup; real `backup create` + `verify`; upgrade 0010→0012 in 1.5 s; row counts identical (audit +3 rows from the backup commands); content checksums of job, application, company_score, preference_revision identical; owner is user 1 with the same hash; 0 user-owned rows without `user_id`; downgrade to 0010 in 0.8 s with identical checksums; re-upgrade 0.7 s |
| Security | No new endpoint. Password hash copied verbatim, never re-derived. Email tokens store only SHA-256 |
| Remaining | M1.4: 0013 (NOT NULL, FKs, per-user uniques, RLS, DB roles), 0014 renames, `db verify-v2`, writers set `user_id`, Mac 48 h observation |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-MIG-01/02/03/05/06 in `test_migrations_v2.py`; sign-in unchanged; rehearsal on 20k |
| B Quality | Pass | Lint, format, mypy strict, import contracts, `alembic check` clean; suites in both modes |
| C Security | Pass | Same hash, no secrets in migration output; backup is mandatory before the upgrade |
| D Documentation | Pass | DATABASE_MIGRATIONS §9, runbook M1.3 row and upgrade steps, development guide, README, status, traceability, test report, known issues KI-7/KI-8, changelog |
| E Operational | Pass | Backup guard; rollback = previous commit + `alembic downgrade 0010` (tested on 20k) |

## 6a. M1.4a — Per-user isolation (migration 0013)

| | |
|---|---|
| Objective | Every user-owned row belongs to exactly one user, and the database itself refuses to show or accept another user's rows (ADR-V2-008, DATABASE_MIGRATIONS 0013) |
| Backlog items | EB-015 (0013 done; 0014 and `db verify-v2` in M1.4b), EB-016 (In Progress: scope plumbing and RLS; explicit `UserScope` repositories come with the M2/M3 rewrites), EB-018 (In Progress) |
| Implemented | `infrastructure/db/scope.py`: every transaction on an app engine, ORM or Core, sets `app.user_id` (transaction-local) to the request's user, or to the fallback: the owner (self-hosted) or the only user (SaaS until M1.5; with two or more users unscoped work sees nothing). New ORM rows of user-owned tables are stamped with that user; the four Core inserts pass it explicitly. The API scopes each request from the signed-in session. Self-hosted bootstrap makes sure an owner exists (a placeholder that setting the password adopts). 0013: backfill again (placeholder owner if data exists without one), `user_id NOT NULL` + FK (cascade) + index on the 15 user-owned tables and `web_session`; FK (set null) + index on `company_decision`, `llm_call`; preference/profile revision numbers, current preference, approved profile and company scores unique per user; RLS policy `user_isolation` on the 15 tables. `jobradar doctor` gains "Data isolation": skipped in the single-user edition, FAIL in SaaS when the app's role would bypass RLS |
| Deviations | (1) RLS is **enabled, not forced**, and no `jobradar_app` role is created by the migration: table owners, superusers and `BYPASSRLS` roles bypass it, so migrations and `pg_dump` backups keep working (forcing broke `pg_dump` for non-superuser owners, found by the backup tests). SaaS instead connects as a role that owns nothing; the doctor check enforces that. (2) Isolation is enforced by the scope plumbing plus RLS rather than by rewriting every repository to take a `UserScope` now; repositories adopt it as M2/M3 rewrite them. (3) Identity tables have no RLS: sign-in must look a user up before any scope exists |
| Files changed | `infrastructure/db/scope.py` (new), `session.py`, `models.py` (`USER_OWNED`, FKs, uniques); `bootstrap.py`; `application/auth.py` (`ensure_owner`), `doctor.py`, `discovery.py`, `gmail.py`, `notifications.py`; `interfaces/api/app.py` (request scope); `migrations/versions/20261207_0013_user_scope_enforce.py` (new); tests `integration/test_isolation.py` (new), conftest, doctor, retention, migrations |
| Database changes | 0013: constraints, indexes, policies; no data changes except the repeated backfill. Reversible (downgrade tested; only safe while one user owns data) |
| API changes | None |
| Tests | 1,240 passed in each mode (self-hosted and SaaS legs run one after the other) |
| Rehearsal | 20k synthetic database at 0012: upgrade to 0013 in 0.8 s, row counts identical, 0 rows without `user_id`; downgrade to 0012 in 0.7 s; re-upgrade 0.8 s |
| Security | Fails closed: no user means user-owned tables look empty and writes are refused. Policies tested as a role that owns nothing (TC-ISO-01..05) |
| Remaining | M1.4b: 0014 renames (incl. `telegram_link` → `telegram_account` with its owner column), `db verify-v2`; Mac upgrade to 0013/0014 with a verified backup and 48 h observation |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-ISO-01..06 in `test_isolation.py` and `test_doctor.py`; whole suite unchanged in behaviour |
| B Quality | Pass | Lint (`ruff check src tests migrations`), format, mypy strict, `alembic check` clean; both suites |
| C Security | Pass | RLS on every user-owned table (test lists them against `USER_OWNED`); cross-user write refused by the database; unscoped multi-user work sees nothing |
| D Documentation | Pass | DATABASE_MIGRATIONS §9, runbook M1.4a row, status, traceability, test report, known issues KI-9/KI-10, changelog |
| E Operational | Pass | Mac connects as the container superuser, so RLS is inert there and the edition behaves as before; backup guard applies; rollback = previous commit + `alembic downgrade 0012` |

## 6b. M1.4b — Target vocabulary (migration 0014) and `db verify-v2`

| | |
|---|---|
| Objective | Rename tables to the target vocabulary once (ADR-V2-019), give the Telegram account an owner, and give the operator one command that proves an upgrade lost nothing (DATABASE_MIGRATIONS §6) |
| Backlog items | EB-015 (Done: 0011–0014 and `db verify-v2`), EB-018 (In Progress: Mac upgrade) |
| Implemented | 0014 renames 15 tables (`company*` → `employer*`, `company_board` → `employer_source`, `source` → `source_provider`, `source_observation` → `job_source_record`, `source_job_identity` → `job_source_identity`, `telegram_link` → `telegram_account`, `telegram_pairing` → `telegram_link_token`, `web_session` → `user_session`) and every constraint, index and sequence named after them. `telegram_account.user_id` (the Telegram id) becomes `telegram_user_id`; a new `user_id` names the owner (backfilled, required, FK, index, RLS); one active link per user and per Telegram account. `jobradar db verify-v2`: schema at head, row conservation against the newest backup from before the upgrade (counts may grow, never shrink), ownership, Telegram link kept and owned, owner hash identical; checks for 0015/0016 report "not yet applicable". Backup manifests count `employer` (and `company` on older schemas) |
| Deviations | Python class and column names keep the old words for now (`Company`, `company_id`): only table, constraint and index names changed. Renaming identifiers across ~100 files is a mechanical risk with no user value; classes and columns move to the new vocabulary as M2/M3 rewrite each module. Public API, CLI, bot and UI wording unchanged |
| Files changed | `migrations/versions/20261207_0014_target_vocabulary.py` (new); `infrastructure/db/models.py`; `application/upgrade_checks.py` (new), `backups.py`, `telegram.py`; `bootstrap.py`; `interfaces/cli/main.py` (`db verify-v2`); tests (renamed tables in raw SQL, `test_migrations_v2.py` +2 tests and Telegram ownership), synthetic builder |
| Database changes | 0014: renames only (metadata), plus the Telegram owner column. Reversible (tested) |
| API changes | None |
| Tests | 1,242 passed in each mode |
| Rehearsal | 20k synthetic database taken back to 0012 (the Mac's schema), then exactly the Mac's steps: `backup create`, `backup verify` (restore test passed), `db upgrade` 0012 → 0014 in 1.7 s including the source sync, `db verify-v2` all pass ("10 tables, none smaller"), `doctor`: schema 0014, Data isolation skipped. Downgrade 0014 → 0012 in 0.8 s, re-upgrade 0.9 s, verify-v2 passes again |
| Remaining | Mac upgrade 0012 → 0014 with a verified backup and `db verify-v2` (needs Amit's go), then 48 h observation |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-MIG-01/03/04 extended to 0014 (renamed tables identical, linked chat kept and owned); `db verify-v2` passes and catches a lost row and a changed hash |
| B Quality | Pass | Lint, format, mypy strict, import contracts; `alembic check` clean; every constraint and index name in the database equals the model's |
| C Security | Pass | `telegram_account` is user-owned with RLS; one Telegram account links to one user at a time |
| D Documentation | Pass | DATABASE_MIGRATIONS §9, runbook M1.4 row, status, traceability, test report, changelog |
| E Operational | Pass | Same upgrade path as the Mac rehearsed end to end; rollback = previous commit + `alembic downgrade 0012` (tested) or the pre-upgrade backup |

## 6c. M1.5a — SaaS sign-in hardening (AUTH review F-4..F-8)

| | |
|---|---|
| Objective | Close the SaaS-only auth findings before SaaS sign-up exists, without changing the self-hosted sign-in |
| Backlog items | EB-017 (In Progress: prerequisites done; registration, verification, reset in M1.5b) |
| Implemented | F-4 `DbFailureLimiter` (PostgreSQL, RL-AUTH: 5/15 min per account per IP prefix, 20/h per prefix, no global or account-wide lock, accounts hashed; migration 0014a `auth_failure`). F-5 `JR_TRUSTED_PROXIES` and `infrastructure/security/client.py` (right-most untrusted `X-Forwarded-For` hop; /24, /56 prefixes); config check refuses bad entries. F-6 bundled breached-password list and `new_password_problem` (SaaS 12–128 and not breached). F-7 `__Host-` cookies, always Secure, session SameSite=Lax in SaaS. F-8 `/auth/csrf` omits `owner_configured` in SaaS. https loopback origins are accepted too. The SPA reads either CSRF cookie name |
| Deviations | 0014a is an extra migration not in the plan's 0011–0022 list (failed sign-ins must be shared between processes); additive, platform table, reversible |
| Files changed | `application/auth.py`, `bootstrap.py`, `config/settings.py`, `config/validation.py`, `infrastructure/security/` (new: `client.py`, `passwords.py`, `breached_sha1.txt.gz`), `infrastructure/db/models.py`, `interfaces/api/app.py`, `migrations/versions/20261207_0014a_auth_failure.py`, `tools/build_breached_list.py`, `frontend/src/lib/api.ts` (+ rebuilt bundle); tests `unit/test_auth_hardening.py`, `integration/test_auth_saas.py`; API tests run over https with `__Host-` names in the SaaS leg |
| Database changes | 0014a: `auth_failure` (expand only) |
| API changes | SaaS only: cookie names and attributes; `/auth/csrf` without `owner_configured`. Self-hosted unchanged |
| Tests | 1,263 passed in each mode |
| Security | AUTH_SECURITY_REVIEW F-4..F-8 marked fixed with tests |
| Remaining | M1.5b: SaaS registration, email verification and reset (API-AUTH-*), session list and revoke (F-9), email delivery port (a real provider needs Amit's approval: cost) |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Limiter windows, sharing and reset; proxy parsing incl. spoofed hops and IPv6; password policy; SaaS cookie attributes |
| B Quality | Pass | Lint, format, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | Findings closed; no network call for the breached check; account names never stored in clear |
| D Documentation | Pass | AUTH_SECURITY_REVIEW, SECURITY_ARCHITECTURE §3.1, DATABASE_MIGRATIONS §9, `.env.example`, status, test report, changelog |
| E Operational | Pass | Self-hosted unchanged (same cookie names, same limiter); 0014a is additive and goes with the next Mac upgrade |

## 6d. M1.5b — SaaS accounts (EB-017)

| | |
|---|---|
| Objective | Self-service accounts for the SaaS edition: sign-up, email verification, sign-in by email, password reset and change, session list and revoke, profile (PRD-AUTH-001..008) |
| Backlog items | EB-017 (Done for the API; the SPA screens follow in M1.5c) |
| Implemented | `application/accounts.py` `AccountService`: registration that never reveals whether an email exists (same 202, same hash work; a known address gets a "someone tried to register" mail), consents recorded per version, 256-bit single-use email tokens stored as SHA-256 (verify 24 h, reset 1 h; a new link replaces the older one), sign-in by email through the shared limiter with one failure message, reset revokes every session, change keeps the current session and ends the others, security mails, session list and revoke (F-9), profile validation (IANA timezone, ISO country, locale). Limits: 5 sign-ups an hour per network, 3 resends an hour per account, 5 reset requests an hour per network. `application/mail.py`: `Mailer` port and `OutboxMailer` (0600 JSON files in `<data>/mail_outbox`). `MultiUserIdentity`: a session counts only while its user is active or awaiting verification, so a suspended account is signed out at once. `issue_session` is shared by both sign-ins |
| Deviations | No email provider: one needs Amit's approval (cost, and it would receive addresses). Until then SaaS staging and production refuse to start (`config check` error `mail`). Self-hosted keeps `owner_account` sign-in, so `/auth/password/change` is SaaS only for now (the owner changes the password with `jobradar auth set-password`) |
| Files changed | `application/accounts.py`, `application/mail.py` (new), `application/auth.py` (`issue_session`, `limiter`), `application/identity.py`, `application/capabilities.py` (`account`, `accounts`), `bootstrap.py`, `config/validation.py`, `interfaces/api/app.py`; tests `integration/test_accounts.py` (new) and sign-in helpers in the API tests |
| Database changes | None (0011 tables) |
| API changes | Additive. SaaS only: `POST /auth/register`, `/auth/verify-email`, `/auth/verify-email/resend`, `/auth/password/forgot`, `/auth/password/reset`, `/auth/password/change`. Both editions: `GET`/`PATCH /me`, `GET /me/sessions`, `DELETE /me/sessions/{id}`. `POST /auth/session` accepts `email` as well as `username`; SaaS signs in by email. New error `410 token_expired` |
| Tests | 1,291 passed (self-hosted); 1,290 passed and 1 skipped (SaaS; the skip is the personal-edition 404 check) |
| Security | Enumeration-safe answers, hashed single-use tokens, links carry the token after `#` (never sent to servers or logs), rate limits, session revocation on reset/change, suspended accounts lose sessions |
| Remaining | M1.5c: SPA sign-up, verify, reset and account screens. An approved email provider before any SaaS deployment. Unverified users must be kept from alerts, Telegram linking and reports once those exist in SaaS (PRD-AUTH-002) |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-AUTH-01..09 in `test_accounts.py` (service and API) |
| B Quality | Pass | Lint, format, mypy strict, import contracts; both suites |
| C Security | Pass | No enumeration, token expiry/reuse/replacement, limits, revocation; F-9 closed |
| D Documentation | Pass | Status, traceability, test report, changelog, known issues, AUTH_SECURITY_REVIEW F-9 |
| E Operational | Pass | No migration; self-hosted sign-in, cookies and routes unchanged apart from the new `/me` routes |

## 6e. M1.5c — Sign-up and account screens

| | |
|---|---|
| Objective | The web app side of EB-017: SaaS visitors can sign up, confirm the email, sign in by email and reset a password; every user can manage the account |
| Backlog items | EB-017 (Done) |
| Implemented | Pages `/signup`, `/verify-email`, `/forgot-password`, `/reset-password` (`features/auth/`); the sign-in page asks for email in SaaS and links to sign-up and reset. Email-link tokens are read from the URL fragment and removed from the address bar and history at once; the verify call runs once even under StrictMode. Settings → Account (`features/settings/Account.tsx`): email and confirmation status with "send a new link" (SaaS), profile (name, timezone, country, language), password change (SaaS), signed-in devices with sign-out per device (both editions; device names from the browser, no fingerprinting), and the Mac terminal commands only in the personal edition. The account menu says "Your account" in SaaS. `/auth/csrf` now names the edition and, in SaaS, the Terms and Privacy versions |
| Deviations | Terms and Privacy texts do not exist yet (counsel in V2-3), so the check box names the draft version only |
| Files changed | `frontend/src/features/auth/*`, `features/settings/Account.tsx` (+ test), `SettingsPage.tsx`, `components/shell/{AppShell,Sidebar}.tsx`, `lib/{queries,types}.ts`, `router.tsx`, rebuilt bundle; backend `interfaces/api/app.py` (`/auth/csrf`), `application/accounts.py` (mail link) |
| Database changes | None |
| API changes | Additive: `/auth/csrf` returns `mode` and, in SaaS, `terms_version` and `privacy_version` |
| Tests | vitest 22 passed; targeted backend suites in both modes; browser walk-through in both editions (below) |
| Remaining | None for M1.5. Before SaaS goes live: an approved email provider (KI-11) and the legal texts |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Playwright over https in SaaS: sign up (weak password refused), verify link from the outbox, sign in, edit profile, devices list, reset in a second browser, then the first browser is signed out. Self-hosted over http: username sign-in, no sign-up link, `/signup` redirects, terminal panel shown, no password panel |
| B Quality | Pass | tsc, eslint, vitest, build; ruff, mypy; backend suites in both modes |
| C Security | Pass | Tokens never stay in the URL or history; no console errors; no new data exposed before sign-in beyond the edition and legal versions |
| D Documentation | Pass | Status, changelog, test report, runbook |
| E Operational | Pass | Mac deploy is pull and restart; nothing changes for the owner apart from the devices list |

## 7. Plan for the rest of M1 (V2-1)

| Step | Scope | Database |
|---|---|---|
| M1.3 | Identity foundation: `app_user`, identities, sessions moved to users, consents, audit extension; the owner becomes user 1 (EB-015) | 0011, 0012 (expand) |
| M1.4a | Done (§6a): scope plumbing, required `user_id`, per-user uniques, RLS (EB-015, EB-016, EB-018) | 0013 |
| M1.4b | Done (§6b): ADR-V2-019 renames, Telegram account owner, `db verify-v2`. Mac upgraded 0012 → 0014a on 7 Dec 2026 (verified backup, `verify-v2` passed); 48 h observation | 0014 |
| M1.5a | Done (§6c): review findings F-4..F-8 closed | 0014a |
| M1.5b | Done (§6d): SaaS registration, verification, reset and session management (EB-017); local outbox until a provider is approved | None |
| M1.5c | Done (§6e): sign-up, verify, reset and account screens | None |

## 8. Gate 1 review (M1 exit), 7 Dec 2026

| # | Criterion | Result | Evidence |
|---|---|---|---|
| G1-1 | All tests pass in both modes | Pass | CI on PR #45 (both backend legs, frontend, docs, secrets green); 1,291 / 1,290 + 1 skipped locally at M1.5b |
| G1-2 | 0011–0014 upgrade and downgrade on a realistic fixture, `db verify-v2` exit 0 | Pass | 20k synthetic instance: 0012 → 0014 in 1.7 s, `verify-v2` passed, down and up again (§6b); migration round-trip tests in CI |
| G1-3 | Amit's instance upgraded after a verified backup; doctor OK; web, bot and scheduled runs unchanged for 48 h | **Open** | Upgraded 7 Dec 10:31 UTC (backup verified, `verify-v2` passed, doctor all OK, bot linked; §6b). Waiting: the 48 h ends 9 Dec 10:31 UTC, and Amit has not yet confirmed a web sign-in |
| G1-4 | Cross-tenant suite: 0 failures with two users across every user-owned endpoint | **Pass with one known exception** | `integration/test_cross_tenant.py` runs the API as a role that owns nothing and cannot bypass RLS: applications, job detail, dashboard, preferences, sessions and account show each user only their own data. Exception: when a second user tracks a job the first user already tracks, the request fails (500, primary key collision) because `application` is keyed by job only (KI-10). No data is read or changed across users, but the failure reveals that someone tracks that job. Recorded as a strict xfail; fixed by migration 0016 in M2.2 |
| G1-5 | RLS on every user-owned table; the app role has `NOBYPASSRLS` | Pass | `test_isolation.py::test_every_user_owned_table_has_a_policy`; `test_cross_tenant.py::test_the_probe_role_really_cannot_bypass_rls`; doctor "Data isolation" check for SaaS |
| G1-6 | No secrets or personal data in the repository | Pass | gitleaks job green on every PR |
| G1-7 | Auth security review before SaaS registration merged; high/critical closed | Pass | AUTH_SECURITY_REVIEW (M1.1, PR #38) before PR #44; F-1..F-9 fixed |
| G1-8 | Edition boundary holds in both modes | Pass | `test_editions.py` (TC-MODE-03, TC-MODE-06); Gmail and apply-assist suites in the self-hosted leg |

Release R0 (self-hosted v2 foundation) is in use on the Mac. Gate 1 closes when G1-3 is confirmed. M2 starts now, because none of its work depends on G1-3.

## 9. Plan for M2 (V2-2, discovery engine)

| Step | Scope | Database |
|---|---|---|
| M2.1 | Done (§10): source governance, every current source flagged for SaaS legal review, personal edition unchanged (EB-020, EB-021) | 0015 (expand) |
| M2.2a | Done (§11): `application` keyed per user, per-user idempotency keys (closes the KI-10 tracking collision) | 0016a (expand) |
| M2.2b | Done (§12): job lifecycle with events and reopen counts, the J-1/J-2 state machine, and the per-user `job_match` (backfilled, dual-written). `application` stage/outcome and moving reads to `job_match` follow with the SPA and API v2 work (M4) | 0016b (expand) |
| M2.3a | Done (§13): durable PostgreSQL task queue with leases, retries and reclaim; owner requests moved onto it; per-host spacing shared through the database (EB-022, AT-29, AT-30) | 0016c (`task`, `host_rate`) |
| M2.3b | Done (§14): a `source_run` per company board per collection with the CANONICAL §12 outcome and §13 error class, J-2 suspect-empty detection guarding absence evidence, board health and `source_health_event` | 0016d (`source_run`, `source_health_event`) |
| M2.3c | Done (§15): collection writes lifecycle through `domain/lifecycle.transition` (removed_from_source with evidence, stale window, reopen), `next_due_at` kept per board | 0016e (trigger functions only) |
| M2.3d | Done (§18): SaaS collects each employer source as a `collect` task when `next_due_at` passes and processes it as a `process` task; per-board new/updated/unchanged counts on both paths | None |
| M2.4a | Done (§16): compensation per job (structured field, then posting text) with FX rates from the owner or the ECB daily file, USD equivalents with the rate kept, upgrade backfill and `verify-v2` check | 0017a (`job_compensation`, `fx_rate`) |
| M2.4b | Done (§17): 249 countries and named regions, every posting location parsed, remote scope with evidence (G-1, G-2, restriction beats worldwide), visa and relocation, backfill and `verify-v2` check | 0017b |
| M2.5a | Done (§19): admin APIs for employer sources, source runs and source health; refresh now, pause/resume/retire, refresh interval; SaaS operations admin-only | None |
| M2.5b | Done (§20): Sources tab (health, freshness, refresh now, pause/resume), job lifecycle badge, daily FX fetch with stale-rate events | None |
| M2.5c | Tool done (§21): `jobradar db shadow-compare` and a daily recorded comparison. The week-long watch on the Mac runs from the deploy; then the Gate 2 review | None |

Every migration step needs Amit's go before it runs on the Mac (decision card), as in M1.

## 10. M2.1 — Source governance (migration 0015)

| | |
|---|---|
| Objective | Record whether each source may be collected, and enforce it per edition, without changing what the personal edition collects (SOURCE_GOVERNANCE, CANONICAL §4) |
| Backlog items | EB-020, EB-021 (Tests Passing) |
| Implemented | Migration 0015: `source_provider.permission_status` and terms fields; `employer_source.status`, `permission_status`, `refresh_minutes`, `next_due_at` and a due index; `source_permission_review`. Every existing provider is flagged `needs_legal_review` with a review record that quotes its v1 feasibility verdict; manual intake is `manual_only`. Board status comes from v1 verification (verified → active, unverified → proposed, failed → paused, unsupported → rejected), and a trigger keeps it in step while v1 code still writes `verification_status`. `domain/source_policy.py`: personal edition collects unless `prohibited` or `manual_only`; SaaS needs a positive permission at the provider and the board. Collection skips a disallowed source with the reason; fixture runs are exempt (they fetch nothing). New providers start flagged, with a record. `jobradar sources review KEY --decision … --note … [--evidence https://…]` and `sources reviews KEY`; `sources list` and `GET /sources` show the permission and whether SaaS may collect. `db verify-v2` gains the Sources check |
| Deviations | (1) Existing providers are flagged `needs_legal_review`, not `documented_public_api` as the DATABASE_MIGRATIONS §4 example suggested, because EB-021 says none is SaaS-approved without counsel. (2) `failed` boards become `paused`, not `degraded`, so no board starts being collected that was not before. (3) `source_run`, `source_health_event`, `task` and `host_rate` move to 0015b with the queue (M2.3), where they are first used. (4) A trigger, not application code, derives board status until M2.3, because v1 code and tests update `verification_status` with Core statements that skip ORM events |
| Files changed | `migrations/versions/20261208_0015_source_governance.py`, `domain/source_policy.py` (new), `infrastructure/db/models.py`, `application/{runs,sources,intake,dto,upgrade_checks}.py`, `bootstrap.py`, `interfaces/cli/main.py`; tests `unit/test_source_policy.py`, `integration/test_source_governance.py` |
| Database changes | 0015 (expand, reversible; downgrade tested) |
| API changes | Additive: `GET /sources` items gain `permission_status` and `saas_collectable` |
| Tests | Self-hosted 1,343 passed + 1 xfailed (KI-10) after the fix below; SaaS 1,343 passed, 1 skipped, 1 xfailed |
| Rehearsal | 20k synthetic instance: 0014 → 0015 in 0.95 s; 400 verified boards → 400 active; 9 providers flagged with 10 review records (incl. manual); `verify-v2` Sources pass; down to 0014a and up again |
| Remaining | Employer-source reviews for SaaS (admin API in M2.5); review expiry alerts (`permission_expiring`, M2.3 health events) |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-SRC-01..03: backfill, trigger, policy per edition, reviews validated and recorded |
| B Quality | Pass | ruff, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | No permission invented; SaaS fails closed; review notes and https-only evidence |
| D Documentation | Pass | Status, traceability, test report, changelog, runbook, KNOWN_ISSUES |
| E Operational | Pass | Personal edition collects the same boards (test and rehearsal); the Mac needs migration 0015, which waits for Amit's go |

## 11. M2.2a — Applications per user (migration 0016a)

| | |
|---|---|
| Objective | Let two users track the same job, each with their own status, history and request keys (KI-10, Gate 1 exception G1-4) |
| Backlog items | Part of EB-023 (job/match split); closes the G1-4 exception |
| Implemented | Migration 0016a: `application.id` (uuid, backfilled) becomes the primary key, with unique `(user_id, job_id)` and an index on `job_id`; `application_event.idempotency_key` is unique per user. Every query on applications names the user (`scope.mine`): the tracker (set, get, list, history, idempotency), Gmail matching and suggestions, job lists, job detail, dashboard counts, other postings and exports. Row-level security already filtered a SaaS connection; the explicit predicate keeps the personal edition (connected as the tables' owner, RLS inert) correct as well. `db verify-v2` gains the Applications check. The test suite truncates before its start-of-session downgrade, since the 0016a downgrade refuses shared jobs |
| Deviations | 0016 in the plan is split into 0016a (this, small and safe for the Mac) and 0016b (`job_match` split, stage/outcome, lifecycle), so the KI-10 fix does not wait for the larger reshape |
| Files changed | `migrations/versions/20261208_0016a_application_per_user.py`, `infrastructure/db/{models,scope}.py`, `application/{tracker,gmail,runs,exports,upgrade_checks}.py`; tests `integration/test_application_per_user.py` (new), `test_cross_tenant.py`, `test_migrations_v2.py`, `conftest.py` |
| Database changes | 0016a (expand, reversible; the downgrade refuses once two users track one job or share a key) |
| API changes | None |
| Tests | Self-hosted 1,349 passed (the KI-10 xfail now passes as a normal test); SaaS 1,348 passed, 1 skipped |
| Rehearsal | 20k synthetic instance: 0015 → 0016a in 1.1 s; 197 applications kept, all with an id; down to 0015 and up again; `alembic check` clean |
| Remaining | Other global uniques in KI-10 (`notification.dedupe_key`, `email_message.provider_id`, `material.cache_key`) are self-hosted-only features or the M5 outbox |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Two users track one job independently (service and API with RLS); untracked users see "new"; migration keeps every row |
| B Quality | Pass | ruff, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | Cross-tenant suite has no exceptions left; a shared job no longer reveals that someone else tracks it |
| D Documentation | Pass | Status, traceability, test report, changelog, runbook, KNOWN_ISSUES |
| E Operational | Pass | No API change; the Mac needs 0015 and 0016a, which wait for Amit's go |

## 12. M2.2b — Job lifecycle and per-user matches (migration 0016b)

| | |
|---|---|
| Objective | Give every job a global lifecycle (CANONICAL §3) with an event history, and start the per-user `job_match` that replaces the v1 evaluation columns on `job`, without changing what anyone sees |
| Backlog items | EB-023 (In Progress: reads still come from the v1 columns) |
| Implemented | Migration 0016b: `job.lifecycle_status`, `lifecycle_changed_at`, `closure_evidence`, `reopened_count`, index `(lifecycle_status, first_seen_at DESC)`; `job_event`; `job_match` (user-owned, RLS, indexes for the feed, new matches and job). Lifecycle is backfilled from v1 verification; the trigger `job_lifecycle_sync` keeps it in step when v1 code changes `verification_state` and counts reopenings, and `job_lifecycle_event` records `created`, `lifecycle_changed` and `reopened` events. A writer that sets `lifecycle_status` itself wins over the derivation. The owner's match for every job is backfilled (DATABASE_MIGRATIONS §5, with v1 `skipped` as `dismissed`), and the migration refuses to finish if any job lacks one. Evaluation dual-writes the scope's user's match and keeps that user's own state and first match time; the tracker mirrors `skipped` as dismissed. `domain/lifecycle.py`: the state machine, J-1 (only a successful complete fetch is absence evidence), J-2 (suspect empty) and the v1 mapping, which a test keeps equal to the trigger's. `domain/match.py`: CANONICAL §5/§7 vocabulary. `db verify-v2` gains the Job and match and Lifecycle checks |
| Deviations | (1) `job_score` keeps its name and v1 shape; `job_match_score` comes with matching v2 (M3). (2) `salary_status` is nullable until salary parsing lands (M2.4). (3) Lifecycle is derived by a trigger until collection records fetch outcomes per source (`source_run`, M2.3), the same approach as 0015. (4) The J-2 rule treats a board that drops to zero as suspect only when it had at least 5 jobs, so a small board whose roles were all filled can still close jobs. (5) Application `stage`/`outcome` waits for the board UI that uses them (M4); the CANONICAL §9 mapping is kept for that migration. (6) Existing jobs get no back-dated events |
| Files changed | `migrations/versions/20261208_0016b_job_match_lifecycle.py`, `domain/{lifecycle,match}.py` (new), `infrastructure/db/models.py`, `application/{evaluation,tracker,upgrade_checks}.py`; tests `unit/test_lifecycle.py` (56), `integration/test_job_match_lifecycle.py` (5), `test_migrations_v2.py` |
| Database changes | 0016b (expand, reversible) |
| API changes | None |
| Tests | Self-hosted 1,410 passed; SaaS 1,409 passed, 1 skipped (after one test fix, below) |
| Rehearsal | 20k synthetic instance: 0016a → 0016b in 3.6 s. 19,584 verified → open_verified, 205 → open_unverified, 816 closed unchanged; 20,605 owner matches (16 dismissed from skipped); no events back-dated; `verify-v2` Ownership, Sources, Applications, Job and match, and Lifecycle all pass; down and up; `alembic check` clean. The triggers add about 0.3 s to an update of all 20k jobs (1.0 s against 0.7 s) |
| Remaining | Collection writes lifecycle through `domain/lifecycle.transition` with `source_run` outcomes (M2.3); `stale`, `removed_from_source` and `expired` start being used then. Reads move to `job_match` with API v2 (M4); 0022 drops the v1 columns |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-LIFE-02/03 (unit), backfill mapping, trigger events and reopen count, dual-write per user, user state kept |
| B Quality | Pass | ruff, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | `job_match` is user-owned with RLS; dual-write uses the transaction's user only and writes nothing without one |
| D Documentation | Pass | Status, traceability, test report, changelog, runbook, KNOWN_ISSUES |
| E Operational | Pass | No visible change; the Mac upgrade 0014a → 0016b waits for Amit's go |

## 13. M2.3a — Durable task queue (migration 0016c)

| | |
|---|---|
| Objective | Background work survives a restart or a crash, is never run twice at once, and retries sensibly; request spacing per host holds across processes (ADR-V2-004, TDD §18) |
| Backlog items | EB-022 (In Progress: collection moves onto the queue in M2.3b) |
| Implemented | Migration 0016c: `task` (queue, kind, user, payload, idempotency key unique among unfinished tasks, status, priority, attempts, `run_after`, lease, last error, result) and `host_rate`. `application/tasks.py` `TaskQueue`: idempotent enqueue; claim with `FOR UPDATE SKIP LOCKED` by priority and due time; a 2-minute lease renewed every worker tick; an expired lease makes the task claimable again, and `reap` marks a task dead once its last attempt's process died; retry backoff 30 s doubling to 1 h; failures the owner must fix (`AppError`) fail at once. The worker's owner requests (generation, company discovery, Gmail sync now) are queue tasks: each lane claims its own queue (`user`, `collect`, `maintenance`), the task runs as the user who asked, task ids keep the 32-hex API format, and the web page and Telegram see the same four states. `infrastructure/db/host_rate.reserve` books the next slot per host in one statement; `HostRateLimiter` uses it (falls back to in-process spacing if the database is unreachable). Retention purges finished tasks after 7 days and failed ones after 30 |
| Deviations | (1) Planned as 0015b; it is 0016c because 0015–0016b merged first, and `source_run`/`source_health_event` move to M2.3b (0016d) with the collection code that writes them. (2) `task.result` is added (not in DATA_MODEL) for the summary the web page and Telegram show. (3) Scheduled pipeline runs keep their `run` rows (already durable) and lanes; they move to `collect` tasks in M2.3b. (4) The `on_done` callback (Telegram sends the generated file) stays in memory: after a restart the task still completes and shows in the app, but the Telegram message is not sent; the notify queue (M5) replaces it |
| Files changed | `migrations/versions/20261208_0016c_task_queue.py`, `application/{tasks,worker,retention}.py`, `infrastructure/db/{models,host_rate}.py`, `infrastructure/net/safe_fetch.py`, `bootstrap.py`; tests `integration/test_task_queue.py` (13), `test_migrations_v2.py` |
| Database changes | 0016c (expand, reversible; new tables only) |
| API changes | None (`GET /tasks/{id}` reads the queue; ids and states unchanged; tasks now outlive a restart) |
| Tests | Self-hosted 1,424 passed; SaaS 1,423 passed, 1 skipped |
| Rehearsal | 20k synthetic instance: 0016b → 0016c in 1.3 s; down and up; `alembic check` clean |
| Remaining | M2.3b: collection per employer source as tasks with `source_run`, J-2, health events and lifecycle transitions; worker pool size per queue for SaaS |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | AT-29 (restart: a request queued by one process runs in the next), AT-30 (lease reclaim, reap), concurrent claims (4 threads × 20 tasks, each once), retry/backoff/dead, idempotency, cancel, retention, shared host slots |
| B Quality | Pass | ruff, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | Payloads hold ids only (size-capped); tasks run in the requesting user's scope; errors are redacted before they are stored |
| D Documentation | Pass | Status, traceability, test report, changelog, runbook |
| E Operational | Pass | Same lanes and behaviour for the owner; the Mac needs migration 0016c (new tables only) |

## 14. M2.3b — Source runs and board health (migration 0016d)

| | |
|---|---|
| Objective | Know, per company board, whether each collection was complete; never treat a suspicious or partial fetch as proof that jobs closed (CANONICAL §12/§13, J-1, J-2) |
| Backlog items | EB-023 (In Progress), EB-022 (In Progress: collection onto the queue is M2.3c) |
| Implemented | Migration 0016d: `source_run` (status, counts, previous count, last HTTP status, error class, adapter version, duration; `ux_source_run_active` allows one open run per board), `source_health_event`, and on `employer_source` the last attempt, last success, last complete success, consecutive failures, health, parser version and last good run. `domain/source_runs.py`: `fetch_failure` (429 → rate_limited, 401/403 → blocked, 404 → `http_404_board`, 5xx, timeouts...), `settle` (parse errors or > 20 % rejects → partial; J-2 collapse → suspect_empty), `next_health` (degraded on the first bad run, failing after 3, recovered on success; one event per change, one per suspect or partial run). The pipeline opens a `source_run` per catalog board before fetching (a board another run holds is skipped), records pages, requests and per-board record counts, settles each after parsing, and runs absence checks only for boards whose run `succeeded`; `absent_jobs` is counted per board. A failed or cancelled run closes its open source runs, and so does stale-run recovery. Retention: source runs 180 days (a board's last good run is kept), health events 1 year |
| Deviations | (1) `source_run.run_id` (not in DATA_MODEL) links the v1 pipeline run, because collection still runs inside it until M2.3c; `task_id` stays empty until then. (2) `previous_count` (not in DATA_MODEL) stores the J-2 baseline used. (3) The J-2 baseline is the last succeeded run's record count, falling back to the board's `last_job_count` from discovery. (4) `new_jobs`, `updated_jobs`, `unchanged_jobs` stay 0: persistence does not know the board yet; M2.3c fills them. (5) Lifecycle still comes from the 0016b trigger; a suspect or partial run now simply records no absence. (6) Aggregator feeds (RemoteOK etc.) have no employer source, so they keep only `run_source` |
| Files changed | `migrations/versions/20261208_0016d_source_runs.py`, `domain/source_runs.py`, `application/{runs,retention}.py`, `infrastructure/db/models.py`, `infrastructure/sources/base.py` (`BoardRef.source_id`); tests `unit/test_source_runs.py` (16), `integration/test_source_runs.py` (7), `test_migrations_v2.py` |
| Database changes | 0016d (expand, reversible; new tables and nullable or defaulted columns) |
| API changes | None |
| Tests | Self-hosted 1,447 passed; SaaS 1,446 passed, 1 skipped |
| Rehearsal | 20k synthetic instance: 0016c → 0016d in 0.8 s; down and up; `alembic check` clean |
| Remaining | M2.3c: collection and processing as queue tasks, scheduler from `next_due_at`, lifecycle transitions in code; admin views of runs and events in M2.5 |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-SRC-09, J-1 (a plausible drop counts absences), J-2 (a collapse records none), overlap skip, abort closes source runs, retention keeps the last good run |
| B Quality | Pass | ruff, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | Error details are redacted and capped at 500 characters; platform tables hold no user data |
| D Documentation | Pass | Status, traceability, test report, changelog, runbook |
| E Operational | Pass | Same boards collected; fewer false closures when a board misbehaves. The Mac needs 0016c + 0016d (new tables and columns only) |

## 15. M2.3c — Collection writes job lifecycle (migration 0016e)

| | |
|---|---|
| Objective | Lifecycle follows CANONICAL §3 from collection evidence instead of mirroring v1 verification: absence is "removed from source", collection trouble is "stale", and reappearance reopens |
| Backlog items | EB-023 (In Progress) |
| Implemented | Migration 0016e replaces the two 0016b trigger functions: `job_lifecycle_sync` skips its derivation in a transaction that set `jobradar.lifecycle_writer = 'code'`, and `job_lifecycle_event` stores the transaction's `jobradar.source_run_id`. `infrastructure/db/lifecycle_writer.code_writes_lifecycle` sets both, transaction-local. The verify stage moves lifecycle through `transition`: a listed job goes to the status its listing proves (stale → open, removed or closed → open_verified as a reopen, clearing closure evidence); the second absence from complete fetches 12 h apart is `removed_from_source` (v1 verification still says closed), with `closure_evidence` {kind, at, source_run_id, detail} and the event pointing at that source run. After each run, open jobs of a board with no complete fetch for 2 × `refresh_minutes` and not listed in that window become `stale`; a board with no source run yet is left alone, so an upgraded install does not mark everything stale. Moves the state machine forbids are skipped (an aggregator relisting a removed job does not reopen it). Each source run sets the board's `next_due_at` |
| Deviations | (1) `stale → removed_from_source` added to the state machine and CANONICAL §3 (a stale job absent from a later complete fetch). (2) A first absence no longer downgrades lifecycle (v1 verification still records it). (3) Manual intake, Telegram and Gmail keep the trigger derivation until they move. (4) Collection as queue tasks moved to M2.3d: pipeline runs are already durable `run` rows |
| Files changed | `migrations/versions/20261208_0016e_lifecycle_by_code.py`, `application/runs.py`, `domain/lifecycle.py`, `infrastructure/db/lifecycle_writer.py`; tests `integration/test_lifecycle_by_code.py` (5), `test_migrations_v2.py` |
| Database changes | 0016e (trigger functions only; reversible) |
| API changes | None (reads stay on v1 columns, KI-13) |
| Tests | Self-hosted 1,452 passed; SaaS 1,451 passed, 1 skipped |
| Rehearsal | 20k synthetic instance: 0016d → 0016e in 2.0 s; down and up; `alembic check` clean |
| Remaining | M2.3d (collect/process tasks); move the other writers to code; reads to lifecycle in M4 |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | TC-LIFE-02 and TC-LIFE-03 (removed with evidence after two complete fetches 12 h apart, reopen, stale and back), recent fetch keeps jobs open, no stale without evidence, other writers unchanged |
| B Quality | Pass | ruff, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | Settings are transaction-local and carry only ids |
| D Documentation | Pass | Status, traceability, test report, changelog, runbook, CANONICAL §3 |
| E Operational | Pass | Nothing visible changes (screens read v1 columns); the Mac needs 0016e |

## 16. M2.4a — Compensation and FX rates (migration 0017a)

| | |
|---|---|
| Objective | Every job has a record of what its posting says about pay, in its own currency and period, with an approximate USD equivalent only when a stored rate supports it (CANONICAL §6, PRD-SALARY-009/010, DEC-10.9) |
| Backlog items | EB-024 (In Progress) |
| Implemented | Migration 0017a: `fx_rate` (units per 1 USD by date and source: owner, admin, ecb, peg) and `job_compensation` (component, disclosure, amounts, currency with its basis, period, amount kind, yearly amounts, USD yearly amounts with the rate, date and source used, confidence, snippet). Constraints keep "no currency without a basis" and "no yearly amount without a period". `domain/compensation.py`: structured salary first (high confidence), then posting text (medium) where a currency-marked amount sits near a pay word; `k`, `lakh`/`LPA`, `crore` multipliers; "up to" and "from"; the period only from stated words; a bare `$` gives no currency; nothing from location. `domain/fx.py`: ECB file rebased on USD, five dollar pegs. `application/compensation.py`: rows rewritten whenever collection or intake records a changed posting; `backfill` (run by `jobradar db upgrade`), `reconvert` after a rate change. CLI `jobradar fx list | set CUR RATE | refresh`. `verify-v2` gains a Compensation check |
| Deviations | (1) Rows are filled by `db upgrade` after the migration, not inside it, so the parser has one home. (2) Lakh and crore amounts are rupees by the unit itself (not the place). (3) Conversions use the newest stored rate, not the rate on the job's first-seen date (TC-SAL-02 in full later). (4) ECB rates are fetched only on `fx refresh`; a daily schedule and the stale-rate health event (TC-SAL-08) come with M2.5. (5) Evaluation still reads the v1 salary and the preference FX table (KI-13) until matching moves (M3/M4). (6) `job_compensation.created_at` added |
| Files changed | `migrations/versions/20261209_0017a_compensation_fx.py`, `domain/{compensation,fx}.py`, `application/{compensation,runs,upgrade_checks}.py`, `bootstrap.py`, `interfaces/cli/main.py`, `infrastructure/db/models.py`; tests `unit/test_compensation.py` (24), `integration/test_compensation.py` (5), `test_migrations_v2.py` |
| Database changes | 0017a (expand, reversible; new tables) |
| API changes | None |
| Tests | Self-hosted 1,481 passed; SaaS 1,480 passed, 1 skipped |
| Rehearsal | 20k synthetic instance: 0016e → 0017a in 1.1 s; backfill of 20,605 jobs in 31 s (12,091 with pay stated, 8,014 of them with a currency); Compensation check passes |
| Remaining | M2.4b location and remote scope; rate schedule and stale-rate event; floor checks and the shared formatter with the API v2 work |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass (partial TC-SAL-01/02/03/05) | Parsing table (structured and text, currencies, periods, kinds, false positives), conversion and re-conversion with the rate kept, owner rate wins, failed fetch stores nothing, backfill and check |
| B Quality | Pass | ruff, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | ECB fetched through SafeFetcher (allow-listed content types); no personal data sent; free public source, no cost |
| D Documentation | Pass | Status, traceability, test report, changelog, runbook |
| E Operational | Pass | No visible change; `db upgrade` reads ~5k jobs on the Mac in seconds |

## 17. M2.4b — Locations and remote scope (migration 0017b)

| | |
|---|---|
| Objective | Every job knows the countries it names and, when remote, who may do it, with the evidence; a remote job with no stated scope is never worldwide (CANONICAL §7, PRD-GEO-001..003, 005) |
| Backlog items | EB-024 (In Progress) |
| Implemented | Migration 0017b: `country` (all 249 ISO 3166-1 codes, region codes, currency where it is one national currency), `geo_region` and `geo_region_country` (EU, EUROPE, EMEA, APAC, LATAM, NA, AMERICAS, DACH, NORDICS, GCC), `job_location`, `job_remote_eligibility`, and on `job` `work_arrangement`, `remote_scope` (null unless remote, enforced), `visa_sponsorship`, `relocation`, `processing_version`. `domain/geo.py`: multi-location split; country from names, aliases, ISO codes, US states and Canadian provinces, or a city that exists in one country only (Hyderabad and Cambridge stay unknown); remote scope from remote locations, the source's allowed regions and restriction phrases in the description, then time-zone bands, then one named country (G-2), then worldwide wording; otherwise `unknown` (G-1). Visa sponsorship and relocation offered / not offered / unknown. `application/geo.py` writes the rows with each changed posting; `jobradar db upgrade` backfills; `verify-v2` gains a Locations check |
| Deviations | (1) `remote_scope` is null for jobs that are not remote (DATA_MODEL says not null; CANONICAL §7 defines it only for remote). (2) `EUROPE` and `AMERICAS` regions added. (3) `default_priority` stays empty until the market defaults land with onboarding (PRD-GEO-006, V2-3). (4) Reference rows are seeded from `domain/geo_data.py`; tests keep them between cases. (5) Per-user geo eligibility (PRD-GEO-004) and the "Scope not stated" label come with matching (M3) and API v2 (M4); v1 eligibility is unchanged (KI-13) |
| Files changed | `migrations/versions/20261209_0017b_job_location.py`, `domain/{geo,geo_data}.py`, `application/{geo,runs,upgrade_checks}.py`, `bootstrap.py`, `interfaces/cli/main.py`, `infrastructure/db/models.py`; tests `unit/test_geo.py` (54), `integration/test_geo.py` (3), `integration/conftest.py`, `test_migrations_v2.py` |
| Database changes | 0017b (expand, reversible; new tables, nullable or defaulted columns, seeded reference data) |
| API changes | None |
| Tests | Self-hosted 1,538 passed; SaaS 1,537 passed, 1 skipped |
| Rehearsal | 20k synthetic instance: 0017a → 0017b in 2.1 s; backfill of 20,605 jobs in 54 s (19,672 places, 17,732 with a country; remote: 1,982 countries, 933 region, 72 worldwide, 935 unknown); Locations and Compensation checks pass; down and up |
| Remaining | Skills and roles (`job_skill`, `role_*`) with matching; per-user geo eligibility (M3) |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass (TC-GEO-01/02/04/06; TC-GEO-03 at the data level) | Location table (16 forms incl. ambiguous cities), remote locations, 18 scope cases incl. restriction over worldwide, visa and relocation, collection writes rows, backfill and check, seeded data |
| B Quality | Pass | ruff, mypy strict, import contracts, `alembic check`; both suites |
| C Security | Pass | Reference data only; no external calls |
| D Documentation | Pass | Status, traceability, test report, changelog, runbook |
| E Operational | Pass | No visible change; `db upgrade` reads ~5k jobs on the Mac in about 15 s |

## 18. M2.3d — Collection and processing as queue tasks (no migration)

| | |
|---|---|
| Objective | In SaaS, each employer source is collected on its own refresh interval as durable tasks instead of one pipeline run over every board (ADR-V2-004, BACKGROUND_WORKFLOWS WF-COLLECT/WF-PROCESS) |
| Backlog items | EB-022 (In Progress) |
| Implemented | `application/ingestion.py`: the scheduler leader queues `collect.employer_source` for each permitted, due source (key `collect:{source}:{slot}`) and moves `next_due_at` forward at once; a collect task opens the source run (one active per source), fetches, stores raw pages and enqueues `process.source_run` in the same transaction (`TaskQueue.enqueue_in`); a failed fetch settles the run there. A process task parses the stored pages, settles the run (J-1/J-2), persists jobs, records absence only after a complete plausible fetch, sweeps stale jobs and evaluates what it touched. Source runs left open without a live task for an hour are closed. Worker lanes `collect` and `process`; `TaskQueue.claim(kinds=...)` lets company discovery and source collection share the `collect` queue without waiting on each other. Pipeline runs now also write per-board `new_jobs`/`updated_jobs`/`unchanged_jobs` |
| Deviations | (1) Self-hosted keeps pipeline runs; the task path is wired only in SaaS (BACKGROUND_WORKFLOWS lets self-hosted keep `run`/`run_stage`). (2) A process task is not retried: a crash closes the source run as `failed`/`internal` and the next due slot collects again, which is simpler than retrying a half-persisted run. (3) Raw pages are found by digest from the task payload rather than a `source_run_id` column (no migration). (4) One collect and one process thread for now; per-queue concurrency limits come with the SaaS worker role (V2-4). (5) No `match`/`notify` hand-off yet (M3) |
| Files changed | `application/{ingestion,runs,tasks,worker}.py`, `bootstrap.py`; tests `integration/test_ingestion.py` (11) |
| Database changes | None |
| API changes | None |
| Tests | Self-hosted 1,548 passed; SaaS 1,547 passed, 1 skipped (before the worker test was added; it and the queue, scheduler and unit tests pass in both modes) |
| Remaining | Per-queue concurrency and SaaS worker role (V2-4); `match`/`notify` tasks (M3); admin "run now" for one source (M2.5) |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass (TC-SRC-08 with one worker; AT-30 one active collection per source) | Due queuing once per slot, policy filter, transactional hand-off, settle and counts, J-1/J-2 absence, failed fetch, processing crash, orphan close, worker end to end |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | Same SafeFetcher and source policy; nothing new reaches the network |
| D Documentation | Pass | Status, traceability, test report, changelog |
| E Operational | Pass | Self-hosted behaviour unchanged apart from the extra counts; no migration, so the Mac needs only pull and restart |

## 19. M2.5a — Source administration APIs (no migration)

| | |
|---|---|
| Objective | Operators can see every employer source with its health and freshness, its source runs and health events, and can pause, resume, retire, re-time or refresh a source (API-ADM-06/08/10, API-OPS-03..05) |
| Backlog items | EB-020 (governance operations), EB-068 (Operations area, API side) |
| Implemented | `application/source_admin.py` and capability `source_admin` (Operations, both editions) under `/api/v1/admin`: `GET employer-sources` (filters status, health, provider; total), `GET employer-sources/{id}` (with the last 20 health events), `PATCH employer-sources/{id}` (`status` paused/retired/active, `refresh_minutes` 30–10,080; audited `source.updated`; resuming an unverified board returns it to review), `POST employer-sources/{id}/refresh` (one `collect.employer_source` task at priority 10; 409 while collecting or paused, 429 within 10 minutes of the last manual refresh; audited), `GET source-runs` (+ detail), `GET source-health` (per provider: health counts, fresh/stale/never, failing sources, last complete fetch; runs in 24 h). The collect and process lanes now run in both editions for these refreshes; only SaaS schedules sources by `next_due_at`. **Security:** in SaaS every Operations and Advanced capability now requires `app_user.role = admin` (403 `forbidden`), and `/auth/me` lists only Everyday capabilities to other users |
| Deviations | (1) Paths are under `/api/v1/admin` until API v2 (M4). (2) Registering a source (API-ADM-07) and recording a permission review (API-ADM-09) stay on `jobradar catalog` / `jobradar sources review` until counsel's process is set (SOURCE_GOVERNANCE §2). (3) Telegram has no admin commands for sources yet; the SaaS bot's operations commands get the same role check when the central bot lands (KI-14) |
| Files changed | `application/{source_admin,capabilities,worker}.py`, `bootstrap.py`, `interfaces/api/app.py`; tests `integration/test_source_admin.py` (6), `integration/test_ingestion.py` |
| Database changes | None |
| API changes | Additive: six `/api/v1/admin/*` routes. SaaS only: Operations routes answer 403 to non-admins |
| Tests | Self-hosted 1,557 passed, 1 skipped (the SaaS role test); SaaS 1,557 passed, 1 skipped |
| Remaining | M2.5b UI and FX schedule |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Lists, filters, detail, health; pause/resume/interval validation and audit; refresh 202/409/429; source runs after a collection |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | SaaS role check on every Operations route (test), CSRF on writes, input bounds, audit on every write |
| D Documentation | Pass | Status, traceability, test report, changelog, known issues |
| E Operational | Pass | No migration; the Mac needs only pull and restart. The owner gains the new admin routes |

## 20. M2.5b — Source health in the app, lifecycle badge, daily FX (no migration)

| | |
|---|---|
| Objective | Operators see source health and freshness in the app; a job that may be gone says so; FX rates stay current without a person (PRD-SOURCE-*, CANONICAL §3, WF-FX, TC-SAL-08) |
| Backlog items | EB-068 (Operations area, Sources view), EB-024 (FX schedule) |
| Implemented | **Automation → Sources** (shown when `source_admin` is offered): a card per provider (sources, fresh/stale/never, failing and degraded counts, last full fetch), a filterable table of employer sources with health and freshness badges, last full fetch with its job count, refresh interval, and Refresh now / Pause / Resume. **Job detail** shows a lifecycle badge for jobs that may be gone: "Not recently confirmed" (stale), "Removed from the board", "Closed", "Expired", "Restricted"; open jobs show none. `JobView.lifecycle_status` is added (additive). **WF-FX:** the scheduler leader queues one `maintenance.fx_fetch` per working day after 15:30 UTC (key `fx:{date}`, never twice, also across restarts); the task fetches ECB rates, re-converts pay and records a `degraded` health event for provider `ecb` when the newest rate is over four days old, or `failure` when the fetch fails (then retries). `JR_FX_DAILY` (default: on in SaaS, off in the personal edition, where `jobradar fx refresh` stays on demand) |
| Deviations | (1) The stale-rate and failure events reuse the `degraded` and `failure` kinds with provider `ecb` (no migration for a new kind). (2) The lifecycle badge reads `job.lifecycle_status` directly; lists still use v1 columns (KI-13). (3) The shadow comparison moves to M2.5c because it needs a week of Mac runs |
| Files changed | `frontend/src/features/automation/{SourcesTab,AutomationPage}.tsx`, `frontend/src/features/discover/JobDetail.tsx`, `frontend/src/lib/{types,vocab}.ts`, `frontend/src/router.tsx`, built bundle; `application/{compensation,tasks,worker,runs,dto}.py`, `bootstrap.py`, `config/settings.py`; tests `integration/test_fx_daily.py` (3), `frontend/src/lib/lifecycle.test.ts` (3) |
| Database changes | None |
| API changes | Additive: `lifecycle_status` on job views |
| Tests | Self-hosted 1,560 passed, 1 skipped; SaaS 1,560 passed, 1 skipped; frontend 25 passed; typecheck, lint, build |
| Remaining | M2.5c shadow comparison and Gate 2 |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | FX queued once per working day after publication, stored, stale and failure events; Sources tab and lifecycle badge (typecheck, unit tests, build) |
| B Quality | Pass | ruff, mypy strict, import contracts, eslint, tsc; both suites |
| C Security | Pass | ECB is the existing free public source through SafeFetcher; Sources tab uses the admin-guarded API |
| D Documentation | Pass | Status, changelog, test report, traceability |
| E Operational | Pass | No migration; personal edition unchanged except the Sources tab and the badge; the daily FX stays off on the Mac unless `JR_FX_DAILY=true` |

## 21. M2.5c — Shadow comparison of v1 and v2 open jobs (no migration)

| | |
|---|---|
| Objective | Before Gate 2, show for a week that the v2 lifecycle and the v1 verification state agree on which jobs are open (KI-13 watch, DATABASE_MIGRATIONS §6) |
| Backlog items | EB-023 (lifecycle invariants) |
| Implemented | `application/shadow.py`: counts jobs open in both, closed in both, open only in v1 or only in v2, the full (v1 → v2) pair table, and up to five job ids per disagreeing pair. `stale` counts as open (v2's "open, unconfirmed"); `removed_from_source` with v1 `closed` counts as closed. `jobradar db shadow-compare` (exit 1 on a disagreement; `--record`, `--history`). The server records one comparison a day after 03:00 UTC (`maintenance.shadow_compare`, key `shadow:{date}`) to `<data>/shadow/compare.jsonl` |
| Deviations | The watch week starts when this reaches the Mac, not at the merge |
| Files changed | `application/{shadow,worker}.py`, `bootstrap.py`, `interfaces/cli/main.py`; tests `integration/test_shadow.py` (4) |
| Database changes | None |
| API changes | None |
| Tests | Self-hosted 1,564 passed, 1 skipped; SaaS 1,564 passed, 1 skipped |
| Rehearsal | 20k synthetic instance: 20,605 jobs compared in about 5 s (CLI start included); 19,789 open in both, 816 closed in both, no disagreement |
| Remaining | Seven daily records on the Mac with no disagreement, then the Gate 2 review document |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Agreement after collection; stale and removed agree; disagreements counted, sampled, recorded; one comparison a day |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | Read-only query; the record holds job ids and counts only |
| D Documentation | Pass | Status, changelog, test report, traceability |
| E Operational | Pass | No migration; one small query a day |

## 22. Plan for M3 (V2-3, candidate intelligence)

| Step | Scope | Database | Needs approval |
|---|---|---|---|
| M3.1 | Role taxonomy as data (22 families, 94 skills), job classification and skill extraction, backfill and `verify-v2` check (EB-035) | 0017c | No |
| M3.2a | Resume reading (PDF, Word, text; safety limits) and deterministic extraction with personal-data scrub; golden set G2-1; `jobradar resume check` (EB-030) | None | No |
| M3.2b | Storing resumes: upload, encryption at rest, extraction records, per-user limits (EB-030). The LLM port for optional assist moved to M3.5, next to the provider comparison it depends on (EB-031) | 0018a (`resume`, `resume_extraction`) | No |
| M3.3a | Career profile: candidate skills, experience, education, certifications, projects; from a resume, review, edit and confirm with versions and history; backfill skills from today's preferences (EB-038) | 0018b (`candidate_*`) | No |
| M3.3b | Role families for the user: suggestions with reasons, approve/reject, seniority range, priority, search strategy (EB-038) | none planned (`candidate_role` is in 0018b) | No |
| M3.3c | Preferences split into `user_location_preference`, `user_search_preference`, `user_employer_preference`, with backfill | 0018c | No |
| M3.4 | Per-user matching with explanations and rescoring on the new tables, shadowed against v1 scores before it replaces them (EB-036) | none planned | No |
| M3.5 | AI provider comparison report (EB-032) and the consent screen (EB-034) | none | The provider itself (EB-033) and counsel (EB-037) need Amit's approval |

Self-hosted keeps v1 evaluation until M3.4's shadow comparison shows the new matching agrees or improves (KI-13). Nothing in M3 sends data to a paid or remote service.

## 23. M3.1 — Role taxonomy and job classification (migration 0017c)

| | |
|---|---|
| Objective | Move role families out of code into reviewed data, and record for every job which families and skills it has, with evidence (ROLE_TAXONOMY §1–§5, PRD-ROLE-*) |
| Backlog items | EB-035 |
| Implemented | `domain/taxonomy_v1.yaml`: 7 categories, 22 families (incl. Java backend, full stack, tech lead, staff/principal, engineering manager, AI, LLM, AI platform and ML engineering), 204 titles (canonical, synonym, excluded), 94 skills with 227 aliases, parents and 14 equivalences. `domain/taxonomy.py`: `classify` (exact title 0.95, synonym 0.8, a longer phrase of another family wins, excluded titles map to nothing, family exclusions, skills fallback 0.6 only when the title names no family and never for leadership-required families, children imply parents), `extract_skills` (required/preferred/mentioned from the section a skill appears in, "a plus" lines are preferred, evidence ≤ 300 chars, "Spring Boot" is not also "Spring", the bare word "go" is never Go), `seniority`. `application/taxonomy.py`: `write_roles` on every changed posting, `TaxonomyService.backfill/sync/stats`. CLI `jobradar roles classify|stats`; `db upgrade` syncs and backfills; `verify-v2` "Roles" check |
| Deviations | (1) Ids are uuid5 of the slugs, so code and rows agree without a lookup. (2) No trigram index on `role_title.normalized` yet: `pg_trgm` arrives with 0019, and classification runs in memory. (3) `job.taxonomy_version` added (not in DATA_MODEL) so the backfill knows which jobs to redo. (4) Evaluation still reads the v1 role keywords (KI-13) until M3.4 |
| Files changed | `domain/{taxonomy.py,taxonomy_v1.yaml}`, `application/{taxonomy,runs,upgrade_checks}.py`, `infrastructure/db/models.py`, `bootstrap.py`, `interfaces/cli/main.py`, migration 0017c; tests `unit/test_taxonomy.py` (35), `integration/test_taxonomy.py` (4) |
| Database changes | 0017c (expand): 8 reference tables seeded from the YAML, `job_skill`, `job_role_mapping`, `job.taxonomy_version`. Downgrade drops them |
| API changes | None |
| Tests | Self-hosted 1,603 passed, 1 skipped; SaaS 1,603 passed, 1 skipped (the first runs failed 4 migration tests that still named 0017b as head; fixed and re-run in both modes) |
| Accuracy | 70 labelled titles (62 with a family, 8 without): every one classified as labelled. The ROLE_TAXONOMY target (precision ≥ 0.92, recall ≥ 0.85) is asserted by the test; the 500-title set grows from real postings at Gate 2 |
| Rehearsal | 20k synthetic instance: 0017b → 0017c, then the backfill classified 20,605 jobs in about 100 s (while a test suite ran on the same machine); 16,804 in at least one family; `verify-v2` Roles passed |
| Remaining | Done: the Mac was upgraded to 0017c on 8 Dec 2026 (backup verified, 9,859 jobs classified, `verify-v2` passed). Tuning from its real titles in §24 |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Families and skills written on collection and by the backfill; excluded titles; verify-v2 check |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | Pure local text matching; no data leaves the machine |
| D Documentation | Pass | Status, changelog, test report, traceability |
| E Operational | Pass | Expand-only migration with downgrade; backfill in batches of 500 with SKIP LOCKED |

## 24. M3.1b — Taxonomy tuning from real postings (no migration)

| | |
|---|---|
| Objective | Fix what a sample of 40 open jobs on the Mac showed after M3.1: sales, audit and HR titles got engineering families from their descriptions; plain "Software Engineer" titles got tech lead, staff/principal and architect from their skills; some jobs got four or more families |
| Backlog items | EB-035 |
| Implemented | Taxonomy version 2. The skills fallback runs only for software-engineering titles (engineer, developer, programmer, software, SDE, SWE, DevOps, SRE) without a non-engineering word (sales, account executive, recruiter, audit, marketing, people, HR, support, finance…); it keeps the best two families. Tech lead, staff/principal, both architect families, engineering manager and director are `title_only`: never inferred from skills. "People/HR/business systems engineer" and "internal audit" are excluded titles. The real titles are in the labelled test set |
| Mac sample (taxonomy v1) | 9,859 jobs, 4,079 in a family. Correct: Java backend, full stack, security, SRE, QA, EM, solutions engineer, staff+, and non-tech roles left unassigned. Wrong: the cases above. Missed: "Staff Developer Advocate" (no developer-relations family) and "Lead Systems HPC Engineer" |
| Deviations | None |
| Files changed | `domain/{taxonomy.py,taxonomy_v1.yaml}`; tests `unit/test_taxonomy.py` (36), `integration/test_taxonomy.py` |
| Database changes | None. `jobradar db upgrade` syncs the version 2 rows and re-classifies every job (no schema change, so no backup is needed) |
| Tests | Self-hosted 1,604 passed, 1 skipped; SaaS 1,604 passed, 1 skipped |
| Remaining | Done: deployed 8 Dec 09:17 UTC; 3,216 of 9,859 jobs in a family (was 4,079). Still to tune before matching uses families (M3.4): "Solution Engineer" singular, "Senior Staff … Engineer", "Cloud Data Architect", generic "Software Engineer" titles, "Research Scientist" |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Real wrong titles now right; labelled set still meets the targets |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | Local text matching only |
| D Documentation | Pass | Status, changelog, test report |
| E Operational | Pass | Code deploy plus `db upgrade` (reclassifies in about a minute) |

## 25. M3.2a — Reading and extracting resumes (no migration)

| | |
|---|---|
| Objective | Read a resume file safely and turn its text into explainable facts, with no personal identifiers in any field (RESUME_INTELLIGENCE §2–§4, §8) |
| Backlog items | EB-030 |
| Implemented | `infrastructure/resume/reader.py`: type by magic bytes (PDF, DOCX, UTF-8 text); 5 MiB limit; DOCX refused for macros, more than 1,000 parts, over 50 MiB or 100× expansion, and external template/OLE/frame links; PDF read by pypdf in a child process (`pdf_worker.py`, `python -I`) with a 30 s CPU limit, 512 MiB address-space limit where the OS enforces it, and a 30 s timeout; encrypted PDFs and PDFs over 10 pages refused; under 300 characters is `no_text`. `domain/resume.py`: personal data redacted first (email, phone, profile links except portfolio sites, date of birth, gender, nationality, marital status, address, passport/Aadhaar/PAN lines; only the kinds are reported); section headings by synonym table; date ranges in eight formats ("Mar 2019 – Present", "2019-03 to 2021-11", "03/2019 - 11/2021", "2019 – 2021", "Sept 2018 - Current", "Jan '20 – Dec '21", …) anchor experience entries, with title and employer from the line and up to two lines around it; total experience as the union of non-intern ranges with gaps of 3+ months; skills from the taxonomy dictionary in the skills section and in each entry (a framework counts for its language), with years, last use, primary/secondary and confidence 0.9/0.75/0.6; leadership level and team size (never people manager without "managed …" or reports/performance reviews); education, certifications, metric achievements; current title and seniority. With no headings every confidence is capped at 0.6. `jobradar resume check FILE [--json]` shows the result locally and stores nothing |
| Golden set | `tests/fixtures/resumes.py`: 60 synthetic resumes (30 text, 15 Word, 8 PDF, 7 two-column PDF), six career tracks, five date styles, four header layouts, Indian/EU/US places, and overlapping jobs, gaps, an internship, a career change, an undated entry and no headings; each carries an email, phone, date of birth, address and profile link. Result: skill F1 1.00, entry recall 191/191, total experience within ±6 months 60/60, no personal identifier in any field. The labels come from the generator, so this guards regressions; real-world accuracy is measured on a reviewed sample before Gate 2 |
| Deviations | (1) No malware scan in this step: files are only read in memory and never stored; ClamAV comes with storage in SaaS (M3.2b). (2) LLM assist is not wired yet; the existing local-only Ollama client and the SaaS refusal (`JR_LLM_ENABLED` must be false in SaaS) stay as they are until M3.2b formalises the port |
| Files changed | `domain/resume.py`, `infrastructure/resume/{reader,pdf_worker}.py`, `interfaces/cli/main.py`, `pyproject.toml` (+ `pypdf` 6.21.4, BSD); tests `unit/test_resume.py` (34), `fixtures/resumes.py` |
| Database changes | None |
| API changes | None |
| Tests | Self-hosted 1,637 passed, 1 skipped; SaaS 1,637 passed, 1 skipped |
| Remaining | M3.2b storage and records |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Golden-set targets met; every rejection reason tested |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | Type by content; DOCX bombs, macros and external links refused; PDF parsing isolated in a limited child process; personal data redacted before extraction and never in a field |
| D Documentation | Pass | Status, changelog, test report, traceability |
| E Operational | Pass | No migration; one new pure-Python dependency |

## 26. M3.2b — Storing resumes and what was read from them (migration 0018a)

| | |
|---|---|
| Objective | Keep a user's resumes, encrypted at rest, with the extraction of each, and let the user manage them (DATA_MODEL §3, API-RES-01..08, RESUME_INTELLIGENCE §2) |
| Backlog items | EB-030 |
| Implemented | Migration **0018a**: `resume` (label, sanitised file name, type, size ≤ 5 MiB, sha256 of the plaintext, server-generated `storage_key`, nonce and key id, status, page count ≤ 10, `is_primary`; `ux_resume_primary` one primary per user, `ux_resume_user_sha` one copy of a file per user) and `resume_extraction` (extractor version, encrypted text, sections, result, per-field confidence, warnings, status; one row per resume and extractor version). Both user-owned with row-level security. `application/resumes.py` `ResumeService`: upload reads the bytes with the M3.2a reader, encrypts the original with the data key (AES-GCM, context `resume:<id>`) into `data/resumes/<user>/<id>.bin` (0600, written atomically and removed again if the row does not commit), and runs the deterministic extractor at once; the same file again returns the stored resume (`duplicate: true`); a rejected file is not stored, only an audit row with the reason and size. First resume is primary; deleting the primary promotes the newest other one. Limits per user: SaaS 5 stored and 10 uploads per 24 h (uploads and rejections count), personal edition 50 and 50. Every query names the user (`scope.mine`), so the personal edition's owner connection is scoped too. Capability `resumes` (Everyday, both editions). API: `POST /resumes` (multipart; the body is refused before it is read when it has no Content-Length or is over 5 MiB + 64 KiB), `GET /resumes`, `GET/DELETE /resumes/{id}`, `POST /resumes/{id}/primary`, `POST /resumes/{id}/extract`, `GET /resumes/{id}/extraction`, `GET /resumes/{id}/file` (attachment, `no-store`). Errors: 413 `file_too_large`, 415 `unsupported_media_type`, 422 `resume_rejected` with `details[].reason`, 429 `quota_exceeded`. CLI `jobradar resume add|list|show|primary|reread|delete`. Backups now include `data/resumes` and count `resume` rows |
| Deviations | (1) **Extraction runs during the upload** and the upload answers 201 with the result, not 202 with a task: the deterministic extractor takes milliseconds and the PDF read is already bounded to 30 s. The `user.resume_extract` task arrives with LLM assist (M3.5), when extraction can take longer. (2) **No malware scan** yet: SaaS needs ClamAV before public sign-up (Gate 2 item; tracked as KI-15). The reader never runs embedded content, and stored files are only ever decrypted back to their owner. (3) Rejected files are not stored, so `rejected` and `scanning` statuses are unused until the scan exists. (4) Upload by Telegram and the web screens come with the career profile (M3.3), where the extraction is reviewed. (5) Python dependency `python-multipart` 0.0.34 (Apache-2.0), which FastAPI needs for uploads |
| Files changed | `migrations/versions/20261210_0018a_resume_store.py`, `infrastructure/db/models.py`, `application/resumes.py`, `application/backups.py`, `application/capabilities.py`, `bootstrap.py`, `interfaces/api/app.py`, `interfaces/cli/main.py`, `pyproject.toml`, `uv.lock`; tests `integration/test_resumes.py` (10), `integration/test_cross_tenant.py` (+1), `integration/test_migrations_v2.py` (head) |
| Database changes | 0018a, expand only: two new tables, nothing existing changes. Downgrade drops both tables (files under `data/resumes` stay on disk) |
| API changes | New `/api/v1/resumes*` routes; nothing existing changes |
| Tests | Self-hosted 1,649 passed, 1 skipped; SaaS 1,649 passed, 1 skipped |
| Remaining | M3.3 career profile (0018b) |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Upload, duplicate, rejection, primary, re-read, delete, limits, original download; API and CLI |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass with KI-15 | Encrypted at rest with the data key; server-generated paths checked to stay under `data/resumes`; body size refused before parsing; no file name or content in audit or logs; cross-tenant API test (two SaaS users, probe role) and owner-connection test; malware scan still to do for SaaS |
| D Documentation | Pass | Status, changelog, test report, traceability, runbook, known issues |
| E Operational | Pass | Expand-only migration with tested downgrade; backups cover the new files |

## 27. M3.3a — Career profile (migration 0018b)

| | |
|---|---|
| Objective | One career profile per user, built from a resume and kept by the user, with provenance and confidence on every fact (PRD-PROFILE-001..005, 007; RESUME_INTELLIGENCE §6–§7; CANONICAL §11) |
| Backlog items | EB-038 (profile part) |
| Implemented | Migration **0018b**: `candidate_profile` (one per user: headline, total and relevant experience, seniority, leadership, team size, summary, `field_provenance`, `version`, `status` draft/confirmed), `candidate_profile_version` (snapshot per version), `candidate_skill` (one row per taxonomy skill, or per name when the taxonomy has none), `candidate_experience`, `candidate_education`, `candidate_certification`, `candidate_project`, `candidate_role` (filled in M3.3b). All user-owned with row-level security. `domain/career.py`: skill names to taxonomy skills, resume extraction to profile rows, entry identity, the confirm gate, and when matching may use a fact. `application/career.py` `CareerService`: **from a resume** fills empty fields and adds new skills and entries as `resume_extracted`, refreshes only unconfirmed ones, never overwrites `user_entered`/`user_confirmed`, never re-adds removed items, and returns the diff; **edits** are `user_entered`, header edits need `If-Match` (409 `stale_revision`); **remove** is sticky; **bulk review** confirms or rejects skills, or confirms all extracted skills at confidence ≥ 0.7; **confirm** needs a job or the total and 3 verified skills, then marks reviewed fields and entries `user_confirmed`; every change raises the version and stores a snapshot. Personal edition: `db upgrade` turns `preferences.profile.skills` and `core_skills` (primary) into the owner's `user_entered` skills once; `verify-v2` gains a "Career profile" check. Capability `career_profile` (Everyday, both editions). API under `/api/v1/career/…` (profile, confirm, from-resume, history, skills, review, sections). CLI `jobradar career show|from-resume|add-skill|remove|confirm-skills|confirm|history` |
| Deviations | (1) **Routes are `/api/v1/career/...`**, not `/profile/...` (API-PRO-*): `/api/v1/profile` already serves the claim profile for tailored materials. The v2 API maps them to `/profile` (ADR-V2-016). (2) **`candidate_profile_version`** is new (not in DATA_MODEL) and keeps the history PRD-PROFILE-007 asks for. (3) **Every change raises the version**, not only confirmation: edits are the user's own facts, and `If-Match` needs a version that moves. (4) `removed_by_user` is on every section, not only skills, so a removed job does not come back with the next resume. (5) Skill `category` uses the taxonomy's categories. (6) **No rescore yet** on confirm (PRD-PROFILE-004): matching on these tables is M3.4. (7) Web screens and Telegram come with M3.3b. YAML import/export is optional (PRD-PROFILE-007) and not built |
| Files changed | `migrations/versions/20261210_0018b_career_profile.py`, `infrastructure/db/models.py`, `domain/career.py`, `application/career.py`, `application/upgrade_checks.py`, `application/capabilities.py`, `bootstrap.py`, `interfaces/api/app.py`, `interfaces/cli/main.py`; tests `unit/test_career.py` (17), `integration/test_career.py` (10), `integration/test_cross_tenant.py` (+1), `integration/test_migrations_v2.py` (head) |
| Database changes | 0018b, expand only: eight new tables. Downgrade drops them |
| API changes | New `/api/v1/career/*` routes; nothing existing changes |
| Tests | Self-hosted 1,677 passed, 1 skipped; SaaS 1,677 passed, 1 skipped |
| Remaining | M3.3b role families and search strategy; M3.3c preferences split |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | From a resume, sticky removal, user facts win, stale edit 409, confirm gate, history, sections CRUD, preferences backfill |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | RLS on every new table; cross-tenant API test; owner-connection isolation test; https-only URLs; field and size validation; no personal data from the resume reaches the profile |
| D Documentation | Pass | Status, changelog, test report, traceability, runbook |
| E Operational | Pass | Expand-only migration; the upgrade backfill runs once and `verify-v2` checks it |

## 28. M3.3b — Role families for the profile (no migration)

| | |
|---|---|
| Objective | Suggest role families from the profile with factual reasons and cautions; let the user approve, reject, add, prioritise and set a seniority range and titles; show the search strategy of each approved family (PRD-ROLE-002..004, 006; ROLE_TAXONOMY §4, §6) |
| Backlog items | EB-038 (roles part) |
| Implemented | `domain/roles.py`: score per family = weighted mean of skills 0.45 (required 1.0, common 0.6; a child skill implies its parent; taxonomy equivalences at their weight), titles 0.30 (best classification of a title held in the last 5 years, the family or a child), years 0.15 (years in jobs of the family; 2+ is a full fit) and leadership 0.10 (only where the family expects it). Suggest at ≥ 55, at most 6; a parent is dropped when a child scores ≥ 70; `title_only` families need a mapped title; families that require leadership are never suggested without people-management evidence (a caution says why). Default seniority range: the profile's level to the next IC level. `strategy()`: canonical titles, synonyms + child titles + custom titles, primary skills ∩ family core, framework skills, seniority tokens in range, and exclusions (family, user, rejected families). `application/roles.py` `RoleService`: suggest (keeps approved/rejected states, refreshes scores, withdraws stale suggestions), add by hand (approved), update (state, priority 1–20, seniority range checked, up to 20 titles of ≤ 120 characters, de-duplicated), strategies, and the taxonomy browse. Uses only usable facts (verified, or extracted at confidence ≥ 0.7). API: `GET /role-families`, `GET/POST /career/roles`, `POST /career/roles/suggest`, `PATCH /career/roles/{id}`, `GET /career/search-strategy` (capability `career_profile`). CLI `jobradar career roles [--suggest]`, `career role`, `career strategy` |
| Deviations | (1) The taxonomy has no typical-years band per family, so years are a floor (2 years = full fit), not a band. (2) A rejected family stays rejected; the spec's "unless the profile changes materially" re-suggestion is left for M3.4 together with rescoring. (3) Generic titles such as "Software Engineer" map to no family (open taxonomy item), so such a job adds no title evidence; tuning is in M3.4. (4) Matching does not use approved families yet (M3.4) |
| Files changed | `domain/roles.py`, `application/roles.py`, `application/capabilities.py`, `bootstrap.py`, `interfaces/api/app.py`, `interfaces/cli/main.py`; tests `unit/test_roles.py` (6), `integration/test_roles.py` (5), `integration/test_cross_tenant.py` (+1) |
| Database changes | None (`candidate_role` came with 0018b) |
| API changes | New routes only |
| Tests | Self-hosted 1,689 passed, 1 skipped; SaaS 1,689 passed, 1 skipped |
| Remaining | Web screens for resume, profile and roles; M3.4 matching |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Suggest, approve, reject, re-suggest keeps decisions, add, validation, strategy |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | Per-user rows (owner connection and cross-tenant API tests); input limits on titles and ranges |
| D Documentation | Pass | Status, changelog, test report, traceability |
| E Operational | Pass | No migration; code-only deploy |

## 29. M3.3c — Where and how you search (migration 0018c)

| | |
|---|---|
| Objective | Move the parts of the preferences document that the per-user matcher filters on into per-user tables: preferred countries and cities with priority and arrangement, search settings (remote mode, salary floor in any currency, job types, minimum relevance, maximum job age), and followed or excluded employers (DATA_MODEL §4; PRD-PREF-001..005; API-PREF-01..03, 06..08, 10) |
| Backlog items | EB-038 (preferences part) |
| Implemented | Migration 0018c: `user_location_preference` (country FK, optional city, priority 1–3, enabled, arrangements ⊆ remote/hybrid/onsite, relocation, sponsorship and work authorization yes/no/unknown; one row per country and city, city case ignored), `user_search_preference` (one row per user; salary floor needs amount, currency and period together), `user_employer_preference` (follow or exclude); row-level security on all three. `application/search_prefs.py` `SearchPreferenceService`: read all, supported countries, replace locations (at most 30; refused lists change nothing), patch search settings (every field validated), follow/exclude/clear an employer. `db upgrade` copies once from the current preferences document: India with Noida and Gurugram at priority 1 and the rest of NCR at priority 2, the INR floor as a yearly floor (base when fixed pay is preferred), the exclusion age as the maximum job age; in the personal edition, blocked companies become excluded and priority companies followed. `verify-v2` adds a Preferences check. API: `GET /preferences` also returns `locations`, `search` and `employers` (additive); `PUT /preferences/locations`, `PATCH /preferences/search`, `GET /preferences/employers`, `PUT/DELETE /preferences/employers/{employer_id}`, `GET /countries` (capability `preferences`). CLI `jobradar prefs where`, `prefs location`, `prefs search`, `prefs employer` |
| Deviations | (1) Today's scoring still reads the preferences document; the new tables are read by the per-user matcher in M3.4, so nothing visible changes yet. (2) API-PREF-01's "notifications" and "advanced" parts stay in the document until M5 and M3.4. (3) In SaaS the shared company registry's statuses are not copied into a user's employer choices. (4) Rescoring on change (`match.user_rescore`) comes with M3.4 |
| Files changed | `migrations/versions/20261210_0018c_user_preferences.py`, `infrastructure/db/models.py`, `application/search_prefs.py`, `application/upgrade_checks.py`, `application/capabilities.py`, `bootstrap.py`, `interfaces/api/app.py`, `interfaces/cli/main.py`; tests `unit/test_search_prefs.py` (11), `integration/test_search_prefs.py` (6), `integration/test_cli.py` (+1), `integration/test_cross_tenant.py` (+1), `integration/test_migrations_v2.py` (head) |
| Database changes | Three new tables (expand only); downgrade drops them |
| API changes | New routes; one additive change to `GET /preferences` |
| Tests | Self-hosted 1,708 passed, 1 skipped; SaaS 1,708 passed, 1 skipped |
| Remaining | Web screens for resume, profile, roles and preferences; M3.4 matching |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | One-time copy, replace locations, search settings, employer choices, CLI and API flows |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | RLS on the three tables; per-user rows on the owner connection and through the cross-tenant API test; every input bounded |
| D Documentation | Pass | Status, changelog, test report, traceability, runbook |
| E Operational | Pending | Mac upgrade 0017c → 0018c needs Amit's go (backup, `db upgrade`, `verify-v2`) |

## 30. M3.4a — Matching engine (no migration)

M3.4 is split so each step can be checked before the next (plan; EB-036):

| Step | Content | Migration |
|---|---|---|
| M3.4a | Pure engine: eligibility rules, relevance components with coverage, preference fit, rank, band, confidence, salary status, template explanations | None |
| M3.4b | Matching service on the stored facts; results kept as score history beside the v1 scores (shadow), `jobradar match` CLI and a comparison report | 0018d (`job_match_score`, explanation columns) |
| M3.4c | Triggers: new jobs per batch with candidate selection, rescoring on profile, role and preference changes (debounced tasks) | 0018e (`match_candidates` function; was "none planned") |
| M3.4d | Switch the owner's views to the new matches once the comparison is reviewed; needs Amit's go because it changes what he sees | None planned |

| | |
|---|---|
| Objective | The matching of JOB_MATCHING_ENGINE §1–§6 as pure functions, so the rules can be tested without a database (PRD-MATCH-002..004, 006..008) |
| Backlog items | EB-036 (engine part) |
| Implemented | `domain/matching.py`: inputs `Candidate` (skills with tier, last use and whether usable; approved families with priority, seniority range and excluded titles; rejected families; seniority, experience, leadership), `Wants` (places with priority, arrangements, relocation and sponsorship; remote mode; excluded places; salary floor; employment types; freshness; followed and excluded employers) and `Posting` (skills by importance, family mappings, experience, type, lifecycle, offices, arrangement, remote scope, visa, pay). **Eligibility**: location/remote scope, authorization, seniority (≥ 2 levels outside fails), employment type, exclusions (employer, title, place), lifecycle, freshness; any fail → ineligible, location unknown → unknown, authorization unknown → likely eligible; missing data never fails. **Relevance** (version `m2.0`): core skills (required 1.0, preferred 0.4, mentioned 0.15; child skill counts for its parent; equivalents capped at 0.7; skills last used over 5 years ago 0.6; unconfirmed resume skills 0.5), role alignment (approved 1.0, related 0.7, skills-only 0.5, rejected 0.2), seniority and years, technical depth (architecture and practice skills), leadership (only when the family or posting asks); coverage-aware mean, low evidence below 60 %. **Preference fit**: location priority 40 %, arrangement 25 %, salary 25 % (SALARY_INTELLIGENCE §6 statuses; undisclosed neutral), employer 10 %. **Rank** = 0.75 × relevance pulled toward 50 by missing evidence + 0.25 × fit. Explanations are template keys with facts (`render`) |
| Deviations | (1) `domain` and `education_certs` are always unknown: postings have no extracted domain or degree yet, so they are excluded rather than scored 0. (2) Seniority uses one scale across ladders (lead 3.5, manager = staff) for distances. (3) A user with no location rows gets location "unknown", not ineligible. (4) No golden-set calibration yet (§9): weights are the spec's hypotheses; the comparison with v1 in M3.4b is the first check |
| Files changed | `domain/matching.py`; tests `unit/test_matching.py` (48) |
| Database changes | None |
| API changes | None |
| Tests | Unit suite 997 passed (48 new); integration suites run in CI only (no database code changed) |
| Remaining | M3.4b–d |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | 17 eligibility cases, relevance components, salary statuses, fit, explanations |
| B Quality | Pass | ruff, mypy strict, import contracts |
| C Security | Pass | Pure code; no new inputs |
| D Documentation | Pass | Status, changelog, test report, traceability |
| E Operational | Pass | Nothing to deploy beyond code; nothing visible changes |

## 31. M3.4b — Stored matches beside today's scores (migration 0018d)

| | |
|---|---|
| Objective | Run the M3.4a engine on the stored facts for a user, keep the results with their versions, and compare them with the v1 scores before anything switches (PRD-MATCH-005, PRD-MATCH-010; JOB_MATCHING_ENGINE §4, §9) |
| Backlog items | EB-036 (service part) |
| Implemented | Migration 0018d: `job_match_score` (user-owned, RLS; one row per user, job, scoring version, profile version and preferences revision; eligibility and rules, relevance, coverage, components, fit, rank, band, confidence, low evidence, salary status, families, explanation as template keys, gaps) and `scoring_config` (global; `m2.0` seeded active with the engine's weights and thresholds). `application/matching.py` `MatchService`: `run` loads the profile (usable skills, approved and rejected families with their settings, seniority, experience, leadership), the search preferences (places, floor converted to USD with the newest stored rate, employer choices) and the facts of open jobs in batches of 500 (skills, family mappings, offices, remote eligibility, pay), evaluates, and upserts rows only where a value changed; `show` gives one job's newest match with its reasons as sentences; `compare` sets the newest `m2.0` matches against v1 (eligibility and band matrices and agreement, top-50 overlap, Spearman of v1 fitness with relevance) and can append it to `data/shadow/match_compare.jsonl`. `RoleService.backfill_from_preferences`: on `db upgrade`, the v1 role targets become approved role families once (java_lead → Java backend + Tech lead, java_senior → Java backend, full_stack, tech_lead, staff → Staff/principal, manager → Engineering manager, ai → AI + LLM engineering), so the comparison is meaningful. `verify-v2` adds a Matching check. CLI `jobradar match run|show|compare [--record|--history]` |
| Deviations | (1) **`job_match_score` is a new table**, not the renamed `job_score` (DATA_MODEL §9): v1 keeps writing `job_score` until the switch-over, and the two must live side by side for the comparison; `job_score` retires with v1. (2) Matching is run by hand (`match run`) in this step; triggers come in M3.4c. (3) Users cannot override weights yet (API-PREF-09, later) |
| Files changed | `migrations/versions/20261211_0018d_match_scores.py`, `infrastructure/db/models.py`, `application/matching.py`, `application/roles.py`, `application/upgrade_checks.py`, `bootstrap.py`, `interfaces/cli/main.py`; tests `integration/test_matching.py` (8), `integration/test_cli.py` (+1), `integration/conftest.py` (keeps `scoring_config`), `integration/test_migrations_v2.py` (head) |
| Database changes | Two new tables (expand only); downgrade drops them |
| API changes | None |
| Tests | Self-hosted 1,765 passed, 1 skipped; SaaS 1,765 passed, 1 skipped |
| Remaining | M3.4c triggers; on the Mac, after the upgrade: `match run` and `match compare --record` to review before M3.4d |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Run, unchanged rerun writes nothing, new profile version adds history, closed jobs skipped, comparison, role backfill once |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | RLS on `job_match_score`; per-user rows tested on the owner connection |
| D Documentation | Pass | Status, changelog, test report, traceability, runbook |
| E Operational | Pending | Mac upgrade to 0018d needs Amit's go |

## 32. M3.4c — Matching follows changes (migration 0018e)

| | |
|---|---|
| Objective | Keep each user's matches current without a manual run: after profile, role-family and preference edits, after each job search, and for new or changed jobs in SaaS collection (JOB_MATCHING_ENGINE §3, §4; PRD-MATCH-001, PRD-PROFILE-004, PRD-PREF-006) |
| Backlog items | EB-036 (triggers part) |
| Implemented | Migration 0018e: `match_candidates(job_ids uuid[])`, a `SECURITY DEFINER` SQL function with a pinned `search_path` that returns (user, job) id pairs: approved family equal to the job's family or its parent or child, remote or a country in common (or no country on either side), employer not excluded; unmapped jobs go to users with an approved family whose skills cover at least half of the job's skills. `MatchService`: `request_rescore_in` (one open `match.user_rescore` task per user, starting a minute later, enqueued in the transaction of the edit), `candidates`, `enqueue_jobs` (one `match.jobs` task per user and 500 jobs). Hooks: `CareerService` on every profile version, `RoleService` on add and update, `SearchPreferenceService` on locations, search settings and employer choices. The worker has a `match` lane (its own thread) for both kinds; after each job search run it queues the owner's rescore; the daily shadow task also records the owner's match comparison. SaaS processing queues `match.jobs` for the new and changed jobs of each source page |
| Deviations | (1) A migration was not planned for M3.4c: the selection crosses users, and in SaaS the application role sees one user per transaction, so it needs a definer function. It returns ids only and takes only job ids. (2) Debounce is "one open task per user, started a minute after the first edit", not a sliding window. (3) Preference-only changes rescore everything rather than eligibility and fit alone (TC-MATCH-09's cheaper path), since a full run of the owner's ~10k jobs takes seconds |
| Files changed | `migrations/versions/20261211_0018e_match_candidates.py`, `application/matching.py`, `application/worker.py`, `application/ingestion.py`, `application/career.py`, `application/roles.py`, `application/search_prefs.py`, `bootstrap.py`; tests `integration/test_matching.py` (+3), `integration/test_cross_tenant.py` (+1), `integration/test_migrations_v2.py` (head) |
| Database changes | One function (expand only); downgrade drops it |
| API changes | None |
| Tests | Self-hosted 1,769 passed, 1 skipped; SaaS 1,769 passed, 1 skipped |
| Remaining | M3.4d switch-over after the comparison on the Mac is reviewed |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Edits queue one rescore per user; candidate selection (family, parent, other family, excluded employer); worker lane runs `match.jobs` |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | Under a role bound by RLS, `candidate_role` reads return nothing while `match_candidates` returns only the matching user's id pair |
| D Documentation | Pass | Status, changelog, test report, traceability, runbook |
| E Operational | Pending | Mac upgrade to 0018e needs Amit's go |

## 33. M3.4e — Calibrate matching against the Mac comparison; open-file limit (no migration)

| | |
|---|---|
| Objective | Fix what the first comparison on the Mac (11,108 jobs: new eligibility agreed with today's 67%, top-50 overlap 0.14) showed to be wrong in the new matching, before the M3.4d switch-over; fix the server losing name lookups after running a while |
| Backlog items | EB-036 (calibration), EB-024 (geo parsing) |
| Findings | (1) 386 jobs today's scoring keeps were location fails. 19 of 20 sampled were We Work Remotely "Anywhere in the World" postings whose description begins "Headquarters: Remote, US"; the restriction pattern read that as "US only". (2) About 1,200 remote rows had no country: "US - Remote Zone 1", "Remote - California", "USA - Remote - CA", "UK - Remote Zone 1", "Republic of Ireland (Remote", "Remote-Friendly US". (3) A remote job that also names an office in India failed on its remote scope. (4) The seniority rule was unknown for every job: the profile has no stated level or years. (5) The server's open-file soft limit under launchd is 256; after it ran out, every lookup failed until a restart |
| Implemented | `domain/geo.py`: lines starting "Headquarters", "HQ", "Head office" or "Company location" are dropped before restriction, timezone and worldwide wording is read; labels that name no place directly are read chunk by chunk (" - ", brackets, "Zone N"), then word by word (only capitalised two- or three-letter codes, so "join us" is not the US); full US state names (Georgia left out, it is a country); "Republic of Ireland". `application/geo.py` `PROCESSING_VERSION` 2, so `db upgrade` rereads every job. `domain/matching.py`: a remote job passes location when it also names an office in one of your places; when the profile has no level, years of experience give one (`level_for_years`: under 1 intern, 2.5 junior, 5 mid, 9 senior, 13 staff, else principal). `CareerService.backfill_experience_from_preferences`: on `db upgrade`, the profile's empty total experience takes the preferences' `experience.target_years` (what today's scoring already uses as your years). `observability/files.py`: the server raises its soft open-file limit to 4096 (within the hard limit) at start and records its open files every 5 minutes in `data/open_files.json`, warning in the log above 80%; the launchd plist asks for 4096 too; `jobradar doctor` gains "Open files" |
| Deviations | Scoring version stays `m2.0`: the engine is still in shadow, and the comparison is rerun after deploy |
| Files changed | `domain/geo.py`, `domain/geo_data.py`, `domain/matching.py`, `application/geo.py`, `application/career.py`, `application/doctor.py`, `observability/files.py` (new), `interfaces/cli/main.py`, `interfaces/cli/launchd.py`; tests `unit/test_geo.py` (+15), `unit/test_matching.py` (+2), `unit/test_open_files.py` (new, 12), `integration/test_career.py` (+1), `integration/test_doctor.py`, `integration/test_geo.py` |
| Database changes | None (data: geo reread, profile years backfilled once) |
| API changes | None |
| Tests | Self-hosted 1,799 passed, 1 skipped; SaaS 1,799 passed, 1 skipped |
| Remaining | Deploy (code, `db upgrade` for the reread and backfill, `service install` once for the plist), rerun `match run` and `match compare --record`, then review with Amit before M3.4d |

### Gate status

| Gate | Result | Evidence |
|---|---|---|
| A Functional | Pass | Mac labels resolve; HQ line ignored; restriction still beats worldwide wording (TC-GEO-02); office-in-your-country pass; years-based seniority; one-time experience backfill |
| B Quality | Pass | ruff, mypy strict, import contracts; both suites |
| C Security | Pass | No new inputs or endpoints; the status file holds counts only |
| D Documentation | Pass | Status, changelog, known issues, test report, runbook |
| E Operational | Pending | Mac deploy and comparison rerun |

## 34. M3.2c — Resume reader fixes from the first real resume (no migration)

| | |
|---|---|
| Objective | Fix what the owner's own resume showed when it was loaded on the Mac (12 Dec): roles stacked under one company lost the employer, and a bracketed city joined the title |
| Backlog items | EB-030 |
| Implemented | `domain/resume.py` (extractor `det-2`): a role directly under another role with no body of its own takes that role's employer (a promotion); a bracketed part ("Engineer (Mumbai)") is its own piece, so a city is never part of a title; a city run into the employer's name ("Acme Technology Noida") is dropped, but not a name ending "of <place>" ("Bank of India") |
| Deviations | None. Existing resumes keep their det-1 reading until `jobradar resume reread`; the profile never overwrites what the user entered |
| Files changed | `domain/resume.py`; tests `unit/test_resume.py` (+1) |
| Database changes | None |
| API changes | None |
| Tests | Unit 1,027 passed (golden set targets still met); `integration/test_resumes.py` and `test_career.py` 21 passed in each edition; full suites in CI |
| Remaining | On the Mac: `resume reread` and `career from-resume` |

## 35. M3.4f — Side-by-side review before the switch-over (no migration)

| | |
|---|---|
| Objective | Agreement with today's scores is not the goal in itself (the new matching is meant to differ), so before M3.4d the owner judges the two top lists directly |
| Backlog items | EB-036 |
| Implemented | `MatchService.review(n)`: the top `n` open jobs by the new rank (not ineligible) and by today's priority (not ineligible), each with both verdicts and the new matching's first three reasons. CLI `jobradar match review [--n 25] [--out file.md]` marks jobs in both lists |
| Deviations | None |
| Files changed | `application/matching.py`, `interfaces/cli/main.py`; tests `integration/test_matching.py` (+1), `integration/test_cli.py` |
| Database changes | None |
| API changes | None |
| Tests | `test_matching.py` and `test_cli.py` 28 passed in each edition; full suites in CI |
| Remaining | Run on the Mac and share the lists with Amit; M3.4d on his go |

## 36. M3.4g — Fixes from the first side-by-side review (no migration)

| | |
|---|---|
| Objective | Fix what the owner's first `match review` on the Mac showed (12 Dec) |
| Backlog items | EB-036, EB-024, EB-035, EB-038 |
| Findings | (1) Remote jobs whose title limits them to one country ("… \| USA \| Remote", "US Remote", "(Chile)", "Remote @ Florida", "West Coast Preferred") were read as worldwide from the description. (2) "Business Development Manager" mapped to Engineering Manager through the synonym "development manager". (3) Re-reading a resume after the M3.2c reader fix added the corrected jobs beside the old readings (10 jobs instead of 6). (4) The same posting listed twice gets two verdicts (two job rows): duplicate postings are EB-074 (M4) |
| Implemented | `domain/geo.title_places`: whole title chunks (split on `\|`, brackets, `@`, `/`, commas, " - ", and the words remote/based) that name a country, region, US state or a US coast restrict a remote job; they are added before the description is read, so they beat worldwide wording (TC-GEO-02). `remote_scope(..., title=)`; `application/geo` passes the title; `PROCESSING_VERSION` 3. Taxonomy v3: `engineering_manager` excludes business, sales, partner, market and channel development manager titles. `CareerService.apply_resume`: entries this same resume gave before that the new reading no longer gives are removed, unless the user edited, confirmed or removed them; `ApplyResult.dropped`, printed by `career from-resume` |
| Deviations | (4) left to EB-074 as planned |
| Files changed | `domain/geo.py`, `domain/taxonomy_v1.yaml`, `application/geo.py`, `application/career.py`, `interfaces/cli/main.py`; tests `unit/test_geo.py` (+12), `unit/test_taxonomy.py` (+1), `integration/test_career.py` (+1) |
| Database changes | None (data: `db upgrade` rereads locations and reclassifies jobs) |
| API changes | None (`from-resume` API result unchanged) |
| Tests | Self-hosted 1,815 passed, 1 skipped; SaaS 1,815 passed, 1 skipped |
| Remaining | Mac: pull, `db upgrade` (reread + reclassify, no schema change), restart, `career from-resume`, `match run`, `match review` |

## 37. M3.5a — AI reading port, golden-set check and provider comparison (no migration)

| | |
|---|---|
| Objective | Prepare the optional AI reading of resumes without switching anything on (V2-3) |
| Backlog items | EB-031, EB-032 |
| Implemented | `application/resume_assist.py`: `LlmProvider` port (the Ollama client fits it); `suggest` removes identifiers (`resume.redact` plus the name line), caps the text at 24,000 characters, asks for skills and jobs as JSON and keeps only skills found in the taxonomy and jobs with a YYYY-MM start; `merged_entries` only fills a missing title or employer of an entry the deterministic reader dated. `evaluate` scores reader alone vs reader plus AI on the golden set; a provider is worth it only with F1 gain ≥ 0.03 and no loss of entry recall. CLI `jobradar resume eval [--provider none\|ollama] [--limit N]`. The golden set moved to `infrastructure/resume/golden.py` so the CLI can use it (tests keep a shim). Report [AI_PROVIDER_COMPARISON.md](../product-v2/07-integrations/AI_PROVIDER_COMPARISON.md) |
| Findings | The reader scores F1 1.000 and entry recall 1.000 on its own golden set, so a held-out synthetic set is needed before any provider can show a gain (M3.5b) |
| Deviations | No hosted adapter yet: it waits for Amit's provider pick and sign-up (EB-033). Nothing is sent anywhere by default; SaaS stays on `none` |
| Files changed | `application/resume_assist.py` (new), `infrastructure/resume/golden.py` (moved from `tests/fixtures/resumes.py`), `interfaces/cli/main.py`, `pyproject.toml` (lint ignores for the golden set); tests `unit/test_resume_assist.py` (13) |
| Database changes | None |
| API changes | None |
| Tests | Self-hosted 1,828 passed, 1 skipped; SaaS 1,828 passed, 1 skipped |
| Remaining | Mac: `resume eval --provider ollama`. M3.5b: consent record and screen (EB-034), held-out set, hosted adapter after sign-up |

## 38. M3.5b — Consent screen for AI reading (no migration)

| | |
|---|---|
| Objective | Let each user grant or withdraw AI help reading their resume, naming the service first (PRIVACY_AND_CONSENT §3) |
| Backlog items | EB-034 (TC-PRIV-01) |
| Implemented | `AccountService.consents`, `has_consent`, `set_consent` (optional kinds only: `ai_processing`, `marketing`; each change appends a `user_consent` row and an audit event, the log is never edited). `resume_assist.notice` names the AI reader: SaaS "No AI service is switched on" until a provider is picked; personal edition the local Ollama model. `ai_reading_allowed`: SaaS needs a provider and the user's consent; personal edition only the local model. API `GET /api/v1/me/consents` (API-AUTH-15), `POST /api/v1/me/consents` (API-AUTH-16) (capability `account`, both editions, CSRF). Settings → Account → Privacy panel |
| Deviations | No migration: `user_consent` (0011) already holds the kinds. The held-out resume set and the hosted adapter move to M3.5c, after Amit picks a provider |
| Database changes | None |
| API changes | Two additive endpoints |
| Tests | `unit/test_resume_assist.py` (+2), `integration/test_accounts.py` (+2), `integration/test_api.py` (+1). Self-hosted 1,833 passed, 1 skipped; SaaS 1,833 passed, 1 skipped |
| Remaining | M3.5c: hosted adapter, held-out set, provider accuracy run (after EB-033 sign-up) |

## 39. M4 plan (V2-4, discovery experience)

| Sub-milestone | Scope | Migration |
|---|---|---|
| M4.1 | Job search (PG full-text + trigram), save / dismiss / seen, saved searches, JobFilterV1; first `/api/v2` routes | 0019 |
| M4.2 | Feed: sections by role family, grouping (one or two dimensions), facets, freshness (API-JOB-01..03) | none planned |
| M4.3 | Duplicate postings: "Also posted N more times" with sources and links (EB-074, AT-37) | possibly 0019a |
| M4.4 | Job detail v2 (fixed header, tabs Job details / Company / Application), salary display rules (PRD-SALARY-009/010) | none |
| M4.5 | New Jobs screens in the web app on `/api/v2` (feed, search, saved), Home as an action page, three-layer navigation (ADR-V2-023) | none |
| M4.6 | Applications reshape (stage + outcome), Companies workspace, profile links (portfolio) | possibly |
| Owner steps | Repository private (EB-046, approved; needs Mac git sign-in first), hosting pick and staging (EB-045), alpha terms (EB-037) | — |

## 40. M4.1 — Job search, saved jobs and saved searches (migration 0019)

| | |
|---|---|
| Objective | One search over all open jobs with the user's match laid over it, plus save, hide and saved searches (V2-4) |
| Backlog / requirements | API-JOB-04, API-JOB-06..11, API-SRCH-01..05, ADR-V2-005 |
| Implemented | Migration **0019**: `pg_trgm`; stored generated `job.search_tsv` (title A, first 20,000 description characters B, English) with GIN; trigram GIN on `job.normalized_title`; `saved_search` (RLS, unique name per user, one default); a guard that fails the upgrade if a table with `user_id` lacks RLS (account and system tables exempt). `domain/job_filter.py` (JobFilterV1: validated, every problem reported, unknown fields refused, `salary_band`). `application/search.py` `SearchService`: search ranks by text rank plus title similarity with `q`, else by the user's rank score, then newest; hides dismissed and ineligible by default; JobCards with employer, locations, base pay, match and `user_state`; save / dismiss / undo (only undoes the current state), seen (≤ 200, only `new` rows), saved jobs, saved-search CRUD (≤ 25 per user). API `/api/v2/...` under the new capability `job_search` (both editions); CSRF now covers every `/api/` path |
| Deviations | Indexes built in the migration transaction, not `CONCURRENTLY` (seconds at this size). Cursors are offsets into the ranked list (rank expressions are not stable keys); a page can shift if jobs change between requests. v2 dismiss is not mirrored to the v1 "skipped" status. Saved jobs are ordered by first seen, not by when saved (no `saved_at` column) |
| Database changes | 0019 (expand only) |
| API changes | Additive: `/api/v2/jobs/search`, `/api/v2/jobs/{id}/save`, `/dismiss`, `/api/v2/feed/seen`, `/api/v2/saved-jobs`, `/api/v2/saved-searches[/{id}]` |
| Tests | `unit/test_job_filter.py` (20), `integration/test_search.py` (4), cross-tenant (+saved jobs, hidden jobs, saved searches), editions (v2 routes in the registry). Self-hosted 1,861 passed, 1 skipped; SaaS 1,861 passed, 1 skipped |
| Remaining | Mac: 0019 needs Amit's go. M4.2 feed |

## 41. M4.2 — Feed: role sections, grouping and facets (no migration)

| | |
|---|---|
| Objective | The personalised feed behind the new Jobs screen (V2-4; API_SPECIFICATION §3.7) |
| Backlog / requirements | API-JOB-01..03 (Feed sections, grouping, facets in the V2-4 roadmap) |
| Implemented | `application/feed.py` `FeedService`: the user's scored jobs (`job_match.scoring_version` set) passing JobFilterV1, best first. `sections()`: "All roles" plus approved role families with total / new / strong counts. `feed()`: grouping on one or two of country, city, remote, salary band, employer, seniority, employment type, industry, role; each leaf has its count, first items and a cursor; `group` + `subgroup` page one leaf. A job is counted once per view (first office country; no country and remote → "Remote, no country stated"). Salary bands from the base pay's USD annual figure; "not comparable" when the match says so. `facets()`: top 15 values per facet for the current filters. Freshness: count of stale jobs with a notice. Routes `/api/v2/feed`, `/feed/sections`, `/feed/facets` |
| Deviations | Freshness reports stale jobs, not per-source health (source health is admin-only in SaaS) |
| Database changes | None |
| API changes | Additive |
| Tests | `integration/test_search.py::test_feed_sections_groups_and_facets` (both editions) |
| Remaining | M4.3 duplicates |

## 42. M4.3 — "Also posted N more times" and possible duplicates (no migration)

| | |
|---|---|
| Objective | Show deterministic duplicates as one job with every posting, and fuzzy pairs as possible duplicates (DEDUPLICATION §6, PRD-JOB-012) |
| Backlog / requirements | EB-074 (part), TC-DEDUP-06..07, PRD-TELEGRAM-007 |
| Implemented | JobCards carry `also_posted` (source identities − 1) and `possible_duplicates` (pending `dedupe_candidate` pairs). `SearchService.postings(job_id)`: every posting merged by L1–L4 keys with source, link (latest record), location as posted, first and last seen; possible duplicates as cards with a reason ("same company and title, same place / a different place"); never merged. `GET /api/v2/jobs/{id}/postings`; bot `/listings <id>` |
| Deviations | The v1 company-and-title grouping on the web and `/others` stay until the new Jobs screens replace the v1 list in M4.5 (then both are retired, TC-DEDUP-08). The review-queue item for possible duplicates comes with Home in M4.5 |
| Database changes | None |
| API changes | Additive (`also_posted`, `possible_duplicates` on cards; postings route) |
| Tests | `integration/test_search.py::test_postings_and_possible_duplicates`, `integration/test_telegram.py::test_listings_shows_where_a_job_is_posted` |
| Remaining | M4.4 job detail v2 |

## 43. M4.4 — Job detail v2 and one salary formatter (no migration)

| | |
|---|---|
| Objective | One job view with a fixed header and the Job details / Company / Application tabs (PRD-UX-016), and one shared salary formatter (PRD-SALARY-009/010, DEC-10.8/10.9) |
| Backlog / requirements | EB-075, API-JOB-05, PRD-SALARY-009, PRD-SALARY-010, PRD-UX-016 |
| Implemented | `domain/salary_display.py`: `amount()` (₹ lakh/crore, k/M elsewhere), `describe()` returning label, text as posted, an approximate conversion line with rate, date and source, and a status (`disclosed`, `no_currency` → "Currency not disclosed", `no_period` → "pay period not stated", `not_disclosed`). Pay period and currency are never inferred. `SearchService.detail(job_id)` and `GET /api/v2/jobs/{id}`: the card (header), description, every pay component, skills by importance, this user's application, and the match explanation (`MatchService.show`), kept separate from eligibility |
| Deviations | The Company tab reuses the existing company endpoints until M4.6 |
| Database changes | None |
| API changes | Additive |
| Tests | `unit/test_salary_display.py` (6), `integration/test_search.py::test_job_detail_v2_header_pay_and_tabs` |
| Remaining | M4.5 new Jobs screens and navigation |

## 44. M4.5a — Job page shows where a job is posted; v1 grouping retired (no migration)

| | |
|---|---|
| Objective | Replace the interim company-and-title grouping (DEC-10.10) with EB-074 on the web and in Telegram, and show pay through the shared formatter |
| Backlog / requirements | EB-074, EB-075 (part), PRD-JOB-012, TC-DEDUP-08, AT-37 |
| Implemented | `RunService.list_jobs` lists every job on its own (the `group` option is gone) and `job_counts` counts one per job; `JobView.also_posted` from `job_source_identity`. Web: `Postings.tsx` ("Also posted N more times" with site, link, place, first/last seen; possible duplicates with the reason and an Open link) replaces `OtherPostings.tsx`; list rows show "Also posted N more times"; the job header shows pay from `GET /api/v2/jobs/{id}` with the approximate conversion. Telegram: job card says "Also posted N more times: /listings id"; `/others` is an alias of `/listings` and leaves the command menu |
| Deviations | `similar_ids`, `other_postings` and `other_postings_total` stay in v1 responses, always empty, so older clients keep working |
| Database changes | None |
| API changes | v1: grouping retired (rows that were folded now appear on their own); `also_posted` added. Additive in shape |
| Tests | `integration/test_listing.py` (4), `integration/test_api.py::test_jobs_api_lists_each_posting_on_its_own`, `integration/test_telegram.py::test_each_posting_is_its_own_job_in_telegram`; browser check of the job page |
| Remaining | M4.5b navigation and Home |

## 45. M4.5b — Navigation on three layers and an in-app Profile (no migration)

| | |
|---|---|
| Objective | The everyday navigation of DEC-10.5 / ADR-V2-023 and a Profile screen on the M3 career-profile and resume APIs |
| Backlog / requirements | EB-041 (part), EB-038 (screens), PRD-UX-003, PRD-UX-012, PRD-PROFILE-007 |
| Implemented | `nav.ts`: Home, Jobs, Applications, Companies, Profile (layer 1); Operations (`/automation`, layer 2) sits apart at the bottom of the sidebar and in the phone "More" menu; Settings in both the sidebar and the account menu. Labels: Overview → Home, Discover → Jobs, Automation → Operations, Resume Studio → Tailored documents (under Profile). `features/profile/ProfilePage.tsx`: resumes (upload PDF/DOCX/TXT ≤ 5 MB, use, fill profile from it, download, delete), About you (headline, level, years, summary; provenance badge per field; save with If-Match; 412 explained), skills by tier (add, remove; unconfirmed marked), experience, education, certifications, projects (remove), confirm. `api.upload` (multipart with CSRF), `api.patchWith`. API: `DataKeyError` now answers 503 `data_key_unavailable` with the fix, instead of a 500 |
| Deviations | Advanced (weights, scoring rules, discovery controls) stays in Settings → Match score and Operations until EB-067. Operations is a sidebar item, not a Settings sub-page, so nothing moves behind an extra click. Editing a single experience entry in place comes with M4.6 |
| Database changes | None |
| API changes | Additive (new error code) |
| Tests | `integration/test_api.py::test_missing_data_key_is_a_clear_503`, `frontend ProfilePage.test.ts`; browser check: upload, fill profile, add skill, sections render |
| Remaining | M4.5c Home and the review queue |

## 46. M4.5c — Home with the review queue (no migration)

| | |
|---|---|
| Objective | Home as an action page (PRD-UX-013) with a review queue that holds only items needing a human (PRD-UX-014) |
| Backlog / requirements | EB-069, EB-070, EB-074 (review-queue item), TC-UX-12, TC-UX-13 |
| Implemented | `application/review.py` `ReviewService.queue()`: **Needs my decision** (pending Gmail suggestions and discovered companies, personal edition only; unconfirmed profile skills), **Needs verification** (jobs where eligibility is unclear, the same count as the Jobs "Needs review" view; possible duplicates among the user's matched jobs), **System issue** (Gmail sign-in expired, personal edition), **Awaiting a reply** (applications at "applied" for over 14 days). Each item has a count, a sentence and the screen that resolves it. `GET /api/v2/review` (capability `job_search`). Home shows the queue first; the email alert moved into the queue |
| Deviations | Source-sync problems stay on the Operations panel (admin in SaaS) until notifications land in M5. The 14-day threshold is fixed until notification preferences exist |
| Database changes | None |
| API changes | Additive |
| Tests | `integration/test_review.py` (2, both modes); browser check of Home |
| Remaining | M4.6 applications, companies, profile links |

## 47. M4.6a — Follow or hide a company (no migration)

| | |
|---|---|
| Objective | Your own follow / hide choice on the company page (Companies workspace, EB-071 part) |
| Backlog / requirements | EB-071 (part), PRD-EMP-007 |
| Implemented | `features/companies/FollowControl.tsx` on the company page: Follow / Following and Hide / Hidden, backed by the M3.3c `/api/v1/preferences/employers/{id}` (PUT, DELETE). Matching already reads these choices, so a hidden company leaves your matches after the next rescore. The shared company review (approve, watch, reject) is unchanged |
| Deviations | Explore careers page, locations and roles per company come with the Companies list rework |
| Database changes | None |
| API changes | None |
| Tests | Covered by the M3.3c preference tests; frontend tsc and lint |
| Remaining | M4.6b profile links (portfolio) |

## 48. M4.6b — Profile links (migration 0019a)

| | |
|---|---|
| Objective | Keep portfolio, GitHub, LinkedIn and similar links on the profile (PRD-PROFILE-001) |
| Backlog / requirements | EB-038 (part), PRD-PROFILE-001 |
| Implemented | Migration **0019a**: `candidate_profile.links` JSONB array (≤ 10, check constraint). `domain/career.clean_links`: http(s) only, no user name or password in the address, ≤ 300 characters, labels ≤ 40, duplicates dropped, empty labels named after known sites (GitHub, LinkedIn …) else "Website". `CareerService.set_links` (If-Match, version bump, audit `profile.links_updated`), `PUT /api/v1/career/profile/links`; the profile view returns `links`. Profile page: Links panel (add, edit, remove, open, save) |
| Deviations | Not yet used in tailored documents; links are shown and kept only |
| Database changes | 0019a, additive; downgrade drops the column |
| API changes | Additive |
| Tests | `unit/test_career.py::test_clean_links`, `integration/test_career.py::test_profile_links`, migrations head updated; `ProfilePage.test.ts` (linkHref); browser check |
| Remaining | M4 gate review; Mac upgrade 0018e → 0019a needs Amit's go |

## 49. M5 plan and M5.1 — Export your data, delete your account (migration 0020)

M5 plan (V2-5), one pull request each: **M5.1** export and deletion (0020); **M5.2** notifications inbox and delivery outbox, quiet hours and caps (0021); **M5.3** saved-search digests and alerts; **M5.4** admin console screens SCR-25..28 and dead-task handling; **M5.5** official bot wiring (needs Amit: bot username, email provider and domain, EB-045). The plan's saas_accounts (0021) and contract (0022) migrations shift by one.

| | |
|---|---|
| Objective | Self-service access and erasure (PRIVACY_AND_CONSENT "Access / portability" and "Erasure") |
| Backlog / requirements | EB-055, API-AUTH-17..21, PRD-PRIV |
| Implemented | Migration **0020** `data_export` (user-owned, RLS). `application/account_data.py`: `request_export` builds a ZIP (account.json, consents.json, `data/<table>.json` for every user-owned table read through `mine`, original resumes, README) with secret columns dropped by name (password, hash, token, secret, ciphertext, nonce, key id, fingerprint) and every binary column dropped; file mode 0600 under `data/exports`; one an hour (429); download once within 7 days, then 410 and the file is removed. `AccountService.request_deletion` (password re-entry, 403 `reauth_required` and rate-limited; admins refused with 409; other sessions end; email notice), `cancel_deletion` (409 when none pending), `purge_due` after 14 days. `purge_user` deletes resume files and every user-owned row under the user's own scope, plus sessions, sign-in methods and email tokens, and keeps an anonymous tombstone (`deleted+<id>@deleted.invalid`, status `deleted`) so audit history still resolves. Worker task `maintenance.account_upkeep` once a day: expires old exports (both editions) and erases accounts past the grace period (SaaS). Routes: `GET /me/exports`, `POST /me/export`, `GET /me/export/{id}/download`, `DELETE /me`, `POST /me/deletion/cancel`. Settings → Account: "Your data" panel (export, list, download) and, in SaaS, "Delete account" with a password dialog, a pending notice and "Keep my account" |
| Deviations | (1) API-AUTH-18 (status of one export) is served as a list, `GET /me/exports`, because the archive is built at once (seconds for one user) rather than queued. (2) API-AUTH-20 is SaaS only: the personal edition has one owner, and deleting it would delete the installation (`DELETE /me` answers 404 `not_available_in_mode`; the owner can still export). (3) The consent log is kept after erasure, tied to the anonymous tombstone, as the record of what was agreed |
| Database changes | 0020, additive; downgrade drops the table |
| API changes | Additive |
| Tests | `integration/test_account_data.py` (6: export contents and no secrets, once-only download, hourly limit, cross-tenant 404, expiry, personal edition, deletion password/cancel, erasure after the grace period leaves the other user intact, worker task once a day); migrations head 0020; `account.test.ts` (file size, grace date); browser check |
| Remaining | Merged as PR #81 (da0f862). Mac upgrade needs Amit's go |

## 50. M5.2 — Notification inbox and Telegram delivery settings (migration 0021)

| | |
|---|---|
| Objective | One place in the app for every message, and control over what Telegram sends and when (PRD-UX-015, DEC-10.6) |
| Backlog / requirements | API-NOTIF-01..02, API-PREF-04..05, KI-10 (outbox key) |
| Implemented | Migration **0021**: `notification.channel`, `read_at`, status `suppressed`, key unique per user (`uq_notification_user_id_dedupe_key`), inbox index; `notification_preference` (user-owned, RLS; per channel and kind: on/off, daily cap 1–200, quiet hours pair). `NotificationService`: each message gets a kind (`category()`: new-job alert, digests, application updates, search runs and sources, account); `enqueue` applies the saved Telegram setting: off or over the 24-hour cap → `suppressed` (still in the inbox, never sent), inside quiet hours → held until they end in the account's time zone. `inbox`, `mark_read`, `mark_all_read`, `settings`, `update_settings`. Routes (capability `notifications`, both editions): `GET /notifications`, `POST /notifications/{id}/read`, `POST /notifications/read-all`, `GET`/`PATCH /preferences/notifications`. Web: the bell lists messages with unread dots, "Mark all read" and links (job, runs, applications), plus a link to settings; Settings → Notifications → "Telegram delivery" (four kinds, alerts a day, quiet hours) |
| Deviations | (1) Only the Telegram channel has settings; email waits for an approved provider (EB-045) and the in-app inbox always shows everything. (2) Quiet hours are one window for all Telegram kinds in the screen (the table allows one per kind). (3) A held message keeps `pending` with `not_before` instead of a separate `scheduled` state. (4) `notification_item` comes with digests in M5.3. (5) The existing alert preferences (on/off, minimum priority, alerts per run) stay where they are and still apply first |
| Database changes | 0021: additive columns and table; the unique key changes from global to per user (no existing rows collide: one user). Downgrade restores the global key and turns `suppressed` into `expired` |
| API changes | Additive |
| Tests | `unit/test_notification_rules.py` (14: quiet hours across midnight and time zones, kinds), `integration/test_notification_inbox.py` (8: inbox titles and links, read and read-all, 404s, CSRF, defaults, validation, off/cap/quiet hours and release after quiet hours); migrations head 0021; frontend `delivery.test.ts` (3); browser check |
| Remaining | Merged as PR #82 (e405364). Mac upgrade needs Amit's go |

## 51. M5.3 — Saved-search alerts and digests (migration 0022)

| | |
|---|---|
| Objective | Hear about new jobs from a saved search as they arrive, daily or weekly, never twice (PRD-NOTIF, AT-21) |
| Backlog / requirements | EB-054, AT-21, CANONICAL §8 |
| Implemented | Migration **0022**: `notification_item` (user-owned, RLS; the jobs each message carried) and `saved_search.last_alert_at`. `application/digests.py` `DigestService.run`: for each active person, under their own scope, saved searches with an alert mode are due when their period has passed (instant 1 h, daily 1 day, weekly 7 days, 30 minutes' slack) and, for digests, after 08:00 in their time zone. A due search runs its filters with "first seen after the last alert" (15-minute look-back) and its band floor, leaves out jobs already announced to that person, and sends at most 10 in one message: through Telegram when the search lists it (subject to M5.2's delivery settings), otherwise to the in-app inbox only (`channel = web`, delivered at once). Instant alerts from runs now also record their job, so a saved search never repeats it. `NotificationService.enqueue(channel=, job_ids=)`, `announced()`; the Telegram sender only reads Telegram rows. Worker task `maintenance.digests` once an hour. Web: Settings → Notifications → "Saved searches and alerts" (create with name, keywords and match floor; change the alert; Telegram on/off in the personal edition; delete) |
| Deviations | (1) Weekly digests go out seven days after the last one rather than on a fixed weekday. (2) No `search_schedule` table: the alert mode on the saved search is the schedule. (3) Email digests wait for an approved provider (EB-045, EB-053) |
| Database changes | 0022, additive; downgrade drops the table and column |
| API changes | None new (saved-search fields already existed); `/api/v2` client gains PATCH |
| Tests | `unit/test_notification_rules.py` (+1: due rules and band floors), `integration/test_digests.py` (2: one message per new job across two searches, nothing new sends nothing, a later job alone, items recorded, worker queues once an hour); migrations head 0022; frontend (+1); browser check |
| Remaining | Merged as PR #83 (1e35d76). Mac upgrade needs Amit's go |

## 52. M5.4a — Operator health screen, failed tasks, audit log, accounts (no migration)

| | |
|---|---|
| Objective | SCR-25 "Is the platform healthy?" and SCR-28 "What needs fixing?" for the operator (the owner in the personal edition) |
| Backlog / requirements | EB-055 (admin console part), API-OPS-06..09, API-OPS-15 |
| Implemented | `application/admin_ops.py` `AdminOpsService`: `overview` (accounts by status, open tasks, finished in 24 h, failed or dead count, oldest waiting task, last run of each daily upkeep task), `tasks` (failed and dead by default; error text redacted and cut to 300 characters; payloads never returned), `retry` (failed, dead or cancelled → queued, attempts reset), `cancel` (queued only), `audit_events` (filter by action prefix or target; reading is itself audited), `users` (email, status, role, dates only; no profile data) and `set_suspended` (suspend ends every session; admins refused; reinstate returns to active or pending verification). Capabilities `admin_ops` (both editions, operator only in SaaS) and `admin_users` (SaaS only). Routes `GET /admin/overview`, `GET /admin/tasks`, `POST /admin/tasks/{id}/retry`, `POST /admin/tasks/{id}/cancel`, `GET /admin/audit-events`, `GET /admin/users`, `POST /admin/users/{id}/suspend`, `POST /admin/users/{id}/reinstate`. Web: Operations → Health tab (four numbers, daily upkeep, failed tasks with Retry, accounts with Suspend/Reinstate in SaaS, recent audit events) |
| Deviations | (1) API-OPS-10..14 (usage, job reports, duplicate review) and API-ADM-01..05 (employer suggestions and merge) move to M5.4b. (2) The overview has no notification counts: notifications are user-owned rows under row-level security, so an operator sees only their own |
| Database changes | None |
| API changes | Additive |
| Tests | `integration/test_admin_ops.py` (3: overview, list with redacted error, retry/cancel and 409s, 404, CSRF, audit filter and read logging; suspend ends the session, 409 twice, reinstate, admin refused, non-admin closed; personal edition has no accounts screen), edition boundary updated; frontend `health.test.ts`; browser check |
| Remaining | Merged as PR #84 (f22ccb8). M5.4b employer suggestions and job reports; M5.4c duplicate review and employer merge |

## 53. M5.4b — Employer suggestions and job reports (migration 0023)

| | |
|---|---|
| Objective | In the online version, people can suggest an employer and report a job with wrong details; an operator reviews both, and the sender hears the outcome in their inbox (SCR-26 queue, SCR-28 job reports) |
| Backlog / requirements | EB-055, PRD-EMP-002, PRD-JOB-009, PRD-ADMIN-001 (suggestion part), PRD-ADMIN-004 (job reports); API-EMP-05/06, API-ADM-01/02, API-JOB-12, API-OPS-11/12 |
| Implemented | Migration **0023**: `employer_suggestion` and `job_report` (user-contributed global rows, DATA_MODEL §15: scoped in code, no row-level security; one open report per person, job and kind). `application/contributions.py` `ContributionService`: `suggest` (name, optional careers link checked like any fetch target, note; 20 a day), `my_suggestions`, `suggestion_queue` (oldest first, sender never shown), `decide_suggestion` (accepted: links a chosen employer or adds it from the link through discovery; duplicate: needs the existing employer; rejected), `report_job` (7 kinds, a note required for "other"; 30 a day; 409 while the same report is open), `my_reports`, `report_queue` (with the job's open report count), `resolve_report` (confirmed or rejected, with an optional note). Every decision is audited and the sender gets an inbox message. Capabilities `contributions` (Everyday) and `admin_review` (Operations), both SaaS only. Routes `GET/POST /api/v2/employer-suggestions`, `POST /api/v2/jobs/{id}/reports`, `GET /api/v2/job-reports`, `GET /api/v1/admin/employer-suggestions`, `POST /api/v1/admin/employer-suggestions/{id}/decision`, `GET /api/v1/admin/job-reports`, `POST /api/v1/admin/job-reports/{id}/resolve`. Data export includes the person's suggestions and reports; account erasure keeps the rows but clears who sent them and their notes. Web: Companies → "Suggest an employer" and "Your suggestions"; job detail ··· → "Report a problem…"; Operations → Review tab |
| Fix | Setting the owner's password from the host shell (`auth set-password`) ended every web session, including other people's in SaaS. It now ends only the owner's sessions |
| Deviations | (1) Both features are SaaS only: in the personal edition the owner adds companies directly and corrects jobs themselves, so the Mac app is unchanged. (2) Confirming a report does not edit the job: the operator fixes it with the existing tools (Sources, employer page; duplicates in M5.4c) and then confirms. (3) Employer create/edit/merge (API-ADM-03..05), duplicate review (API-OPS-13/14) and usage (API-OPS-10) move to M5.4c. (4) Admin routes stay under `/api/v1/admin` as in M5.4a |
| Database changes | Migration 0023, additive (two new tables) |
| API changes | Additive |
| Tests | `integration/test_contributions.py` (3: suggestions accepted from a link, refused without one, duplicate needs an employer, rejected, 409 twice, sender hidden, non-operator closed, audit, inbox messages, CSRF, bad link 422; reports 409 while open, note needed for "other", 404 unknown job, queue with counts, confirm and reject with note, report again after resolution, erasure unlinks; personal edition 404), edition boundary and migration head updated; frontend `contributions.test.ts`; browser check |
| Remaining | Merged as PR #85 (95db9f0). M5.4c duplicate review and employer merge; M5.5 official bot (needs Amit) |

## 54. M5.4c — Duplicate review and employer merges (migration 0024)

| | |
|---|---|
| Objective | An operator settles the "possible duplicate" pairs collection proposes, and the employers that may be the same company (SCR-28 duplicate queue, SCR-26 merge) |
| Backlog / requirements | EB-055, EB-074 (review half), PRD-JOB-006, PRD-JOB-007, PRD-ADMIN-004 (duplicate part), PRD-ADMIN-001 (merge); API-OPS-13/14, API-ADM-05 |
| Implemented | Migration **0024**: `job.merged_into_id` and `job.merged_at`, and the database function `jobradar_merge_user_rows(loser, survivor)` (SECURITY DEFINER, so an operator's connection can move other people's rows under row-level security). `application/dedupe_review.py` `DuplicateReviewService`: `queue` (most similar first; pairs whose job was merged elsewhere drop out), `decide` (merge keeps the job seen first unless the operator picks the other; the merged job's source postings and observations move to the survivor, so later collection lands there; saved state and applications follow it; both jobs get a `merged` event; or mark the pair distinct), `split` (undo: postings move back, the job is listed again, `split` events). Lists hide merged jobs (v2 search and feed; the v1 list unless the person tracks it). `GET /api/v2/jobs/{id}` returns `merged_into_id`. Employer merge candidates (already found by discovery) get operator routes over the existing `resolve_merge`. Capability `admin_dedupe` (Operations, both editions). Routes `GET /admin/dedupe-candidates`, `POST /admin/dedupe-candidates/{id}/decision`, `POST /admin/dedupe-candidates/{id}/split`, `GET /admin/employer-merge-candidates`, `POST /admin/employer-merge-candidates/{id}/decision`. Web: Operations → Review shows the duplicate pairs side by side (which job is kept, Merge, Different jobs) and the employer pairs (Merge, Keep separate); in the personal edition the Review tab shows only these two |
| Deviations | (1) Merged jobs are kept, not deleted after 30 days (DEDUPLICATION §5): deleting one would also delete an application left on it when the person already tracked the survivor. (2) Split leaves moved applications and saved state on the survivor, where people last saw them. (3) Employer create and edit (API-ADM-03/04) stay on Companies → Add and the company decision menu; usage per account (API-OPS-10) waits for the beta plan's limits (EB-052) |
| Database changes | Migration 0024, additive (two nullable columns, one partial index, one function) |
| API changes | Additive (`merged_into_id` on the job card) |
| Tests | `integration/test_dedupe_review.py` (2: queue, bad keep 422, CSRF, merge keeps the job seen first, the application and saved state move, postings move, two events, merged job hidden from both lists and marked on its detail, 409 twice, split moves postings back and keeps the application, split twice 409, audit; keep the other job, distinct closes the "possible duplicate" label, 404, employer queue answers) in both modes; frontend `contributions.test.ts` (default kept job); browser check |
| Remaining | Merged as PR #86 (fd9c2d4). M5.6 free beta plan; M5.5 official bot (needs Amit's picks); Gate 5 review |

## 55. M5.6 — Free beta plan: fair-use limits and usage (no migration)

| | |
|---|---|
| Objective | Every online account is on one free `beta` plan with the same fair-use limits, shown in Settings → Plan and usage; the personal edition shows "no limits" (DEC-07, SCR-23) |
| Backlog / requirements | EB-052, PRD-BILL-002, PRD-BILL-006; API-AUTH-22, API-AUTH-23, API-OPS-10; TC-BILL-06 |
| Implemented | `domain/plans.py`: `BETA` (stored resumes 3, saved searches 5, new-job alerts on Telegram 20 a day; always included: tracking, search, digests, export and deletion) and `PERSONAL` (same items, no limits). `application/plans.py` `PlanService`: `usage` (counted from the records themselves, so it can't drift; "a day" is the last 24 hours, with the time the oldest use drops out), `check`, and an operator view of any account's counters. Enforced where the action happens: resumes (`SAAS_LIMITS.stored` now comes from the plan), saved searches (`SearchService(max_saved=…)`, 429 `quota_exceeded`; the personal edition keeps its safety cap of 25) and Telegram alerts (`NotificationService(caps=…)`: beyond 20 a day the alert stays in the inbox and is not sent). Capability `plan` (both editions). Routes `GET /me/usage`, `GET /plans` (public), `GET /admin/users/{id}/usage` (SaaS operators). Web: Settings → Plan and usage with bars and "Always included" |
| Deviations | (1) No `plan`/`subscription`/`usage_counter` tables yet: one plan per edition needs no storage, and counting from the records avoids a second source of truth. They arrive with paid plans (Approval Required). (2) "Run discovery 10 a day" waits until people can start a refresh themselves in SaaS (only operators can today, and they are not limited). (3) Role families (5) and countries (10) are not limited yet; they join when those preferences move to the v2 screens. (4) Over the saved-search limit the API now answers 429 `quota_exceeded` (was 422) in both editions |
| Database changes | None |
| API changes | Additive; saved-search over-limit status 422 → 429 |
| Tests | `integration/test_plans.py` (beta: public plan list, usage, 6th saved search refused with 429, the 21st Telegram alert held back, counters and reset time, operator view, 404, non-operator closed; personal: no limits, more than 5 saved searches); frontend `plan.test.ts`; browser check |
| Remaining | M5.5 official bot (needs Amit's picks: bot username, email provider, domain); Gate 5 review |

## 56. M5.5a — Official bot: webhook and one-time account links (migration 0025)

| | |
|---|---|
| Objective | The online edition's one official bot (DEC-05.2) receives updates by webhook, and a signed-in person connects a Telegram chat with a single-use deep link and a Confirm button in the bot (DEC-05.3) |
| Backlog / requirements | EB-050 (code half), PRD-TELEGRAM-*, AT-22, AT-23; TELEGRAM_BOT_SPECIFICATION §2-§3 |
| Implemented | Migration **0025**: `telegram_update` (update ids, kept 7 days by `purge`) and the function `jobradar_telegram_owner(code_hash, token_id, telegram_user)` (SECURITY DEFINER: the webhook has no signed-in user, and row-level security hides link tokens and accounts from an unscoped connection; it returns one account id, and all later work runs in that account's scope). `application/telegram_links.py` `TelegramLinkService`: `issue` (token `lnk_…`, SHA-256 stored, 10 minutes, older unused ones revoked, 5 an hour), `claim` (`/start lnk_…`), `confirm` and `cancel` (only the Telegram user who opened the link), `disconnect`, `unlink` (web); one Telegram user per account and one account per Telegram user; relinking tells the old chat; expired, unknown and used links get generic answers, used ones are audited `telegram.link_reuse_attempt`, 5 failures an hour per Telegram user. `interfaces/telegram/official.py` `OfficialDispatcher` (private chats only, leaves groups; `/start`, `/help`, `/disconnect` with confirm; buttons `lk:ok|no|off|keep`). Route `POST /api/v2/telegram/webhook/{path_secret}`: path secret and `X-Telegram-Bot-Api-Secret-Token` compared in constant time (401, no body), over 1 MiB 413, redelivered updates processed once, always `200 {}` once accepted; exempt from the browser CSRF check. Routes `GET/DELETE /api/v2/me/telegram`, `POST /api/v2/me/telegram/link-token`. Capability `official_bot` (Everyday, SaaS only). Settings `JR_OFFICIAL_BOT_TOKEN`, `JR_TELEGRAM_WEBHOOK_PATH`, `JR_TELEGRAM_WEBHOOK_SECRET` (with `JR_BRAND_BOT_USERNAME`; `config check` wants all four or none). CLI `jobradar telegram set-webhook <https origin>`. The polling bot no longer starts in SaaS (it would remove the webhook). Web: Settings → Integrations → Telegram (Connect, link with countdown, waits for Confirm, Disconnect, delivery problems in words) |
| Deviations | (1) The failure limit per Telegram user is kept in memory (one webhook process); a second process would need the database limiter. (2) The full command set and alert delivery through the official bot are M5.5b; until then a linked chat gets `/help` and `/disconnect` only. (3) No QR code next to the link yet |
| Database changes | Migration 0025, additive (one table, one function) |
| API changes | Additive (SaaS only) |
| Tests | `integration/test_official_bot.py` (7: AT-22 link, hash only, 401/400/413, redelivery once, wrong presser refused, double tap, audit, inbox note, disconnect; AT-23 expired, reused (audited), rate limit after 5; relink tells the old chat, Telegram user linked elsewhere refused; groups left; personal edition 404; no bot configured 404; settings come together) in both modes; frontend `official-telegram.test.ts`; browser check |
| Remaining | M5.5b: bot commands per account and alert delivery to linked chats. Going live needs Amit's picks: bot username, domain (https webhook), email provider |

## 57. M3.4h — Thin evidence is never a strong match (no migration)

| | |
|---|---|
| Objective | The Mac's comparison of 13 Dec showed the new matching calling 4,039 of 11,211 jobs "strong", including a business development role, because the band read relevance over the *known* parts only: a job whose one known part (seniority) fitted scored 100 |
| Implemented | `domain/matching.py`: the band now reads the evidence-weighted relevance (the same value the rank uses: relevance × coverage + 50 × (1 − coverage)). Relevance and coverage are unchanged and still shown. A job with under 60% of the usual evidence can be at most "partial"; full evidence that fits is still "strong" |
| Deviations | Scoring version stays `m2.0`: the new matching is still in shadow, so nothing shown to Amit changes until the M3.4d switch, and `match run` recomputes every row |
| Tests | `unit/test_matching.py::test_thin_evidence_is_never_strong`; integration test_matching, test_search (both modes) |
| Remaining | On the Mac: `match run`, `match compare --record`, `match review`, then judge whether to ask Amit for the M3.4d switch |

## 58. M3.4d — Lists rank by the new matching (no migration)

| | |
|---|---|
| Objective | Amit approved the switch-over on 13 Dec after the M3.4h comparison: job lists, filters and bands show the per-user matching instead of the v1 scores |
| Implemented | Setting `JR_MATCH_SOURCE` (`new` by default, or `v1`). With `new`, `MatchService(publish=True)` writes every result into `job_match` as well (eligibility, location verdict, relevance, coverage, fit, rank, band, confidence, salary status, versions), keeping the person's own state (seen, saved, dismissed); the v1 evaluation still runs and fills the v1 columns on `job` (exports, Telegram v1 commands, `explain`) but no longer writes `job_match`. With `v1` it is the other way round |
| Way back | Set `JR_MATCH_SOURCE=v1`, restart, `jobradar jobs reevaluate` (rewrites `job_match` from the v1 scores) |
| Deviations | Telegram `/top` and the v1 web list still order by the v1 priority; they move with the bot's v2 commands (M5.5b) |
| Tests | `integration/test_matching.py::test_published_matches_are_what_lists_show`; `test_job_match_lifecycle.py` now pins the v1 path it covers |
| Remaining | Deploy: pull, restart, `match run` (publishes every open job) |

## 59. M5.5b — Official bot: alerts and first commands (migration 0026)

| | |
|---|---|
| Objective | A linked chat gets that account's Telegram alerts through the official bot and can ask for its best matches and saved jobs |
| Implemented | Migration **0026**: `jobradar_telegram_outbox(due_at)` (SECURITY DEFINER; account ids and chat ids of linked chats with Telegram messages due, nothing else). `OfficialDelivery` (`interfaces/telegram/official.py`): the SaaS server sends every 5 seconds, per account inside its own scope, about one message a second per chat; a job alert becomes "New match" plus title, employer, band and link; Telegram 429 makes the round wait; 403/400 marks the chat `blocked`/`chat_not_found` (Settings → Integrations shows it) and stops sending to it; files are not sent by the official bot. `NotificationService.pending` now names the user (`scope.mine`). Commands `/top [n]` (best open matches by the new matching, at most 10) and `/saved` |
| Deviations | The rest of the v2 command list (TELEGRAM_BOT_SPECIFICATION §4) follows as later steps; the web app covers it. Telegram messages for a blocked chat wait in the outbox and expire instead of being marked `suppressed` |
| Tests | `integration/test_official_bot.py::test_alerts_and_commands_reach_only_the_linked_chat` (alerts to the right chat only, sent once, `/top`, `/saved`, blocked chat stops and shows) in both modes |
| Remaining | Going live needs Amit's picks: bot username, domain (https webhook) |

## 60. Decision reports: hosting, email, domain (EB-045, EB-051, EB-053) and the held-out resume set (M3.5c prep)

| | |
|---|---|
| Objective | Prepare Amit's remaining picks without him, with current prices, and make the AI provider check measurable |
| Implemented | [HOSTING_AND_EMAIL_COMPARISON.md](../product-v2/02-architecture/HOSTING_AND_EMAIL_COMPARISON.md): five hosting options (AWS Lightsail Mumbai, DigitalOcean Bangalore, Supabase + Lightsail, Render, Hetzner Singapore), four email providers, domain and official-bot notes, monthly totals against the ₹5,000 ceiling. Recommendation: Lightsail Mumbai (one 4 GB server ≈ ₹2,430/month, then a managed 2 GB database ≈ ₹4,050), Amazon SES Mumbai (≈ ₹90/month at beta), a second bot for the online version (one bot cannot poll on the Mac and take webhooks online). `infrastructure/resume/heldout.py`: 40 synthetic resumes in other layouts and wording; `jobradar resume eval --set golden\|heldout`; reader alone scores F1 0.879 and finds 43% of jobs on it |
| Deviations | None. Nothing was signed up for or provisioned |
| Tests | `unit/test_resume_assist.py` (held-out set fixed and labelled; redacted text only; CLI `--set`) |
| Remaining | Amit picks hosting, email, domain and bot username (EB-045/051/053) and the AI provider (EB-033); then M3.5c runs the provider on the held-out set |

## 61. Profile: add and edit in every section (no migration)

| | |
|---|---|
| Objective | Amit (13 Dec): Certifications, Projects and other Profile sections had no edit option |
| Implemented | The API already had `POST /career/{section}` and `PATCH /career/{section}/{id}`; the Profile page only offered remove. Each section (Experience, Education, Certifications, Projects) now has Add and a per-entry Edit form (`EntryEditor`, fields from `ENTRY_FIELDS`, the same names and limits as `SECTION_FIELDS`); checks mirror the API (required name, https links, date order, years). Months are a text box (Safari has no month picker) read by `toMonth` |
| Tests | `features/profile/ProfilePage.test.ts`; browser check in SaaS mode |
| Remaining | Code-only Mac deploy |

## 62. verify-v2 accepts the new matching (no migration)

| | |
|---|---|
| Objective | After the Mac upgrade to 0026 (13 Dec), `db verify-v2` "Job and match" failed with 4,581 matches "out of step": it still compared every `job_match` row with the v1 eligibility, but since M3.4d the rows come from the new matching |
| Implemented | `upgrade_checks._matches` compares only rows the v1 evaluation wrote (`scoring_version` = the v1 version); rows from the new matching (`m2.0`) are its own verdicts |
| Tests | `integration/test_job_match_lifecycle.py` (new-matching rows pass; v1 drift still fails) |
| Remaining | Code-only Mac deploy |

## 63. Online launch runbook (docs only)

| | |
|---|---|
| Objective | Amit (13 Dec): write down every open item for the online version, with exact steps, pricing, why, where and how, so the work can be picked up later |
| Implemented | [ONLINE_LAUNCH_RUNBOOK.md](ONLINE_LAUNCH_RUNBOOK.md): state on 13 Dec; Amit's five picks (A1–A5) with costs; his sign-ups step by step (AWS account and budget, Parameter Store secrets, domain and DNS, BotFather, SES, Bedrock, Lightsail); Claude's engineering items C1–C7 (SaaS mode, SES adapter, Bedrock adapter and held-out switch-on rule, server scripts, ClamAV, bot go-live, restore drill); later approvals D1–D6 (private repo, counsel, sources, alpha, beta, pen test, EB-076); order of play |
| Remaining | Waits on Amit's picks |


## 64. Section A — PR 1: Expected salary and profile details (JR-P1-05, JR-P1-06; migration 0027)

| | |
|---|---|
| Objective | Amit's brief (13 Dec), Section A. JR-P1-06: the live pay floor (`user_search_preference`) had no screen, and the Settings floor only fed the old evaluator. JR-P1-05: Profile had no full name, current CTC, notice period or saved cover letter |
| Implemented | Migration **0027** (additive): `candidate_profile` phone, city, country, current CTC (amount, currency, period), notice period days and negotiable, cover letter text; `user_search_preference` salary target, flexibility % (0–50) and negotiable; `job_match.salary_status` gains `meets_target` and `near_floor`. `application/profile_details.py` (GET/PATCH `/api/v1/career/details`, cover-letter upload; name/phone/city copied once from the approved profile; audit records field names only, never values). Matching: target above the minimum, "near your minimum" inside the flexibility band; the minimum itself never moves. An annual INR/USD minimum saved on Profile is mirrored into the old floor so both evaluators agree. Profile page regrouped: completeness, Personal and professional, Job search (preferences, Expected salary), Application documents (resumes, cover letter, tailored), Experience and skills. Settings → Compensation now links to Profile → Expected salary. Apply assist uses the saved name/phone/city; CTC and notice are never filled into forms |
| Tests | `unit/test_matching.py` (target, flexibility, other currency), `integration/test_profile_details.py` (both modes), `frontend/src/features/profile/details.test.ts`, migration round trip |
| Remaining | Done: deployed on the Mac 13 Dec |

## 65. Section A — PR 2: Needs Review you can act on (JR-P1-01; migration 0028)

| | |
|---|---|
| Objective | 3,354 jobs sat in "Needs review" because the Jobs list, counts and Home read the v1 `job.eligibility`, not the per-user matching that has been the source since M3.4d (13 Dec Mac: the matching already settles ~2,835 of them as ineligible). The rest were remote jobs that never say where they hire. There was no way to say "I can apply" or "not for me" |
| Implemented | `RunService` lists, counts and job views read an effective eligibility when `JR_MATCH_SOURCE=new`: your own verdict, else the matching (eligible and likely-eligible → Eligible, unknown → Needs review, ineligible → Not eligible), else v1. `JobView` gains `eligibility_source` and `salary_status`. `domain/remote_evidence.py` reads soft signals in a posting with no stated place: region locks (US benefits, US work authorisation, US state pay notices, US-hours, UK/EU or Canadian right to work) and India signals (India, IST, INR, APAC). Any India signal → remote PASS; two or more independent locks → FAIL; one → stays unknown with a note. Signals that lock to the person's own country never count against them. Migration **0028** `job_eligibility_override` (RLS); `application/eligibility_review.py`; GET/PUT/DELETE `/api/v2/jobs/{id}/eligibility` (reason, rule outcomes, what's missing, signals, confidence, recommended action, your verdict and note); audit `job.eligibility_set` / `job.eligibility_cleared`. Job detail: eligibility panel (full for Needs review and your own decisions, one line otherwise) with "I can apply" / "Not for me" / Undo and an optional note; job rows show your verdict and a salary note. Telegram: `/review`, `/canapply`, `/notforme`, `/undecide` |
| Tests | `unit/test_remote_evidence.py`, `unit/test_matching.py` (remote evidence), `integration/test_eligibility_review.py` (lists and counts follow the matching; verdict wins, survives a re-run, audited; bad input refused), `integration/test_telegram.py`, `frontend/src/features/discover/eligibility.test.ts` |
| Remaining | Done: Mac on 0028 and `match run` 13 Dec (Needs Review 3,354 → 819). Scoring version stays m2.0 |

## 66. Section A — PR 3: Email updates sorted automatically (JR-P1-02; migration 0029)

| | |
|---|---|
| Objective | Every status-like email was queued as "pending" even when no job matched (all 13 pending on the Mac 13 Dec were unmatched); Amit applies outside JobRadar, so acknowledgements rarely matched a tracked job. Nothing was applied automatically, and there was no way to correct a category |
| Implemented | New categories: `info_request` (asks for CTC, notice period, CV or a form), `position_closed` (closed, filled or on hold; suggests Closed), `promotional` (newsletters; kept by Gmail id only, like `other`). `domain.email.route`: a status is set automatically only when the email is high confidence, tied to exactly one job, and moves the application forward (never backwards, never out of an ended state, never an offer); otherwise it waits for review. Interviews, tests, offers, requests for details and recruiter messages are flagged "needs your action". Matching also finds an untracked job at the sender's company whose title clearly matches (unique, similarity ≥ 90), so an acknowledgement starts tracking it. Migration **0029**: `review_state` `auto`, `auto_status`/`previous_status` (undo), `needs_action`/`action_done_at`, `kind_source` (your correction sticks through `gmail reclassify`). API: `GET /emails?view=action|review|processed`, `POST /emails/{id}/undo`, `/kind`, `/done` (DELETE reopens). Audit: `email.auto_applied`, `email.auto_undone`, `email.kind_changed`, `email.action_done`. Tracker updates keep the per-email idempotency key. Inbox: "Needs your action", "Needs review", "Processed", with Undo, Mark done and Change category. Home lists emails that need action. Telegram: `/emails action|review|processed`, `/email <id> undo|done|kind <kind>`, an Undo button on each automatic update. Gmail stays read-only (`gmail.readonly`) |
| Tests | `unit/test_email_routing.py`, `integration/test_gmail.py` (automatic update, undo, never backwards or an offer, untracked job tracked, new kinds, views, corrections), `integration/test_api_writes.py`, `frontend/src/features/applications/inbox.test.ts` |
| Remaining | Done: Mac on 0029 and `gmail reclassify` run 13 Dec |

## 67. Section A — PR 4: Company registry and bulk actions (JR-P1-03, JR-P1-04; migration 0030)

| | |
|---|---|
| Objective | 98% of the Mac's 2,655 companies had no website: aggregators don't give one, and Wikidata was only consulted for companies that already had a domain. There was no size tier, no directory of known companies, and decisions were one company at a time with the whole list filtered in the browser |
| Implemented | **Registry** (`company_registry`, global reference data): organisations from the Wikidata Query Service (CC0, free; no paid service) that state an official website (P856), fetched in head-count bands plus Indian companies and listed companies, one query at a time through SafeFetcher. `jobradar companies registry refresh|import <file>|recognize|stats`; `import` reads a saved response, for networks that can't reach Wikidata. **Tiers** (`domain/company_tier.py`) only from stated facts: Tier 1 = 10,000+ employees or listed with 5,000+; Tier 2 = 1,000+ or listed; Tier 3 = the rest. The facts are kept as `tier_evidence`. **Recognition** links an employer to exactly one registry row by its domain, else by unique name or alias; ambiguity or a different website links nothing, and a known domain is never replaced. A link adds tier, evidence, industry, country and, only when missing, the official website (`website_verified='registry'`). It runs after every import and in each discovery run (before scoring). **Auto-watch**: linked companies in `discovery.registry_auto_watch_tiers` (default `[1, 2]`, `[]` turns it off) move to Watch when you never decided about them; each move is a recorded system decision (`registry_tier`) you can change. Off in SaaS (shared statuses). **Directory** tab: search, tier, "in my lists" filter, paging, Add (Watch/Approve/Priority) via `POST /companies/directory/{qid}/track`. **Bulk** (JR-P1-04): `POST /companies/decisions` (≤200 ids; each company its own transaction; per-company results; retrying with the same key applies nothing twice; audit `company.bulk_decision`). `GET /companies` now takes several statuses, `q`, `tier`, `offset` and returns `total`. Companies screens: checkboxes, select page, bulk bar with confirm, failed list with Retry failed, server-side search and paging, tier badges with the evidence on hover. Telegram: `/approve`, `/watch`, `/priority`, `/block`, `/reject` accept several ids |
| Tests | `unit/test_company_registry.py` (tier rules, parser, band client), `integration/test_company_directory.py` (import, recognition outcomes, auto-watch and its off switch, SaaS, directory, track, bulk partial failure and retry, paging, discovery hook), `integration/test_api_writes.py`, `integration/test_telegram.py`, `frontend/src/features/companies/companies.test.ts` |
| Remaining | Done: Mac on 0030 since 13 Dec; registry refreshed (23,914 companies by 15 Dec) |

## 68. Section A — closed (19 Dec 2026)

| | |
|---|---|
| Objective | Close Section A of the owner's 13 Dec brief with the Phase 1 report |
| Implemented | [SECTION_A_REPORT.md](SECTION_A_REPORT.md): root causes, fixes, migrations 0027–0030, tests, Mac state, limitations. Fix PR #100 (stale-run recovery, India query split) deployed on the Mac 15 Dec |
| Tests | Docs only |
| Remaining | Section B assessment and Section C discussion wait for the owner; an urgent task comes first |

## 69. Section B — step 1: One match score everywhere (31 Dec 2026)

Amit approved the plan for Section B (JR-P2-01 … 08) and Section C (JR-P3-01) on 31 Dec 2026. Build order: 1 one match score, 2 full filters with designation and experience search, 3 search profiles and "Worth a look", 4 six-hourly Telegram message, 5 saved answers, review page and application tracking, 6 more Gmail accounts and email drafts, 7 AI provider settings, 8 custom sources. Standing decisions: the person always presses Submit; email applications become Gmail drafts, never sends; the AI stays local unless a key is added; Upwork and Yahoo are left out.

| | |
|---|---|
| Objective | Since M3.4d eligibility came from the matching, but the number, order, minimum-score filter and Telegram alerts still read v1 `job.priority`. Search profiles, filters and digests need one score to build on |
| Implemented | `runs.effective_score(new_match)` gives the score and band beside `_effective`; `list_jobs`, `get_job`, `JobFilters.min_priority`, `ExportService.rows` and `run_report`, and `MaterialsService.top_jobs` use it. Only `job_match` rows written by the matching (`scoring_version` `m…`) count; an unscored job has no score (sorted last) rather than one from the other scale. `EvaluationService.use_matching` scores jobs the matching has not seen as part of the evaluation (`MatchService.run_unscored`), so a run's export and alerts have it; a failure there is logged and never fails a run, and the full rescore still follows. `MatchService.explain` adds reasons with a tone and `score_parts`; GET `/api/v1/jobs/{id}` returns it as `match`, `JobView` gains `band`, `/auth/me` gains `match_source`. API names stay (`priority`, `min_priority`). Telegram `/why` and `jobs explain` lead with it. Settings → Match score is an explanation; the v1 weight editors show only with `JR_MATCH_SOURCE=v1` |
| Tests | `integration/test_one_score.py` (order, minimum, export, report, v1 way back, new jobs scored at once, a matching failure, the parts add up), `frontend/src/lib/vocab.test.ts`; existing list tests now give their person a location, because the matching rules out every office for someone who chose none |
| Remaining | Mac deploy after a verified backup, with the before/after of the top 20. Hold back from the candidate instance's Mac copy until after the first week of January 2027 |

## 70. Section B — step 2: Full filters, designation and experience search (31 Dec 2026)

| | |
|---|---|
| Objective | JR-P2-04 and JR-P2-02: one server-side filter set for the Jobs screen, saved views and alerts |
| Implemented | `domain/designation.py` reads a title as role families plus a level range (no new taxonomy). `JobFilter` gains `title`, `title_exact`, `experience_min/max`, `experience_stated`, `score_min`, `eligibility`, `application_status`, `company_tier`, `location_fit`, `source`, `salary_min` with a required `salary_currency`. `SearchService.listing` and `.options` back GET `/api/v2/jobs/list` (total, cursor) and `/api/v2/jobs/options`. Pay in another currency is compared through the newest stored rate; a job without published pay never passes a pay filter. The Jobs screen uses the new list; saved views are `saved_search` rows, so there is no second concept. No migration |
| Tests | `integration/test_job_list_filters.py`, `unit/test_designation.py`, `frontend/src/features/discover/filters.test.ts` |
| Remaining | Mac deploy after a verified backup. v1 `/jobs` stays for older callers |

## 71. Section B — step 3: Search profiles and "Worth a look" (31 Dec 2026; migration 0031)

| | |
|---|---|
| Objective | JR-P2-01 and JR-P2-03 without a second "search" concept and without scoring every job once per search |
| Implemented | `saved_search` gains `paused`, `role_focus`, `weights`, `min_score`, `last_run_at`. `domain/search_lens.py` holds the focus and weights; `SearchService._score(lens)` re-weighs the stored `job_match_score.components` in SQL, so a search is never stale and nothing is rescored. With equal weights the formula gives the match score itself (tested). `search_id` on GET `/api/v2/jobs/list`; POST `/api/v2/saved-searches/{id}/run` and `/duplicate`. Digests use the same list and lens. `application/worth_look.py` is one SQL clause plus its reasons, behind the `worth_a_look` filter; limits are `user_search_preference.worth_look_pct` and `worth_look_min_score`. `GmailService.is_connected` includes `unreachable`, and a sync after a two-day gap reads up to `MAX_SYNC` |
| Decisions | A job without stated pay is never "worth a look". Eligibility stays one verdict for every search. A role focus limits the list, it does not only rank it |
| Tests | `integration/test_search_profiles.py`, `unit/test_search_lens.py`, `integration/test_gmail.py`, `frontend/src/features/searches/search.test.ts` |
| Remaining | Mac deploy with migration 0031 after a verified backup |

## 72. Section B — step 4: The job round-up (31 Dec 2026; migration 0032)

| | |
|---|---|
| Objective | JR-P2-06: one useful message every six hours instead of one per job, with no repeats |
| Implemented | `application/round_up.py`, run by the existing hourly digest task after saved searches (their jobs are then already announced). Settings per person in `round_up_setting`; `notification_item.reason` tells an announcement from a reminder. Jobs come from `SearchService.listing(where=...)`, so score, eligibility and duplicates are the Jobs screen's own. GET/PATCH `/api/v2/round-up`, GET `/api/v2/round-up/preview`, `/roundup` on Telegram. Titles are links through Telegram text entities, so no markup is ever parsed |
| Decisions | New means found in the last 3 days and never announced, nor another listing of the same title at the same company. The clock moves on even when nothing is sent. Reminders stop 14 days after the announcement. Nobody linked to Telegram gets it in the web inbox. On the shared online bot the message has links but no buttons yet |
| Tests | `integration/test_round_up.py`, `integration/test_telegram.py` |
| Remaining | Mac deploy with migration 0032 after a verified backup |

## 73. Section C — part 1: Saved answers, review and tracking (31 Dec 2026; migration 0033)

| | |
|---|---|
| Objective | JR-P3-01 steps 1 to 5 for forms: prepare, show everything, approve, fill, record |
| Implemented | `domain/answers.py` decides which question a saved answer may answer; `application/answers.py` stores them (`application_answer`). `application/apply_prep.py` builds the review and keeps the choices and the approval (`application_prep`); `ApplyAssistService.require_approval` makes `start` refuse anything else. Questions come from `boards-api.greenhouse.io/.../jobs/{id}?questions=true` through `SafeFetcher`, once a day per job. The browser fills text and exact choices, then matches questions it only sees on the page (Lever, Ashby) against the approved answers. `TrackerService.record_submission`, `application.applied_via` and `applied_reference` |
| Decisions | The approval is a fingerprint of the form address, documents, fields and answers. Permission to work and sponsorship are saved per country and never used for another. A choice is picked only when one option says exactly the saved answer. Personal questions and declarations are never answered, even when saved. Audit entries name the question, never the answer. No AI writes any answer |
| Limits | Radio buttons, tick boxes, several-choice questions and extra files stay with the user. Greenhouse's EU boards and Lever and Ashby don't publish questions before the form opens |
| Tests | `unit/test_answers.py`, `integration/test_apply_prep.py` (two with a real browser), `integration/test_api_writes.py`, `integration/test_telegram.py`, `frontend/src/features/jobs/applicationReview.test.ts` |
| Remaining | Mac deploy with migration 0033 after a verified backup |

## 74. Section B step 6 and Section C part 2 — Gmail accounts and applications by email (31 Dec 2026; migration 0034)

| | |
|---|---|
| Objective | JR-P2-07 (second Gmail account first) and JR-P3-01 for postings that take applications by email |
| Implemented | `gmail_account` holds several rows, one per address; `email_message.account_id`, unique with `provider_id`. `GmailService.accounts/sync/_sync_account`: `SyncResult.failed` and `expired` name the accounts that failed. `domain/application_email.py` picks addresses, writes subject and body, and builds the MIME message. `ApplyPrepService` has the route `email`, the fingerprint covers address, subject, body and resume, and `save_draft` needs a current approval. `GmailApi.save_draft` (`POST`/`PUT /drafts`). `application_prep.email` keeps the user's wording, `draft` the saved draft |
| Decisions | Google has no narrower scope for drafts than `gmail.compose`, which also permits sending; it is asked for only with `--drafts`, reading works without it, and a test fails if the client ever contains a send path. A form, when there is one, wins over an email address. An address counts only when the posting links it, asks for applications next to it, or it is a hiring mailbox. Saving again replaces the same draft. Outlook waits until it is needed; Yahoo is left out |
| Limits | Google sign-in still runs on the Mac. A changed draft in Gmail is overwritten if the email is approved and saved again. LinkedIn, Naukri, Hirist and Wellfound come only from alert emails and pasted jobs |
| Tests | `unit/test_application_email.py`, `integration/test_gmail.py` (accounts and drafts), `integration/test_apply_prep.py`, `integration/test_telegram.py`, `integration/test_api_writes.py`, `frontend/src/features/jobs/applicationReview.test.ts` |
| Remaining | Mac deploy with migration 0034 after a verified backup. Trying the Google app "In production", which would end the 7-day sign-in, is the owner's step in Google Cloud |

## 75. Section B — step 7: Choose the AI (31 Dec 2026; migration 0035)

| | |
|---|---|
| Objective | JR-P2-05: other AI providers with the user's own key, without surprise costs or silent sharing of personal data |
| Implemented | `infrastructure/llm/outside.py`: `ClaudeClient` (official SDK) and `OpenAiCompatClient` (OpenAI, Gemini, Kimi, custom), behind the same `chat_json` port as Ollama. `application/ai_providers.py`: keys sealed with the data key, model list, test, consent, active provider, monthly token limit read from `llm_call`. `MaterialsService` asks for the current provider per document; the cache key includes the provider. Table `ai_provider`; routes under `/api/v2/ai`; `/ai`; `jobradar ai`. Capability `ai_provider`, personal edition only |
| Decisions | A key is never returned, logged or echoed in an error. Changing a key or model clears the test; changing a custom address also drops the key and the agreement. The address must be HTTPS and public, except this computer's own; redirects are refused. No retries and no fallback provider, because each would spend or share without being asked. The limit is in tokens, not money, because providers don't return a price; prices change and are not stored. A failed answer that was billed still counts. OpenCode is not a model provider and was left out |
| Limits | The limit is checked before a call, so the last one can pass it by one document. JobRadar can't tell a free Gemini key from a paid one, so it warns that free-tier content may be used by Google and leaves the choice to the user. Only documents use the AI |
| Tests | `unit/test_outside_llm.py`, `integration/test_ai_providers.py`, `integration/test_materials.py`, `integration/test_api_writes.py`, `integration/test_telegram.py`, `integration/test_doctor.py`, `integration/test_cli.py`, `frontend/src/features/settings/aiProviders.test.ts`. No real provider was called: none had a key |
| Remaining | Mac deploy with migration 0035 and `uv sync` (new package `anthropic`) after a verified backup. A first real test with the owner's key |

## 76. Section B — step 8: Add your own sources (31 Dec 2026; migration 0036)

| | |
|---|---|
| Objective | JR-P2-08: let the owner add sources, and say honestly what each one can give |
| Implemented | `application/own_sources.py`: `check` answers fully, partly, already, manual or unsupported; `add` checks again and then follows the board (`CatalogService` and `ProbeService`) or stores the feed. `domain/feeds.py` reads RSS and Atom (defusedxml, then feedparser). `infrastructure/sources/own_feeds.py` is one source adapter over all added feeds, so runs, duplicates, scoring and the run history work as for any source. Table `own_feed`. Routes under `/api/v2/sources`; `/addsource`, `/feeds`; `jobradar feeds`. Web: `features/automation/OwnSources.tsx`. Capability `own_sources`, personal edition only |
| Decisions | A page is read only to find a board or feed it links to, one link deep; job lists are never scraped. The way a feed names its company is found once from the whole feed and kept; an item whose company can't be read is left out, never guessed. A feed shows only its newest items, so a job missing from it is not called closed. One broken feed never stops the others and shows its own reason. A system that starts off until a first board opens (Lever, Ashby, Workable) is turned on by a successful add, unless the owner had turned it off. `own_feed` belongs to the installation, like `employer_source` |
| Limits | Up to 30 feeds and 300 items per feed. Workday, SmartRecruiters and other systems are recognised but not read. Sites that build their job list with JavaScript show nothing to read |
| Tests | `unit/test_feeds.py`, `integration/test_own_sources.py`, `integration/test_api_writes.py`, `integration/test_telegram.py`, `integration/test_cli.py`, `frontend/src/features/automation/ownSources.test.ts` |
| Remaining | Mac deploy with migration 0036 after a verified backup |

## 77. Searches and sleep, boards that are gone (1 Jan 2027; no migration)

| | |
|---|---|
| Cause: failed company search | 31 Dec 2026: the Mac slept in short stretches. Between the search's start at 18:32 UTC and the wake at 19:23:55 it was awake for about 2 minutes. Recovery compared clock times and failed the search 8 seconds after the wake. The search went on and finished by itself |
| Fix | `Worker._recover_dead_runs` remembers each run's last sign of life and fails a run only after 30 minutes without a new one on the monotonic clock, which stands still during sleep on macOS and Linux. `recover_stale(only=)` rechecks the sign under a row lock. Heartbeats in every long step. `Run.created_at` is set by the application |
| Cause: "partial" job searches | One Greenhouse board (HTTP 404 in 76 searches in a row) stayed active |
| Fix | `board_is_gone` (three or more 404s in a row, over at least 24 hours) and `RunService._set_aside_if_gone`: failed verification, which pauses the board, plus a `paused` health event. Needs a successful fetch of another board of that system in the last 12 hours |
| Tests | `integration/test_scheduler.py`, `integration/test_source_runs.py`, `unit/test_source_runs.py` |
| Limits | A search still doesn't progress while the Mac sleeps; it finishes later. Other times written by the database can still lag after sleep |
