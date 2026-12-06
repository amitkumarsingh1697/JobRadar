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

## V2-4 — Discovery experience (R1 alpha)

| Id | Item | Trace | Gate | Done when |
|---|---|---|---|---|
| EB-040 | 15-minute UI walkthrough with Amit using UI_REVIEW_PREP | DEC-10.2 | Deferred (any time before EB-041) | Findings confirmed or dropped |
| EB-041 | New shell: six nav items, Home, Jobs with sections and grouping, plain-language match bands | PRD-UX-003, PRD-DISC-* | Ready (wording refined by EB-040) | TC-UX-*, TC-FEED-* |
| EB-042 | Dark-first theme as default; design-system pass on all screens | DEC-08, PRD-UX-010 | Ready | TC-UX-09 |
| EB-043 | Replace India-specific labels ("Can apply from India", "India OK") with per-user country wording | DEC-04.2 | Ready | No hard-coded country in UI copy (lint check) |
| EB-044 | Hosting comparison India vs EU with Stage A cost | DEC-03.2, DEPLOYMENT_ARCHITECTURE §6 | Deferred → V2-4 start (report Ready) | Report sent to Amit |
| EB-045 | Provision staging SaaS (Stage A) | DEC-03.3, DEC-06.5 | **Approval** | Amit approves provider, region and monthly cost |
| EB-046 | Make the repository private before SaaS-specific code lands | DEC-09.3, ADR-V2-021 | **Approval** | Amit approves; plan limits checked; Mac credentials updated |
| EB-047 | Cost ledger (`cost_entry`), monthly report and 50/80/100 % alerts | DEC-06.3–06.4, PRD-OPS-006 | Ready | TC-OPS-06, TC-OPS-07 |
| EB-048 | PG full-text search and saved searches | PRD-DISC-010 | Ready | TC-FEED-* |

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
