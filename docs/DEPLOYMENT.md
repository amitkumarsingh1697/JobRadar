# JobRadar — Deployment, Operations and Configuration

Target: the owner's own machine (fully local, $0; owner rule 1 Dec 2026) running Docker Compose, reachable privately over Tailscale. Nothing here has been executed yet. The commands are the planned interface for Phase 4/7 and will be verified then.

## 1. Host requirements (estimate, verify in Phase 7)
- 2 vCPU, 4 GB RAM (8 GB if LibreOffice rendering or a local LLM is enabled), 20 GB disk.
- Linux x86_64 or arm64 with Docker Engine + Compose v2. All images (python, postgres, redis/valkey) publish arm64 and amd64 (ASSUMED; verified at build time).
- Tailscale installed on the host and the owner's devices.

## 2. Compose topology

```mermaid
flowchart LR
  subgraph host
    subgraph net_internal["network: backend (internal: true)"]
      PG[(postgres:16)]
      RD[(redis:8)]
    end
    MIG[migrate one-shot] --> PG
    API[api] --> PG & RD
    WRK[worker] --> PG & RD
    SCH[scheduler] --> PG & RD
    BOT[bot] --> PG & RD
    WRK --> EGRESS((egress network))
    BOT --> EGRESS
    API ---|127.0.0.1:8000| LO((host loopback))
  end
  TS[tailscale serve https:443 → 127.0.0.1:8000] --- LO
```

| Service | Image | Command | Healthcheck | Restart | Depends on |
|---|---|---|---|---|---|
| postgres | postgres:16 (digest-pinned) | default | `pg_isready` | unless-stopped | — |
| redis | redis:8 (or valkey:9) | `--requirepass` from secret, `--save ""` | `redis-cli ping` | unless-stopped | — |
| migrate | jobradar | `jobradar db upgrade && jobradar seed --idempotent` | exits 0 | no | postgres healthy |
| api | jobradar | `jobradar api` | `GET /readyz` (DB + Redis) | unless-stopped | migrate completed |
| worker | jobradar | `jobradar worker --concurrency 2` | `celery inspect ping` + heartbeat row age < 60 s | unless-stopped | migrate completed |
| scheduler | jobradar | `jobradar scheduler` | heartbeat row age < 60 s | unless-stopped | migrate completed |
| bot | jobradar | `jobradar bot` | heartbeat row age < 60 s (only if a token is configured; otherwise idle-healthy) | unless-stopped | migrate completed |

Graceful shutdown: `stop_grace_period: 60s` for the worker (Celery warm shutdown finishes the current task or reaches its next checkpoint), 15 s for the others. The scheduler releases its advisory lock on SIGTERM. The bot stops polling and flushes the send queue. Uvicorn uses `--timeout-graceful-shutdown 10`.

Hardening as in SECURITY.md §10: non-root UID 10001, read-only rootfs, tmpfs `/tmp`, `cap_drop: ALL`, `no-new-privileges`, memory limits (api 512M, worker 1G, others 256M). Only `api` publishes a port, and only on `127.0.0.1`.

Volumes: `pgdata`, `artifacts` (mounted in api and worker at `/data/artifacts`, owned by UID 10001, mode 700), `backups`.

## 3. Configuration and secrets
- `deploy/.env` holds non-secret settings, e.g. `JR_PUBLIC_ORIGIN=https://jobradar.<tailnet>.ts.net`, `JR_TIMEZONE=Asia/Kolkata`, `JR_LOG_LEVEL=INFO`, `JR_RUN_TIMEOUT_MIN=30`, retention days, budget defaults.
- `deploy/secrets/` holds one file per secret. Compose mounts them as `secrets:`; the app reads `*_FILE` variables:
  `postgres_password`, `redis_password`, `jr_session_secret`, `jr_data_key` (32-byte, for AES-GCM; it encrypts the Telegram token, Gmail refresh token and TOTP secret stored in PG), `anthropic_api_key` / `openai_api_key` / `gemini_api_key` (optional), `gmail_client_secret.json` (Phase 6).
- `jobradar secrets init` generates the random ones with correct permissions (0600) and never prints them.
- `.env.example` is committed with names and comments only. `jobradar doctor` validates config, file permissions, connectivity, timezone, the Telegram token (getMe) and LLM keys (a cheap models-list call, no completion).
- Changing preferences, sources, schedules and models needs no code change and no restart: they live in the DB and are edited in the UI or CLI. Secrets change by replacing a file and recreating the affected containers.

## 4. Remote access: Tailscale (preferred)
1. Install Tailscale on the host and run `tailscale up`.
2. Enable HTTPS certificates for the tailnet (admin console). Verified: Serve "requires you to enable HTTPS certificates in your tailnet".
3. `tailscale serve --bg https / http://127.0.0.1:8000`. Verified: Serve routes traffic only from devices in your tailnet. **Funnel** is the public option and must stay off for JobRadar. The page notes "Tailscale Funnel is enabled by default" as a device capability, so the guide turns it off in the ACL policy.
4. Set `JR_PUBLIC_ORIGIN` to the `https://<device>.<tailnet>.ts.net` URL (needed for CSRF Origin checks and cookie `Secure`).
5. The app login is still required. Optionally, the app can show the `Tailscale-User-Login` header as information in Settings → Sessions, but **never uses it for authentication**.

Alternatives (documented, not default): WireGuard directly; Cloudflare Tunnel + Access (public edge, needs extra auth hardening); LAN-only. Exposing port 8000 publicly is unsupported.

## 5. Backups and restore
- **Cadence:** nightly `pg_dump -Fc` at 02:30 IST via a scheduler task (`kind=backup`) running in the worker with a postgres client, plus a tar of the `artifacts` volume.
- **Encryption:** `age` public-key encryption (the recipient key is in `.env`; the private key is kept off-host by the owner). Backups are useless without that key, which is stored separately.
- **Retention:** 7 daily, 4 weekly, 6 monthly (GFS) in the `backups` volume. Optional copy to an owner-chosen off-host target via `rclone` is documented but not configured by default (no paid service is introduced).
- **Restore test:** `jobradar backup verify --latest` restores into a throwaway `postgres:16` container, runs `alembic current` and row-count sanity checks, and records the result and date in `ops_backup_check`. Monthly automatic run. Settings shows "Last restore test: never" until one passes.
- **Restore procedure:** stop app services → `jobradar backup restore <file> --i-understand` (decrypts with the provided key, `pg_restore --clean`), restore the artifacts tar → `docker compose up -d` → `jobradar doctor`.

## 6. Observability
- Logs: JSON (structlog) to stdout. Docker `json-file` driver with `max-size=10m, max-file=5`. A redaction processor is applied to every record (SECURITY §3).
- Metrics: `/metrics` on the api's internal port, plus a worker exporter, covering run durations and status counts, per-source fetch outcomes and latency, LLM tokens and cost, queue depth, notification failures, scheduler lag, backup age. No Prometheus server is included in Compose by default (optional profile `monitoring` adds Prometheus + Grafana if the owner wants it).
- Heartbeats table checked by the UI System panel and by health checks.
- Sentry: off. Only with explicit approval, with `before_send` redaction.

## 7. Upgrades
`git pull` → `docker compose build` → `docker compose run --rm migrate` → `docker compose up -d`. Before migrating, an automatic pre-upgrade backup runs. Rollback means restoring that backup and checking out the previous tag.

## 8. Fresh-install verification (Phase 7 acceptance script)
`scripts/fresh_install_check.sh`: clean VM → clone → `jobradar secrets init` → `docker compose up -d` → wait for health → `jobradar owner create` → `jobradar doctor` → fixture run (`jobradar run --fixtures`) → assert counts → backup + restore verify → teardown. It is run in CI on a schedule and reported honestly.

## 9. Gmail setup (Phase 6 preview)
- Create a dedicated Google Cloud project. On the OAuth consent screen choose user type **Personal** when the alerts arrive in a personal Gmail account (verified: limits authorization to the creating account, no 7-day token expiry, no unverified-app screen; one-time irreversible choice). Choose **Internal** for a Workspace account.
- Enable the Gmail API. Create an OAuth client (Desktop or Web with loopback redirect). Scope `https://www.googleapis.com/auth/gmail.readonly`, plus `gmail.compose` only if application emails should be saved as drafts.
- JobRadar runs the consent flow from Settings → Integrations and stores the refresh token encrypted with `jr_data_key`.
- If Personal type is unavailable, the fallback is External + Testing, which **expires every 7 days** (verified). The UI then warns and shows a re-consent reminder. This is acceptable only temporarily.

## 9b. Availability on the owner's Mac (ADR-032)
- Keep the Mac on power with sleep disabled: System Settings → Battery/Energy → "Prevent automatic sleeping on power adapter when the display is off" (exact label to verify in Phase 4), and Docker Desktop set to start at login. A closed lid on power without an external display may still sleep; this is verified on the owner's Mac in Phase 4.
- While the Mac is fully off nothing runs. On wake, the scheduler applies the misfire policy (one catch-up run, not one per missed fire), and the bot reads queued Telegram updates (kept ≤ 24 h by Telegram).
- `jobradar doctor` reports the last sleep/wake gap so missed windows are visible.

## 10. Cost (owner rule, 1 Dec 2026: fully local, $0)

The owner requires everything to run on their own machine at no cost. The default configuration therefore spends **$0**:

| Item | Cost | Notes |
|---|---|---|
| Hosting | $0 | Owner's own machine with Docker. No VPS. |
| Tailscale (optional, phone access) | $0 | Personal plan assumed free for 1 user; not re-verified |
| Job and discovery sources | $0 | Only free public endpoints are enabled. Paid sources (JSearch, SerpApi) stay off. |
| LLM | $0 | Local Ollama (OpenAI-compatible API on the host at port 11434). Paid providers are disabled; the budget ledger's monthly cap defaults to **$0**, so any paid call is refused unless the owner raises it. |

Local LLM notes:
- From inside Docker, the host's Ollama is reached at `http://host.docker.internal:11434/v1` (Docker Desktop provides this name; on Linux the compose file adds `extra_hosts: host.docker.internal:host-gateway`). `localhost` inside a container is the container itself.
- Quality and speed depend on the owner's hardware and the model pulled. This is not measured yet; Phase 3 evaluates materials quality on ≥10 real JDs and reports failures honestly.
- Free cloud LLM tiers are off by default. One is added only if its terms are read and say prompts are not used for training (Gemini's free tier is blocked for this reason, SECURITY.md §9).
- Claude Pro (the owner's subscription) is a chat product without API access, so JobRadar cannot call it. The owner can still use it manually.

Cost controls stay in place in case a paid provider is ever enabled: deterministic parsing first, LLM only for missing fields on eligible jobs, caching by input hash, per-run and monthly caps with pre-call estimates, 80% alert and a hard stop.
