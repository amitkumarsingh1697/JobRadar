# Incident Response and Recovery

Status: **Proposed**. Required before public beta (PRD-OPS-005, Gate 6). For self-hosted mode the owner is the whole team; §6 lists the self-hosted procedures, which exist today.

## 1. Severity levels

| Sev | Definition | Examples | Response target | Comms |
|---|---|---|---|---|
| SEV-1 | Data exposure, security breach, or full outage | Cross-tenant leak, credential compromise, DB loss | Acknowledge ≤ 15 min (on-call hours), all hands | Status page within 30 min; user notification as required by law (PRIVACY_AND_CONSENT §8) |
| SEV-2 | Major feature down or SLO burning fast | Alerts not sent, sign-in failing, webhook rejected | Acknowledge ≤ 30 min | Status page |
| SEV-3 | Partial degradation | One provider failing, queue backlog, digest delays | Next business day | Internal; status page if user-visible > 2 h |
| SEV-4 | Minor | Stale FX, cosmetic issue | Backlog | None |

On-call: during beta the on-call is the maintainer(s) with alert routing to phone (Telegram ops channel + email). Hours are stated on the status page *(hypothesis: best-effort outside IST business hours during beta)*.

## 2. Roles

Incident commander (decides, communicates), operator (investigates, changes), scribe (timeline). In a one-person team one person holds all three and writes the timeline as they go.

## 3. Process

```mermaid
flowchart LR
    D[Detect: alert, user report, admin] --> T[Triage: assign severity]
    T --> C[Contain: flags off, pause sources, revoke tokens, scale]
    C --> R[Recover: fix forward or roll back]
    R --> V[Verify: SLIs back, data checks]
    V --> P[Post-incident review ≤ 5 business days for SEV-1/2]
```

Containment toolbox: feature flags (instant alerts, email, LLM assist, sign-up), `jobradar sources pause --provider`, maintenance mode (read-only API), Telegram webhook removal (`deleteWebhook`) to stop processing, session revocation for all users, KMS key disable for storage (last resort).

**Security/privacy branch (SEV-1):** preserve evidence (logs, audit, DB snapshot) before changes; rotate exposed secrets; determine affected users and data categories from audit events; counsel decides notification duties; notify affected users with what happened, what data, what we did, what they should do.

## 4. Backup and recovery

| Mode | Mechanism | RPO | RTO | Test |
|---|---|---|---|---|
| SaaS lean stage (alpha, early beta; DEPLOYMENT_ARCHITECTURE §4 Stage A) | Nightly encrypted dump to object storage (existing `jobradar backup`), PITR if the lean database tier includes it | ≤ 24 h | ≤ 8 h | Monthly restore drill |
| SaaS public beta (Stage B) | Managed PITR (35 days) + standby; weekly encrypted logical export to a separate account | ≤ 15 min (PRD-NFR-005) | ≤ 4 h | Monthly drill: restore to a scratch instance, run `db verify-v2`, re-apply deletions (DATA_RETENTION §4), record duration (WF-BACKUP) |
| Self-hosted | Nightly encrypted dump at 02:30 IST, GFS 7/4/6 (existing `jobradar backup`) | ≤ 24 h | ≤ 1 h on the same Mac | `jobradar backup verify` restores into a throwaway database (existing) |

Object storage: versioning on, 30-day noncurrent retention; resumes can be restored independently of the DB.

Recovery scenarios:

| Scenario | Procedure |
|---|---|
| Bad migration | Stop rollout; `alembic downgrade` to previous revision (expand/contract keeps it safe) or restore PITR to just before the release job |
| Accidental bulk delete/update | PITR restore to a new instance, extract affected rows, repair in place with audit |
| Region/provider outage | Restore latest logical export in another region (manual, RTO target relaxed to 24 h until multi-region exists) |
| Lost KMS/data key | Keys have deletion protection and backups in the secret manager; self-hosted owner keeps the data key backup privately (existing instruction) |

## 5. Runbooks (summaries)

### 5.1 API errors / latency
Check deploy timeline → roll back image if correlated → check DB saturation and slow queries → scale api → enable maintenance mode if writes are failing.

### 5.2 Queue backlog, dead tasks, leaderless scheduler
Inspect `task` by queue/kind; check worker logs; scale workers; for poison tasks cancel and quarantine; confirm scheduler leader (advisory lock holder) and restart scheduler containers; reclaim leases.

### 5.3 Source failures
Classify error kind; if provider-wide, pause provider (jobs go stale, never closed); open an adapter fix; if `blocked`/legal notice, keep paused and re-open the permission review (SOURCE_GOVERNANCE §3).

### 5.4 Telegram or email delivery
Check provider status; verify webhook (`getWebhookInfo`), secret, certificate; check rate-limit responses; for email check bounce/complaint rates and sender reputation. Undelivered notifications retry automatically; expired instant alerts roll into the next digest.

### 5.5 Security alert
Follow the security branch of §3; RLS violation errors are treated as SEV-1 until disproven.

### 5.6 Database
Check connections (pool exhaustion), long transactions, autovacuum on `task` and `job_match`, storage growth; failover is provider-managed.

## 6. Self-hosted procedures (owner)

`jobradar doctor` → fix what it reports; `jobradar backup restore` for data loss; restart via launchd (`launchctl kickstart -k gui/$UID/com.jobradar.server`); Telegram token rotation per docs/TELEGRAM_SETUP.md; Gmail reconnect every 7 days while the Google app is in Testing mode (existing alert). No status page or on-call is needed.

## 7. Status page and communication

A hosted status page lists components (Web app, API, Telegram alerts, Email, Job updates) and incidents. Templates: investigating, identified, monitoring, resolved; post-incident summary for SEV-1/2.
