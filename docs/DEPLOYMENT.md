# JobRadar — Deployment, Operations and Configuration

Target: one host (home server, mini-PC, NAS or small VPS) running Docker Compose, reachable privately over Tailscale. Nothing here has been executed yet. The commands are the planned interface for Phase 4/7 and will be verified then.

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
- Enable the Gmail API. Create an OAuth client (Desktop or Web with loopback redirect). Scope `https://www.googleapis.com/auth/gmail.readonly` only.
- JobRadar runs the consent flow from Settings → Integrations and stores the refresh token encrypted with `jr_data_key`.
- If Personal type is unavailable, the fallback is External + Testing, which **expires every 7 days** (verified). The UI then warns and shows a re-consent reminder. This is acceptable only temporarily.

## 10. Cost estimate (monthly, owner's own hardware unless noted)

| Item | Low | Typical | Notes |
|---|---|---|---|
| Hosting | $0 (existing machine) | $5–8 (small VPS) | VPS price not verified; owner choice |
| Tailscale | $0 | $0 | Personal plan assumed free for 1 user; not re-verified today |
| Job sources (GO list) | $0 | $0 | All free public endpoints |
| LLM extraction/classification | $0 (deterministic only) | ~$0.20–1 | Assumes ~200 LLM extractions/month × ~3k tokens with a $0.10–0.25/M-input model. This is an estimate to be measured. |
| LLM materials | $0 | ~$1–4 | Assumes ~20 tailored resume + cover-letter pairs/month × ~15k tokens in / 3k out on a $2/$10 per M model (Claude Sonnet 5.5 list price) ≈ $0.09 each. Estimate. |
| Hard cap | — | **$10/month default** | Enforced by the budget ledger; configurable |
| Paid sources (JSearch $25/mo, SerpApi $25/mo) | not enabled | — | Owner approval needed |
Total typical: **$0–15/month**, dominated by optional LLM use and hosting choice.

Cost controls: deterministic parsing first; LLM only on eligible jobs and only for missing fields; caching by input hash; per-run and monthly caps with pre-call estimates; materials only on request or ≤N per run (default 2); a cheapest-model-first route; month-to-date spend on the dashboard; 80% alert; hard stop at 100%.
