# Architecture Decision Records — JobRadar v2 (SaaS evolution)

These ADRs extend the original record in [`docs/DECISIONS.md`](../../DECISIONS.md) (ADR-001 … ADR-032). Ids here are `ADR-V2-nnn`. Where a v2 ADR supersedes an older one it says so. Status values: **Accepted** (adopted for this design), **Proposed** (needs the product owner's confirmation), **Superseded**. Since 6 Dec 2026 each ADR touched by an owner decision cites it (`DEC-nn`, [OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md)) and names any part that is Deferred or Approval Required.

Summary:

| ID | Decision | Status | Reversibility |
|---|---|---|---|
| ADR-V2-001 | Keep the modular monolith; split into process roles only in SaaS mode | Accepted | High |
| ADR-V2-002 | One codebase, two deployment modes (`self_hosted`, `saas`) | Accepted | Medium |
| ADR-V2-003 | Shared global ingestion, per-user matching | Accepted | Low (foundational) |
| ADR-V2-004 | PostgreSQL-backed durable task queue; no Redis/Celery at launch | Accepted | High |
| ADR-V2-005 | PostgreSQL full-text + trigram search; pgvector optional; no search engine at launch | Accepted | High |
| ADR-V2-006 | Deterministic, explainable matching with taxonomy; embeddings as one optional component; LLM never scores | Accepted | Medium |
| ADR-V2-007 | One official Telegram bot via webhook in SaaS; owner bot via polling in self-hosted | Accepted | Medium |
| ADR-V2-008 | Tenant isolation: application-layer scoping + PostgreSQL RLS as defence in depth | Accepted | Medium |
| ADR-V2-009 | In-house identity behind an `IdentityProvider` port, after a security review; no hosted IdP at launch (DEC-02) | Accepted | Medium |
| ADR-V2-010 | Resumes in private object storage with per-user envelope encryption; local disk in self-hosted | Accepted | High |
| ADR-V2-011 | AI: deterministic first; LLM behind a provider port; SaaS uses a paid no-training provider chosen after a documented comparison (DEC-01; selection Approval Required) | Accepted (provider: Approval Required) | High |
| ADR-V2-012 | Employer-source approval model: no collection before permission review | Accepted | Low (policy) |
| ADR-V2-013 | Canonical job + source records; only deterministic auto-merge | Accepted | Medium |
| ADR-V2-014 | Dated FX snapshots, USD base, ECB reference rates + documented pegs | Accepted | High |
| ADR-V2-015 | Keep React SPA; dark-first premium design system; public landing page as static pages (DEC-08) | Accepted | High |
| ADR-V2-016 | Free alpha/beta on one `beta` plan; entitlements and metering ready; payments later (DEC-07) | Accepted (payments: Approval Required) | High |
| ADR-V2-017 | SaaS hosting: single region, managed PostgreSQL, container platform; India vs EU decided at V2-4 within ₹5,000/month (DEC-03, DEC-06) | Deferred (spend: Approval Required) | Medium |
| ADR-V2-018 | Gmail sync, apply assist and tailored materials stay in the self-hosted edition only (DEC-12, [EDITIONS](EDITIONS.md)) | Accepted | High |
| ADR-V2-019 | Rename tables to the target vocabulary once, in lockstep with code | Accepted | High |
| ADR-V2-020 | Telegram parity through a shared capability registry | Accepted | High |
| ADR-V2-021 | Make the repository private before SaaS-specific code; secrets management regardless (DEC-09) | Proposed (Approval Required) | Medium |
| ADR-V2-022 | Cost governance: ₹5,000/month ceiling, per-category tracking, paid services off by default (DEC-06) | Accepted | High |
| ADR-V2-023 | Three functional layers (Everyday, Operations, Advanced) in the capability registry, navigation and permissions (DEC-10.5) | Accepted | Medium |

---

## ADR-V2-001 — Modular monolith with process roles

- **Context.** The code is a layered monolith with enforced import contracts. Everything runs in one process (`jobradar api`): API, scheduler, worker threads, Telegram polling.
- **Problem.** SaaS needs isolation of failures (a stuck source fetch must not stall the API) and independent scaling of collection vs. API, without a rewrite.
- **Options.** (a) Microservices per domain. (b) Keep one process. (c) One codebase and image, several **process roles**: `api`, `worker`, `scheduler`, `bot-webhook` is part of `api`.
- **Decision.** (c). CLI entry points `jobradar api`, `jobradar worker --queues …`, `jobradar scheduler`. In `self_hosted`, `jobradar api` keeps starting everything in-process as today.
- **Reasons.** Reuses every service; a team of 1–4 cannot operate microservices well; modules already have clean boundaries.
- **Trade-offs.** One image carries all dependencies (Playwright excluded from the SaaS image via an extras group).
- **Consequences.** Workers must not hold state in memory between tasks; in-memory `TaskView` is replaced by the `task` table (ADR-V2-004).
- **Reversibility.** High: a module can later move to its own service behind its existing application-service interface.

## ADR-V2-002 — Two deployment modes, one codebase

- **Context.** Amit's local setup (Mac, launchd, local Ollama, his own bot, `$0`) must keep working unchanged while the product becomes a SaaS.
- **Options.** (a) Fork a SaaS repo. (b) Feature flags everywhere. (c) A single `JR_MODE` setting that selects adapters at composition time (`bootstrap.py`), with mode checks only at the edges.
- **Decision.** (c). `self_hosted` is the default. Differences are composed, not branched: identity provider (`SingleUserIdentity` vs `MultiUserIdentity`), Telegram transport (`PollingTransport` vs `WebhookTransport`), file store (`LocalFileStore` vs `ObjectStore`), LLM provider, entitlements (`UnlimitedEntitlements` vs `PlanEntitlements`).
- **Trade-offs.** Two configurations to test. CI runs the integration suite in both modes (QA_STRATEGY §4).
- **Consequences.** Every migration must be safe for an existing self-hosted database with real data (DATABASE_MIGRATIONS §2). Self-hosted users get the multi-user schema with one user row.
- **Reversibility.** Medium.

## ADR-V2-003 — Shared ingestion, per-user matching

- **Context.** The brief forbids per-user scraping. Today `job` holds per-owner columns (`priority`, `eligibility`).
- **Decision.** Collection, normalization, dedupe and lifecycle are global and run once per source on the source's schedule. Per-user work is limited to matching (`job_match`) and delivery. Manual "Run discovery" re-runs matching against the current global index and shows source freshness. **Update (6 Dec 2026, DEC-10.5):** it may also request a priority refresh of the sources of employers the user follows; requests are coalesced per source and never exceed the source's rate limit or minimum interval, so collection stays global and cost does not grow per user.
- **Reasons.** Cost scales with sources, not users; respects source rate limits; one canonical record per job.
- **Trade-offs.** A user cannot force a fresh fetch of a specific employer. Admins can trigger a source refresh (rate-limited).
- **Consequences.** `job` user columns move to `job_match` (migration 0016). Search-now SLA is about matching latency, not source freshness.
- **Reversibility.** Low; foundational.

## ADR-V2-004 — Durable task queue on PostgreSQL

- **Context.** The original record chose Celery + Redis (ADR-002/005) but Phase 4 replaced it with an in-process engine. SaaS needs durable, multi-process work with retries and dead letters.
- **Options.** (a) Celery + Redis. (b) RQ/Arq + Redis. (c) A PostgreSQL queue: a `task` table claimed with `SELECT … FOR UPDATE SKIP LOCKED`, which the scheduler already uses. (d) A PG-native library such as Procrastinate.
- **Decision.** (c), implemented as a small `TaskQueue` port with the table schema in DATA_MODEL `task`. (d) is the documented fallback if the in-house queue grows beyond ~600 lines.
- **Reasons.** No new infrastructure (cost, ops, backups); transactional enqueue with the data change (outbox pattern for free); the team already owns and tests the scheduler pattern.
- **Trade-offs.** PG becomes the throughput bottleneck. Workload model (SCALABILITY_AND_RELIABILITY §2) puts launch-year peak at < 50 tasks/s, well inside one PG instance. Re-evaluate when sustained > 300 tasks/s or queue latency p95 > 60 s.
- **Consequences.** Queues: `collect`, `process`, `match`, `notify`, `user` (resume parse, exports, deletion), `maintenance`. Each has its own worker concurrency.
- **Reversibility.** High: producers call the port, not SQL.

## ADR-V2-005 — Search: PostgreSQL first

- **Decision.** Job search uses a generated `tsvector` (title weight A, employer B, skills C, description D) with GIN index, plus `pg_trgm` on titles and employer names for typo tolerance. Feed queries read precomputed `job_match` rows (indexed by `user_id, rank_score`). `pgvector` is enabled only if the embedding component of matching ships (ADR-V2-006).
- **Rejected.** OpenSearch/Elasticsearch/Meilisearch at launch: an extra stateful service and sync pipeline for a corpus estimated at ≤ 1M job rows in year one.
- **Revisit when.** p95 search latency > 800 ms at the modelled load, or > 3M open jobs.
- **Reversibility.** High.

## ADR-V2-006 — Hybrid but deterministic matching

- **Context.** Today's scoring is deterministic and explainable, with coverage-aware weighting. The brief proposes weights and asks for semantic understanding (synonyms, transferable skills).
- **Decision.** Relevance stays a deterministic weighted model over **canonical skills and role taxonomy** (synonyms resolved by the skill dictionary, not by an LLM at match time). An optional `semantic_similarity` component (embedding cosine between profile summary and job requirements) may be added in V2-3b with a capped weight (≤ 10 %) and is shown in explanations as "similar wording", never as a requirement match. LLMs are used for resume section extraction and job requirement extraction **offline**, with schema validation, and never produce scores or free-text explanations shown to users.
- **Reasons.** Auditable, cheap, testable with golden sets; avoids per-user LLM cost; explanations are grounded by construction (PRD-MATCH-007).
- **Trade-offs.** Taxonomy maintenance effort; recall for unusual titles depends on synonyms (mitigated by the feedback loop in JOB_MATCHING_ENGINE §9).
- **Reversibility.** Medium.

## ADR-V2-007 — Telegram transport

- **Decision.** SaaS: one platform-owned bot; token in the secret manager; updates by **webhook** at `POST /api/v2/telegram/webhook/{path_secret}` verified with the `X-Telegram-Bot-Api-Secret-Token` header. Self-hosted: keep the owner-created bot, encrypted token in the DB, long polling (ADR-030 unchanged). Users never create bots in SaaS (PRD-TELEGRAM-001).
- **Reasons.** Webhooks scale horizontally and remove the long-poll thread; polling suits a Mac with no public URL.
- **Trade-offs.** Webhook needs a public HTTPS endpoint and idempotent handling of Telegram's redelivery (keyed on `update_id`).
- **Reversibility.** Medium (both transports share the same dispatcher).

## ADR-V2-008 — Tenant isolation

- **Decision.** Two layers. (1) Every user-owned repository method requires a `UserScope` value; queries without it fail type checking and an import-linter contract forbids raw access to user-owned models outside repositories. (2) PostgreSQL Row-Level Security on every user-owned table: `USING (user_id = current_setting('app.user_id')::uuid)`; the API sets `SET LOCAL app.user_id` per transaction; platform workers run as a separate DB role with `BYPASSRLS` only for global tables they own, and per-user matching workers set the scope per task.
- **Reasons.** A missed `WHERE user_id` is the most likely data-leak bug; RLS turns it into an empty result instead of a leak.
- **Trade-offs.** RLS adds planner overhead and complicates migrations (run as the owner role). Admin access is a separate, audited role.
- **Reversibility.** Medium.

## ADR-V2-009 — Identity (Accepted, DEC-02)

- **Decision (6 Dec 2026).** Option (a). Step 1 is a documented security review of the existing auth code (`application/auth.py`, session and CSRF handling in the API); high and critical findings are fixed before registration, verification and reset are built (PRD-SEC-010). Identity sits behind an `IdentityProvider` port (`authenticate`, `create_identity`, `link_identity`) with the in-house implementation, so an external provider can be added later without touching other modules. An external IdP is Deferred until a real need appears.

- **Options.** (a) Extend the in-house session auth (already has scrypt, server-side sessions, CSRF, rate limits) with registration, email verification, password reset and optional TOTP; add Google OIDC sign-in later. (b) Hosted IdP (Auth0, Clerk, Cognito, Supabase Auth). (c) Self-hosted IdP (Keycloak, Ory).
- **Recommendation.** (a) for launch: zero recurring cost, no new service, reuses tested code. Transactional email needs a provider (THIRD_PARTY_INTEGRATIONS §3). Add "Sign in with Google" in V2-6.
- **What would change it.** If enterprise SSO (SAML) or a compliance certification becomes a launch requirement, (b) becomes cheaper than building it.
- **Reversibility.** Medium: `user_identity` is provider-agnostic (provider, subject).

## ADR-V2-010 — Resume storage

- **Decision.** Original files are stored encrypted (AES-256-GCM, per-file data key wrapped by a key-encryption key per environment; per-user key id recorded). SaaS: private S3-compatible bucket, no public ACLs, access only through the API (no pre-signed URLs longer than 60 s). Self-hosted: `data/resumes/` on local disk with the existing data key. Extracted text is stored in PG (encrypted column) because matching needs it; users can delete the original file and keep the profile.
- **Reversibility.** High.

## ADR-V2-011 — AI provider strategy (Accepted; provider selection Approval Required, DEC-01)

- **Decision (6 Dec 2026).** SaaS uses a paid, production-grade provider with contractual no-training and limited-retention terms, behind explicit user consent and identifier minimization. The provider is chosen only after the comparison in THIRD_PARTY_INTEGRATIONS §2 (privacy, retention, security, accuracy, cost, structured output) and its expected monthly cost are approved by the owner (PRD-PRIV-006). Until then `JR_LLM_PROVIDER=none` in SaaS and extraction is deterministic. Ollama stays the self-hosted provider. No vendor-specific types outside the adapter.

- **Context.** Today only local Ollama is wired. Amit's own use must stay `$0`. SaaS resume extraction needs better quality and availability than a laptop GPU.
- **Decision (accepted part).** A provider port `LlmProvider` with implementations `OllamaProvider` (self-hosted default) and `HostedProvider` (OpenAI-compatible endpoint). Every LLM task has a deterministic fallback, a JSON schema, a validation step and a cache. No LLM call carries data from more than one user.
- **Proposed part (owner decision).** For SaaS: (a) a commercial API under a zero-data-retention / no-training agreement, or (b) a self-hosted open-weight model on a rented GPU. Recommendation: (a) for launch, because a GPU server costs more per month than API usage at the modelled volume (≈ 1 extraction per resume upload, ≈ 3k–8k tokens each), and add a consent screen naming the processor.
- **Reversibility.** High.

## ADR-V2-012 — Source approval model

- **Decision.** Nothing is collected automatically until an `employer_source` has `permission_status` in the collectable set and `status` approved (CANONICAL_DEFINITIONS §4). Permission is assessed per **provider** (does the provider document public job-board access and allow this use?) and per **employer** (does the employer's own site or contract say otherwise?). robots.txt is checked and obeyed for any HTML fetch but never counts as permission. Reviews are recorded in `source_permission_review` with reviewer, evidence URL, terms snapshot hash and date; they expire after 12 months.
- **Reasons.** Legal and reputational risk dominates; the brief requires it.
- **Reversibility.** Low (policy), deliberately.

## ADR-V2-013 — Canonical jobs and deduplication

- **Decision.** One `job` per real posting. Each source sighting is a `job_source_record`. Auto-merge only on deterministic keys: same `(provider, source_job_id)`, same canonical apply URL, or same employer + ATS requisition id. Fuzzy similarity (title, location, employer, description shingles) only creates `dedupe_candidate` rows for admin review, and never merges across different employers.
- **Reasons.** A wrong merge hides a real job from users (worse than a duplicate, which the UI can group).
- **Reversibility.** Medium (merges are recorded and can be split).

## ADR-V2-014 — FX normalization

- **Decision.** Daily FX snapshot table `fx_rate(base='USD', quote, rate, as_of, source)`. Source: European Central Bank euro reference rates (published on working days, free), converted to a USD base; currencies pegged by law (e.g. AED, SAR) use the documented peg with `source='peg'`; any other currency without a rate shows the original amount only, with "no conversion available". Every converted figure keeps the original amount, currency, rate, rate date and source. Self-hosted keeps today's owner-editable FX table as an override layer.
- **Reversibility.** High.

## ADR-V2-015 — Frontend

- **Update (6 Dec 2026, DEC-08).** Visual direction: premium, dark-first (dark default; light stays available), strong typography, subtle gradients and depth, motion only for feedback. This supersedes the earlier 3D-motion direction.

- **Decision.** Keep the React 19 + Vite + Tailwind + Radix SPA (it already has a component library, accessibility fixes and a design token system). Add: a public **landing site** as pre-rendered static pages (SEO, no auth), onboarding flow, role sections. Generate TypeScript API types from the committed OpenAPI document (fixes the drift noted in CURRENT_ARCHITECTURE §9).
- **Rejected.** Migrating to Next.js: SSR is only needed for the landing pages.
- **Reversibility.** High.

## ADR-V2-016 — Billing readiness

- **Update (6 Dec 2026, DEC-07).** Alpha and beta are free: all SaaS users are on a single `beta` plan with uniform fair-use limits. No payment gateway, subscriptions or paid restrictions are built now. The entitlement checks and metering stay (they also serve the cost limits of ADR-V2-022), and are kept small so they never delay the core product. Payments are Approval Required.

- **Decision.** Build `plan`, `subscription`, `usage_record` and an `Entitlements` service in V2-6; enforcement points call `entitlements.check(user, feature, amount)`. No payment provider integration until paid tiers launch (Stripe is the default candidate). Core discovery code never reads plan names, only entitlement checks. Security and privacy controls are never gated (PRD-BILL-005).
- **Reversibility.** High.

## ADR-V2-017 — SaaS hosting (Deferred to V2-4; spend Approval Required, DEC-03)

- **Decision (6 Dec 2026).** Keep the shape below; choose provider and region (India or EU) at the start of V2-4 using the comparison in DEPLOYMENT_ARCHITECTURE §6. Nothing paid is provisioned before approval, and the running total stays within the ₹5,000/month ceiling (ADR-V2-022) unless the owner approves more.

- **Recommendation.** One region close to the first users (India or EU, compared in DEPLOYMENT_ARCHITECTURE §6 and decided in V2-4 per DEC-03), a managed PostgreSQL 16 with point-in-time recovery, a container platform running the `api`, `worker` and `scheduler` roles, an S3-compatible bucket, and a secret manager. No Kubernetes at launch.
- **Cost note.** This is the first recurring cost in the project; Amit's self-hosted use remains `$0`. DEPLOYMENT_ARCHITECTURE §4 gives a sizing; prices must be checked at decision time.
- **Reversibility.** Medium.

## ADR-V2-018 — Self-hosted-only features (DEC-12)

- **Update (6 Dec 2026).** Confirmed as an edition boundary, documented in [EDITIONS](EDITIONS.md). SaaS onboarding never requests Gmail permissions or offers apply assist; personal and SaaS configuration are separate; CI keeps the self-hosted tests for these features.

- **Decision.** Gmail sync (restricted Google scope requiring verification and annual security assessment for a public app), apply assist (needs a browser on the user's machine) and claim-cited tailored materials (LLM cost, quality review) stay available in `self_hosted` and are hidden in `saas` until a later decision. The code stays shared.
- **Reversibility.** High.

## ADR-V2-019 — Table renames

- **Decision.** Rename once to the target vocabulary (`company` → `employer`, `company_board` → `employer_source`, `source` → `source_provider`, `source_observation` → `job_source_record`, `source_job_identity` → `job_source_identity`, `telegram_link` → `telegram_account`, `telegram_pairing` → `telegram_link_token`, `web_session` → `user_session`, `company_*` → `employer_*`) in migration 0014, deployed together with the ORM class renames.
- **Reasons.** Clear vocabulary for a new team; renames are metadata-only in PostgreSQL; self-hosted deploys are stop–migrate–start.
- **Trade-offs.** One large mechanical code change. Rollback renames back.
- **Reversibility.** High.

## ADR-V2-020 — Interface parity registry

- **Decision.** Keep the ADR-031 principle. A `capabilities.py` registry lists every user capability with its web route, API endpoint and Telegram command (or an explicit "web only: reason"). A test fails if a capability lacks a Telegram mapping or a documented exception. The canonical list is in [TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md) §4.
- **Reversibility.** High.

## ADR-V2-021 — Repository visibility (Proposed; Approval Required, DEC-09)

- **Context.** The repository is public. SaaS work will add anti-abuse logic, admin tooling and operational configuration.
- **Recommendation.** Make the repository private before the first SaaS-specific code lands (no later than V2-4). Implications (CI minutes, security features by plan, community use, Mac credentials) are in OWNER_DECISIONS §4.
- **Regardless of visibility.** Secrets only in the secret manager or local secret files; CI secret scanning; separate dev/staging/production configuration; no customer or personal data in the repository. Private visibility is never counted as a security control.
- **Status.** Nothing changes until the owner approves.
- **Reversibility.** Medium: history already published stays public.

## ADR-V2-022 — Cost governance (Accepted, DEC-06)

- **Decision.** Initial ceiling ₹5,000/month for development, testing and early beta, excluding one-time costs. Prefer free tiers and low-cost managed services; no extra infrastructure. Costs are tracked per category (infrastructure, database, storage, AI API, email, other) in `cost_entry` plus metered usage (`usage_record`), with alerts at 50/80/100 % (OBSERVABILITY §8). Paid integrations (AI provider, email, hosting) are off by default and enabled by configuration only after an approved cost estimate. Hitting a metered limit degrades gracefully (deterministic extraction, digest instead of email) instead of spending more.
- **Reversibility.** High (the ceiling is configuration).

## ADR-V2-023 — Three functional layers (Accepted, DEC-10.5)

- **Context.** The current UI puts job-search work, system operations (backups, Gmail sync, runs) and algorithm tuning (match weights) side by side. Amit's walkthrough answers (6 Dec 2026) asked for a product that can be used every day without understanding its technical operations, without losing any capability.
- **Decision.** Every capability in the registry of ADR-V2-020 carries a `layer`:
  - **Everyday:** the job-search experience (Home, Jobs, Applications, Companies, Profile, plus the user's own alerts, connections and account).
  - **Operations:** system management (integrations' sync controls, Gmail sync, backups, system schedules, run history, sources, system health).
  - **Advanced:** power-user configuration (match weights, scoring rules, discovery controls, advanced preferences).
  The web shell builds its primary navigation from Everyday capabilities only, and Operations and Advanced get their own areas. In SaaS, platform Operations and scoring rules are admin-only (role check in the API, not only hidden in the UI); in self-hosted the owner is the admin and reaches them under Settings → Operations and Settings → Advanced. Telegram exposes every Everyday capability and the Operations capabilities the owner uses (self-hosted), so parity is kept (PRD-TELEGRAM-006). A CI test fails if a capability has no layer or if an Operations/Advanced capability appears in primary navigation (TC-UX-11).
- **Notifications vs operations (6 Dec 2026, DEC-10.6).** Personal notification rules (digest times, channels, frequency) are Everyday capabilities stored per user; discovery-run and system-job schedules are Operations capabilities. They use separate tables, API resources and bot commands even though both are schedules, so changing one never changes the other.
- **Alternatives.** Hide operations behind feature flags (rejected: loses capability); a separate admin app (rejected for now: two front-ends for one maintainer).
- **Reversibility.** Medium (layer tags are data; navigation follows them).
