# Notification System

> States: CANONICAL_DEFINITIONS §8. Data: `notification`, `notification_item`, `notification_preference`, `search_schedule`. Existing: Telegram outbox with `dedupe_key` (`application/notifications.py`), 1 msg/s, alerts after each run. Requirements: PRD-NOTIF-*, PRD-SCHED-*.

## 1. Kinds and channels

| Kind | Trigger | Channels | Default |
|---|---|---|---|
| `instant_alert` | New `job_match` with band ≥ user's `min_band` (default `strong`) and eligibility ≠ ineligible | telegram, email, web | Telegram on, email off |
| `daily_digest` | `search_schedule` daily at local time | telegram, email | Telegram 08:00 local |
| `weekly_digest` | `search_schedule` weekly | telegram, email | off |
| `search_now_result` | Search-now task finished | web, telegram (if started there) | on |
| `application_reminder` | `application.follow_up_at` / `next_interview_at` reached | telegram, email, web | on |
| `source_issue` | A followed employer's sources stale > 48 h | web | on |
| `account` | Security events (new sign-in, password change, deletion scheduled) | email (always), telegram | always on (cannot be disabled; PRD-BILL-005) |

## 2. Pipeline

```mermaid
flowchart LR
    M[match.job_batch result:<br/>new strong matches] --> Q{per user:<br/>instant enabled? band ≥ min?<br/>not paused? under daily cap?}
    Q -- yes --> N[notification pending<br/>dedupe alert:user:job]
    Q -- quiet hours --> S[scheduled until quiet end]
    Q -- cap reached --> D[deferred to next digest]
    SCH[digest scheduler tick] --> G[collect unseen, undelivered matches since last digest<br/>exclude jobs already in an instant alert]
    G --> N2[notification digest:user:channel:period]
    N --> SEND[notify worker]
    N2 --> SEND
    S --> SEND
    SEND -->|ok| OK[sent + provider_message_id<br/>job_match.notified_at]
    SEND -->|retryable| R[retrying, backoff]
    SEND -->|403 blocked| X[suppressed + account delivery=blocked]
    R --> SEND
    R -->|max attempts| F[failed]
```

## 3. Deduplication (AT-21, AT-24)

- `dedupe_key` unique: `alert:{user}:{job}`; `digest:{user}:{channel}:{period_start}`; `reminder:{application}:{due_at}`.
- `notification_item(notification_id, job_id)` records each job delivered. A digest selects matches with `notified_at IS NULL` and not present in any `notification_item` for that user in the last 30 days; a job is therefore delivered once per user across instant alerts and digests (unless its content changes materially — salary added, reopened — which produces a new key `alert:{user}:{job}:v{n}` at most once per 7 days).
- Send idempotency: the worker claims a notification (`status=sending`, lease 2 min). If the provider call succeeded but the DB update failed, the lease expires and the retry would resend; to prevent this, the worker writes `sending_attempt_id` before the call and Telegram messages include no side effects other than display — a rare duplicate message is possible only on a crash between provider success and commit; this is accepted and measured (`notification_duplicate_suspected` metric via `provider_message_id` collisions per dedupe key).

## 4. Retry policy

| Error | Retry | Backoff |
|---|---|---|
| Network / 5xx | Yes, up to 6 attempts | 30 s, 2 min, 10 min, 30 min, 2 h, 6 h (jitter ±20 %) |
| Telegram 429 | Yes | `retry_after` seconds (+1 s), does not count as an attempt |
| Telegram 400 (bad markup) | No | `failed`, error logged, alert if rate > 1 % |
| Telegram 403 (blocked) / chat not found | No | `suppressed`; account `delivery` updated |
| Email hard bounce | No | `suppressed`; email channel disabled; web banner |
| Expiry | Instant alerts older than 48 h or job no longer open → `expired` | — |

## 5. Quiet hours, caps and pausing

- Quiet hours per user in their timezone (default none); notifications created in quiet hours get `scheduled_for = quiet_end`.
- Daily caps: instant alerts default 10/day (Free 5), Telegram cards per digest ≤ 30 (paginated).
- `/pause` or API-SRCH-13 sets `paused_until`; nothing but `account` notifications is sent; on resume the next digest covers the paused period (capped at 7 days).

## 6. Digests

- Scheduler tick every minute selects `search_schedule` rows with `next_run_at ≤ now` using `FOR UPDATE SKIP LOCKED`, enqueues `notify.digest` with key `digest:{user}:{channel}:{period_start}` and advances `next_run_at` (DST-safe via `zoneinfo`).
- Content: grouped by role section (approved family priority order), top N by rank, "N more in JobRadar" link, freshness line.
- Empty digest: not sent by default ("no news" is optional per user).

## 7. Email channel (SaaS)

Transactional email provider (THIRD_PARTY_INTEGRATIONS §3) with SPF/DKIM/DMARC on the sending domain, `List-Unsubscribe` header (one-click) for digests and alerts, plain-text alternative, no tracking pixels by default. Self-hosted: email channel unavailable unless SMTP is configured (optional).
