# Feature Prioritization

Status: **Draft**. MoSCoW per release, with the scoring used to order work inside a phase. Release classes match the PRD (MVP = needed for private beta; Beta = needed for public beta; Later). Requirement counts come from the PRD catalogue (198 requirements).

## 1. Method

Each epic is scored 1–5 on **user value**, **trust/risk reduction**, **enablement** (does other work depend on it) and **effort** (5 = small). Priority score = value + trust + enablement + effort. Ties go to whatever keeps the self-hosted instance working.

| Epic ([EPICS_AND_USER_STORIES](../11-execution/EPICS_AND_USER_STORIES.md)) | Value | Trust | Enablement | Effort | Score | Class |
|---|---|---|---|---|---|---|
| E0 Deployment modes (self-hosted continuity) | 3 | 5 | 5 | 4 | 17 | MVP |
| E1 Accounts + E17 Security (isolation, audit) | 3 | 5 | 5 | 3 | 16 | MVP |
| E8 Sources + E9 Ingestion (governance, lifecycle) | 3 | 5 | 5 | 3 | 16 | MVP |
| E2 Resume + E3 Profile | 5 | 3 | 5 | 2 | 15 | MVP |
| E4 Roles | 5 | 3 | 5 | 2 | 15 | MVP |
| E10 Matching | 5 | 4 | 4 | 3 | 16 | MVP |
| E6 Geography + E5 Preferences | 5 | 5 | 3 | 3 | 16 | MVP |
| E11 Salary | 4 | 4 | 2 | 3 | 13 | MVP |
| E12 Discovery UX + E21 Experience | 5 | 3 | 2 | 3 | 13 | MVP |
| E13 Automation + E14 Notifications + E15 Telegram | 5 | 3 | 2 | 3 | 13 | MVP |
| E16 Applications | 4 | 2 | 1 | 4 | 11 | MVP |
| E19 Admin + E7 Employers | 2 | 4 | 3 | 3 | 12 | MVP |
| E1 Accounts (export, deletion) | 2 | 5 | 1 | 4 | 12 | MVP |
| E18 Plans (free `beta` plan, fair-use limits, entitlement checks; payments Deferred per DEC-07) | 2 | 3 | 2 | 4 | 11 | Beta |
| E21 Experience (landing, help) | 3 | 3 | 1 | 4 | 11 | Beta |
| E1 Accounts (2FA, Google) | 2 | 4 | 1 | 4 | 11 | Beta |
| E20 Operations + E22 Quality | 1 | 5 | 2 | 3 | 11 | Beta |
| Payments | 2 | 1 | 1 | 3 | 7 | Later |
| Estimated salary insights | 3 | 1 | 1 | 1 | 6 | Later |
| Gmail sync / apply assist / tailored materials in SaaS | 4 | 1 | 1 | 1 | 7 | Later (self-hosted keeps them) |
| Native mobile apps | 2 | 1 | 1 | 1 | 5 | Won't (v2) |

## 2. MoSCoW by release

| | R1 private alpha | R2 private beta | R3 public beta |
|---|---|---|---|
| **Must** | Self-hosted continuity; accounts + isolation; source governance; lifecycle invariants; resume → profile → roles; per-user matching; feed with sections, grouping, filters; job detail with explanation | Official bot (webhook) with parity; digests and instant alerts with dedupe; admin console; export/deletion; job reports | Free beta plan with fair-use limits and entitlement checks (DEC-07); cost ledger within ₹5,000/month (DEC-06); landing, legal, help; pen test; SLOs and alerts; DR drill; counsel sign-off |
| **Should** | FTS search with typo tolerance; saved searches | Email channel; employer suggestions | 2FA; Google sign-in |
| **Could** | Employer follow/exclude | Quiet hours | Product analytics dashboard |
| **Won't (this release)** | Payments (Deferred, DEC-07); estimated salaries; SaaS Gmail/apply assist; auto-submission (never) | — | — |

## 3. What we cut deliberately

- **Auto-apply** — never in SaaS; it breaks employer trust and user control.
- **Scraping custom career sites without permission** — coverage gaps are shown honestly and filled through suggestions and reviews.
- **LLM-decided scores** — deterministic scoring stays explainable and cheap (ADR-V2-006).
- **Microservices and new data stores** — PostgreSQL does the queue and search until measured triggers (SCALABILITY_AND_RELIABILITY §5).
