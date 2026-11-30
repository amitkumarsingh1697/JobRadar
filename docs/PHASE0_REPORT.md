# JobRadar — Phase 0 Completion Report

Date: 1 Dec 2026 (IST). Status: **Phase 0 approved by the owner on 1 Dec 2026 (00:39 IST). Phase 1 in progress.** Later owner requirements: fully local $0 (§11), Telegram as a first-class interface (TELEGRAM_INTERFACE.md, ADR-031), hosting on the owner's Mac kept awake (ADR-032).

## Repository inspection (updated 1 Dec 2026)
The repository `amitkumarsingh1697/jobradar` now exists. It is public and contains one commit with only `README.md` (title and tagline). There is no code, configuration or dependency to reconcile, so nothing in this report changes. Details: PLAN.md §1.

## 1. Executive summary and recommended architecture
JobRadar is a self-hosted modular monolith with one Python codebase and one React SPA, deployed with Docker Compose and reached privately over Tailscale Serve.

- **Processes:** api (FastAPI, which also serves the SPA), worker (Celery), scheduler (a small in-house PostgreSQL scheduler) and bot (python-telegram-bot, long polling).
- **Data:** PostgreSQL 16 is the single source of truth. Redis is used only as the Celery broker.
- **Shared logic:** the web UI, Telegram bot and CLI all go through the same application services, with the same authorization checks and audit trail.
- **Pipeline:** a 14-stage pipeline, idempotent and resumable, with explicit run and stage states.
- **Scoring and evidence:** deterministic scoring with evidence comes first. The LLM is optional, budget-capped and schema-validated, and never takes actions.
- **Company discovery:** a separate, incremental workflow that proposes companies for approval and never adds them automatically.

Diagrams: ARCHITECTURE.md §1, §3, §5, §9; COMPANY_DISCOVERY.md §2; DEPLOYMENT.md §2. All 11 Mermaid diagrams were render-checked with mermaid-cli 11.

## 2. Major technical decisions
Full table in DECISIONS.md. The ones that need your approval:
- **ADR-003:** an in-house PostgreSQL scheduler instead of a Celery-beat variant.
- **ADR-008:** Telegram pairing uses a code plus confirmation in the authenticated UI or CLI. (ADR-030, the token entered in Settings and stored encrypted, follows your instruction.)
- **ADR-011:** TypeScript 5.9 and TanStack Table v8, because of verified peer-dependency limits.
- **ADR-012:** scoring formulas and weights.
- **ADR-016:** local Ollama as the default LLM, with paid caps at $0 (your 1 Dec rule).
- **ADR-022:** the MVP source list.
- **ADR-023 / ADR-027:** company discovery as a new Phase 2B, and the CLI-first Telegram pairing.

## 3. Technology stack and verified compatibility
TECH_STACK.md. Every version was read live from PyPI, npm or Docker Hub on 30 Nov 2026. Binding constraints found:
- typescript-eslint requires TypeScript below 6.1, so TypeScript 7 cannot be used.
- python-telegram-bot 22.8 requires httpx below 0.29, so httpx is pinned to 0.28.x.
- React Router 8 requires Node 22.22 or later, so the build uses Node 24.
- FastAPI, SQLAlchemy 2.1 and uvicorn require Python 3.11 or later, so Python 3.12 is fine.

Runtime compatibility is **not yet proven**. Nothing was installed. Phase 1 creates the lockfiles and CI.

## 4. Job-source feasibility
SOURCE_FEASIBILITY.md (21 sources) and COMPANY_DISCOVERY.md §3 (12 discovery sources).

| Status | Sources |
|---|---|
| GO | Greenhouse, Ashby, Himalayas, RemoteOK, Remotive (at most about 4 calls a day, 24-hour delay), We Work Remotely, HN Algolia, manual intake |
| GO-VERIFY | Lever, Workable public endpoint |
| CONDITIONAL | Adzuna (India coverage unconfirmed), JSearch (paid), SerpApi (paid), Gmail (Personal OAuth type) |
| DEFERRED | Jooble, Arbeitnow |
| UNSUPPORTED | SmartRecruiters (keyed), Workday (terms), Careerjet (terms forbid building a job database), Working Nomads (no API), LinkedIn/Naukri/Indeed/Glassdoor scraping |

Honest coverage note: Indian employers that post only on Workday, Naukri or LinkedIn are not reachable until Gmail alerts arrive in Phase 6.

## 5. UI
- Sitemap and flows: UI_SITEMAP.md.
- Design system: DESIGN_SYSTEM.md. Dark-first tokens with computed WCAG contrast, Geist font, and component inventory.
- Screen specs and acceptance criteria for all 11 areas: SCREEN_SPECS.md.
- Low-fidelity ASCII wireframes for 11 screens: wireframes/WIREFRAMES.md. No visual mockups were made in a design tool.

## 6. Architecture, data model, API
- Architecture: ARCHITECTURE.md.
- Data model: DATA_MODEL.md, with the ERD, uniqueness guards, retention rules and migration strategy. COMPANY_DISCOVERY.md §6 adds the discovery tables.
- API conventions: API_CONVENTIONS.md. Covers the error envelope, cursor pagination, sorting and filtering, idempotency keys, CSRF and the endpoint inventory.

## 7. Telegram setup and secure linking
TELEGRAM_SETUP.md was revised on 1 Dec 2026 to match your integration requirements. JobRadar never creates bots; you create exactly one with @BotFather. The flow:
- **Connect:** paste the token in Settings → Integrations → Telegram (password re-check). JobRadar validates it with `getMe` and shows the bot identity.
- **Storage:** the token is stored AES-256-GCM-encrypted in PostgreSQL, and the key is a host secret file kept outside the database. Only the bot process decrypts it; the worker sends notifications through an outbox. The token is never returned to the UI, logs or errors.
- **Running:** the bot hot-reloads with long polling, with no restart.
- **Pairing:** a 128-bit, 10-minute, single-use code, plus confirmation of your numeric user ID and a check phrase in the signed-in UI or CLI.
- **Controls:** status, test notification, disconnect, reconnect and same-bot token rotation.
- **Also covered:** troubleshooting, required tests and the definition of done.

No step has been executed yet. Each is marked "verify in Phase 4/5".

## 8. Security, privacy, threat model
SECURITY.md covers:
- STRIDE analysis
- SSRF policy (IP pinning, re-validating every redirect)
- Prompt-injection policy
- Redaction, including the httpx bot-token URL leak
- Secrets handling and rotation
- Security headers, container hardening
- Privacy: no CTC or contact details are sent to LLMs, and the Gemini free tier is blocked for personal data because Google says it uses that data to improve its products

## 9. Testing strategy
TEST_STRATEGY.md covers the test layers, fixture provenance and FIXTURE labelling, the critical test catalogue by risk, the coverage policy (80% on core modules as a goal, not a gate), the CI pipeline and the format for phase evidence.

## 10. Deployment and infrastructure
DEPLOYMENT.md covers:
- Compose topology, health checks and graceful shutdown
- Configuration and secrets files
- Tailscale Serve set-up (Funnel turned off)
- Nightly encrypted backups with a monthly automated restore test
- Observability, the upgrade procedure and the fresh-install check
- A preview of the Gmail set-up

## 11. Costs and cost control
DEPLOYMENT.md §10. Revised 1 Dec 2026 to your rule: everything runs locally and costs **$0 a month**.
- Hosting: $0 on your own machine. No VPS.
- Sources: $0. Paid sources stay off.
- LLM: $0 with local Ollama. The paid cap defaults to $0. Claude Pro has no API access, so JobRadar cannot use it.

The caps stay in the design in case you ever enable a paid provider. Controls: deterministic processing first, caching, per-run and monthly caps with pre-call estimates, and an alert at 80%.

## 12. Risks, trade-offs, unresolved decisions
RISK_REGISTER.md has 30 risks and a component feasibility matrix. The top risks:
- **R-01:** the volume of tier-1 jobs is unknown.
- **R-02:** remote eligibility is usually ambiguous.
- **R-05:** major Indian employers are not covered before Gmail alerts.
- **R-07:** hallucination risk in generated materials.
- **R-27:** overall scope.

Open decisions are listed in DECISIONS.md and PLAN.md §6.

## 13. Documents created
All under `/mnt/project-files/jobradar/docs/`:
PHASE0_REPORT.md · PLAN.md · ARCHITECTURE.md · SECURITY.md · RISK_REGISTER.md · DECISIONS.md · SOURCE_FEASIBILITY.md · COMPANY_DISCOVERY.md · TECH_STACK.md · DATA_MODEL.md · API_CONVENTIONS.md · DEPLOYMENT.md · TEST_STRATEGY.md · TELEGRAM_SETUP.md · UI_SITEMAP.md · DESIGN_SYSTEM.md · SCREEN_SPECS.md · wireframes/WIREFRAMES.md

## 14. Recommended MVP and implementation order
PLAN.md §4–5. The order is:
1. Phase 1: discovery foundation
2. Phase 2: filters, scoring and verification
3. Phase 2B: company discovery v1
4. Phase 3: materials
5. Phase 4: API, Telegram and scheduler
6. Phase 5: web UI
7. Phase 6: Gmail (post-MVP)
8. Phase 7: hardening
9. Phase 8: optional apply-assist, only after separate approval

Deferred items are listed with their rationale in PLAN.md §4.

## What was verified and what was assumed
PLAN.md §3. Every assumption is also labelled where it is used (ASSUMED, GO-VERIFY or "verify in Phase N").
