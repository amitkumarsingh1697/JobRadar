# QA Strategy (incl. test data strategy)

> Extends [`docs/TEST_STRATEGY.md`](../../TEST_STRATEGY.md) (v1). Merges the brief's `TEST_DATA_STRATEGY.md`. Test cases: [TEST_PLAN](TEST_PLAN.md). Scenarios: [ACCEPTANCE_CRITERIA](ACCEPTANCE_CRITERIA.md). Gates: [RELEASE_GATES](RELEASE_GATES.md).

## 1. Quality principles (QA Director's stance)

1. **Invariants over examples.** The costliest bugs here are silent: a leaked row, a job closed by an outage, a duplicate alert, a fabricated salary. Each has a named invariant and a property or generated test, not only examples.
2. **Both modes, every PR.** The integration suite runs in `self_hosted` and `saas` modes (ADR-V2-002).
3. **No live network in CI** (existing rule): adapters use fixtures; live probes are manual and recorded.
4. **Evidence or it didn't happen.** A gate passes only with linked CI runs, reports and sign-offs (RELEASE_GATES).
5. **Requirements traceability is executable**: `tools/validate_docs.py` fails CI if a requirement lacks tests or a referenced test id is undefined.

## 2. Test levels

| Level | Tooling | Scope | When |
|---|---|---|---|
| Unit (domain) | pytest, hypothesis (property tests) | Pure rules: normalization, salary, geo, dedupe, lifecycle, scoring, eligibility, explanations, taxonomy | Every PR (< 30 s) |
| Unit (frontend) | Vitest + Testing Library | Filter state, grouping logic, formatters, components | Every PR |
| Integration | pytest + PostgreSQL 16 service (existing CI job) | Services + repositories + RLS + task queue + migrations | Every PR, both modes |
| API contract | Schemathesis against committed OpenAPI + example validation | Every endpoint: schema, error envelope, auth/404-scoping, idempotency | Every PR |
| Migration | Alembic up/down on fixture dumps; `db verify-v2` | 0011–0022 | Every PR touching migrations; nightly |
| Worker / scheduler | Integration harness with controllable clock, injected failures, SIGKILL | Leases, retries, dead letters, overlap | Every PR (fast subset), nightly (chaos) |
| Source adapters | Fixture golden tests, fuzzed payloads | Parse correctness and robustness | Every PR |
| Telegram | Fake Bot API server (existing pattern) | Commands, callbacks, linking, webhook auth, rate limits | Every PR |
| End-to-end | Playwright (Chromium pre-installed) against API + worker + fixtures | Journeys A–F, AT scenarios marked E2E | Every PR (smoke), nightly (full) |
| Security | Semgrep, ruff `S`, pip-audit/npm audit, gitleaks, ZAP baseline on staging, custom isolation generator, upload corpus | OWASP ASVS L2 subset | PR (static), nightly (dynamic), pre-beta pentest |
| Privacy | Redaction tests, export/delete verification, LLM payload inspection | PRD-PRIV-* | Every PR |
| Performance | k6 (API), custom load harness (ingestion/matching) on a staging dataset | NFR targets | Weekly + before Gates 5/6 |
| Accessibility | axe-core in Playwright (existing approach: 0 violations both themes) + manual keyboard/screen-reader pass | WCAG 2.2 AA | Every PR (axe), per release (manual) |
| Responsive | Playwright screenshots at 360/768/1024/1440 | Layout regressions | Every PR (key screens) |
| Backup/restore | Scripted restore to fresh instance + checksums | DR | Monthly + Gate 6 |
| Evaluation | Golden sets for resume extraction, role classification, matching | Quality metrics | Nightly + before scoring/taxonomy changes |

Coverage gate: domain + application layers ≥ 85 % line coverage (current CI already reports coverage); mutation testing (mutmut) on `domain/` monthly as a quality signal, not a gate.

## 3. Named invariants and how they are tested

| Invariant | Test technique |
|---|---|
| I-1 Tenant isolation (no cross-user reads/writes) | Route-table generator (TC-ISO-01), RLS with filter disabled (TC-ISO-05), Telegram scope (TC-ISO-03) |
| I-2 Failed fetches never close jobs (J-1/J-2) | Hypothesis property test over random run-status sequences (TC-LIFE-03) |
| I-3 One delivery per job per user | Concurrency + replay tests (TC-NOT-02/03, TC-WRK-04) |
| I-4 No fabricated salary | Parser corpus + "not disclosed" checks (TC-SAL-*) |
| I-5 Unknown remote scope never worldwide | Table tests + filter test (TC-GEO-01/03) |
| I-6 Missing data never makes a job ineligible | Property test generating partial jobs (TC-MATCH-05) |
| I-7 Explanations grounded | Template placeholder resolution test (TC-MATCH-11) |
| I-8 Self-hosted continuity | Upgrade E2E (AT-31) on every release |
| I-9 Single active run per source / search-now per user | Partial unique index races (TC-WRK-03) |

## 4. Environments

| Env | Purpose | Data |
|---|---|---|
| CI | PR checks | Fixtures + generated synthetic data |
| Self-hosted test rig | Upgrade tests of real-shape databases | Sanitized dump generated from fixtures (no Amit data) |
| Staging (SaaS) | E2E, load, ZAP, pentest | Synthetic users; real public job data from approved providers only |
| Production | — | Real |

Amit's real database is **never** copied off his Mac. Upgrade rehearsal on the Mac uses `jobradar backup create` + restore into a scratch database on the same machine.

## 5. Test data strategy

- **Synthetic people only.** Resumes, profiles, emails and Telegram ids are generated (names from a fictional list, `example.test` domains). A CI check rejects fixtures containing patterns of real emails/phones.
- **Resume golden set:** 60 synthetic resumes with truth JSON (RESUME_INTELLIGENCE §8), varied layouts produced from templates (single/two-column PDF, DOCX, TXT), seniorities and regions.
- **Job fixtures:** recorded provider payloads, sanitized (recruiter names/emails removed), stored under `backend/tests/fixtures/sources/` (existing), plus generated jobs for scale tests (300k jobs, 5k employers, 10k users) produced by a seeded generator so runs are reproducible.
- **Matching golden set:** 300 labelled pairs (JOB_MATCHING_ENGINE §9), labels versioned with the scoring config.
- **Malicious file corpus:** EICAR, macro DOCX, zip bombs (bounded), polyglots, encrypted PDFs — stored encrypted in the repo with a password in CI secrets to avoid antivirus noise on developer machines.
- **Time control:** all time-dependent code takes a `Clock`; tests advance time instead of sleeping.
- **Reset:** each integration test runs in a transaction or a fresh schema; worker tests use a dedicated database.

## 6. Defect policy

Severity S1 (data loss, isolation breach, security, wrong closure, mass duplicate alerts) blocks merge/release; S2 blocks gate unless waived in writing by the product owner; S3 next release. Flaky tests are quarantined only with an issue and owner and fixed within 5 working days; quarantined tests cannot cover S1 scenarios.

## 7. Regression prevention

- Golden tests for adapters, scoring (fixed fixtures produce fixed scores per scoring version), salary and geo tables.
- Snapshot tests for Telegram message templates.
- Visual regression on key screens (threshold-based).
- Every production incident adds a regression test referenced in its postmortem.
