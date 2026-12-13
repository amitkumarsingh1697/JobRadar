# Deployment Architecture

Status: **Proposed** for SaaS; **§2 describes what runs today** and must keep working (PRD-MODE-001). The existing operator guide is [docs/DEPLOYMENT.md](../../DEPLOYMENT.md).

## 1. Modes

| | Self-hosted (default, `JR_MODE=self_hosted`) | SaaS (`JR_MODE=saas`) |
|---|---|---|
| Users | One owner | Many |
| Processes | One `jobradar api` process (api + scheduler + worker threads + polling bot) | Separate `api`, `scheduler`, `worker` containers from the same image |
| Database | Local PostgreSQL 16 in Docker | Managed PostgreSQL 16 with PITR |
| Files | Local disk under `backend/data/`, encrypted with the local data key | Private object storage bucket + envelope encryption |
| Telegram | Owner's own BotFather bot, long polling | One official bot, webhook |
| LLM | Local Ollama | Provider per ADR-V2-011 (open) |
| Email | None | Transactional email provider |
| Cost | $0 | Hosting + email + AI (see §4) |

## 2. Self-hosted (current, preserved)

```mermaid
flowchart LR
    subgraph Mac["Owner's Mac (always on, sleep disabled)"]
        LD[launchd<br/>com.jobradar.server] --> P[jobradar api<br/>127.0.0.1:8765<br/>web + API + scheduler + worker + Telegram polling]
        P --> PG[(Docker: PostgreSQL 16<br/>127.0.0.1:5544)]
        P --> OL[Ollama<br/>localhost:11434]
        P --> FS[backend/data<br/>secrets, backups, logs, profile]
    end
    P -->|HTTPS| SRC[Job sources]
    P -->|HTTPS long poll| TG[Telegram Bot API]
    P -->|HTTPS| GM[Gmail API read-only]
    Phone[Owner's phone] --> TG
    Browser[Owner's browser] --> P
```

Upgrade procedure for v2 releases (unchanged shape, one extra verification step):

1. `jobradar backup create` and `jobradar backup verify` (existing).
2. `git pull` on `main` (built SPA is committed, so no Node is needed on the Mac).
3. `uv sync` then `uv run jobradar db upgrade`.
4. `uv run jobradar db verify-v2` (new): row counts and spot values before/after (TC-MIG-*).
5. Restart via launchd; `jobradar doctor` must be all OK; `/healthz` 200.
6. Rollback: `db downgrade` to the previous revision (each v2 revision is reversible until 0022) or restore the backup.

Nothing in v2 requires the owner to register a domain, open ports, buy services or change the Telegram bot. Network exposure stays loopback-only.

## 3. SaaS

```mermaid
flowchart TB
    DNS[DNS + TLS certs] --> LB[Managed HTTPS load balancer / CDN<br/>landing site static, /app SPA, /api, /api/v2/telegram/webhook]
    LB --> API1[api container]
    LB --> API2[api container]
    subgraph Private network
        API1 & API2 --> PG[(Managed PostgreSQL 16<br/>primary + standby, PITR)]
        SCH[scheduler x2<br/>advisory-lock leader] --> PG
        W1[worker] & W2[worker] --> PG
        W1 & W2 --> OBJ[(Object storage<br/>private, versioned)]
        API1 & API2 --> OBJ
    end
    SM[Secret manager] -.-> API1 & API2 & SCH & W1 & W2
    W1 & W2 -->|egress| EXT[Sources, Telegram, email, LLM, ECB]
    OBS[Logs, metrics, traces, error tracking] -.-> API1 & W1
```

| Concern | Choice |
|---|---|
| Runtime | A managed container platform (provider chosen in V2-4: ADR-V2-017, DEC-03). Requirements: private networking to the database, secret injection, rolling deploys, health checks, ≥ 2 zones |
| Images | One image built in CI, tagged by git SHA, signed; SBOM attached; vulnerability scan blocks critical CVEs |
| Environments | `dev` (local Docker Compose), `staging` (same topology, smaller, synthetic data only), `production` |
| Config | 12-factor env vars (`JR_*`); secrets only from the secret manager; no secrets in images or the public repo |
| Migrations | A one-off release job runs `alembic upgrade head` before new containers roll; expand/contract so old and new code run together ([DATABASE_MIGRATIONS](../03-data/DATABASE_MIGRATIONS.md)) |
| Deploy | Rolling, health-gated; automatic rollback on failed readiness; feature flags for risky features |
| Egress | Workers egress through a fixed NAT IP (so providers can allowlist and so the bot page can name it); api has no general egress except Telegram/email/LLM |
| Telegram webhook | `setWebhook` with `secret_token`; path secret; only the api role receives it ([TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md)) |
| Backups | Managed PITR (RPO ≤ 15 min) + weekly encrypted logical export to a separate account/bucket; monthly restore drill (WF-BACKUP) |

## 4. SaaS sizing and cost drivers *(hypothesis)*

Budget rule (DEC-06, ADR-V2-022): development, testing and early beta run within **₹5,000 per month** in total (infrastructure, database, storage, AI, email, other), excluding one-time costs. Nothing paid is provisioned before the owner approves its expected cost. Sizing therefore has two stages.

**Stage A — lean (staging, R1 alpha, early R2 beta; must fit the ceiling):**

| Item | Size | Notes |
|---|---|---|
| App | 1 small container running all three roles in one process (the self-hosted layout), ~1 vCPU / 1–2 GB | Same image; `JR_MODE=saas`; split roles only when the triggers in SCALABILITY_AND_RELIABILITY §5 fire |
| PostgreSQL | Smallest managed instance or a free tier with daily backups; no standby | PITR if included at that tier; otherwise nightly encrypted dumps (existing `jobradar backup`) to object storage |
| Object storage | Free tier or a few GB | Resumes, exports, backups |
| Email | Free tier of a transactional provider, or Telegram/web only until approved | Verification emails can use invite links in alpha |
| AI | Off (`JR_LLM_PROVIDER=none`) until DEC-01 approval; then capped monthly | Deterministic extraction always available |
| Observability | Platform logs + free-tier error tracking | Cost report from `cost_entry` |

**Stage B — scaled (public beta at the modelled load; each step needs approval):**

| Item | Launch size | Cost driver |
|---|---|---|
| api | 2 × (1 vCPU, 1 GB) | Requests |
| worker | 2 × (1 vCPU, 2 GB) | Sources × cadence, matching volume |
| scheduler | 2 × (0.25 vCPU, 512 MB) | Fixed |
| PostgreSQL | 2 vCPU / 8 GB / 100 GB + standby + PITR | Largest fixed cost; `job_match` rows dominate storage |
| Object storage | < 50 GB at 10k users | Resumes, exports |
| Email | ~100k messages/month | Digest subscribers |
| AI | Resume extraction only: ~1 call per upload | Fair-use limits (PRD §25) cap it |
| Observability | Logs 30 days, metrics 13 months | Log volume (sample debug logs) |

Stage B will likely exceed ₹5,000/month; moving to it is an explicit owner decision with a cost estimate. Prices are deliberately not quoted here: they depend on the hosting decision (DEC-03, V2-4) and change often. Gate 6 checks that cost per weekly active user is measured monthly and stays within the approved budget.

## 5. Environment parity and CI

CI runs the backend suite twice (`JR_MODE=self_hosted` and `saas`), the migration round trip on a realistic self-hosted fixture, frontend build freshness (existing), contract tests against the generated OpenAPI, and container build + scan. Staging receives every merge to `main`; production deploys are manual promotions of a staging-verified image.

## 6. Hosting comparison: India vs EU (DEC-03, decided at V2-4)

Provider and region stay open until V2-4. The comparison is written then, using current prices, and the choice is approved by the owner before anything is provisioned.

The Stage A comparison with current prices is in [HOSTING_AND_EMAIL_COMPARISON.md](HOSTING_AND_EMAIL_COMPARISON.md) (13 Dec 2026; recommendation: AWS Lightsail in Mumbai, with Amazon SES for email, awaiting Amit's pick).

| Criterion | Questions to answer | Evidence |
|---|---|---|
| Data protection and regulation | Which law applies to stored resumes (DPDP Act, GDPR)? Transfer mechanisms needed for users outside the region? Counsel view (DEC-11) | Counsel notes; provider DPA |
| Latency and user experience | p95 page and API latency from Bengaluru, Delhi NCR, Europe and US test points | Synthetic probe results against a trial deployment |
| Infrastructure and database cost | Monthly cost of Stage A and Stage B in each region in ₹ | Provider calculators on the decision date |
| Scalability and reliability | Managed PostgreSQL tiers, zones per region, upgrade path to Stage B without migration | Provider documentation |
| Backup and disaster recovery | PITR availability at the lean tier, cross-region backup copy cost, restore time | Restore drill on a trial instance |
| Data residency and expansion | Can a second region be added later? Can EU users' data stay in the EU if needed? | Architecture note (single region now; residency later) |

Default lean starting point *(hypothesis)*: India region, because the initial audience is in India (DEC-04) and latency matters most for them; EU remains the alternative if counsel advice or cost favours it.
