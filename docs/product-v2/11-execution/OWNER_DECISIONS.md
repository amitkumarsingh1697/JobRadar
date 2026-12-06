# Owner Decision Log

Decisions by Amit (product owner) on 6 Dec 2026, answering the open questions Q1–Q12 in [RISKS_AND_ASSUMPTIONS](RISKS_AND_ASSUMPTIONS.md) §3. These are the working product decisions for v2. Where another document disagrees with this log, this log wins until the other document is corrected.

## 1. Classification

| Class | Meaning | Effect on work |
|---|---|---|
| **Confirmed** | Can be implemented now | Build it in the phase listed |
| **Deferred** | Finalized at a later milestone | Not a blocker for unrelated work; design keeps the option open |
| **Approval Required** | Needs Amit's explicit confirmation before the step is executed | Prepare the evidence (comparison, cost, implications), then ask; never execute first |

One decision can have parts in more than one class. Each part has its own id (`DEC-nn.x`).

## 2. Summary

| Id | Topic | Confirmed | Deferred | Approval Required |
|---|---|---|---|---|
| DEC-01 | AI service for resume processing (SaaS) | Paid provider class, consent, minimization, abstraction, no training, Ollama for self-hosted | Provider choice (after comparison) | Choosing and integrating a paid provider; any paid AI spend |
| DEC-02 | Accounts and logins | Extend in-house auth behind a modular identity port | External IdP (only if needed) | — |
| DEC-03 | Hosting provider and region | Comparison criteria | Provider and region (at V2-4) | Any paid infrastructure |
| DEC-04 | First target audience | India-based tech professionals targeting India, global remote and international roles; globally extensible | Expansion beyond tech | — |
| DEC-05 | Name, domain, official bot | Name "JobRadar" (configurable); one central official bot; deep-link linking | Bot username; domain | Buying a domain; registering the bot username |
| DEC-06 | Budget ceiling | ₹5,000 per month ceiling for dev, test and early beta; per-category cost tracking; limits and monitoring | — | Any recurring spend; any spend above the ceiling |
| DEC-07 | Pricing | Free in alpha and beta; entitlement-ready architecture | Plans, prices, payment provider | Introducing payments or paid restrictions |
| DEC-08 | Visual style | Premium, dark-first, restrained motion, clarity first | Light theme refinement | — |
| DEC-09 | Repository visibility | Secrets management and environment separation regardless of visibility | Timing of the change | Changing the repository to private |
| DEC-10 | UI feedback session | Inspect the app and prepare screens and questions; expert-review approach, preliminary directions and the three-layer structure (DEC-10.3–10.5) | — (walkthrough done 6 Dec 2026) | — |
| DEC-11 | Legal consultation | Start in V2-3 with the listed scope; flag sources needing review | Counsel selection | Engaging paid counsel; any source whose terms are unclear |
| DEC-12 | Gmail sync and apply assist | Self-hosted edition only; preserve them; documented edition boundary | SaaS availability (later decision) | — |

## 3. Decisions in detail

### DEC-01 — AI service for resume processing in SaaS

| Part | Class | Decision |
|---|---|---|
| DEC-01.1 | Confirmed | SaaS uses a paid, production-grade AI service with contractual assurances on privacy, retention and no training on customer data. |
| DEC-01.2 | Confirmed | Explicit user consent before any resume data is sent to an external AI provider. Without consent, extraction is deterministic only (PRD-PRIV-001). |
| DEC-01.3 | Confirmed | Providers are evaluated on privacy, data retention, security, accuracy, cost and structured-output support ([THIRD_PARTY_INTEGRATIONS](../07-integrations/THIRD_PARTY_INTEGRATIONS.md) §2). |
| DEC-01.4 | Confirmed | Provider is interchangeable behind the `LlmProvider` port; no vendor-specific types outside the adapter (ADR-V2-011). |
| DEC-01.5 | Confirmed | Personal information sent to the provider is minimized (identifiers scrubbed, only the sections needed). |
| DEC-01.6 | Confirmed | Customer resumes and extracted personal data are never used for model training. |
| DEC-01.7 | Confirmed | Ollama remains the AI option for the self-hosted edition, at $0. |
| DEC-01.8 | Deferred | Which provider — decided after the documented comparison (V2-3). |
| DEC-01.9 | Approval Required | Finalizing or integrating a paid provider, and any paid AI usage, needs Amit's approval of the comparison, expected cost and privacy terms. |

### DEC-02 — Accounts and logins

| Part | Class | Decision |
|---|---|---|
| DEC-02.1 | Confirmed | Extend the existing in-house authentication; no external paid auth service. |
| DEC-02.2 | Confirmed | A security review of the existing auth code is the first V2-1 task, before new auth features are built. |
| DEC-02.3 | Confirmed | Production-grade authentication, authorization, password recovery, email verification, session management and account isolation as specified in [SECURITY_ARCHITECTURE](../08-security/SECURITY_ARCHITECTURE.md). |
| DEC-02.4 | Confirmed | The identity layer is modular (an `IdentityProvider` port with the in-house implementation) so an external identity provider can be added later. |
| DEC-02.5 | Deferred | An external identity provider, only if a real need appears (enterprise SSO, certification). |

### DEC-03 — Hosting provider and region

| Part | Class | Decision |
|---|---|---|
| DEC-03.1 | Deferred | Provider and region are chosen at the start of V2-4. |
| DEC-03.2 | Confirmed | India and EU options are compared on data protection and regulation, latency, infrastructure and database cost, scalability and reliability, backup and DR, data residency and expansion ([DEPLOYMENT_ARCHITECTURE](../02-architecture/DEPLOYMENT_ARCHITECTURE.md) §6). |
| DEC-03.3 | Approval Required | No paid production (or staging) infrastructure is provisioned before approval. |

### DEC-04 — First target audience

| Part | Class | Decision |
|---|---|---|
| DEC-04.1 | Confirmed | Initial audience: software engineers and technology professionals in India looking for roles in India, global remote and international markets — Java and backend, full stack, technical leads and engineering managers, senior/staff/principal engineers, AI/ML and agentic AI engineers. |
| DEC-04.2 | Confirmed | The architecture stays globally extensible: no hard-coding for Indian job seekers or employers. Countries, currencies, remote eligibility and location restrictions are supported from the beginning (PRD-GEO-*, PRD-SALARY-*). |
| DEC-04.3 | Deferred | Other technology and non-technology professions as the platform evolves. |

### DEC-05 — Product name, domain and official Telegram bot

| Part | Class | Decision |
|---|---|---|
| DEC-05.1 | Confirmed | Product name: JobRadar. Name, logo and bot identity are configuration (`JR_BRAND_*` settings), not code. |
| DEC-05.2 | Confirmed | SaaS has one centrally operated official bot. Users never create their own bots in SaaS. |
| DEC-05.3 | Confirmed | Telegram linking uses a short-lived, single-use token in a deep link (AT-22, AT-23). |
| DEC-05.4 | Deferred | Bot username and domain, after availability checks and the hosting decision. |
| DEC-05.5 | Approval Required | Buying a domain and registering the official bot. |

The self-hosted edition keeps the owner's own BotFather bot (owner rule of 1 Dec 2026); that is the only place a user creates a bot.

### DEC-06 — Monthly budget ceiling

| Part | Class | Decision |
|---|---|---|
| DEC-06.1 | Confirmed | Ceiling: **₹5,000 per month** for development, testing and early beta infrastructure, excluding one-time costs. It is a ceiling, not a target. |
| DEC-06.2 | Confirmed | Prefer free tiers and low-cost managed services; no unnecessary infrastructure or microservices. |
| DEC-06.3 | Confirmed | Track infrastructure, database, storage, AI API, email and other recurring costs separately ([OBSERVABILITY](../10-operations/OBSERVABILITY.md) §8). |
| DEC-06.4 | Confirmed | Usage limits and cost monitoring with alerts at 50 %, 80 % and 100 % of the ceiling. |
| DEC-06.5 | Approval Required | Any new paid AI or cloud expense needs a documented expected cost and approval first; exceeding the ceiling needs explicit approval. |

### DEC-07 — Pricing

| Part | Class | Decision |
|---|---|---|
| DEC-07.1 | Confirmed | JobRadar is free during alpha and beta. |
| DEC-07.2 | Confirmed | No payment gateway, subscriptions or paid-plan restrictions in the initial implementation. Only abuse- and cost-protection limits apply, equally to every user (a single `beta` plan). |
| DEC-07.3 | Confirmed | Plans, usage limits, entitlements and billing can be added later without a rewrite (`Entitlements` service and metering, ADR-V2-016). This work must not delay the core product. |
| DEC-07.4 | Deferred | Plan structure, prices and payment provider (before R4). |
| DEC-07.5 | Approval Required | Introducing payments or paid-plan restrictions. |

### DEC-08 — Visual style

| Part | Class | Decision |
|---|---|---|
| DEC-08.1 | Confirmed | A premium, polished, modern SaaS look; **dark-first** theme; strong typography and clear hierarchy; subtle gradients, depth and detail. |
| DEC-08.2 | Confirmed | Motion only where it improves feedback or understanding; no heavy 3D or motion-heavy interactions; fast interactions; responsive layouts; one design system across all screens. |
| DEC-08.3 | Confirmed | Clarity first: job discovery, match explanations, filters and application tracking must be understandable at once. |
| DEC-08.4 | Deferred | Light theme polish (the current light theme stays available but is secondary). |

This replaces the 1 Dec 2026 "3D-motion" direction.

### DEC-09 — GitHub repository visibility

| Part | Class | Decision |
|---|---|---|
| DEC-09.1 | Confirmed | Secrets management and environment separation are enforced regardless of visibility; private visibility is not treated as secret protection. |
| DEC-09.2 | Confirmed (recommendation) | Make the repository private before SaaS-specific implementation and sensitive infrastructure configuration land. Implications are documented in §4. |
| DEC-09.3 | Approval Required | Changing the visibility. Nothing is changed until Amit approves. |
| DEC-09.4 | Deferred | Timing: no later than the start of V2-4 (the first SaaS-only code). V2-0 to V2-3 work may stay public because it holds no SaaS operations detail. |

### DEC-10 — UI feedback session

| Part | Class | Decision |
|---|---|---|
| DEC-10.1 | Confirmed | Inspect the existing app and document confusing areas, screens and specific questions ([UI_REVIEW_PREP](../01-product/UI_REVIEW_PREP.md)). |
| DEC-10.2 | Deferred → done | A focused 15-minute walkthrough with Amit; it does not block other work. Completed in writing on 6 Dec 2026. |
| DEC-10.3 | Confirmed | (Amit, 6 Dec 2026, after reviewing the preparation) Treat it as an expert review: the walkthrough validates which observations affect his experience and priorities. Answers are recorded against the ten questions, and every finding is classed Confirmed, Partially Confirmed, Rejected or Requires Further Discussion. Findings are not implemented automatically. |
| DEC-10.4 | Confirmed | N2, D1, D2, S1, R1, D4, N1 and N3 are preliminary V2-4 design directions, to be validated against the walkthrough and the SaaS PRD. Navigation may consolidate to six sections if user journeys support it, without hiding existing functionality; operations (background runs, source health, backups) move to admin or advanced areas. |
| DEC-10.5 | Confirmed | (Amit, 6 Dec 2026, walkthrough answers) The product has three functional layers: **Everyday** (Home, Jobs, Applications, Companies, Profile), **Operations** (integrations, Gmail sync, backups, schedules, runs, sources, system health) and **Advanced** (match weights, scoring rules, discovery controls, advanced preferences). No core capability is dropped; access is simplified. Telegram stays first-class for the same functional operations. The resulting tasks are endorsed directions, built in phase order, not immediately (ADR-V2-023, UI_REVIEW_PREP §6–§8). |
| DEC-10.6 | Confirmed | (Amit, 6 Dec 2026) Personal notifications and system operations stay separate even though both involve schedules. Home shows new alerts and items needing attention; Settings → Notifications configures preferences, channels, frequency and delivery rules; Operations → Schedules configures discovery runs and system jobs; Telegram delivers alerts and lets the user act on them. A scheduled discovery run is a system operation; an alert about a new job is a personal notification. |
| DEC-10.7 | Deferred (design review; D5–D7 approved, R2 pending) | Amit's decisions on the four outstanding findings (salary formats, "1 similar job", job-detail tabs, generated-document filters) go through a design review against user journeys, terminology, discoverability and web/Telegram consistency. They stay pending until he approves it; then the PRD, IA and backlog are updated together (UI_REVIEW_PREP §10). |
| DEC-10.8 | Confirmed | (Amit, 6 Dec 2026, design review approved) Salary: one shared formatter for web and Telegram; pay period always shown and never inferred; original amount and currency kept; ranges vs fixed pay distinguished; undisclosed pay marked; no silent conversion; negotiable, commission-based and unspecified pay handled. Duplicates: "Also posted N more times", every source and posting link inspectable; duplicate postings and similar jobs are separate concepts. Job detail: fixed header (title, company, location, salary, match classification, Apply, Save, Track) and tabs Job details (requirements merged with match analysis, match explanation kept), Company, Application. Generated-document filters stay pending. No new paid service or spend without approval. |
| DEC-10.9 | Confirmed | (Amit, 6 Dec 2026, clarifications) (1) Currency comes only from an explicit source code or an unambiguous symbol; otherwise "Currency not disclosed"; never from location. (2) Labelled conversions are allowed: original first, conversion separate and marked approximate, rate and conversion time kept, one logic for bands, filters, web and Telegram, unknown currency never converted, source vs calculated salary distinguishable. (3) Old duplicate grouping retired; until V2-4 it is a documented known limitation, v1 groups are never treated as confirmed duplicates, and the migration is a V2-4 acceptance test. (4) Header keeps Eligibility, as a separate indicator from Match; never combined. (5) Unknown pay period: visible, "Pay period unknown", excluded from band comparisons and floor checks; not comparable is distinct from below expectation; unknown never fails eligibility. Process: never overwrite review evidence when updating decisions. |
| DEC-10.10 | Confirmed (interim) | (Amit, 6 Dec 2026) Interim Mac-app visibility fix for the v1 company-and-title grouping. Each grouped entry lists every other posting with its own id, place (remote and unknown explicit), remote type, source, posting and apply links, eligibility and tracker status. Web: list summary plus a detail-pane list; Telegram: `/jobs` summary, cards, and the new `/others <id> [page]`. No records deleted, merged or altered; `similar_ids` is kept; nothing is labelled duplicate, similar or the same opening. Approved for implementation, not deployment. EB-074 (V2-4) stays the final implementation; V2-4 migration and AT-37 are unchanged in scope. Web salary period, Telegram salary formatter and RemoteOK evidence stay in V2-4 (EB-073, EB-075). EB-076 is still pending. |

### DEC-11 — Legal consultation

| Part | Class | Decision |
|---|---|---|
| DEC-11.1 | Confirmed | Start legal consultation during V2-3, before source collection expands and before public beta. |
| DEC-11.2 | Confirmed | Scope: job-board and ATS terms; data collection and permitted use; copyright and job descriptions; privacy policy and terms of service; GDPR and Indian data protection; resume and personal-data processing; AI provider agreements; retention and deletion; consent and account deletion; Telegram data processing ([PRIVACY_AND_CONSENT](../08-security/PRIVACY_AND_CONSENT.md) §6). |
| DEC-11.3 | Confirmed | Publicly accessible job listings are not assumed free to collect, store or redistribute. Sources follow documented APIs, terms, contracts and rate limits; unclear sources are flagged `needs_legal_review` and not collected for SaaS. |
| DEC-11.4 | Approval Required | Engaging paid counsel (cost), and enabling any source flagged for legal review. |

### DEC-12 — Gmail sync and apply assist

| Part | Class | Decision |
|---|---|---|
| DEC-12.1 | Confirmed | Gmail sync and apply assist are exclusive to the self-hosted (personal) edition; not in the initial public SaaS scope. |
| DEC-12.2 | Confirmed | Existing functionality is preserved; CI keeps their tests in self-hosted mode (TC-MODE-04). |
| DEC-12.3 | Confirmed | Personal and SaaS configuration are separated; SaaS onboarding never asks for Gmail permissions or offers apply assist. |
| DEC-12.4 | Confirmed | The edition boundary is documented in [EDITIONS](../02-architecture/EDITIONS.md). |
| DEC-12.5 | Deferred | Whether SaaS ever offers them (needs Google restricted-scope verification for Gmail). |

## 4. Repository visibility: implications (for DEC-09.3)

| Topic | Public today | After making it private |
|---|---|---|
| Secrets | Never in the repo; CI secret scanning | Same rules; private visibility is not protection |
| GitHub Actions | Free unlimited minutes for public repos | Private repos use the account's included minutes (the free allowance is limited; check the current GitHub plan before switching). CI time must be watched against DEC-06 |
| Branch protection and some security features | Available on public repos for free | Some features (e.g. certain rulesets, secret scanning push protection, code scanning) may need a paid plan for private repos — check before switching |
| Self-hosted community | Anyone can run JobRadar | Not possible unless a self-hosted edition is published separately (e.g. a public mirror of the self-hosted subset) |
| Existing clones and forks | Exist | Remain public copies of history up to the switch; anything already pushed must be assumed public forever |
| Links in docs, README badges | Work for anyone | Work only for collaborators |
| Claude/GitHub app access | Works | Works (the app is installed on the repo) |
| Your Mac | `git pull` works | Needs Git credentials on the Mac (HTTPS token or SSH key) |

Recommended sequence when approved: confirm GitHub plan limits → check the history for anything sensitive (personal data was never committed, verified by scans) → switch visibility → update the Mac's Git credentials → confirm CI runs.

## 5. Change log

| Date | Change |
|---|---|
| 6 Dec 2026 | Initial log from Amit's decisions; Q1–Q12 closed in RISKS_AND_ASSUMPTIONS §3 |
| 6 Dec 2026 | DEC-10.3 and DEC-10.4 added after Amit reviewed UI_REVIEW_PREP; PRD-UX-003 reworded, PRD-UX-011 and PRD-UX-012 added |
| 6 Dec 2026 | DEC-10.6 and DEC-10.7 added (notifications vs operations; four outstanding findings pending design review); PRD-UX-015 |
| 6 Dec 2026 | DEC-10.5 added from the walkthrough answers; ADR-V2-023; PRD-UX-013/014, PRD-PROFILE-007, PRD-EMP-007, PRD-MATCH-012 added; "Search now" renamed Run discovery |
| 6 Dec 2026 | DEC-10.8 (design review D5–D7 approved); PRD-JOB-012, PRD-SALARY-009, PRD-UX-016 added; PRD-SALARY-006, PRD-DISC-008, PRD-TELEGRAM-007 revised; R2 still pending |
| 6 Dec 2026 | DEC-10.9 clarifications: PRD-SALARY-010, AT-37, AT-38 added; PRD-SALARY-006/-008/-009, PRD-JOB-012, PRD-UX-016, PRD-MATCH-012, PRD-TELEGRAM-007 revised; EB-073..075 updated |
| 6 Dec 2026 | DEC-10.10: interim other-postings visibility fix approved for implementation only; DEDUPLICATION §6 and UI_REVIEW_PREP §10.7 appended; EB-074 note added |
