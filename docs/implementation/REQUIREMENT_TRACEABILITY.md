# Requirement Traceability

Status of every engineering backlog item ([ENGINEERING_BACKLOG](../product-v2/11-execution/ENGINEERING_BACKLOG.md)), with its requirement trace, implementation and evidence. Requirement-to-test links for all 210 PRD requirements are kept in [TRACEABILITY_MATRIX](../product-v2/09-quality/TRACEABILITY_MATRIX.md) and checked by `tools/validate_docs.py`; this file records **what has actually been built and verified**.

Milestones: `M<n>` = roadmap phase `V2-<n>` ([IMPLEMENTATION_STATUS §2](IMPLEMENTATION_STATUS.md#2-milestone-map)).

Statuses: **Not Started**, **In Progress**, **Implemented** (code merged, tests not yet proving it), **Tests Passing** (automated tests prove it), **Blocked** (waits on a decision or approval), **Deferred** (decided at a later milestone), **Verified** (tests pass and the result was checked in its real environment, or the item is a decision already recorded). Code being written is never enough for a status above *Implemented*.

## Backlog items

| Id | Milestone | Item | Trace | Status | Implementation | Verification |
|---|---|---|---|---|---|---|
| EB-001 | M0 (V2-0) | Record owner decisions and update the plan | DEC-01..12 | Verified | PRs #28–#34 merged | OWNER_DECISIONS.md |
| EB-002 | M0 (V2-0) | Realistic synthetic self-hosted fixture (20k jobs) for migration tests | PRD-MODE-003 | Verified | `backend/tests/fixtures/synthetic_instance.py` | test_synthetic_instance.py (2 tests); 20,605-job build in 23 min (TEST_EXECUTION_REPORT) |
| EB-003 | M0 (V2-0) | Run `tools/validate_docs.py` in CI | PRD-NFR-006 | Verified | CI job `docs` | validate_docs.py PASS locally and in CI (PR #36) |
| EB-004 | M0 (V2-0) | Add a `JR_MODE=saas` CI leg (stub adapters) | PRD-MODE-002 | Verified | CI matrix `backend (saas)`; `config/validation.py` | Full suite 1,148/1,148 with JR_MODE=saas locally and in CI (PR #36) |
| EB-010 | M1 (V2-1) | Security review of the existing auth code (password hashing, sessions, CSRF, rate limits, cookie flags, … | DEC-02.2, PRD-SEC-010 | Tests Passing | [AUTH_SECURITY_REVIEW](../product-v2/08-security/AUTH_SECURITY_REVIEW.md); fixes in `application/auth.py`, `interfaces/api/app.py` | No high/critical; F-1..F-3 fixed with 4 regression tests in `test_api.py`; F-4..F-7 (SaaS only) open for M1.5 |
| EB-011 | M1 (V2-1) | `IdentityProvider` port with the in-house implementation | DEC-02.4, ADR-V2-009 | Tests Passing | `application/identity.py` (`IdentityProvider`, `OwnerIdentity`); API authenticates through it | `test_editions.py::test_owner_identity_never_creates_accounts_over_the_network`; whole API suite |
| EB-012 | M1 (V2-1) | `JR_MODE` bootstrap composition and capability registry | PRD-MODE-002 | In Progress | `JR_MODE` + start-up refusal (M0); capability registry `application/capabilities.py` (M1.1); identity composed in `bootstrap.py`. Remaining: per-mode adapters as they are built (Telegram transport M5, file store M3, LLM M3) | TC-MODE-03 self-hosted half: personal routes 404 in SaaS (`test_editions.py`); the SaaS-only half needs SaaS routes (M1.5) |
| EB-013 | M1 (V2-1) | Edition boundary enforcement (no Gmail/apply assist/materials in SaaS; config separation; Playwright to a … | DEC-12, PRD-MODE-005 | Tests Passing | API middleware and bot enforce the boundary (M1.1); the web app builds navigation and pages from `/auth/me` capabilities (M1.2). Remaining: Playwright to a `personal` extra when the SaaS image is built (M4) | TC-MODE-06: `test_editions.py` (39 tests), `capabilities.test.ts`, browser check of both editions (M1.2); TC-MODE-04: personal suites pinned to self_hosted and green in both CI legs |
| EB-014 | M1 (V2-1) | Brand configuration `JR_BRAND_*` | DEC-05.1, PRD-MODE-006 | Tests Passing | `config/brand.py`; web title, sign-in page, sidebar, bot, alerts, run reports; public `/brand` (M1.2). Emails arrive with SaaS auth (M1.5) and read the same brand | TC-MODE-07: `unit/test_brand.py` (21), `integration/test_brand.py` (7) |
| EB-015 | M1 (V2-1) | Migrations 0011–0014 with `db verify-v2` | PRD-MODE-003 | Done | 0011 identity foundation and 0012 user-scope expand, owner as user 1, backup guard on `db upgrade` (M1.3); 0013 enforce step (M1.4a); 0014 renames and `db verify-v2` (M1.4b). DATABASE_MIGRATIONS §9 | TC-MIG-01, -02 (hash, ownership), -03 (0011–0012 down/up with identical checksums), -05, -06: `test_migrations_v2.py` (11), TC-MIG-04 `db verify-v2`; rehearsals on the 20k synthetic database |
| EB-016 | M1 (V2-1) | `UserScope` repositories and RLS | PRD-ACCT-001, PRD-SEC-001 | In Progress | Transaction scope + stamping (`infrastructure/db/scope.py`), API request scope, RLS policies (0013), doctor check (M1.4a). Remaining: repositories take `UserScope` explicitly as M2/M3 rewrite them | TC-ISO-01..06: `test_isolation.py` (8), `test_doctor.py` |
| EB-017 | M1 (V2-1) | Registration, verification, reset, sessions (SaaS mode) | PRD-AUTH-001..008 | Done | Hardening in M1.5a; `AccountService`, outbox mailer, `MultiUserIdentity`, API-AUTH-02..05, 08..14 in M1.5b; web screens in M1.5c | `unit/test_auth_hardening.py` (15), `integration/test_auth_saas.py` (6), `integration/test_accounts.py` (28) |
| EB-018 | M1 (V2-1) | Upgrade Amit's Mac to the V2-1 release | PRD-MODE-001 | In Progress | Mac at 0014a since 7 Dec 10:31 UTC (verified backup, `verify-v2` passed, doctor all OK); M1.5 code deployed. Remaining: 48 h observation and Amit's sign-in check (G1-3) | Mac deploy checks |
| EB-019 | M1 (V2-1) | Secrets scanning, environment separation checks in CI | DEC-09.1 | In Progress | CI job `secrets` (gitleaks on every PR); `JR_ENV` and SaaS deployment checks | test_config_validation.py; gitleaks green in CI (PR #36) |
| EB-020 | M2 (V2-2) | Source governance tables, permission statuses incl. `needs_legal_review` | DEC-11.3, PRD-COMP-001 | Tests Passing | Migration 0015 (provider and employer-source permission and status, `source_permission_review`, status trigger); `domain/source_policy.py` applied to collection; `jobradar sources review/reviews`; `/sources` shows the permission (M2.1) | TC-SRC-01..03: `test_source_governance.py` (14), `unit/test_source_policy.py` (36); 20k rehearsal |
| EB-021 | M2 (V2-2) | Flag every current source for SaaS legal review (keep self-hosted use unchanged) | DEC-11.3 | Tests Passing | 0015 flags every provider `needs_legal_review` with a review record (manual intake `manual_only`); SaaS collects nothing until counsel; the personal edition collects as before (M2.1) | `test_source_governance.py`: backfill, personal edition unchanged, SaaS blocked until both levels are permitted |
| EB-022 | M2 (V2-2) | Durable task queue, workers, lease reclaim | ADR-V2-004 | In Progress | M2.3a: migration 0016c (`task`, `host_rate`); `TaskQueue` (SKIP LOCKED claims, leases, reclaim, reap, backoff, idempotency); owner requests run as tasks; shared host spacing. Collection moves onto the queue in M2.3b | `test_task_queue.py` (13: AT-29, AT-30); 20k rehearsal |
| EB-023 | M2 (V2-2) | Global `job` vs per-user `job_match` split; lifecycle invariants | PRD-JOB-*, ADR-V2-003, PRD-SOURCE-007 | In Progress | M2.2a: 0016a keys `application` per user. M2.2b: 0016b adds lifecycle (trigger-derived from v1 verification, `job_event`, reopen count) and `job_match` (backfilled, dual-written by evaluation); `domain/lifecycle.py` (J-1/J-2) and `domain/match.py`. M2.3b: 0016d `source_run` per board with §12 outcomes; J-2 suspect-empty and partial runs record no absence; board health and `source_health_event`. M2.3c: 0016e, collection writes lifecycle via `transition` (removed_from_source with evidence, stale window, reopen). Reads move to `job_match` in M4 | `test_application_per_user.py` (4), `test_cross_tenant.py`, `unit/test_lifecycle.py` (56, TC-LIFE-02/03), `test_job_match_lifecycle.py` (5), `unit/test_source_runs.py` (16), `test_source_runs.py` (7, TC-SRC-09), `test_lifecycle_by_code.py` (5, TC-LIFE-02/03); 20k rehearsals |
| EB-024 | M2 (V2-2) | Location, remote-scope and compensation parsing with FX (global, not India-specific) | DEC-04.2, PRD-GEO-*, PRD-SALARY-* | In Progress | M2.4a: 0017a `job_compensation` + `fx_rate`; `domain/compensation.py` (no guessed period or currency), `domain/fx.py` (ECB, pegs); backfill on `db upgrade`; `fx` CLI; verify-v2 Compensation. M2.4b: 0017b countries/regions, `job_location`, `job_remote_eligibility`, work arrangement, remote scope (G-1/G-2), visa, relocation; verify-v2 Locations | `unit/test_compensation.py` (24), `test_compensation.py` (5, TC-SAL-01/02/03/05 partial), `unit/test_geo.py` (54, TC-GEO-01/02/04/06), `test_geo.py` (3, TC-GEO-03 data level); 20k rehearsals |
| EB-030 | M3 (V2-3) | Deterministic resume extraction pipeline with PII scrub | PRD-RESUME-* | Not Started | — | — |
| EB-031 | M3 (V2-3) | `LlmProvider` port: Ollama (self-hosted), `none` (SaaS default), hosted adapter behind a flag | DEC-01.4, DEC-01.7 | Not Started | — | — |
| EB-032 | M3 (V2-3) | AI provider comparison report (privacy, retention, security, accuracy on golden set, structured output, … | DEC-01.3, THIRD_PARTY_INTEGRATIONS §2 | Not Started | — | — |
| EB-033 | M3 (V2-3) | Enable the chosen paid AI provider in SaaS | DEC-01.9, PRD-PRIV-006 | Blocked | — | Needs Amit's approval (Approval) |
| EB-034 | M3 (V2-3) | AI consent screen naming the provider | DEC-01.2, PRD-PRIV-001 | Not Started | — | — |
| EB-035 | M3 (V2-3) | Role taxonomy incl. full-stack, EM, staff/principal, AI/ML and agentic-AI families | DEC-04.1 | Not Started | — | — |
| EB-036 | M3 (V2-3) | Per-user matching, explanations, rescoring | PRD-MATCH-* | Not Started | — | — |
| EB-037 | M3 (V2-3) | Start legal consultation with the DEC-11.2 scope | DEC-11.1 | Blocked | — | Needs Amit's approval (Approval (cost of counsel)) |
| EB-038 | M3 (V2-3) | Create and maintain the career profile in the app: upload, extract, review and edit experience, skills, … | UI R1, PRD-PROFILE-001, PRD-PROFILE-003, PRD-PROFILE-007, PRD-RESUME-009 | Not Started | — | — |
| EB-040 | M4 (V2-4) | UI walkthrough with Amit: record answers and classify every finding | DEC-10.2, DEC-10.3 | Verified | UI_REVIEW_PREP §6–§7 | PR #31 |
| EB-041 | M4 (V2-4) | New shell on the three layers (ADR-V2-023): everyday navigation Home, Jobs, Applications, Companies, … | UI N1, PRD-UX-003, PRD-UX-012, DEC-10.5 | Not Started | — | — |
| EB-042 | M4 (V2-4) | Dark-first theme as default; design-system pass on all screens | DEC-08, PRD-UX-010 | Not Started | — | — |
| EB-043 | M4 (V2-4) | Replace India-specific labels ("Can apply from India", "India OK") with eligibility wording based on each … | UI D4, DEC-04.2, PRD-GEO-004, PRD-PROFILE-006, PRD-UX-011 | Not Started | — | — |
| EB-044 | M4 (V2-4) | Hosting comparison India vs EU with Stage A cost | DEC-03.2, DEPLOYMENT_ARCHITECTURE §6 | Deferred | — | — |
| EB-045 | M4 (V2-4) | Provision staging SaaS (Stage A) | DEC-03.3, DEC-06.5 | Blocked | — | Needs Amit's approval (Approval) |
| EB-046 | M4 (V2-4) | Make the repository private before SaaS-specific code lands | DEC-09.3, ADR-V2-021 | Blocked | — | Needs Amit's approval (Approval) |
| EB-047 | M4 (V2-4) | Cost ledger (`cost_entry`), monthly report and 50/80/100 % alerts | DEC-06.3–06.4, PRD-OPS-006 | Not Started | — | — |
| EB-048 | M4 (V2-4) | PG full-text search and saved searches | PRD-DISC-010 | Not Started | — | — |
| EB-065 | M4 (V2-4) | Distinct actions and labels: Run discovery, Browse jobs, Refresh, Alerts, Find companies; plain run … | UI N2, UI N4, PRD-UX-011, PRD-SCHED-004, PRD-DISC-010 | Not Started | — | — |
| EB-066 | M4 (V2-4) | Match explanation: band first and number secondary; factors shown (skills, experience, eligibility, … | UI D1, UI D2, PRD-MATCH-004, PRD-MATCH-006, PRD-MATCH-012 | Not Started | — | — |
| EB-067 | M4 (V2-4) | Sensible default weights; manual weights move to Advanced, shown as a share of the whole score (preview … | UI S1, UI S3, PRD-UX-012, PRD-MATCH-010, PRD-MATCH-012 | Not Started | — | — |
| EB-068 | M4 (V2-4) | Operations area: integrations and sync controls, Gmail sync, backups, system schedules, runs, sources, … | UI N3, UI S2, UI C2, PRD-UX-012, PRD-ADMIN-001..005 | Not Started | — | — |
| EB-069 | M4 (V2-4) | Home as an action page: new jobs, strong and good matches, applications needing attention, review items, … | UI N1, Q1, Q5, PRD-UX-013 | Not Started | — | — |
| EB-070 | M4 (V2-4) | Review queue with four categories (needs my decision, needs verification, system issue, awaiting external … | UI D3, Q6, PRD-UX-014 | Not Started | — | — |
| EB-071 | M4 (V2-4) | Companies workspace: follow, block, explore careers page, locations, roles and openings; add by name and … | UI C1–C3, Q8, PRD-EMP-007 | Not Started | — | — |
| EB-072 | M4 (V2-4) | Telegram parity for the new everyday actions: /discovery, /refresh, /review, /changes, quick profile … | Q10, PRD-TELEGRAM-005, PRD-TELEGRAM-006 | Not Started | — | — |
| EB-073 | M4 (V2-4) | Shared salary formatter and conversion (`domain/salary_format.py`) used by bands, filters, sorting, web, … | UI D5, DEC-10.8, DEC-10.9, PRD-SALARY-006, PRD-SALARY-008, PRD-SALARY-009, PRD-SALARY-010, PRD-TELEGRAM-007 | Not Started | — | — |
| EB-074 | M4 (V2-4) | Duplicate postings: "Also posted N more times" with every posting (source, link, location, first seen, … | UI D6, DEC-10.8, DEC-10.9, PRD-JOB-012, PRD-TELEGRAM-007 | Not Started | — | — |
| EB-075 | M4 (V2-4) | Job detail: fixed header (title, company, location, salary, Apply/Save/Track) with Match and Eligibility … | UI D7, DEC-10.8, DEC-10.9, PRD-UX-016, PRD-MATCH-012, PRD-DISC-008 | Not Started | — | — |
| EB-076 | M4 (V2-4) | Generated-document filters (type, variant, job, date, status/version, search, download) | UI R2, DEC-10.7 | Blocked | — | Awaiting Amit (UI_REVIEW_PREP §10.4) |
| EB-050 | M5 (V2-5) | Official bot: webhook transport, single-use deep-link linking | DEC-05.2–05.3, PRD-TELEGRAM-* | Not Started | — | — |
| EB-051 | M5 (V2-5) | Register the official bot username and buy the domain | DEC-05.4–05.5 | Blocked | — | Needs Amit's approval (Approval) |
| EB-052 | M5 (V2-5) | Free `beta` plan with uniform fair-use limits; no checkout | DEC-07, PRD-BILL-006 | Not Started | — | — |
| EB-053 | M5 (V2-5) | Transactional email (verification, digests) | PRD-NOTIF-* | Blocked | — | Needs Amit's approval (Approval (if paid; free tier first)) |
| EB-054 | M5 (V2-5) | Digests, instant alerts, dedupe | PRD-NOTIF-*, PRD-SCHED-* | Not Started | — | — |
| EB-055 | M5 (V2-5) | Admin console, export, deletion | PRD-ADMIN-*, PRD-ACCT-002..003 | Not Started | — | — |
| EB-056 | M5 (V2-5) | Enable sources for invited users only after counsel review (G4-7) | DEC-11.3–11.4 | Blocked | — | Needs Amit's approval (Approval) |
| EB-060 | M6 (V2-6) | Landing site with JobRadar brand from configuration | PRD-UX-001, DEC-05.1 | Not Started | — | — |
| EB-061 | M6 (V2-6) | Move to Stage B sizing if the load requires it | DEC-06.5 | Blocked | — | Needs Amit's approval (Approval) |
| EB-062 | M6 (V2-6) | Penetration test | PRD-SEC-009 | Blocked | — | Needs Amit's approval (Approval (vendor cost)) |
| EB-063 | M6 (V2-6) | Privacy policy and terms finalized with counsel | DEC-11.2, PRD-PRIV-005 | Blocked | — | Needs Amit's approval (Approval) |
| EB-064 | M6 (V2-6) | Payments and paid plans | DEC-07.4–07.5 | Deferred | — | — |

## M0 additions outside the backlog

Items the orchestrator prompt lists for Milestone 0 that the backlog does not name. Each maps to an existing requirement or decision.

| Id | Item | Trace | Status | Implementation | Verification |
|---|---|---|---|---|---|
| M0-A | `JR_ENV` environment label and configuration validation (`jobradar config check`, refusal before `jobradar api` starts, doctor "Config" line) | PRD-MODE-001, PRD-MODE-002, EDITIONS §config, DEC-09.1 | Tests Passing | `config/settings.py`, `config/validation.py`, `interfaces/cli/main.py`, `application/doctor.py` | `tests/unit/test_config_validation.py` (21), `test_cli.py` (2 new), `test_doctor.py` (2 new) |
| M0-B | Readiness checks the schema is at the code's migration head | OBSERVABILITY §6, API-OPS-02 | Tests Passing | `interfaces/api/app.py` `/readyz`, `DoctorService.schema_state` | `test_api.py::test_readiness_fails_when_schema_is_behind`, `test_doctor.py::test_schema_state_for_readiness` |
| M0-C | Integration suite refuses a database whose name lacks `test` | PRD-MODE-003 (data preservation) | Tests Passing | `tests/integration/conftest.py` | Exercised by every CI run (the CI database is `jobradar_test`) |
| M0-D | CI migration round trip (downgrade base → upgrade head → `alembic check`) | TC-MIG-03 groundwork | Verified | `.github/workflows/ci.yml` | Executed locally and in CI (PR #36) |
| M0-E | `npm audit` (runtime, high+) in CI | PRD-SEC (supply chain), SECURITY_ARCHITECTURE | Verified | `.github/workflows/ci.yml` | 0 vulnerabilities locally |
| M0-F | `backend/.env.example` and the developer guide | Prompt §9 (local setup) | Tests Passing | `backend/.env.example`, [DEVELOPMENT_GUIDE](DEVELOPMENT_GUIDE.md) | `test_env_example_parses_and_is_valid` |
