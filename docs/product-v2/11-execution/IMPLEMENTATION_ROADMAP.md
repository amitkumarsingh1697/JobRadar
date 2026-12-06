# Implementation Roadmap

Status: **Proposed**. Phases `V2-0`…`V2-6` referenced by every requirement in the [PRD](../01-product/PRD.md) and story in [EPICS_AND_USER_STORIES](EPICS_AND_USER_STORIES.md). Each phase ends with a working system on Amit's self-hosted instance (deployed under the standing authorization) and, from V2-4, on a staging SaaS environment. Estimates assume one engineer with AI assistance *(hypothesis; recalibrate after V2-1)*.

Rules for every phase:
- Owner decisions ([OWNER_DECISIONS](OWNER_DECISIONS.md)) apply: **Approval Required** steps (paid AI provider, paid infrastructure, domain and bot registration, repository visibility, counsel and pen-test spend, payments) are prepared and then wait for Amit; **Deferred** items never block unrelated work. Itemized order: [ENGINEERING_BACKLOG](ENGINEERING_BACKLOG.md).
- Total recurring spend stays within ₹5,000/month unless Amit approves more (DEC-06).
- Expand/contract migrations only; each revision reversible until 0022 ([DATABASE_MIGRATIONS](../03-data/DATABASE_MIGRATIONS.md)).
- CI runs in both modes; no test is skipped to get green.
- Self-hosted regression check (AT-31) before every deploy to the Mac.
- `/api/v1` keeps working until the SPA has moved to `/api/v2` (end of V2-4), then one more release of overlap.

## V2-0 — Decisions and baseline (≈ 1 week)

| | |
|---|---|
| Objective | Lock the decisions the later phases depend on, without changing the product |
| Tasks | Owner decisions recorded (done 6 Dec 2026, OWNER_DECISIONS); create staging plan; tag the current production state (`v1-final`); add CI job running the suite with `JR_MODE=saas` stub; add `tools/validate_docs.py` to CI; build the realistic self-hosted migration fixture (synthetic 20k jobs) |
| DB | None |
| API | None |
| Frontend | None |
| Tests | Fixture builder; docs validation in CI |
| Risks | None blocking: remaining open items are Deferred or Approval Required and do not block V2-1 |
| Exit criteria | Decisions recorded in ADRs (Proposed → Accepted/Rejected); fixture committed (synthetic only); CI green |

## V2-1 — Identity and isolation (≈ 4 weeks) → R0, Gate 1

| | |
|---|---|
| Objective | Multi-user-ready data model with Amit's instance upgraded in place and nothing broken |
| Tasks | **First: security review of the existing auth code, fix high/critical findings (DEC-02.2, PRD-SEC-010)**; `IdentityProvider` port; `JR_MODE` + bootstrap composition; edition boundary and brand configuration (EDITIONS, PRD-MODE-005/006); `app_user`, sessions, registration/verification/reset (SaaS mode only), consents, audit extension; `UserScope` repositories; `user_id` on all existing user-owned tables; RLS + DB roles; table renames (ADR-V2-019) with ORM renames; `db verify-v2`; capability registry skeleton |
| DB | 0011 identity_foundation, 0012 user_scope_expand, 0013 user_scope_enforce (incl. RLS), 0014 target_vocabulary |
| API | `/api/v2` skeleton, error envelope, idempotency keys; API-AUTH-01..16, API-AUTH-24 |
| Frontend | Sign-up/verify/reset pages behind SaaS mode; v1 screens unchanged |
| Tests | AT-25, AT-27, AT-31; TC-AUTH-*, TC-ISO-01..05, TC-MIG-01..05, TC-MODE-*, TC-AUD-* |
| Risks | Rename churn across code (mitigate: one rename PR with mechanical changes only); RLS performance (index `user_id` first) |
| Exit criteria | Gate 1 passed; Amit's Mac on 0014 for 48 h with doctor OK and normal Telegram summaries |

## V2-2 — Discovery engine (≈ 4 weeks)

| | |
|---|---|
| Objective | Global, governed, failure-safe ingestion with a durable queue |
| Tasks | Source governance (providers, employer sources, permission reviews carried forward from v1 as personal-use only); `source_run` completeness; lifecycle state machine with invariants J-1/J-2; split `job` (global) vs `job_match` (per user); PG task queue + worker pool + lease reclaim; per-host spacing; employer registry renames/merge; FX service; salary parsing to `job_compensation` (expand), location parsing to `job_location` |
| DB | 0015 source_governance (+ `task`, `host_rate`), 0016 job_split, 0017 job_enrichment |
| API | API-EMP-01..04; admin API-ADM-06..10, API-OPS-03..08 (admin role) |
| Frontend | Freshness and lifecycle badges on existing job screens; admin source-health page (self-hosted Settings → Sources) |
| Tests | AT-09..AT-17, AT-28..AT-30; TC-SRC-*, TC-ING-*, TC-LIFE-*, TC-DEDUP-*, TC-SAL-*, TC-GEO-*, TC-WRK-* |
| Risks | Lifecycle rules close jobs wrongly (mitigate: property tests, shadow mode for one week comparing v1 and v2 open sets on the Mac) |
| Exit criteria | Gate 4 items G4-1..G4-6 and G4-8 pass; shadow comparison shows no unexplained closures |

## V2-3 — Candidate intelligence (≈ 5 weeks)

| | |
|---|---|
| Objective | Resume → confirmed profile → approved role families → explainable per-user matches |
| Tasks | Upload pipeline (sniffing, limits, sandboxed parsing, scan); deterministic extractor; LLM assist behind the provider port (Ollama self-hosted; SaaS `none` until approval); **AI provider comparison report for approval (DEC-01)**; **start legal consultation (DEC-11, counsel cost needs approval)**; taxonomy covering full-stack, EM, staff/principal and AI/ML/agentic roles (DEC-04); PII scrub; profile editing and versioning; global role taxonomy seed (≥ 40 families) and title classifier; role suggestions with evidence; per-user location/search/employer preferences; matching engine (eligibility, relevance, coverage, preference fit, rank) with geo ladder and salary classification; rescore triggers; migrate Amit's YAML claim profile and hard-coded role families into his v2 profile (private data stays out of the repo) |
| DB | 0018 candidate_intelligence |
| API | API-RES-*, API-PRO-*, API-ROLE-*, API-PREF-*, API-MATCH-* |
| Frontend | Onboarding SCR-03..SCR-08; Profile hub |
| Tests | AT-02..AT-08, AT-18, AT-33, AT-35; TC-RES-*, TC-PRO-*, TC-ROLE-*, TC-PREF-*, TC-MATCH-*, TC-PRIV-01..04; golden-set evaluations |
| Risks | Extraction quality below target (mitigate: editable profile, flagged fields, golden set early); taxonomy coverage gaps (unmapped-title report) |
| Exit criteria | Gate 2 passed, including Amit's top-20 relevance check |

## V2-4 — Discovery experience (≈ 4 weeks) → R1 private alpha

| | |
|---|---|
| Objective | The new Jobs experience and simplified navigation, on web and staging SaaS |
| Tasks | UI walkthrough done 6 Dec 2026 (UI_REVIEW_PREP §6–§8); **hosting comparison India vs EU and approval before provisioning staging (DEC-03)**; **repository made private before SaaS-specific code, with approval (DEC-09)**; cost ledger and alerts (PRD-OPS-006); dark-first design system (DEC-08); per-user country wording instead of India-specific labels; Feed sections, grouping (one or two dimensions), facets, JobFilterV1; PG FTS + trigram search; saved/dismissed/seen; job detail redesign; employer pages; applications reshape (stage + outcome); three-layer structure from the walkthrough (ADR-V2-023): everyday navigation Home, Jobs, Applications, Companies, Profile; Home as an action page; review queue; Companies workspace; Run discovery / Browse jobs / Refresh; Operations and Advanced areas (INFORMATION_ARCHITECTURE §4, EB-065..071); SPA moves to `/api/v2`; staging SaaS environment; alpha terms |
| DB | 0019 search (incl. `saved_search`) |
| API | API-JOB-*, API-SRCH-01..06, API-APP-*, API-PREF-06..08 |
| Frontend | SCR-09..SCR-17, SCR-21; accessibility and responsive checks |
| Tests | AT-19, AT-20, AT-34 (export of new entities), AT-37 (duplicate-logic migration), AT-38 (salary display and comparisons), TC-FEED-*, TC-UX-*, TC-APP-*, TC-PERF-01 (staging dataset) |
| Risks | Feed latency with grouping (mitigate: per-user facet query, measured early) |
| Exit criteria | Gate 4 partial (G4-1..G4-6, G4-8) and Gate 2 still green; ≤ 10 invited alpha users active; Amit confirms the new navigation is clearer |

## V2-5 — Automation, official bot and admin (≈ 4 weeks) → R2 private beta

| | |
|---|---|
| Objective | Reliable delivery at multi-user scale and operable administration |
| Tasks | Official bot username and domain registered after approval (DEC-05); free `beta` plan with fair-use limits, no checkout (DEC-07); Saved-search schedules and digests per user timezone; instant alerts with caps/quiet hours/pause; notification items and dedupe; email channel; webhook transport + official bot linking; parity registry; job reports; employer suggestions; admin console SCR-25..SCR-28; export and deletion workflows; dead-task handling |
| DB | 0020 delivery, 0021 saas_accounts (export/deletion tables; plans seeded but not enforced) |
| API | API-SRCH-07..14, API-TG-*, API-NOTIF-*, API-AUTH-17..21, API-ADM-01..05, API-OPS-09..15, API-JOB-12, API-EMP-05..06 |
| Frontend | SCR-18..SCR-20, SCR-22, SCR-25..SCR-28 |
| Tests | AT-21..AT-24, AT-26, AT-29, AT-30, AT-32, AT-36; TC-TG-*, TC-NOT-*, TC-SCH-*, TC-ADM-*, TC-ACCT-* |
| Risks | Telegram rate limits at digest peaks (mitigate: global limiter, staggered digests); email deliverability (domain authentication before sending) |
| Exit criteria | Gates 3 and 5 passed; Gate 4 full (G4-7) passed; ≤ 200 invited users |

## V2-6 — Public beta readiness (≈ 5 weeks) → R3

| | |
|---|---|
| Objective | Safe to open sign-ups |
| Tasks | Fair-use limits and metering hardened (no paid plans; payments are R4 and Approval Required); landing site, help, legal pages; TOTP and Google sign-in; observability stack, SLO alerts, status page; DR drill; load test; penetration test and fixes; counsel review; contract migration 0022 after one release with no readers |
| DB | 0022 contract_job_user_columns |
| API | API-AUTH-22, API-AUTH-23 |
| Frontend | SCR-01, SCR-23, SCR-24 |
| Tests | TC-BILL-*, TC-OPS-*, TC-PERF-*, TC-REL-*, TC-SEC-14, AT-01 (full E2E) |
| Risks | Pen-test findings delay launch; legal review finds a source cannot be redistributed (mitigate: restricted sources stay self-hosted only) |
| Exit criteria | Gate 6 passed |

## Critical path

```mermaid
flowchart LR
    D0[V2-0 decisions] --> I1[Identity + user_id + RLS]
    I1 --> R1[Renames 0014]
    R1 --> S1[Source governance + queue]
    S1 --> J1[job / job_match split]
    J1 --> L1[Lifecycle invariants]
    J1 --> C1[Resume extraction]
    C1 --> T1[Taxonomy + role families]
    T1 --> M1[Per-user matching]
    L1 --> M1
    M1 --> F1[Feed + sections + search]
    F1 --> N1[Digests + official bot]
    N1 --> H1[Hardening, legal, pen test]
    H1 --> PB[Public beta]
```

Work that can run in parallel off the critical path: FX and salary parsing (after 0017), admin console screens (after V2-2 APIs), landing site and legal drafts (any time after V2-0), observability groundwork (any time).

## Indicative timeline

About 27 weeks from V2-0 to public beta at the estimates above. External dependencies (counsel, pen test, provider permissions) are the most likely sources of delay; they are started early (see [DEPENDENCY_MAP](DEPENDENCY_MAP.md)).
