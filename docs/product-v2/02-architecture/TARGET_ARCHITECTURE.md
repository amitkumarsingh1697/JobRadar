# Target Architecture

Status: **Proposed** (5 Dec 2026). Companion to the [TDD](TDD.md) §4–§6. Decisions are recorded in [ARCHITECTURE_DECISION_RECORDS](ARCHITECTURE_DECISION_RECORDS.md).

## 1. Shape in one paragraph

JobRadar v2 stays a **modular monolith**: one Python codebase, one container image, one PostgreSQL schema. The image runs in three process roles (`api`, `scheduler`, `worker`). In **self-hosted mode** all three run inside the single `jobradar api` process that Amit runs on his Mac today, with the owner-created Telegram bot on long polling and Ollama on the host. In **SaaS mode** the roles run as separate containers behind an HTTPS load balancer, with managed PostgreSQL, object storage, one official Telegram bot on a webhook and a transactional email provider. Jobs are collected and normalized **once, globally**; every user-specific fact (matches, saves, applications, alerts) carries a `user_id` and is protected by repository scoping plus PostgreSQL row-level security.

## 2. Context

```mermaid
flowchart LR
    U[Job seeker] -->|browser| JR[JobRadar]
    U -->|Telegram| TG[Telegram Bot API] --> JR
    A[Operator / admin] -->|admin console, CLI| JR
    JR -->|permitted APIs and feeds| S[Job sources: ATS boards, feeds]
    JR -->|send| TG
    JR -->|send| M[Email provider - SaaS]
    JR -->|extract| L[LLM: Ollama self-hosted, provider TBD for SaaS]
    JR -->|daily rates| FX[ECB reference rates]
```

## 3. Layering (unchanged rule, extended contents)

| Layer | Package | Rule | New in v2 |
|---|---|---|---|
| Interfaces | `jobradar.api.v2`, `jobradar.telegram`, `jobradar.cli` | Thin: parse, authorize, call application services, render | `/api/v2`, webhook transport, admin routes |
| Application | `jobradar.application.*` | Use cases, transactions, task enqueue | identity, accounts, resume, profile, roles, matching, feed, entitlements, admin |
| Domain | `jobradar.domain.*` | Pure functions and value objects; no I/O | salary parsing, geo ladder, taxonomy match, lifecycle, dedupe keys, explanation |
| Infrastructure | `jobradar.infrastructure.*` | DB, adapters, network, files, LLM, mail, Telegram client | `UserScope` repositories, RLS session setup, object store, mail client, task queue |

Import contracts (import-linter, already in CI) gain the three rules listed in TDD §5.

## 4. Key flows

| Flow | Path | Where described |
|---|---|---|
| Collect → process → match → notify | scheduler → `collect` task → raw payloads → `process` task → canonical job + lifecycle → `match` task → `job_match` rows → `notify` task → outbox → Telegram/email | [BACKGROUND_WORKFLOWS](BACKGROUND_WORKFLOWS.md) WF-COLLECT, WF-PROCESS, WF-MATCH, WF-NOTIFY |
| Resume → profile → roles → matches | upload → scan → extract → user confirms → role suggestions → approval → rescore | [RESUME_INTELLIGENCE](../05-intelligence/RESUME_INTELLIGENCE.md), WF-USER |
| Run discovery | user action → rescore against open jobs; SaaS adds a coalesced priority refresh of followed employers' sources within rate limits (self-hosted collects now) | PRD-SCHED-004, AT-33 |
| Telegram command | webhook (SaaS) or polling (self-hosted) → shared dispatcher → same application services as the web | [TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md) |

## 5. Data ownership

Ownership classes from [CANONICAL_DEFINITIONS](../CANONICAL_DEFINITIONS.md) §2: **Global** (shared: employers, sources, jobs, taxonomy, FX), **User-owned** (profile, resumes, preferences, matches, applications, notifications) and **User-contributed global** (suggestions, job reports). Platform tables (tasks, runs, audit, LLM calls) are operational and not user-readable. Only user-owned tables carry `user_id NOT NULL` and RLS. The full table list is in [DATA_MODEL](../03-data/DATA_MODEL.md).

## 6. Mode composition

`bootstrap.py` builds the container of ports from `JR_MODE`:

| Port | `self_hosted` | `saas` |
|---|---|---|
| Identity | single owner account (existing password login, upgraded to `app_user` id 1) | registration, verification, reset, sessions |
| Telegram transport | `PollingTransport` with the owner's own bot token | `WebhookTransport` with the official bot |
| File store | local disk under `data/` (encrypted with the existing data key) | object storage (private bucket, server-side encryption + app-level envelope encryption) |
| LLM | Ollama at `JR_LLM_BASE_URL` | provider chosen in ADR-V2-011 (open) or disabled |
| Mail | none (Telegram + web only) | transactional provider |
| Gmail, apply assist, materials | enabled | not offered at launch (ADR-V2-018) |
| Entitlements | `self_hosted` plan (unlimited) | Free / Pro / Premium |
| Processes | one process, threads for scheduler and worker | separate containers |

## 7. Evolution steps (each ships a working system)

1. **V2-1** identity + `user_id` + RLS + table renames on the self-hosted instance (Amit's data upgraded in place).
2. **V2-2** global/user split of `job`, source governance, PG task queue, job lifecycle.
3. **V2-3** resume extraction, taxonomy, role families, per-user matching.
4. **V2-4** feed, sections, grouping, FTS search, new SPA screens.
5. **V2-5** official bot (webhook), notifications with email, admin console.
6. **V2-6** plans, landing site, hardening, monitoring, DR, legal.

Details: [IMPLEMENTATION_ROADMAP](../11-execution/IMPLEMENTATION_ROADMAP.md).

## 8. What we explicitly do not build

Microservices, Kubernetes, Kafka, Redis, Elasticsearch/OpenSearch, a separate auth server, native mobile apps, automatic submission. Each has a revisit trigger in [SCALABILITY_AND_RELIABILITY](SCALABILITY_AND_RELIABILITY.md) §5.
