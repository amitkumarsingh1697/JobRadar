# JobRadar v2 — Product and Technical Documentation

Status: **Draft for owner review** (5 Dec 2026). Documentation only: no product code, schema or migration was changed to produce this set.

**What this is.** The plan to evolve JobRadar from Amit's self-hosted, single-user tool into a multi-user SaaS product **while self-hosted mode keeps working exactly as today** (local Mac, web UI on `127.0.0.1:8765`, Amit's own Telegram bot, local Ollama, $0). Everything proposed here is labelled *Proposed*; endpoints are proposed `/api/v2` contracts, not implemented APIs.

## Reading order

1. [PRD](01-product/PRD.md) — what and why (205 numbered requirements).
2. [CURRENT_ARCHITECTURE](02-architecture/CURRENT_ARCHITECTURE.md) — what exists today, verified against the code.
3. [TDD](02-architecture/TDD.md) — how (42 sections), with [ARCHITECTURE_DECISION_RECORDS](02-architecture/ARCHITECTURE_DECISION_RECORDS.md).
4. [IMPLEMENTATION_ROADMAP](11-execution/IMPLEMENTATION_ROADMAP.md) and [RELEASE_GATES](09-quality/RELEASE_GATES.md) — when and how we know it's done.
5. [OWNER_DECISIONS](11-execution/OWNER_DECISIONS.md) — Amit's 12 decisions of 6 Dec 2026, each Confirmed, Deferred or Approval Required.

[CANONICAL_DEFINITIONS](CANONICAL_DEFINITIONS.md) is the single source for vocabularies (lifecycle states, match terms, salary and geo classifications); other documents refer to it instead of redefining terms.

## Index

| Folder | Documents |
|---|---|
| 01-product | [PRODUCT_VISION](01-product/PRODUCT_VISION.md), [TARGET_USERS_AND_PERSONAS](01-product/TARGET_USERS_AND_PERSONAS.md), [PRD](01-product/PRD.md), [USER_JOURNEYS](01-product/USER_JOURNEYS.md), [INFORMATION_ARCHITECTURE](01-product/INFORMATION_ARCHITECTURE.md) (screens, navigation, UX review, design system), [UI_REVIEW_PREP](01-product/UI_REVIEW_PREP.md) (15-minute UI walkthrough), [FEATURE_PRIORITIZATION](01-product/FEATURE_PRIORITIZATION.md), [PRODUCT_ROADMAP](01-product/PRODUCT_ROADMAP.md) |
| 02-architecture | [CURRENT_ARCHITECTURE](02-architecture/CURRENT_ARCHITECTURE.md), [TARGET_ARCHITECTURE](02-architecture/TARGET_ARCHITECTURE.md), [TDD](02-architecture/TDD.md), [EDITIONS](02-architecture/EDITIONS.md) (self-hosted vs SaaS boundary), [ARCHITECTURE_DECISION_RECORDS](02-architecture/ARCHITECTURE_DECISION_RECORDS.md), [MODULE_DESIGN](02-architecture/MODULE_DESIGN.md), [BACKGROUND_WORKFLOWS](02-architecture/BACKGROUND_WORKFLOWS.md), [SCALABILITY_AND_RELIABILITY](02-architecture/SCALABILITY_AND_RELIABILITY.md), [DEPLOYMENT_ARCHITECTURE](02-architecture/DEPLOYMENT_ARCHITECTURE.md) |
| 03-data | [DATA_MODEL](03-data/DATA_MODEL.md), [ERD](03-data/ERD.md), [DATABASE_MIGRATIONS](03-data/DATABASE_MIGRATIONS.md), [DATA_NORMALIZATION](03-data/DATA_NORMALIZATION.md), [DATA_RETENTION](03-data/DATA_RETENTION.md) |
| 04-api | [API_CONVENTIONS](04-api/API_CONVENTIONS.md), [API_SPECIFICATION](04-api/API_SPECIFICATION.md), [API_ERROR_CATALOG](04-api/API_ERROR_CATALOG.md) |
| 05-intelligence | [RESUME_INTELLIGENCE](05-intelligence/RESUME_INTELLIGENCE.md), [ROLE_TAXONOMY](05-intelligence/ROLE_TAXONOMY.md), [JOB_MATCHING_ENGINE](05-intelligence/JOB_MATCHING_ENGINE.md), [SALARY_INTELLIGENCE](05-intelligence/SALARY_INTELLIGENCE.md), [GEOGRAPHIC_INTELLIGENCE](05-intelligence/GEOGRAPHIC_INTELLIGENCE.md) |
| 06-discovery | [EMPLOYER_DISCOVERY](06-discovery/EMPLOYER_DISCOVERY.md), [SOURCE_ADAPTERS](06-discovery/SOURCE_ADAPTERS.md), [SOURCE_GOVERNANCE](06-discovery/SOURCE_GOVERNANCE.md), [DEDUPLICATION](06-discovery/DEDUPLICATION.md) |
| 07-integrations | [TELEGRAM_BOT_SPECIFICATION](07-integrations/TELEGRAM_BOT_SPECIFICATION.md), [NOTIFICATION_SYSTEM](07-integrations/NOTIFICATION_SYSTEM.md), [THIRD_PARTY_INTEGRATIONS](07-integrations/THIRD_PARTY_INTEGRATIONS.md) |
| 08-security | [SECURITY_ARCHITECTURE](08-security/SECURITY_ARCHITECTURE.md), [THREAT_MODEL](08-security/THREAT_MODEL.md), [PRIVACY_AND_CONSENT](08-security/PRIVACY_AND_CONSENT.md) |
| 09-quality | [QA_STRATEGY](09-quality/QA_STRATEGY.md), [TEST_PLAN](09-quality/TEST_PLAN.md), [ACCEPTANCE_CRITERIA](09-quality/ACCEPTANCE_CRITERIA.md), [TRACEABILITY_MATRIX](09-quality/TRACEABILITY_MATRIX.md), [RELEASE_GATES](09-quality/RELEASE_GATES.md), [DOCUMENTATION_VALIDATION_REPORT](09-quality/DOCUMENTATION_VALIDATION_REPORT.md) |
| 10-operations | [OBSERVABILITY](10-operations/OBSERVABILITY.md), [INCIDENT_RESPONSE_AND_RECOVERY](10-operations/INCIDENT_RESPONSE_AND_RECOVERY.md), [ADMIN_OPERATIONS](10-operations/ADMIN_OPERATIONS.md) |
| 11-execution | [OWNER_DECISIONS](11-execution/OWNER_DECISIONS.md), [IMPLEMENTATION_ROADMAP](11-execution/IMPLEMENTATION_ROADMAP.md), [ENGINEERING_BACKLOG](11-execution/ENGINEERING_BACKLOG.md), [EPICS_AND_USER_STORIES](11-execution/EPICS_AND_USER_STORIES.md), [DEPENDENCY_MAP](11-execution/DEPENDENCY_MAP.md), [RISKS_AND_ASSUMPTIONS](11-execution/RISKS_AND_ASSUMPTIONS.md) |

## Where combined topics live

Small topics were merged instead of creating thin files.

| Topic | Location |
|---|---|
| Job lifecycle and canonical vocabularies | [CANONICAL_DEFINITIONS](CANONICAL_DEFINITIONS.md) |
| Job normalization | [DATA_NORMALIZATION](03-data/DATA_NORMALIZATION.md) |
| Employer registry, company discovery, career-portal discovery | [EMPLOYER_DISCOVERY](06-discovery/EMPLOYER_DISCOVERY.md) |
| Source compliance | [SOURCE_GOVERNANCE](06-discovery/SOURCE_GOVERNANCE.md) |
| Telegram commands and webhook API | [TELEGRAM_BOT_SPECIFICATION](07-integrations/TELEGRAM_BOT_SPECIFICATION.md) |
| Access control | [SECURITY_ARCHITECTURE §4](08-security/SECURITY_ARCHITECTURE.md#4-access-control) |
| Screen specifications, navigation, design system, UX review | [INFORMATION_ARCHITECTURE](01-product/INFORMATION_ARCHITECTURE.md) |
| Test data strategy | [QA_STRATEGY](09-quality/QA_STRATEGY.md) |
| Subscription tiers | [PRD §25](01-product/PRD.md#25-subscription-readiness) |
| Disaster recovery and backups | [INCIDENT_RESPONSE_AND_RECOVERY](10-operations/INCIDENT_RESPONSE_AND_RECOVERY.md) |

## Identifier families

| Prefix | Meaning | Defined in |
|---|---|---|
| `PRD-<AREA>-nnn` | Requirement | PRD §9 |
| `US-nnn` | User story | EPICS_AND_USER_STORIES |
| `AT-nn` | Acceptance scenario | ACCEPTANCE_CRITERIA |
| `TC-<AREA>-nn` | Test case | TEST_PLAN |
| `API-<AREA>-nn` | Proposed endpoint | API_SPECIFICATION |
| `SCR-nn` | Screen | INFORMATION_ARCHITECTURE §3 |
| `WF-<NAME>` | Background workflow | BACKGROUND_WORKFLOWS |
| `ADR-V2-nnn` | Architecture decision | ARCHITECTURE_DECISION_RECORDS |
| `G<n>-k` | Gate criterion | RELEASE_GATES |
| `T-nn`, `EP-n` | Threat, entry point | THREAT_MODEL |
| `RK-nn`, `AS-nn`, `Qn` | Risk, assumption, owner question (resolved) | RISKS_AND_ASSUMPTIONS |
| `DEC-nn`, `DEC-nn.k` | Owner decision and its parts | OWNER_DECISIONS |
| `EB-nnn` | Engineering backlog item | ENGINEERING_BACKLOG |
| `X-n` | External dependency | DEPENDENCY_MAP |

## Keeping it consistent

`python3 tools/validate_docs.py` (repository root) checks links and anchors, JSON examples, Mermaid blocks, identifier references and requirement-to-test traceability. Results: [DOCUMENTATION_VALIDATION_REPORT](09-quality/DOCUMENTATION_VALIDATION_REPORT.md).
