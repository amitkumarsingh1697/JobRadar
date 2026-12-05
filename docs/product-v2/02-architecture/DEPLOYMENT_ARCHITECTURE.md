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
| Runtime | A managed container platform (provider open: ADR-V2-017, question Q3). Requirements: private networking to the database, secret injection, rolling deploys, health checks, ≥ 2 zones |
| Images | One image built in CI, tagged by git SHA, signed; SBOM attached; vulnerability scan blocks critical CVEs |
| Environments | `dev` (local Docker Compose), `staging` (same topology, smaller, synthetic data only), `production` |
| Config | 12-factor env vars (`JR_*`); secrets only from the secret manager; no secrets in images or the public repo |
| Migrations | A one-off release job runs `alembic upgrade head` before new containers roll; expand/contract so old and new code run together ([DATABASE_MIGRATIONS](../03-data/DATABASE_MIGRATIONS.md)) |
| Deploy | Rolling, health-gated; automatic rollback on failed readiness; feature flags for risky features |
| Egress | Workers egress through a fixed NAT IP (so providers can allowlist and so the bot page can name it); api has no general egress except Telegram/email/LLM |
| Telegram webhook | `setWebhook` with `secret_token`; path secret; only the api role receives it ([TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md)) |
| Backups | Managed PITR (RPO ≤ 15 min) + weekly encrypted logical export to a separate account/bucket; monthly restore drill (WF-BACKUP) |

## 4. SaaS sizing and cost drivers *(hypothesis)*

| Item | Launch size | Cost driver |
|---|---|---|
| api | 2 × (1 vCPU, 1 GB) | Requests |
| worker | 2 × (1 vCPU, 2 GB) | Sources × cadence, matching volume |
| scheduler | 2 × (0.25 vCPU, 512 MB) | Fixed |
| PostgreSQL | 2 vCPU / 8 GB / 100 GB + standby + PITR | Largest fixed cost; `job_match` rows dominate storage |
| Object storage | < 50 GB at 10k users | Resumes, exports |
| Email | ~100k messages/month | Digest subscribers |
| AI | Resume extraction only: ~1 call per upload | Plan limits (PRD §25) cap it |
| Observability | Logs 30 days, metrics 13 months | Log volume (sample debug logs) |

Prices are deliberately not quoted: they depend on the provider decision (Q3) and change often. The finance check for Gate 6 is "cost per weekly active user is measured monthly and the Free tier fits the budget the owner sets" (RELEASE_GATES Gate 6).

## 5. Environment parity and CI

CI runs the backend suite twice (`JR_MODE=self_hosted` and `saas`), the migration round trip on a realistic self-hosted fixture, frontend build freshness (existing), contract tests against the generated OpenAPI, and container build + scan. Staging receives every merge to `main`; production deploys are manual promotions of a staging-verified image.
