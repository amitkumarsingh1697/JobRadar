# JobRadar — Phase 0 Plan, MVP Scope and Implementation Order

Phase 0 date: 30 Nov – 1 Dec 2026. Status: **approved by the owner on 1 Dec 2026**. Phase 1 in progress.

## 1. Repository inspection result
- **Updated 1 Dec 2026:** the owner created the repository `amitkumarsingh1697/jobradar` (GitHub, **public**, default branch `main`, created 30 Nov 2026 18:49 UTC). Inspected on a fresh clone: it holds one commit ("Initial commit") and one file, `README.md`, with the title and tagline only. There is no code, configuration, dependency manifest, CI, licence, `.gitignore` or other implementation.
- Therefore there is still no existing code, configuration, dependency or implementation to reconcile, and no conflict with this plan. The Phase 0 documents live under `/mnt/project-files/jobradar/docs/` and are proposed for `docs/` in the repository, unchanged, on a docs-only branch and pull request. Phase 1 scaffolding is not started.
- **Visibility note:** the plan assumed a private repository. Because this one is public, every commit is world-readable. That is fine for design docs and code, which never contain secrets by rule (SECURITY.md §6), but the owner's personal profile (seed claims, CTC, notice) must stay in the database or git-ignored local files, never in the repo. The owner may prefer to make it private.

## 2. Deliverable index

| Spec requirement | Document |
|---|---|
| Plan, phase plan, MVP, deferred list | PLAN.md (this file) |
| Architecture, Mermaid diagrams, dependency map, module boundaries, folder tree, pipeline/run states, scheduler, LLM routing | ARCHITECTURE.md |
| Threat model, SSRF, secrets, auth, privacy | SECURITY.md |
| Risk register + feasibility matrix | RISK_REGISTER.md |
| Decisions (ADR + decision table) | DECISIONS.md |
| Source feasibility for every proposed source | SOURCE_FEASIBILITY.md |
| Company discovery engine (new requirement) | COMPANY_DISCOVERY.md |
| Stack inventory with versions and compatibility evidence | TECH_STACK.md |
| Data model, ERD, constraints, retention, migrations | DATA_MODEL.md |
| API conventions | API_CONVENTIONS.md |
| Deployment, config/secrets, Tailscale, backups, costs | DEPLOYMENT.md |
| Test strategy, fixtures, CI | TEST_STRATEGY.md |
| Telegram creation, pairing, testing, recovery | TELEGRAM_SETUP.md |
| Telegram as a first-class interface (feature parity) | TELEGRAM_INTERFACE.md |
| UI sitemap, navigation and user-flow diagrams | UI_SITEMAP.md |
| Design system tokens | DESIGN_SYSTEM.md |
| Screen specs, UI acceptance criteria, frontend module tree | SCREEN_SPECS.md |
| Low-fidelity wireframes | wireframes/WIREFRAMES.md |

## 3. Verification summary (what was checked vs assumed)
**Verified on 2026-11-30/12-01** (registry or official page read):
- All backend and frontend package versions and their peer/Python constraints (PyPI JSON, npm registry). Docker Hub tags for python, node, postgres, redis, valkey.
- Greenhouse, Ashby, SmartRecruiters, Workable, Workday terms. Remotive, RemoteOK, Himalayas, WWR, Arbeitnow, HN Algolia. Adzuna, Jooble, Careerjet, JSearch, SerpApi pricing and terms pages.
- Telegram Bot API deep linking, file limits, rate guidance, polling vs webhook exclusivity, version 10.5.
- Google OAuth Testing 7-day expiry and Personal user type.
- Tailscale Serve is tailnet-only and needs HTTPS certs.
- OpenAI and Gemini pricing pages. Anthropic prices from Anthropic's own model table (cached 3 Nov 2026).
- Wikidata CC0 + User-Agent/429 guidance. Common Crawl "research and analysis" + heavy rate limiting.
- Colour contrast ratios were computed.

**Assumed / not verified** (each listed where it is used): Lever official doc and live access, Workable public response schema and rate limits, Adzuna India coverage, JSearch/SerpApi/Common Crawl terms pages, Telegram 4096-character and 64-byte callback limits, exact BotFather menu labels, provider availability in India, Redis licence detail, PG/Python EOL dates, Tailscale free-plan terms, VPS prices, shadcn data-table targeting TanStack v8, multi-arch image availability.

**Not done in Phase 0 (by design):** no packages installed, no code run, no live adapter test, no performance measurement, no LLM call.

## 4. Recommended MVP scope

**In the MVP (Phases 1–5 + 2B core):**
1. Database, migrations, CLI, run engine with stages, health and idempotency.
2. Sources: Greenhouse, Ashby, Lever (if verified), Himalayas, RemoteOK, Remotive, WWR, manual URL/paste intake.
3. Normalization, dedupe (deterministic + review queue), eligibility filters, evidence-based India eligibility, Fitness/Priority/Confidence with explanations, conservative verification.
4. Tracker with status history; XLSX/CSV export.
5. Base claim profile (seeded as draft), one India 2-page + one US 1-page resume template + cover letter, claim-provenance validator, DOCX generation, caching. LibreOffice check optional.
6. LLM adapter with budgets (optional: everything works deterministically without a key, except tailoring materials).
7. Auth (password + sessions + CSRF; TOTP optional), FastAPI `/api/v1`.
8. PG scheduler, Celery worker, Docker Compose, Tailscale guide, nightly encrypted backups + restore test.
9. Telegram integration with the owner's BotFather-created bot: token entered in Settings (CLI first), validated, stored encrypted, hot-reloaded; secure pairing; status, test, disconnect, reconnect, rotation; run notifications, buttons, file delivery, core commands.
10. Web UI: Dashboard, Jobs, Job detail, Tracker (table + board without drag), Runs, Schedules, Resume Studio, Companies (incl. suggested queue), Preferences, Settings.
11. Company discovery v1: signal capture, ATS detection/probe, website verification, Wikidata enrichment, India evidence ladder, relevance score, suggestion queue, decisions.

**Deferred (with rationale):**
| Deferred item | Why |
|---|---|
| Gmail ingestion + reply classification + weekly insights (Phase 6) | Needs OAuth project setup and real alert samples. Valuable, but not needed to prove the core loop. |
| HN, Workable, Adzuna adapters (Phase 2+) | Verification gates; lower yield |
| JSearch, SerpApi | Paid; need approval and a terms read |
| Jooble, Arbeitnow | Low value / unclear terms |
| Careerjet, Workday, Working Nomads, restricted sites | Not permitted / no API |
| Google Sheets export | Optional in spec; XLSX/CSV covers it |
| UK/EU resume variant | Spec says configurable variant. Build after India/US templates are validated. |
| Light mode | ADR-010 |
| Kanban drag-and-drop | Optional in spec (ADR-015) |
| SSE live updates | Polling suffices (ADR-014) |
| Common Crawl seeding, LLM company classification, GitHub signals | Terms or value not yet established |
| Prometheus/Grafana stack | `/metrics` exposed; dashboards optional |
| Sentry | Requires approval |
| Apply-assist (Phase 8) | Built after the owner approved it (2026-12-02). Disabled by default; fills forms, never submits ([PHASE8_REPORT](PHASE8_REPORT.md)). |
| Local LLM tuning | Supported by the adapter; quality evaluation later |

## 5. Implementation order (phase plan)

| Phase | Content | Exit evidence |
|---|---|---|
| **1 — Discovery foundation** | Repo scaffold, CI, DB + Alembic, repositories, CLI, source interface + registry + health, `safe_fetch`, adapters: Greenhouse, Ashby, Himalayas, RemoteOK, Remotive, WWR (+ Lever gate), normalize, dedupe, persist, `discovery_signal` capture, fixture tests, live probe report | Fixture tests green; idempotency proven; live probe table with real counts and timestamps |
| **2 — Filtering, scoring, verification** | Preferences (DB + YAML import/export), hard filters, eligibility evidence, Fitness/Priority/Confidence, verification states and rechecks, run reports, tracker + status history, XLSX/CSV, manual intake, HN/Workable/Adzuna gates | Unit/integration tests for filters, unknowns, ranking; reviewed sample of 20 jobs with explanations |
| **2B — Company discovery v1** | COMPANY_DISCOVERY §11 | Fixture tests; first live discovery run report |
| **3 — Career materials** | Claim profile, templates, tailoring (LLM), provenance validator, DOCX, optional LibreOffice check, caching/versioning, LLM budget ledger | Reviewed set of ≥10 JDs: traceable materials; failures reported as failures |
| **4 — API, Telegram, scheduling** | FastAPI + auth, API contracts/OpenAPI, Celery/Redis, PG scheduler, Telegram integration with the owner's existing bot (CLI `set-token` + pairing first; encrypted token storage, hot reload, rotate/disconnect) + setup guide verified end to end, **full Telegram feature parity per TELEGRAM_INTERFACE.md (capability registry, parity test, NL intents, async progress, file delivery)**, Compose with health checks | Owner can do the whole routine workflow from Telegram alone (TELEGRAM_INTERFACE §10), recover from restarts. Telegram checklist executed. |
| **5 — Web UI** | All screens per SCREEN_SPECS, UI pairing flow, companies UI | Playwright core flows + axe, desktop and mobile |
| **6 — Gmail** | OAuth (Personal), label/sender filters, alert parsers, reply classification, thread mapping, review workflow, weekly insights | Fixture + owner-authorized integration; read-only proven |
| **7 — Hardening** | Backups/restore test, redaction audit, metrics, rate limits, security review, dependency review, failure handling, fresh-server and Tailscale guide verification, retention/deletion | Restore works; no known critical issues; limitations listed |
| **8 — Apply assist (optional)** | Approved 2026-12-02 | [PHASE8_REPORT](PHASE8_REPORT.md) |

Each phase ends with the spec §16 report and a stop for approval.

## 6. Questions for the owner before Phase 1
See DECISIONS.md "Open decisions for the owner". The most important ones:
1. Approve the in-house PG scheduler, the pairing flow, the scoring weights, the LLM caps and the MVP source list.
2. Which LLM provider(s) will you supply keys for? You can also say none for now.
3. Answered in part 1 Dec 2026: on the owner's own machine, fully local, $0. Still open: which machine, RAM, Docker, and whether Tailscale is wanted for phone access.
4. Confirm or supply: notice period, current CTC (optional; never inferred), and whether Unity/Unreal should appear in generated resumes.
5. Do your job-alert emails arrive in personal Gmail or a Workspace account? (Phase 6)
6. Approve the new Phase 2B (company discovery) placement.
7. ~~Where should the repository live?~~ Answered 1 Dec 2026: `amitkumarsingh1697/jobradar` (currently public; keep public or switch to private?).
