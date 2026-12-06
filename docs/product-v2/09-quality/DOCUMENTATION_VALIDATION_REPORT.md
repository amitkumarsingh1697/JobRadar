# Documentation Validation Report

Date: 5 Dec 2026, re-run 6 Dec 2026 after the owner decisions · Scope: every Markdown file under `docs/product-v2/` · Tool: [`tools/validate_docs.py`](../../../tools/validate_docs.py) (standard library; Mermaid parsing optional through Playwright).

## 1. How to run

```text
python3 tools/validate_docs.py
# full Mermaid parsing (needs Playwright and a local copy of mermaid.min.js, v11):
NODE_PATH=$(npm root -g) python3 tools/validate_docs.py --mermaid-js /path/to/mermaid.min.js
```

The script exits non-zero on any error, so it can run in CI (TC-REL-04, Gate 6 criterion G6-10).

## 2. Result

**PASS — 0 errors, 0 warnings** (final run, with full Mermaid parsing).

| Check | Scope | Result |
|---|---|---|
| Relative links resolve | 294 links in 57 files | All resolve |
| Anchors exist (GitHub slug rules) | Every `#anchor` link | All exist |
| JSON examples parse | 16 `json` blocks (API specification, error catalogue, Telegram spec) | All valid |
| Mermaid syntax | 31 diagrams (flowchart, sequence, ER, state, journey, gantt) | All parse with Mermaid 11 in headless Chromium |
| Identifier definitions unique | PRD 210, US 105, AT 38, TC 254, API 135, SCR 30, WF 10, ADR-V2 23 | No duplicates |
| Identifier references defined | ≈ 3,280 references (ranges such as `TC-ISO-01..05` expanded) | All defined |
| Section references (`DOC §n`) | 230 references to numbered headings in v2 documents | All resolve |
| Every requirement has tests | 210 / 210 requirements | All have ≥ 1 `AT-*`/`TC-*` that exists |
| Every requirement in the traceability matrix | 210 / 210 | Complete, no extra rows |
| Matrix modules exist in MODULE_DESIGN | All module names | All defined |
| Matrix entities exist in DATA_MODEL | All table names and `candidate_*`-style groups | All defined |

## 3. Problems found and fixed during validation

| Problem | Fix |
|---|---|
| Five Mermaid sequence diagrams used `;` inside message text (Mermaid treats it as a statement break) | Replaced with commas (BACKGROUND_WORKFLOWS, TDD, DATA_RETENTION, TELEGRAM_BOT_SPECIFICATION) |
| Invalid Mermaid edge syntax `-.x.->` in MODULE_DESIGN | Labelled dotted edges ("forbidden") |
| Traceability matrix linked to the validator with a wrong relative path | Corrected |
| Module names `frontend.shell`, `frontend.onboarding`, `frontend.landing` used in the matrix but not defined | Added to MODULE_DESIGN |
| Two section references pointed to non-existent sections (a "section 5" in THIRD_PARTY_INTEGRATIONS and a "section 4.10" in EMPLOYER_DISCOVERY) | Corrected to §3 and "§4, step 10" |
| Tables `host_rate` and `api_idempotency` used by designs but missing from DATA_MODEL and the migration plan | Added to DATA_MODEL §13, ownership summary and migrations 0015 / 0011 |
| RLS scheduled in migration 0021 although Gate 1 (V2-1) requires it | RLS moved into 0013 (and into each later revision that creates a user-owned table); 0021 renamed and migrations renumbered so numbers follow phase order (0019 search, 0020 delivery, 0021 saas_accounts) |
| Table count stated as 36; the ORM defines 45 tables | Corrected in CURRENT_ARCHITECTURE and TDD |
| TDD said "≈ 120 endpoints"; the specification defines 135 | Corrected |
| Backup retention stated as "≤ 35 days" in one place and "monthly snapshots 6 months" in another | Aligned (DATA_RETENTION principle 3, PRIVACY_AND_CONSENT §5) and added the rule that a restore re-applies completed deletions |
| Security doc proposed Argon2id and a new cookie name, contradicting the current code and API_CONVENTIONS | Aligned to the code: scrypt (N=2^16) kept, cookie `jr_session` kept |
| Release plan let R2 (200 invited users) start without redistribution permission reviews | R2 now requires Gate 4 in full (G4-7) |

## 4. Manual consistency review

Checked by reading, not by script:

- Vocabulary: lifecycle states, match bands, salary statuses and remote scopes are used as defined in CANONICAL_DEFINITIONS.
- Self-hosted continuity: every document that changes behaviour states the self-hosted effect (PRD-MODE-*, DEPLOYMENT_ARCHITECTURE §2, USER_JOURNEYS G).
- Proposed vs existing: all `/api/v2` endpoints, new tables and new modules are labelled proposed/new; existing behaviour is cited from the code.
- No personal data: no resume content, compensation, contact details, tokens or account identifiers of the owner appear in the set (pattern scan for emails, bot tokens, API keys and the owner's figures).
- robots.txt is never presented as permission (SOURCE_GOVERNANCE, THREAT_MODEL T-21, RELEASE_GATES G4-2).

## 5. Limits of this validation

- The validator checks structure and references, not whether a design is right. Designs are reviewable proposals.
- Numeric targets marked *(hypothesis)* (workload, plan limits, quality thresholds, estimates) are not validated data.
- Legal statements are engineering intent, not legal advice; counsel review is a Gate 6 criterion.
- Risk (`RK-`), threat (`T-`), gate (`G`), dependency (`X-`), question (`Q`), decision (`DEC-`) and backlog (`EB-`) ids are checked by reading only.
- Product code was not changed or executed for this documentation set, apart from running the existing backend unit tests once during the architecture assessment (599 passed). Integration tests were not run (no PostgreSQL in the assessment environment).

## 6. Change log

- 6 Dec 2026: Amit's 12 decisions applied ([OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md)). Added OWNER_DECISIONS, EDITIONS, UI_REVIEW_PREP and ENGINEERING_BACKLOG; 7 requirements, 8 test cases, 3 stories and ADR-V2-021/022; updated PRD, TDD, ADRs, roadmap, risks, release gates (G1-7, G1-8, G6-12), deployment (Stage A/B, India vs EU), observability (cost tracking), personas and design system (dark-first). Validator re-run: PASS, 0 errors, 0 warnings, 31/31 Mermaid diagrams parsed.
- 6 Dec 2026 (later): Amit's review of UI_REVIEW_PREP applied (DEC-10.3, DEC-10.4): walkthrough focus, SaaS lens, endorsed directions, answer sheet and findings register with traceability; PRD-UX-003 reworded, PRD-UX-011/012 and TC-UX-10/11 added; IA §2.1 principles and capability placement; backlog EB-038, EB-065..068. Validator: PASS.
- 6 Dec 2026 (walkthrough): Amit's written answers recorded and all 19 findings classified (UI_REVIEW_PREP §6–§7); three-layer structure (DEC-10.5, ADR-V2-023); PRD-UX-013/014, PRD-PROFILE-007, PRD-EMP-007, PRD-MATCH-012 and 5 test cases added; SCR-29 Companies and SCR-30 Review queue; "Search now" renamed Run discovery across API, journeys, bot and AT-33; backlog EB-069..072. Validator: PASS.
- 6 Dec 2026 (notifications): DEC-10.6 (personal notifications vs system operations; PRD-UX-015, TC-UX-14, IA §2.2) and DEC-10.7 (design review of D5, D6, D7, R2 in UI_REVIEW_PREP §10, pending approval). Validator: PASS.
- 6 Dec 2026 (design review): DEC-10.8 applied (salary formatter, duplicate postings, job-detail layout): PRD-JOB-012, PRD-SALARY-009, PRD-UX-016 and 5 test cases added; PRD-SALARY-006, PRD-DISC-008, PRD-TELEGRAM-007 revised; CANONICAL_DEFINITIONS §6 and §14; backlog EB-073..076 (EB-076 pending). Also restored four finding rows in UI_REVIEW_PREP §2 that the previous change had overwritten by mistake. Validator: PASS.
- 6 Dec 2026 (clarifications): DEC-10.9 applied: PRD-SALARY-010, AT-37, AT-38 and 6 test cases added; salary, duplicate and job-detail requirements revised; known limitation for v1 duplicate grouping documented. Review evidence in UI_REVIEW_PREP only appended to. Validator: PASS.
