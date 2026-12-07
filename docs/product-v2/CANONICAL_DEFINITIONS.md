# Canonical Definitions (single source of truth)

Every other document in `product-v2/` links here instead of redefining these vocabularies. If a document disagrees with this file, this file wins and the other document is a defect.

Database enums are implemented as `TEXT` + `CHECK` constraints (the existing convention in `models.py`), so adding a value is an additive migration.

---

## 1. Deployment modes

| Mode | Value of `JR_MODE` | Who | Behaviour |
|---|---|---|---|
| Self-hosted single-user | `self_hosted` (default) | Amit today; any technical user | Exactly one `app_user` row, created by `jobradar auth set-password`. Owner-created Telegram bot via long polling. Local Ollama. Gmail sync and apply assist available. No registration, billing or admin console. **Must keep working unchanged** (PRD-MODE-001). |
| Multi-user SaaS | `saas` | Public customers | Registration, official JobRadar bot via webhook, entitlements, admin console, object storage for resumes. Gmail sync and apply assist off (ADR-V2-018). |

Both modes run the same codebase, the same schema and the same migrations.

## 2. Data ownership classes

| Class | Meaning | Examples |
|---|---|---|
| **Global** | Shared by all users; written only by platform workflows or admins | `employer`, `employer_source`, `job`, `job_source_record`, `fx_rate`, `role_family` |
| **User-owned** | Has `user_id NOT NULL`; readable/writable only by that user (and by admins under audited break-glass) | `resume`, `candidate_profile`, `job_match`, `application`, `telegram_account` |
| **User-contributed global** | Created from a user action, becomes global after review; the contributor link is kept privately | `employer_suggestion` → `employer` |

## 3. Job lifecycle (`job.lifecycle_status`)

```mermaid
stateDiagram-v2
    [*] --> discovered
    discovered --> open_unverified: valid record, aggregator only
    discovered --> open_verified: listed by official employer source
    discovered --> rejected_invalid: fails validation
    open_unverified --> open_verified: seen on official source
    open_verified --> stale: no successful observation within stale window
    open_unverified --> stale: no successful observation within stale window
    stale --> open_verified: re-observed (official)
    stale --> open_unverified: re-observed (aggregator)
    stale --> removed_from_source: absent in 2 complete fetches >= 12 h apart
    open_verified --> removed_from_source: absent in 2 complete fetches >= 12 h apart
    open_unverified --> removed_from_source: absent in 2 complete fetches >= 12 h apart
    removed_from_source --> closed: closure evidence
    removed_from_source --> open_verified: reappears (reopened event)
    open_verified --> closed: explicit closure evidence
    open_verified --> expired: valid_through date passed
    open_verified --> restricted: source requires login or blocks region
    restricted --> open_verified: accessible again
    closed --> open_verified: reappears with same identity (reopened event)
    expired --> open_verified: date extended and listed (reopened event)
```

| Status | Shown to users by default | Entry rule |
|---|---|---|
| `discovered` | No | Transient, inside the processing pipeline only |
| `open_unverified` | Yes, labelled "Unverified listing" | Valid record seen only on an aggregator or user-submitted link |
| `open_verified` | Yes | Listed by the employer's official ATS/feed in a successful, complete fetch within the source's verification window |
| `stale` | Yes, with a freshness warning | Not successfully observed for `2 × refresh_interval` **because collection failed or was skipped** (not because it was absent from a successful fetch) |
| `restricted` | Yes, labelled | Source now requires sign-in or blocks the region; link may still work for a human |
| `removed_from_source` | No (visible in saved/applied lists with a label) | Absent from **two successful, complete** fetches at least 12 h apart |
| `closed` | No (same exception) | Explicit evidence: HTTP 404/410 from the single-job endpoint, closure text, ATS `closed` flag, or `removed_from_source` for ≥ 7 days |
| `expired` | No (same exception) | Employer-stated `valid_through` is in the past |
| `rejected_invalid` | Never | Failed validation (missing title/employer/URL, non-job content) |

"**Reopened**" is an event (`job_event.kind = 'reopened'`, `job.reopened_count += 1`), not a status. "**Unverified**" and "**Verified**" in the brief map to `open_unverified` and `open_verified`.

**Invariant J-1:** a failed, partial, rate-limited, blocked, or empty-but-suspicious fetch never moves any job to `removed_from_source`, `closed` or `expired`. Only successful complete fetches count as absence evidence (existing rule in `domain/verification.py`, kept).

**Invariant J-2:** "empty but suspicious" = a source that returned ≥ 5 jobs last time and 0 now, or a drop of more than 80 % between consecutive successful fetches. Such a fetch is recorded as `source_run.status = 'suspect_empty'` and treated as failed for lifecycle purposes.

## 4. Employer source status and permission

Two independent fields on `employer_source`.

**`status`** (operational state):

| Value | Meaning | Collected? |
|---|---|---|
| `proposed` | Detected or suggested; nothing verified | No |
| `under_review` | Identity, portal and permission review in progress | No |
| `approved` | Review passed; waiting for first successful collection | Yes |
| `active` | Collecting successfully | Yes |
| `degraded` | ≥ 3 consecutive failed runs or parse error rate > 20 % | Yes, with backoff |
| `paused` | Admin pause or automatic pause after 10 consecutive failures | No |
| `rejected` | Review failed (not permitted, wrong employer, not a job source) | No |
| `retired` | Employer moved ATS or source is gone; kept for provenance | No |

**`permission_status`** (may we collect automatically?):

| Value | Meaning |
|---|---|
| `unknown` | Not yet assessed. Blocks collection. |
| `documented_public_api` | The provider publishes the endpoint for public job-board use (e.g. Greenhouse Job Board API) and its terms do not forbid this use. |
| `official_feed` | The employer publishes a feed (XML/JSON) intended for syndication. |
| `licensed` | Data comes under a written licence or partner agreement. |
| `permitted_by_employer` | The employer gave written permission. |
| `manual_only` | Only user-submitted links or manual verification; no automated fetching. |
| `needs_legal_review` | Terms are unclear or restrict the intended use; flagged for counsel (DEC-11.3). Blocks collection in SaaS until resolved and approved. |
| `prohibited` | Terms, contract or law forbid automated access. Never collected. |

Collection requires `status ∈ {approved, active, degraded}` **and** `permission_status ∈ {documented_public_api, official_feed, licensed, permitted_by_employer}`. robots.txt is an additional technical constraint, never a permission (SOURCE_GOVERNANCE).

## 5. Match scoring vocabulary

| Term | Definition | Range |
|---|---|---|
| **Eligibility** | Result of hard checks for one user and one job: `eligible`, `likely_eligible`, `unknown`, `ineligible` (with reasons). Ineligible jobs are hidden by default, never deleted. | enum |
| **Relevance** | How well the job's requirements match the candidate profile, computed over **known** components only (unknown components are excluded and reported as coverage). Successor of today's *Fitness*. | 0–100 |
| **Coverage** | Share of relevance weight that had evidence on both sides. | 0–1 |
| **Preference fit** | How well the job matches the user's stated preferences (location priority, remote preference, salary floor, employer preference). Successor of the non-fitness parts of today's *Priority*. | 0–100 |
| **Rank score** | Ordering key: `0.75 × relevance_adj + 0.25 × preference_fit`, where `relevance_adj` pulls low-coverage relevance toward 50. Successor of today's *Priority*. | 0–100 |
| **Match confidence** | Confidence in the data, not in the match: `high`, `medium`, `low`, from coverage and source reliability. | enum |
| **Match band** | Display bucket of relevance: `strong` ≥ 80, `good` 65–79, `partial` 50–64, `weak` < 50. | enum |

Relevance is **never** described as a probability of being hired, interviewed or selected (PRD-MATCH-008).

## 6. Salary classification

**`disclosure_type`:** `employer_disclosed` (in the posting or the employer's structured field), `third_party_estimated` (from a named external dataset; labelled with source), `inferred` (derived by JobRadar from text such as "up to $X"; labelled), `not_disclosed`.

**`comp_component`:** `base`, `total_cash` (base + target bonus), `total_comp` (cash + equity), `equity`, `hourly`, `contract_rate`, `commission` (commission-based pay, amount or text only).

**`amount_kind`:** `range` (min and max), `fixed` (one amount), `min_only` ("from X"), `max_only` ("up to Y"), `negotiable` (stated as negotiable, no amount), `unspecified` (mentioned without an amount). Components are stored separately and never summed without a stated formula.

**`period`:** `year`, `month`, `week`, `day`, `hour`, `unknown`. `unknown` is stored when the posting does not state the period; it is never guessed and never annualized for display (PRD-SALARY-009). Annualization factors: year 1, month 12, week 52, day 260, hour 2080 (existing `_PERIOD_FACTOR`, kept).

**`salary_confidence`:** `high` (structured employer field), `medium` (parsed from employer text), `low` (inferred or third party).

## 7. Geographic eligibility

**`work_arrangement`:** `remote`, `hybrid`, `onsite`, `unknown`.

**`remote_scope`** (only when `remote`): `worldwide`, `countries` (explicit list), `region` (e.g. EMEA, APAC, EU), `timezone_band` (e.g. UTC−5 … UTC+1), `unknown`.

**Per-user `geo_eligibility`:** `eligible` (explicit evidence covers the user's country or the user is willing to relocate to an explicit location), `likely_eligible` (region or time-zone evidence covers the user), `unknown`, `ineligible` (explicit restriction excludes the user).

Rule G-1: `remote` with `remote_scope = unknown` is **never** treated as worldwide. Rule G-2: "Remote – US" or a single-country location on a remote job sets `remote_scope = countries` with that country.

## 8. Notification states (`notification.status`)

`pending` → `scheduled` (held for quiet hours or digest time) → `sending` → `sent`; failures go to `retrying` (with `next_attempt_at`) and finally `failed`; `suppressed` (opt-out, bot blocked, quota exceeded, account deleted); `expired` (no longer relevant: job closed before delivery or older than 48 h for instant alerts).

Idempotency: `notification.dedupe_key` is unique. Instant job alert key = `alert:{user_id}:{job_id}`; digest key = `digest:{user_id}:{channel}:{period_start}`.

## 9. Application stages

Two fields on `application`:

**`stage`:** `saved`, `applied`, `assessment`, `interview`, `offer`.

**`outcome`:** `active` (default), `rejected`, `withdrawn`, `no_response`, `offer_accepted`, `offer_declined`.

"Discovered" is not an application: it is a `job_match` with no `application` row. Board columns are the five stages plus a "Closed" column that shows any non-`active` outcome.

Mapping from today's 12 statuses (used by migration 0016): `new` → no row (match only); `shortlisted` → `saved`; `applied`/`assessment`/`interview`/`offer` → same stage; `rejected` → stage kept from last event, outcome `rejected`; `withdrawn` → outcome `withdrawn`; `no_response` → outcome `no_response`; `skipped` → `job_match.user_state = 'dismissed'`, no application; `closed` → outcome `no_response` with note "job closed"; `follow_up_due` → derived flag from `follow_up_at`, stage from the last event.

## 10. Role taxonomy levels

`role_category` (e.g. Engineering) → `role_family` (e.g. Backend Engineering) → `canonical_title` (e.g. Senior Backend Engineer) with `seniority_level` ∈ `intern, junior, mid, senior, staff, principal, lead, manager, senior_manager, director, executive`. Full definition in [ROLE_TAXONOMY](05-intelligence/ROLE_TAXONOMY.md).

## 11. Candidate fact provenance

Every candidate profile field carries `provenance`: `resume_extracted`, `ai_inferred`, `user_confirmed`, `user_entered`, `unknown`; plus `confidence` 0–1 for extracted and inferred values. Only `user_confirmed` and `user_entered` facts are treated as verified. Matching may use `resume_extracted` facts with confidence ≥ 0.7, but explanations label them "from your resume, not yet confirmed".

## 12. Source run status (`source_run.status`)

`queued`, `running`, `succeeded` (complete), `partial` (some pages/boards failed), `suspect_empty` (see J-2), `failed`, `rate_limited`, `blocked` (401/403/captcha/challenge page), `skipped` (budget, pause, permission), `cancelled`. Only `succeeded` counts as absence evidence.

## 13. Error classes for sources (`error_kind`)

`network_timeout`, `dns_failure`, `tls_error`, `http_4xx`, `http_404_board` (board gone), `http_429`, `http_5xx`, `blocked_challenge`, `parse_error`, `schema_changed`, `empty_suspect`, `payload_too_large`, `robots_disallowed`, `permission_revoked`.

## 14. Duplicate postings and similar jobs

Two different concepts that must never share a label (DEC-10.8, PRD-JOB-012):

| Term | Meaning | Shown as |
|---|---|---|
| **Duplicate posting** | The same job advertised more than once, possibly on different sources (merged on deterministic keys, PRD-JOB-005) | One job, "Also posted N more times", with every posting's source and link |
| **Possible duplicate** | A fuzzy match not yet confirmed (`dedupe_candidate`) | "Possible duplicate" with the reason; review queue, Needs verification |
| **Similar job** | A different opportunity with comparable role, skills or requirements | Not offered in v2; if added later, always labelled "Similar job", never grouped with duplicates |

Jobs that differ in city, seniority or requisition are separate jobs (PRD-JOB-006), never duplicates.
