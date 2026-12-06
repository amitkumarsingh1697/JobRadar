# Engineering Backlog

Status: **Proposed** (6 Dec 2026). Ordered work items per phase. Each item traces to a requirement (`PRD-*`), story (`US-*`) or owner decision (`DEC-*`, [OWNER_DECISIONS](OWNER_DECISIONS.md)). The **Gate** column uses the decision classes: **Ready** (Confirmed, can start), **Deferred** (prepare only; decided at the milestone shown), **Approval** (prepare the evidence, then wait for Amit's explicit approval before executing). Deferred and Approval items never block unrelated Ready items.

## V2-0 — Decisions and baseline

| Id | Item | Trace | Gate | Done when |
|---|---|---|---|---|
| EB-001 | Record owner decisions and update the plan | DEC-01..12 | Ready | OWNER_DECISIONS merged (this change) |
| EB-002 | Realistic synthetic self-hosted fixture (20k jobs) for migration tests | PRD-MODE-003 | Ready | Fixture committed; no personal data |
| EB-003 | Run `tools/validate_docs.py` in CI | PRD-NFR-006 | Ready | CI job fails on doc errors |
| EB-004 | Add a `JR_MODE=saas` CI leg (stub adapters) | PRD-MODE-002 | Ready | Both modes run on every PR |

## V2-1 — Identity and isolation

| Id | Item | Trace | Gate | Done when |
|---|---|---|---|---|
| EB-010 | **Security review of the existing auth code** (password hashing, sessions, CSRF, rate limits, cookie flags, timing, logging) with written findings | DEC-02.2, PRD-SEC-010 | Ready | Report in `docs/product-v2/08-security/`; high/critical findings fixed |
| EB-011 | `IdentityProvider` port with the in-house implementation | DEC-02.4, ADR-V2-009 | Ready | Auth services depend on the port only |
| EB-012 | `JR_MODE` bootstrap composition and capability registry | PRD-MODE-002 | Ready | TC-MODE-03 passes |
| EB-013 | Edition boundary enforcement (no Gmail/apply assist/materials in SaaS; config separation; Playwright to a `personal` extra) | DEC-12, PRD-MODE-005 | Ready | TC-MODE-06 passes; TC-MODE-04 still green |
| EB-014 | Brand configuration `JR_BRAND_*` | DEC-05.1, PRD-MODE-006 | Ready | TC-MODE-07 passes |
| EB-015 | Migrations 0011–0014 with `db verify-v2` | PRD-MODE-003 | Ready | Gate 1 G1-2 |
| EB-016 | `UserScope` repositories and RLS | PRD-ACCT-001, PRD-SEC-001 | Ready | TC-ISO-01..05 |
| EB-017 | Registration, verification, reset, sessions (SaaS mode) | PRD-AUTH-001..008 | Ready (after EB-010) | TC-AUTH-* |
| EB-018 | Upgrade Amit's Mac to the V2-1 release | PRD-MODE-001 | Ready | 48 h normal operation (G1-3) |
| EB-019 | Secrets scanning, environment separation checks in CI | DEC-09.1 | Ready | Secret scan required on PRs |

## V2-2 — Discovery engine

| Id | Item | Trace | Gate | Done when |
|---|---|---|---|---|
| EB-020 | Source governance tables, permission statuses incl. `needs_legal_review` | DEC-11.3, PRD-COMP-001 | Ready | TC-SRC-02 |
| EB-021 | Flag every current source for SaaS legal review (keep self-hosted use unchanged) | DEC-11.3 | Ready | Each provider has a review record; none marked SaaS-approved without counsel |
| EB-022 | Durable task queue, workers, lease reclaim | ADR-V2-004 | Ready | AT-29, AT-30 |
| EB-023 | Global `job` vs per-user `job_match` split; lifecycle invariants | PRD-JOB-*, ADR-V2-003 | Ready | AT-12 |
| EB-024 | Location, remote-scope and compensation parsing with FX (global, not India-specific) | DEC-04.2, PRD-GEO-*, PRD-SALARY-* | Ready | AT-15..AT-17 |

## V2-3 — Candidate intelligence

| Id | Item | Trace | Gate | Done when |
|---|---|---|---|---|
| EB-030 | Deterministic resume extraction pipeline with PII scrub | PRD-RESUME-* | Ready | Golden set G2-1 (deterministic F1 ≥ 0.75) |
| EB-031 | `LlmProvider` port: Ollama (self-hosted), `none` (SaaS default), hosted adapter behind a flag | DEC-01.4, DEC-01.7 | Ready | TC-PRIV-07 |
| EB-032 | AI provider comparison report (privacy, retention, security, accuracy on golden set, structured output, cost in ₹) | DEC-01.3, THIRD_PARTY_INTEGRATIONS §2 | Ready (report) | Report merged and sent to Amit |
| EB-033 | Enable the chosen paid AI provider in SaaS | DEC-01.9, PRD-PRIV-006 | **Approval** | Amit approves provider, terms and monthly cost |
| EB-034 | AI consent screen naming the provider | DEC-01.2, PRD-PRIV-001 | Ready | TC-PRIV-01 |
| EB-035 | Role taxonomy incl. full-stack, EM, staff/principal, AI/ML and agentic-AI families | DEC-04.1 | Ready | G2-2 on titles from these families |
| EB-036 | Per-user matching, explanations, rescoring | PRD-MATCH-* | Ready | Gate 2 |
| EB-037 | Start legal consultation with the DEC-11.2 scope | DEC-11.1 | **Approval** (cost of counsel) | Counsel engaged; questions list sent |
| EB-038 | Create and edit the career profile in the web app (upload, review, edit, confirm); no terminal command needed. Self-hosted keeps YAML import as an option | UI R1, PRD-PROFILE-001, PRD-PROFILE-003, PRD-UX-002 | Ready (already an MVP requirement; the walkthrough refines the self-hosted flow) | AT-04, AT-06, TC-PRO-03 |

## V2-4 — Discovery experience (R1 alpha)

| Id | Item | Trace | Gate | Done when |
|---|---|---|---|---|
| EB-040 | 15-minute UI walkthrough with Amit using UI_REVIEW_PREP; record answers to the ten questions and classify every finding | DEC-10.2, DEC-10.3 | Ready (to schedule; blocks only the items marked "after EB-040") | UI_REVIEW_PREP §6–§7 filled; IA, this backlog, PRD and TDD updated where a requirement changed |
| EB-041 | New shell: primary navigation (≤ 6 sections, set confirmed from journeys in EB-040), Home, Jobs with sections and grouping, plain-language match bands | UI N1, PRD-UX-003, PRD-DISC-* | Ready for Home and Jobs; navigation set after EB-040 | TC-UX-03, TC-UX-11, TC-FEED-* |
| EB-042 | Dark-first theme as default; design-system pass on all screens | DEC-08, PRD-UX-010 | Ready | TC-UX-09 |
| EB-043 | Replace India-specific labels ("Can apply from India", "India OK") with eligibility wording based on each user's countries and work authorization | UI D4, DEC-04.2, PRD-GEO-004, PRD-PROFILE-006, PRD-UX-011 | Ready | TC-UX-10, AT-17 |
| EB-044 | Hosting comparison India vs EU with Stage A cost | DEC-03.2, DEPLOYMENT_ARCHITECTURE §6 | Deferred → V2-4 start (report Ready) | Report sent to Amit |
| EB-045 | Provision staging SaaS (Stage A) | DEC-03.3, DEC-06.5 | **Approval** | Amit approves provider, region and monthly cost |
| EB-046 | Make the repository private before SaaS-specific code lands | DEC-09.3, ADR-V2-021 | **Approval** | Amit approves; plan limits checked; Mac credentials updated |
| EB-047 | Cost ledger (`cost_entry`), monthly report and 50/80/100 % alerts | DEC-06.3–06.4, PRD-OPS-006 | Ready | TC-OPS-06, TC-OPS-07 |
| EB-048 | PG full-text search and saved searches | PRD-DISC-010 | Ready | TC-FEED-* |
| EB-065 | Distinct labels and controls for searching existing jobs, checking for new jobs now, and scheduled alerts; plain wording for run results | UI N2, UI N4, PRD-UX-011, PRD-SCHED-004, PRD-DISC-010 | Deferred → Ready after EB-040 (direction endorsed 6 Dec) | TC-UX-10, AT-33 |
| EB-066 | Match explanation: band first, how much evidence was available, unknown parts shown as "Not enough information" and never as 0 | UI D1, UI D2, PRD-MATCH-004, PRD-MATCH-006, PRD-MATCH-008 | Deferred → Ready after EB-040 (direction endorsed 6 Dec) | TC-MATCH-05, TC-MATCH-07, AT-35 |
| EB-067 | Matching preferences in plain terms; numeric weights move to Advanced, shown as a share of the whole score, with a preview before re-scoring | UI S1, UI S3, PRD-UX-012, PRD-MATCH-010 | Deferred → Ready after EB-040 (direction endorsed 6 Dec) | TC-UX-11 |
| EB-068 | Separate operations from job-seeker screens: Advanced/System area (self-hosted) and admin (SaaS) for runs, system tasks, sources, backups and the employer registry; nothing removed | UI N3, UI C2, PRD-UX-012, PRD-ADMIN-001..005 | Deferred → Ready after EB-040 (direction endorsed 6 Dec) | TC-UX-11 |

## V2-5 — Automation and official bot (R2 beta)

| Id | Item | Trace | Gate | Done when |
|---|---|---|---|---|
| EB-050 | Official bot: webhook transport, single-use deep-link linking | DEC-05.2–05.3, PRD-TELEGRAM-* | Ready (code) | AT-22, AT-23 |
| EB-051 | Register the official bot username and buy the domain | DEC-05.4–05.5 | **Approval** | Availability checked; Amit approves |
| EB-052 | Free `beta` plan with uniform fair-use limits; no checkout | DEC-07, PRD-BILL-006 | Ready | TC-BILL-06 |
| EB-053 | Transactional email (verification, digests) | PRD-NOTIF-* | **Approval** (if paid; free tier first) | Cost documented; approved if paid |
| EB-054 | Digests, instant alerts, dedupe | PRD-NOTIF-*, PRD-SCHED-* | Ready | AT-21, AT-24 |
| EB-055 | Admin console, export, deletion | PRD-ADMIN-*, PRD-ACCT-002..003 | Ready | Gates 3 and 5 |
| EB-056 | Enable sources for invited users only after counsel review (G4-7) | DEC-11.3–11.4 | **Approval** | Each source approved |

## V2-6 — Public beta readiness

| Id | Item | Trace | Gate | Done when |
|---|---|---|---|---|
| EB-060 | Landing site with JobRadar brand from configuration | PRD-UX-001, DEC-05.1 | Ready | SCR-01 live on staging |
| EB-061 | Move to Stage B sizing if the load requires it | DEC-06.5 | **Approval** | Cost estimate approved |
| EB-062 | Penetration test | PRD-SEC-009 | **Approval** (vendor cost) | No open critical/high |
| EB-063 | Privacy policy and terms finalized with counsel | DEC-11.2, PRD-PRIV-005 | **Approval** | Counsel sign-off |
| EB-064 | Payments and paid plans | DEC-07.4–07.5 | Deferred (R4) / **Approval** | Not started in v2 |

## Cross-phase rules

- Every paid service is off by default and enabled by configuration only after its approval item closes (ADR-V2-022).
- Self-hosted regression (AT-31) runs before every deploy to Amit's Mac; Gmail and apply-assist suites must stay green (DEC-12.2).
- New UI copy never hard-codes a country, currency or the product name (DEC-04.2, DEC-05.1).
- UI review findings (DEC-10) become tasks only after the walkthrough classifies them Confirmed or Partially Confirmed ([UI_REVIEW_PREP](../01-product/UI_REVIEW_PREP.md) §7); the endorsed directions EB-065..068 wait for that step.
