# Implementation Status

Where the v2 implementation stands, milestone by milestone. A milestone is complete only when all five gates below pass; otherwise it stays open with its remaining work listed.

Related: [BASELINE_REPORT](BASELINE_REPORT.md) · [REQUIREMENT_TRACEABILITY](REQUIREMENT_TRACEABILITY.md) · [TEST_EXECUTION_REPORT](TEST_EXECUTION_REPORT.md) · [KNOWN_ISSUES](KNOWN_ISSUES.md) · [DEPLOYMENT_RUNBOOK](DEPLOYMENT_RUNBOOK.md) · [CHANGELOG](CHANGELOG.md) · [DEVELOPMENT_GUIDE](DEVELOPMENT_GUIDE.md)

## 1. Summary

| Milestone | Phase | Objective | Status |
|---|---|---|---|
| M0 | V2-0 | Repository readiness and engineering foundation | **Complete** (gates A–E pass; see §3) |
| M1 | V2-1 | Identity and isolation (accounts, `user_id`, RLS, SaaS auth) → R0, Gate 1 | Not started; proposed plan in §4 |
| M2 | V2-2 | Discovery engine (source governance, task queue, job/job_match split, lifecycle, salary and location parsing) | Not started |
| M3 | V2-3 | Candidate intelligence (resume pipeline, taxonomy, per-user matching) → Gate 2 | Not started |
| M4 | V2-4 | Discovery experience (new shell, feed, search, job detail, applications reshape) → R1 alpha | Not started; needs approvals EB-045, EB-046 first |
| M5 | V2-5 | Official bot, notifications, admin, export and deletion → R2 beta | Not started |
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

## 4. Proposed next milestone: M1.1 (first step of V2-1)

| | |
|---|---|
| Backlog items | EB-010 auth security review (first, DEC-02.2); EB-012 bootstrap composition by mode and capability registry; EB-013 edition boundary (`404 not_available_in_mode` for Gmail, apply assist, materials in SaaS; Playwright moved to a `personal` extra); EB-014 brand configuration `JR_BRAND_*`; EB-011 `IdentityProvider` port around today's owner auth |
| Files expected | `application/auth.py`, `bootstrap.py`, new `application/capabilities.py`, `interfaces/api/app.py` (mode guard), Telegram command registry, `pyproject.toml` (extras), `docs/product-v2/08-security/AUTH_SECURITY_REVIEW.md` (new) |
| Database | None in M1.1 (0011–0014 come in M1.2–M1.3) |
| API | `404 not_available_in_mode` envelope for mode-gated routes; no change in self-hosted |
| Tests | TC-MODE-03, TC-MODE-04, TC-MODE-06, TC-MODE-07; auth review findings get regression tests |
| Acceptance | Review report merged with high/critical findings fixed; self-hosted suite unchanged and green; SaaS leg proves the edition boundary |
| Risks | Moving Playwright to an extra could break the Mac install if `uv sync` is not run with the extra: the Mac deploy step will use `--extra personal` and doctor will check it |

Then M1.2 (0011 identity foundation, 0012 `user_id` expand, owner → first user), M1.3 (0013 RLS + `UserScope`, 0014 renames, `db verify-v2`, rehearsal on the synthetic database, Mac upgrade with backup), M1.4 (SaaS registration, verification, reset, sessions).
