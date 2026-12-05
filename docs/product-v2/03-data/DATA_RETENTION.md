# Data Retention, Export and Deletion

> Extends the existing `RetentionService` (`application/retention.py`), which already purges transient data nightly. Legal retention periods are **assumptions to be confirmed by counsel** before public beta (Gate 6).

## 1. Principles

1. Keep user data only while it serves the user; keep global job data only while it serves search quality and provenance.
2. Deletion is real: rows are deleted or irreversibly anonymised; resume files are deleted from storage and the encryption key reference is discarded.
3. Backups age out on their own schedule; deleted data disappears from backups when the last backup containing it expires (SaaS: 35 days for PITR, up to 6 months for monthly snapshots, R-BACKUP; restores never re-import deleted accounts, see §4). This is stated in the privacy policy.
4. Retention runs as the `maintenance.retention` task (daily) and logs counts only, never content.

## 2. Retention classes

| Class | Data | Kept for | Then |
|---|---|---|---|
| R-ACCOUNT | `app_user`, `candidate_*`, preferences, `saved_search`, `search_schedule`, `notification_preference`, `telegram_account`, `application*` | Account lifetime | Deleted by the deletion workflow (§4) |
| R-RESUME | `resume` files and `resume_extraction` | Until the user deletes the resume or the account | File deleted from object store within 24 h; rows deleted |
| R-MATCH | `job_match`, `job_match_score` | Job open + 180 days; history rows 180 days | Pruned, except rows referenced by an `application` or `saved` state |
| R-NOTIFY | `notification`, `notification_item` | 30 days after terminal state (existing rule) | Deleted |
| R-SESSION | `user_session`, `email_token`, `telegram_link_token` | Until expiry (+7 days for tokens) | Deleted |
| R-JOB | `job` and `job_*` children | Open, plus 1 year after `closed`/`expired`/`removed_from_source` | Description text cleared; skeleton kept 3 years for dedupe and analytics; then deleted unless referenced by an application |
| R-RAW | `raw_payload` | 30 days (existing) | Deleted |
| R-OPS | `source_run` 180 d, `source_health_event` 1 y, `task` 7/30 d, `telegram_update` 7 d, `schedule_event` 90 d (existing) | | Deleted |
| R-AUDIT | `audit_event` | 2 years | Deleted; on account deletion, `user_id`/`ip_prefix` anonymised immediately |
| R-CONSENT | `user_consent` | Account + 6 years (assumed limitation period) | Deleted; user id replaced by a salted hash at account deletion |
| R-BILLING | `subscription`, invoices at the payment provider | As required by tax law (assumed 8 years for invoices, held by the provider) | — |
| R-USAGE | `usage_record`, `usage_counter` | 25 months | Deleted |
| R-BACKUP | Database backups / PITR | SaaS: 35 days PITR + monthly snapshots 6 months (encrypted). Self-hosted: existing GFS 7/4/6 | Expire |
| R-CONTRIB | `employer_suggestion`, `job_report` | Kept (global value) | `user_id` set to NULL on account deletion |

## 3. Data export (PRD-ACCT-002)

- `POST /me/export` creates a `data_export_request` and a `user.export` task.
- The archive (ZIP, AES-encrypted at rest, downloadable once via an authenticated link valid 7 days) contains JSON files: `account.json`, `profile.json` (with provenance), `skills.json`, `experience.json`, `preferences.json`, `role_families.json`, `saved_searches.json`, `matches.json` (saved/applied only, with explanation), `applications.json` (with events), `notifications.json` (last 30 days), `consents.json`, `telegram.json` (chat id masked), plus the original resume files.
- Rate limit: 1 export per 24 h. Audit event `account.export_requested` / `account.export_downloaded`.

## 4. Account deletion (PRD-ACCT-003, AT-26)

```mermaid
sequenceDiagram
    actor U as User
    participant API
    participant DB as PostgreSQL
    participant W as Worker (user queue)
    participant OS as Object store
    participant TG as Telegram
    U->>API: DELETE /me (password re-entry)
    API->>DB: account_deletion_request(status=requested, scheduled_for=now+7d), app_user.status=deletion_requested
    API->>DB: revoke all sessions, pause notifications
    API-->>U: 202 + cancel link (email)
    Note over U,API: 7-day grace: POST /me/deletion/cancel restores the account
    W->>DB: at scheduled_for: lock request (status=processing)
    W->>TG: send final "account deleted" message, then forget chat id
    W->>OS: delete resume objects (verify 404)
    W->>DB: delete U rows (ON DELETE CASCADE from app_user)
    W->>DB: anonymise audit_event, user_consent, employer_suggestion, job_report
    W->>DB: account_deletion_request.status=completed (row keeps only hashed user id)
```

- Grace period 7 days (configurable 0–30). A user may choose "delete immediately" which skips the grace period.
- Idempotent: the task can be re-run safely; each step checks whether it already happened.
- Self-hosted: `jobradar account delete` runs the same workflow for the single user (and refuses unless `--yes`).

**Restores and deletion.** `account_deletion_request` rows (with the user id only) are kept after completion for the backup window. After any restore, the retention workflow re-applies every completed deletion before the restored database serves traffic, so a restore never brings a deleted account back.

## 5. Third parties

| Processor | Data | Deletion |
|---|---|---|
| Telegram | Messages already delivered remain in the user's Telegram chat (outside JobRadar's control); disclosed in the privacy notice | Bot stops messaging; chat id deleted |
| Email provider | Delivery logs | Provider retention (to be configured to the minimum, assumed 30 days) |
| LLM provider (SaaS) | Resume text for extraction | Must be zero-retention / no-training (ADR-V2-011); no stored copy at the provider |
| Payment provider | Billing identity | Provider's legal retention |
