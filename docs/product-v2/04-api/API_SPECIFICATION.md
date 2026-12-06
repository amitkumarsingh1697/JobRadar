# API Specification — `/api/v2` (proposed)

> **Every endpoint in this document is proposed.** Implemented v1 endpoints are listed in [CURRENT_ARCHITECTURE §5](../02-architecture/CURRENT_ARCHITECTURE.md#5-api-inventory-implemented-apiv1-cookie-session--csrf). Conventions: [API_CONVENTIONS](API_CONVENTIONS.md). Errors: [API_ERROR_CATALOG](API_ERROR_CATALOG.md). Vocabularies: [CANONICAL_DEFINITIONS](../CANONICAL_DEFINITIONS.md).
>
> Columns: **Access** `pub` public · `usr` signed-in user · `ver` verified user · `adm` admin · `sup` support or admin. **Idem** `req` Idempotency-Key required · `opt` optional · `nat` naturally idempotent (PUT/DELETE) · `—` read. **RL** rate-limit class. **Audit** `A` writes an audit event. **Mode** `both`, `saas`, `self`.

## 1. Endpoint index

### 1.1 Authentication and identity

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-AUTH-01 | GET | /auth/csrf | Issue CSRF cookie | pub | — | READ | | both | |
| API-AUTH-02 | POST | /auth/register | Create account (email, password, consents) and send verification email | pub | opt | SIGNUP | A | saas | 422, 429 |
| API-AUTH-03 | POST | /auth/verify-email | Verify email with token | pub | nat | SIGNUP | A | saas | 410 token_expired/used |
| API-AUTH-04 | POST | /auth/verify-email/resend | Resend verification | usr | opt | SIGNUP | | saas | 429 |
| API-AUTH-05 | POST | /auth/session | Sign in | pub | — | AUTH | A | both | 401 invalid_credentials, 429 |
| API-AUTH-06 | DELETE | /auth/session | Sign out (revoke current session) | usr | nat | WRITE | A | both | |
| API-AUTH-07 | POST | /auth/session/refresh | Rotate session id, extend idle timeout | usr | opt | WRITE | | both | 401 |
| API-AUTH-08 | POST | /auth/password/forgot | Send reset link (always 202) | pub | opt | AUTH | A | saas | 429 |
| API-AUTH-09 | POST | /auth/password/reset | Set new password with token; revokes all sessions | pub | nat | AUTH | A | saas | 410, 422 |
| API-AUTH-10 | POST | /auth/password/change | Change password (current password required) | usr | opt | AUTH | A | both | 401, 422 |
| API-AUTH-11 | GET | /me | Current user, mode, plan, feature flags | usr | — | READ | | both | |
| API-AUTH-12 | PATCH | /me | Update display name, timezone, country, locale | usr | nat | WRITE | A | both | 422 |
| API-AUTH-13 | GET | /me/sessions | List active sessions | usr | — | READ | | both | |
| API-AUTH-14 | DELETE | /me/sessions/{session_id} | Revoke a session | usr | nat | WRITE | A | both | 404 |
| API-AUTH-15 | GET | /me/consents | Current consent state | usr | — | READ | | both | |
| API-AUTH-16 | POST | /me/consents | Grant or withdraw a consent kind | usr | opt | WRITE | A | both | 422 |
| API-AUTH-17 | POST | /me/export | Request data export | usr | req | EXPORT | A | both | 429 |
| API-AUTH-18 | GET | /me/export/{request_id} | Export status | usr | — | READ | | both | 404 |
| API-AUTH-19 | GET | /me/export/{request_id}/download | Download archive (once, 7 days) | usr | — | READ | A | both | 404, 410 |
| API-AUTH-20 | DELETE | /me | Request account deletion (password re-entry) | usr | req | WRITE | A | both | 403 reauth_required |
| API-AUTH-21 | POST | /me/deletion/cancel | Cancel during grace period | usr | nat | WRITE | A | both | 409 |
| API-AUTH-22 | GET | /me/usage | Usage counters and limits for the period | usr | — | READ | | both | |
| API-AUTH-23 | GET | /plans | Public plan list with limits | pub | — | READ | | saas | |
| API-AUTH-24 | GET | /tasks/{task_id} | Status of an async task owned by the user | usr | — | READ | | both | 404 |
| API-AUTH-25 | GET | /brand | Product brand from `JR_BRAND_*` (name, URL, support address, bot username, whether a logo exists); PRD-MODE-006 | pub | — | READ | | both | |
| API-AUTH-26 | GET | /brand/logo | Custom logo (PNG, JPEG or WebP) | pub | — | READ | | both | 404 |

### 1.2 Resume and candidate intelligence

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-RES-01 | POST | /resumes | Upload resume (multipart, ≤ 5 MiB); starts scan + extraction task | usr | req | UPLOAD | A | both | 413, 415, 422 resume_rejected, 429 |
| API-RES-02 | GET | /resumes | List resumes with status | usr | — | READ | | both | |
| API-RES-03 | GET | /resumes/{resume_id} | Resume metadata and status | usr | — | READ | | both | 404 |
| API-RES-04 | DELETE | /resumes/{resume_id} | Delete resume file and extraction (profile facts keep provenance "deleted source") | usr | nat | WRITE | A | both | 404 |
| API-RES-05 | POST | /resumes/{resume_id}/primary | Make primary | usr | nat | WRITE | A | both | 404 |
| API-RES-06 | POST | /resumes/{resume_id}/extract | Re-run extraction (new extractor version or user request) | usr | req | HEAVY | | both | 409 task_already_active |
| API-RES-07 | GET | /resumes/{resume_id}/extraction | Extraction result with per-field confidence and warnings | usr | — | READ | | both | 404 |
| API-RES-08 | GET | /resumes/{resume_id}/file | Download own original file | usr | — | READ | A | both | 404 |
| API-PRO-01 | GET | /profile | Candidate profile with provenance per field | usr | — | READ | | both | |
| API-PRO-02 | PATCH | /profile | Edit headline, summary, experience totals, leadership (`If-Match: <version>`) | usr | nat | WRITE | A | both | 409 stale_revision, 422 |
| API-PRO-03 | POST | /profile/confirm | Mark the reviewed profile confirmed (provenance → user_confirmed for accepted fields) | usr | opt | WRITE | A | both | 422 (required fields missing) |
| API-PRO-04 | GET | /profile/skills | Skills with tier, years, provenance | usr | — | READ | | both | |
| API-PRO-05 | POST | /profile/skills | Add a skill | usr | opt | WRITE | | both | 409 duplicate |
| API-PRO-06 | PATCH | /profile/skills/{skill_row_id} | Edit tier/years | usr | nat | WRITE | | both | 404 |
| API-PRO-07 | DELETE | /profile/skills/{skill_row_id} | Remove (sticky: re-extraction won't re-add) | usr | nat | WRITE | | both | 404 |
| API-PRO-08 | POST | /profile/skills/confirm | Bulk confirm or reject extracted skills | usr | opt | WRITE | A | both | 422 |
| API-PRO-09 | POST | /profile/{section} | Add experience / education / certification / project entry | usr | opt | WRITE | | both | 422 |
| API-PRO-10 | PATCH | /profile/{section}/{entry_id} | Edit entry | usr | nat | WRITE | | both | 404, 422 |
| API-PRO-11 | DELETE | /profile/{section}/{entry_id} | Delete entry | usr | nat | WRITE | | both | 404 |
| API-ROLE-01 | GET | /role-families | Browse taxonomy (categories, families, titles) | usr | — | READ | | both | |
| API-ROLE-02 | GET | /profile/roles | User's suggested/approved/rejected role families with reasons | usr | — | READ | | both | |
| API-ROLE-03 | POST | /profile/roles/suggest | Re-run role inference from the current profile | usr | opt | WRITE | | both | 409 |
| API-ROLE-04 | POST | /profile/roles | Add a role family manually | usr | opt | WRITE | A | both | 409 duplicate |
| API-ROLE-05 | PATCH | /profile/roles/{candidate_role_id} | Approve/reject, seniority range, priority, custom/excluded titles | usr | nat | WRITE | A | both | 404, 422 |
| API-ROLE-06 | GET | /profile/search-strategy | Generated search strategy per approved family (titles, synonyms, skills, exclusions) | usr | — | READ | | both | |

### 1.3 Preferences

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-PREF-01 | GET | /preferences | All preferences (locations, search, notifications, employers, advanced) | usr | — | READ | | both | |
| API-PREF-02 | PUT | /preferences/locations | Replace country/city list with priority, arrangement, relocation, sponsorship | usr | nat | WRITE | A | both | 422 |
| API-PREF-03 | PATCH | /preferences/search | Remote mode, excluded locations, salary floor, employment types, freshness, min relevance | usr | nat | WRITE | A | both | 422 |
| API-PREF-04 | GET | /preferences/notifications | Per channel/kind settings, quiet hours | usr | — | READ | | both | |
| API-PREF-05 | PATCH | /preferences/notifications | Update settings | usr | nat | WRITE | A | both | 422 |
| API-PREF-06 | GET | /preferences/employers | Followed and excluded employers | usr | — | READ | | both | |
| API-PREF-07 | PUT | /preferences/employers/{employer_id} | Follow or exclude an employer | usr | nat | WRITE | | both | 404 |
| API-PREF-08 | DELETE | /preferences/employers/{employer_id} | Clear preference | usr | nat | WRITE | | both | |
| API-PREF-09 | PATCH | /preferences/advanced | Scoring weight overrides within bounds (`If-Match` revision) | usr | nat | WRITE | A | both | 409, 422 |
| API-PREF-10 | GET | /countries | Supported countries, regions, default priorities | usr | — | READ | | both | |

### 1.4 Employer discovery

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-EMP-01 | GET | /employers | List/search employers (q, category, country, has_open_jobs) | usr | — | READ | | both | |
| API-EMP-02 | GET | /employers/{employer_id} | Employer profile, countries, open job counts, freshness | usr | — | READ | | both | 404 |
| API-EMP-03 | GET | /employers/{employer_id}/sources | Public source status: provider, last successful collection, health (no internal errors) | usr | — | READ | | both | 404 |
| API-EMP-04 | GET | /employers/{employer_id}/jobs | Open jobs at this employer with the user's match overlay | usr | — | READ | | both | 404 |
| API-EMP-05 | POST | /employer-suggestions | Suggest an employer or careers URL | ver | opt | WRITE | A | both | 422, 429 |
| API-EMP-06 | GET | /employer-suggestions | My suggestions and their status | usr | — | READ | | both | |
| API-ADM-01 | GET | /admin/employer-suggestions | Review queue | adm | — | ADMIN | | saas | |
| API-ADM-02 | POST | /admin/employer-suggestions/{id}/decision | Accept (link/create employer), duplicate, reject | adm | opt | ADMIN | A | saas | 409 |
| API-ADM-03 | POST | /admin/employers | Create employer | adm | opt | ADMIN | A | saas | 409 duplicate |
| API-ADM-04 | PATCH | /admin/employers/{employer_id} | Edit registry fields / status | adm | nat | ADMIN | A | saas | 404, 422 |
| API-ADM-05 | POST | /admin/employers/{employer_id}/merge | Merge into another employer | adm | req | ADMIN | A | saas | 409 |
| API-ADM-06 | GET | /admin/employer-sources | Sources with status, permission, health; filter by state | adm | — | ADMIN | | saas | |
| API-ADM-07 | POST | /admin/employer-sources | Register a source (provider, board token, config) → `under_review` | adm | opt | ADMIN | A | saas | 409, 422 |
| API-ADM-08 | PATCH | /admin/employer-sources/{source_id} | Change refresh interval, config, status (pause/resume/retire) | adm | nat | ADMIN | A | saas | 422 |
| API-ADM-09 | POST | /admin/employer-sources/{source_id}/permission-review | Record permission review with evidence | adm | opt | ADMIN | A | saas | 422 |
| API-ADM-10 | POST | /admin/employer-sources/{source_id}/refresh | Enqueue an immediate collection (respects rate policy) | adm | req | ADMIN | A | saas | 409, 429 |

### 1.5 Jobs and discovery experience

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-JOB-01 | GET | /feed/sections | Role sections (approved families) with counts: new, total, strong | usr | — | READ | | both | |
| API-JOB-02 | GET | /feed | Personalized feed: `section`, `group_by`, `then_by`, `JobFilterV1`, cursor | usr | — | READ | | both | 400 |
| API-JOB-03 | GET | /feed/facets | Counts per facet value for current filters (country, salary band, remote, seniority, employer, industry) | usr | — | READ | | both | |
| API-JOB-04 | GET | /jobs/search | Full-text search over all open jobs with the user's match overlay | usr | — | READ | | both | 400 |
| API-JOB-05 | GET | /jobs/{job_id} | Job detail: canonical fields, locations, compensation, lifecycle, sources, freshness, match | usr | — | READ | | both | 404 |
| API-JOB-06 | POST | /jobs/{job_id}/save | Save job | usr | nat | WRITE | | both | 404 |
| API-JOB-07 | DELETE | /jobs/{job_id}/save | Unsave job | usr | nat | WRITE | | both | |
| API-JOB-08 | POST | /jobs/{job_id}/dismiss | Hide from feed (with optional reason used for feedback) | usr | nat | WRITE | | both | |
| API-JOB-09 | DELETE | /jobs/{job_id}/dismiss | Undo dismiss | usr | nat | WRITE | | both | |
| API-JOB-10 | POST | /feed/seen | Mark jobs seen (batch ≤ 200) | usr | nat | WRITE | | both | 422 |
| API-JOB-11 | GET | /saved-jobs | Saved jobs (incl. closed, labelled) | usr | — | READ | | both | |
| API-JOB-12 | POST | /jobs/{job_id}/reports | Report incorrect information | ver | opt | WRITE | A | both | 409 already reported, 429 |

### 1.6 Search and automation

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-SRCH-01 | GET | /saved-searches | List saved searches | usr | — | READ | | both | |
| API-SRCH-02 | POST | /saved-searches | Create (name, filters, grouping, alert mode, channels) | usr | opt | WRITE | A | both | 409 name taken, 429 quota |
| API-SRCH-03 | GET | /saved-searches/{id} | Detail | usr | — | READ | | both | 404 |
| API-SRCH-04 | PATCH | /saved-searches/{id} | Update | usr | nat | WRITE | A | both | 404, 422 |
| API-SRCH-05 | DELETE | /saved-searches/{id} | Delete | usr | nat | WRITE | A | both | 404 |
| API-SRCH-06 | POST | /searches/run | "Run discovery": re-match the user against the current index and request a coalesced priority refresh of followed employers' sources (SaaS) or collect configured sources now (self-hosted); returns task | usr | req | HEAVY | | both | 409 task_already_active, 429 quota_exceeded |
| API-SRCH-07 | GET | /schedules | Digest schedules (daily/weekly per channel) | usr | — | READ | | both | |
| API-SRCH-08 | POST | /schedules | Create digest schedule | usr | opt | WRITE | A | both | 409, 422 |
| API-SRCH-09 | PATCH | /schedules/{schedule_id} | Change time/weekday/timezone/channel | usr | nat | WRITE | A | both | 404, 422 |
| API-SRCH-10 | DELETE | /schedules/{schedule_id} | Delete | usr | nat | WRITE | A | both | 404 |
| API-SRCH-11 | POST | /schedules/{schedule_id}/pause | Pause | usr | nat | WRITE | | both | 404 |
| API-SRCH-12 | POST | /schedules/{schedule_id}/resume | Resume | usr | nat | WRITE | | both | 404 |
| API-SRCH-13 | POST | /alerts/pause | Pause all alerts until a time (or indefinitely) | usr | nat | WRITE | A | both | 422 |
| API-SRCH-14 | POST | /alerts/resume | Resume all alerts | usr | nat | WRITE | A | both | |

### 1.7 Matching

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-MATCH-01 | GET | /jobs/{job_id}/match | Full explanation: eligibility checks, components, matched/missing/uncertain requirements, salary and location verdicts | usr | — | READ | | both | 404 |
| API-MATCH-02 | GET | /jobs/{job_id}/match/history | Score history across versions (profile, prefs, scoring) | usr | — | READ | | both | 404 |
| API-MATCH-03 | POST | /matches/recalculate | Recompute all of the user's matches (after bulk edits); normally automatic | usr | req | HEAVY | | both | 409, 429 |

### 1.8 Applications

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-APP-01 | GET | /applications | List (stage, outcome, follow-up due, cursor) | usr | — | READ | | both | |
| API-APP-02 | POST | /applications | Create (job, stage `saved` or `applied`, applied_at, resume_id) | usr | req | WRITE | A | both | 409 exists, 404 job |
| API-APP-03 | GET | /applications/{id} | Detail with events | usr | — | READ | | both | 404 |
| API-APP-04 | PATCH | /applications/{id} | Follow-up date, interview date, resume used, cover letter ref, salary expectation | usr | nat | WRITE | A | both | 404, 422 |
| API-APP-05 | POST | /applications/{id}/stage | Change stage and/or outcome | usr | req | WRITE | A | both | 409 invalid_transition |
| API-APP-06 | POST | /applications/{id}/notes | Add note | usr | opt | WRITE | | both | 404, 422 |
| API-APP-07 | GET | /applications/{id}/events | History | usr | — | READ | | both | 404 |
| API-APP-08 | DELETE | /applications/{id} | Delete tracker entry (job stays) | usr | nat | WRITE | A | both | 404 |

### 1.9 Telegram and notifications

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-TG-01 | POST | /integrations/telegram/link-token | Create one-time link token (10 min) and deep link | ver | req | WRITE | A | both | 409 already_linked |
| API-TG-02 | GET | /integrations/telegram | Connection status (linked, chat name, delivery state, paused) | usr | — | READ | | both | |
| API-TG-03 | PATCH | /integrations/telegram | Pause until / language | usr | nat | WRITE | | both | 404 |
| API-TG-04 | DELETE | /integrations/telegram | Disconnect | usr | nat | WRITE | A | both | |
| API-TG-05 | POST | /integrations/telegram/test | Send a test message | usr | opt | WRITE | | both | 404, 429 |
| API-TG-06 | POST | /telegram/webhook/{path_secret} | Telegram updates (bot commands, callbacks) | pub* | nat (update_id) | WEBHOOK | per action | saas | 401 (bad secret), always 200 for processed updates |
| API-NOTIF-01 | GET | /notifications | In-app notification inbox | usr | — | READ | | both | |
| API-NOTIF-02 | POST | /notifications/{id}/read | Mark read | usr | nat | WRITE | | both | 404 |

\* Authenticated by the Telegram secret header, not a user session.

### 1.10 Operations and administration

| ID | Method | Path | Purpose | Access | Idem | RL | Audit | Mode | Main errors |
|---|---|---|---|---|---|---|---|---|---|
| API-OPS-01 | GET | /healthz | Liveness | pub | — | — | | both | |
| API-OPS-02 | GET | /readyz | Readiness (DB, queue lag, object store) | pub | — | — | | both | 503 |
| API-OPS-03 | GET | /admin/source-health | Per provider/employer source health, freshness, failures | sup | — | ADMIN | | saas | |
| API-OPS-04 | GET | /admin/source-runs | Source runs (filter status, provider, employer) | sup | — | ADMIN | | saas | |
| API-OPS-05 | GET | /admin/source-runs/{id} | Run detail (counts, error kind, redacted detail) | sup | — | ADMIN | | saas | 404 |
| API-OPS-06 | GET | /admin/tasks | Tasks by queue/status (dead letters) | sup | — | ADMIN | | saas | |
| API-OPS-07 | POST | /admin/tasks/{id}/retry | Retry a dead/failed task | adm | req | ADMIN | A | saas | 409 |
| API-OPS-08 | POST | /admin/tasks/{id}/cancel | Cancel queued/running task | adm | nat | ADMIN | A | saas | 409 |
| API-OPS-09 | GET | /admin/audit-events | Search audit log (user, action, time) | adm | — | ADMIN | A (read logged) | saas | |
| API-OPS-10 | GET | /admin/users/{user_id}/usage | Usage counters and plan (no profile data) | sup | — | ADMIN | A | saas | 404 |
| API-OPS-11 | GET | /admin/job-reports | User reports queue | sup | — | ADMIN | | saas | |
| API-OPS-12 | POST | /admin/job-reports/{id}/resolve | Confirm (apply fix) or reject | adm | opt | ADMIN | A | saas | 409 |
| API-OPS-13 | GET | /admin/dedupe-candidates | Fuzzy duplicate review queue | sup | — | ADMIN | | saas | |
| API-OPS-14 | POST | /admin/dedupe-candidates/{id}/decision | Merge or mark distinct | adm | req | ADMIN | A | saas | 409 |
| API-OPS-15 | POST | /admin/users/{user_id}/suspend | Suspend / reinstate an account | adm | req | ADMIN | A | saas | 404 |

In `self_hosted` mode the single user is also the admin; admin endpoints are available at the same paths but the CLI remains the primary operations tool.

## 2. Shared schemas

```text
JobFilterV1 {
  section?: uuid                    // role family id (approved), or "all"
  q?: string(≤100)
  country?: char(2)[] (≤30)         city?: string[] (≤20)
  arrangement?: ("remote"|"hybrid"|"onsite"|"unknown")[]
  remote_scope?: ("worldwide"|"countries"|"region"|"timezone_band"|"unknown")[]
  geo_eligibility?: ("eligible"|"likely_eligible"|"unknown")[]   // default excludes "ineligible"
  salary_usd_min?: int  salary_usd_max?: int
  salary_status?: ("meets_floor"|"below_floor"|"not_disclosed"|"not_comparable")[]
  seniority?: SeniorityLevel[]      employment_type?: EmploymentType[]
  employer_id?: uuid[] (≤20)        industry?: EmployerCategory[]
  skill?: string[] (skill slugs, ≤10)
  band?: ("strong"|"good"|"partial"|"weak")[]
  relevance_min?: 0..100
  posted_within_days?: 1..365       first_seen_after?: timestamp
  verified_within_days?: 1..90
  lifecycle?: ("open_verified"|"open_unverified"|"stale"|"restricted")[]
  include_dismissed?: bool = false
}
GroupBy = "none"|"country"|"city"|"remote"|"salary_band"|"employer"|"seniority"|"employment_type"|"industry"|"role"
SalaryBand (USD annual, base when available) = "<50k"|"50-100k"|"100-150k"|"150-200k"|"200-300k"|"300k+"|"not_disclosed"|"not_comparable"
```

`JobCard` (feed item):

```json
{
  "job_id": "5c0e7a4e-2f0b-4d1a-9e57-7b1b2a6f4d11",
  "title": "Senior Backend Engineer (Java)",
  "employer": { "id": "1f5a3c2e-8d2b-4b7e-a0a9-2a9d6c0f3e21", "name": "Example Payments GmbH", "category": "product" },
  "locations": [ { "country_code": "DE", "city": "Berlin", "kind": "office" } ],
  "work_arrangement": "hybrid",
  "remote_scope": null,
  "geo_eligibility": "eligible",
  "compensation": {
    "salary_status": "meets_floor",
    "display": { "component": "base", "disclosure_type": "employer_disclosed",
      "original": { "min": { "amount": "85000.00", "currency": "EUR" }, "max": { "amount": "105000.00", "currency": "EUR" }, "period": "year" },
      "usd_annual": { "min": { "amount": "92000.00", "currency": "USD" }, "max": { "amount": "113700.00", "currency": "USD" } },
      "fx": { "rate": "0.92390000", "quote": "EUR", "as_of": "2027-02-01", "source": "ecb" } }
  },
  "match": { "relevance": 84.5, "coverage": 0.86, "band": "strong", "confidence": "high", "rank_score": 82.1,
    "top_reasons": ["Java, Spring Boot and Kafka match your primary skills", "Senior level matches your 9 years"],
    "top_gaps": ["Go is required; not on your profile"] },
  "role_families": [ { "id": "8b4a7c2e-1d3f-4a5b-9c6d-7e8f9a0b1c2d", "name": "Backend Engineer", "primary": true } ],
  "posted_at": "2027-02-03T09:00:00Z", "posted_at_kind": "original",
  "first_seen_at": "2027-02-03T10:12:00Z", "last_verified_at": "2027-02-05T06:00:00Z",
  "lifecycle_status": "open_verified",
  "user_state": "new", "saved": false, "application": null,
  "apply_url": "https://boards.greenhouse.io/example/jobs/123456", "apply_url_kind": "employer_ats"
}
```

All examples use fictitious employers and figures.

## 3. Detailed contracts

### 3.1 API-AUTH-02 `POST /auth/register`

Request:

```json
{ "email": "dev@example.com", "password": "correct horse battery staple", "display_name": "Dev",
  "country_code": "IN", "timezone": "Asia/Kolkata",
  "consents": { "terms": "2027-01", "privacy": "2027-01", "ai_processing": true, "marketing": false } }
```

Validation: email RFC 5322 subset ≤ 254 chars; password 12–128 chars, not in the breached-password list (k-anonymity check is a later option; launch uses a bundled top-100k list), not equal to email; `terms` and `privacy` must equal current versions.

Response `202`:

```json
{ "status": "verification_sent", "message": "If this email can be used, we have sent a verification link." }
```

The same `202` is returned when the email already exists (the existing owner receives a "someone tried to register" email instead), preventing account enumeration. Side effects: `app_user(status=pending_verification)`, `user_identity`, `user_consent` rows, `email_token`, email task. Audit: `account.registered`.

### 3.2 API-AUTH-05 `POST /auth/session`

```json
{ "email": "dev@example.com", "password": "correct horse battery staple" }
```

`200`:

```json
{ "user": { "id": "0e2c8b1a-4f6d-4c3b-9a8e-1d2f3a4b5c6d", "email": "dev@example.com", "display_name": "Dev",
  "email_verified": true, "mode": "saas", "plan": "free", "onboarding": { "step": "profile_review", "completed": false } } }
```

Sets `jr_session`; rotates any pre-auth session. In `self_hosted` mode, `email` may be a bare username. Failures: `401 invalid_credentials` (identical for unknown user and wrong password, constant-time hash comparison with a dummy hash), `429 rate_limited`.

### 3.3 API-RES-01 `POST /resumes`

`multipart/form-data`: `file` (required), `label` (optional ≤ 80), `make_primary` (bool). Header `Idempotency-Key`.

Validation (in order, stop at first failure): size ≤ 5 MiB → magic bytes are PDF (`%PDF-`), DOCX (ZIP with `[Content_Types].xml` and `word/document.xml`) or UTF-8 text → declared MIME ignored → DOCX zip bomb guard (uncompressed ≤ 50 MiB, ≤ 1,000 entries) → no macros (`vbaProject.bin` rejected) → PDF not encrypted, ≤ 10 pages → malware scan (ClamAV in SaaS; skipped with a warning in self-hosted unless installed).

`202`:

```json
{ "resume": { "id": "a3d4e5f6-0718-4293-a4b5-c6d7e8f90a1b", "label": "Backend 2027", "status": "scanning",
  "file_name": "resume.pdf", "size_bytes": 248133, "is_primary": true, "created_at": "2027-02-05T10:00:00Z" },
  "task": { "id": "7b6a5c4d-3e2f-4a1b-8c9d-0e1f2a3b4c5d", "status": "queued", "kind": "user.resume_extract" } }
```

Status progression: `scanning → extracting → extracted | failed | rejected`. Errors: `413 file_too_large`, `415 unsupported_media_type`, `422 resume_rejected {details.reason}`, `429 rate_limited`. Audit: `resume.uploaded` (file name hash and size only).

### 3.4 API-RES-07 `GET /resumes/{id}/extraction`

```json
{
  "resume_id": "a3d4e5f6-0718-4293-a4b5-c6d7e8f90a1b",
  "extractor_version": "rx-1.0",
  "status": "partial",
  "warnings": ["Two date ranges overlap (Acme Corp, Beta Labs)", "No end date for 'Senior Engineer, Beta Labs'; assumed current"],
  "headline": { "value": "Senior Backend Engineer", "provenance": "resume_extracted", "confidence": 0.9 },
  "total_experience_months": { "value": 110, "provenance": "ai_inferred", "confidence": 0.7,
    "basis": "Sum of non-overlapping ranges 2018-03..2027-02" },
  "skills": [
    { "raw": "Spring Boot", "skill": "spring_boot", "category": "framework", "tier": "primary",
      "years": 6.0, "provenance": "resume_extracted", "confidence": 0.88, "evidence": "Experience: Acme Corp (2019–2025)" },
    { "raw": "Kubernates", "skill": "kubernetes", "category": "tool", "tier": "secondary",
      "years": null, "provenance": "resume_extracted", "confidence": 0.62, "evidence": "Skills section (spelling corrected)" }
  ],
  "experience": [
    { "employer_name": "Acme Corp", "title": "Senior Software Engineer", "start_month": "2019-04", "end_month": "2025-06",
      "date_precision": "month", "confidence": 0.93, "achievements": [ { "text": "Cut p95 latency 40%", "metric": "40%" } ] }
  ],
  "education": [ { "institution": "Example Institute of Technology", "degree": "B.Tech", "field": "Computer Science", "end_year": 2017, "confidence": 0.95 } ],
  "certifications": []
}
```

### 3.5 API-ROLE-02 `GET /profile/roles`

```json
{
  "items": [
    { "id": "c1d2e3f4-a5b6-4c7d-8e9f-0a1b2c3d4e5f", "role_family": { "id": "8b4a7c2e-1d3f-4a5b-9c6d-7e8f9a0b1c2d", "slug": "backend_engineering", "name": "Backend Engineer" },
      "state": "suggested", "suggestion_score": 88.0, "priority": null, "seniority_min": "senior", "seniority_max": "staff",
      "reasons": [
        { "kind": "skills", "text": "6 of 8 core skills for this family are primary skills on your profile", "evidence": ["java", "spring_boot", "kafka", "postgresql", "microservices", "rest_api"] },
        { "kind": "titles", "text": "Your last two titles map to this family", "evidence": ["Senior Software Engineer (Acme Corp)"] },
        { "kind": "experience", "text": "9.2 years relevant experience fits senior to staff" } ],
      "cautions": [] },
    { "id": "d2e3f4a5-b6c7-4d8e-9f0a-1b2c3d4e5f6a", "role_family": { "id": "9c5b8d3f-2e4a-4b6c-8d7e-8f9a0b1c2d3e", "slug": "engineering_management", "name": "Engineering Manager" },
      "state": "suggested", "suggestion_score": 61.0,
      "reasons": [ { "kind": "leadership", "text": "You led a team of 6 for 2 years" } ],
      "cautions": [ "Most Engineering Manager roles ask for 2+ years of people management with performance reviews; your profile does not mention them" ] }
  ]
}
```

`PATCH /profile/roles/{id}` request: `{ "state": "approved", "priority": 1, "seniority_min": "senior", "seniority_max": "staff", "excluded_titles": ["sales engineer"] }` → `200` updated item. Side effect: enqueue `match.user_rescore` (debounced 60 s). Audit: `role_family.approved`.

### 3.6 API-PREF-02 `PUT /preferences/locations`

```json
{ "items": [
  { "country_code": "IN", "city": null, "priority": 1, "enabled": true, "arrangements": ["remote","hybrid","onsite"], "willing_to_relocate": false, "work_authorized": "yes", "needs_sponsorship": "no" },
  { "country_code": "DE", "city": "Berlin", "priority": 1, "enabled": true, "arrangements": ["hybrid","onsite"], "willing_to_relocate": true, "work_authorized": "no", "needs_sponsorship": "yes" },
  { "country_code": "NL", "city": null, "priority": 2, "enabled": true, "arrangements": ["remote","hybrid"], "willing_to_relocate": true, "work_authorized": "unknown", "needs_sponsorship": "unknown" } ] }
```

Validation: ≤ 30 items; country codes in `country` with `is_supported`; unique `(country, city)`; priority 1–3. `200` returns the stored list and `{"rematch_task_id": "…"}`. Side effect: eligibility recomputed for the user (preference changes affect eligibility and preference fit, not relevance — cheaper path, JOB_MATCHING_ENGINE §7).

### 3.7 API-JOB-02 `GET /feed`

`GET /api/v2/feed?section=8b4a7c2e-1d3f-4a5b-9c6d-7e8f9a0b1c2d&group_by=country&then_by=salary_band&country=IN&country=DE&arrangement=remote&arrangement=hybrid&limit=25`

```json
{
  "section": { "id": "8b4a7c2e-1d3f-4a5b-9c6d-7e8f9a0b1c2d", "name": "Backend Engineer" },
  "groups": [
    { "key": "DE", "label": "Germany", "count": 14,
      "subgroups": [
        { "key": "100-150k", "label": "$100k–150k", "count": 5, "items": [ { "job_id": "5c0e7a4e-2f0b-4d1a-9e57-7b1b2a6f4d11", "title": "Senior Backend Engineer (Java)" } ], "next_cursor": "eyJrIjoiODIuMSIsImkiOiI1YzBlIn0.sig" },
        { "key": "not_disclosed", "label": "Not disclosed", "count": 9, "items": [], "next_cursor": "eyJrIjoiOTAiLCJpIjoiMDAwIn0.sig" } ] },
    { "key": "IN", "label": "India", "count": 31, "subgroups": [] }
  ],
  "freshness": { "sources_ok": 412, "sources_stale": 3, "oldest_verification_hours": 30, "notice": "3 employers could not be checked recently; their jobs are marked." },
  "applied_filters": { "country": ["IN","DE"], "arrangement": ["remote","hybrid"] }
}
```

Items in groups are full `JobCard`s (abbreviated above). Each subgroup pages independently with its own cursor (`GET /feed?…&group=DE&subgroup=100-150k&cursor=…`). A job appears **once per view**: under its `primary_role_family_id` section when `section=all`, and in every section it maps to when browsing one section (sections are filters, not copies).

### 3.8 API-MATCH-01 `GET /jobs/{id}/match`

```json
{
  "job_id": "5c0e7a4e-2f0b-4d1a-9e57-7b1b2a6f4d11",
  "scoring_version": "m2.0", "profile_version": 7, "prefs_revision": 12, "computed_at": "2027-02-05T06:03:11Z",
  "eligibility": { "result": "eligible", "checks": [
      { "rule": "location", "result": "pass", "evidence": "Berlin, DE is in your enabled countries (priority 1)" },
      { "rule": "work_authorization", "result": "unknown", "evidence": "You need sponsorship in DE; the posting does not mention visa sponsorship" },
      { "rule": "seniority", "result": "pass", "evidence": "Senior is within your range senior–staff" },
      { "rule": "excluded_employer", "result": "pass" } ] },
  "relevance": { "score": 84.5, "coverage": 0.86, "band": "strong", "confidence": "high",
    "components": [
      { "name": "core_skills", "weight": 0.25, "score": 0.86, "known": true,
        "matched": ["java", "spring_boot", "kafka", "postgresql"], "missing_required": ["go"], "uncertain": ["kubernetes (on your resume, not confirmed)"] },
      { "name": "role_alignment", "weight": 0.20, "score": 1.0, "known": true, "evidence": "Title maps to Backend Engineer (synonym 'Senior Backend Engineer')" },
      { "name": "seniority_experience", "weight": 0.15, "score": 0.9, "known": true, "evidence": "Requires 6+ years; you have 9.2" },
      { "name": "technical_depth", "weight": 0.10, "score": 0.7, "known": true, "evidence": "Distributed systems and event-driven architecture on both" },
      { "name": "domain", "weight": 0.10, "score": null, "known": false, "evidence": "Payments domain not on your profile; not counted" },
      { "name": "leadership", "weight": 0.10, "score": null, "known": false, "evidence": "Role does not ask for leadership; weight redistributed" } ] },
  "preference_fit": { "score": 78.0, "parts": [
      { "name": "location_priority", "score": 100, "evidence": "Germany is priority 1" },
      { "name": "arrangement", "score": 80, "evidence": "Hybrid; you prefer remote" },
      { "name": "salary", "score": 70, "evidence": "Top of range $113,700 base vs your floor $90,000" } ] },
  "salary": { "status": "meets_floor", "disclosure_type": "employer_disclosed", "component": "base" },
  "not_a_probability": "This score shows how well the posting matches your profile. It is not a prediction of being hired."
}
```

All text is generated from templates filled with profile and job facts; no free-form LLM text (ADR-V2-006).

### 3.9 API-SRCH-06 `POST /searches/run`

Request: `{ "saved_search_id": null, "filters": { "section": "all" } }`. `202`:

```json
{ "task": { "id": "e1f2a3b4-c5d6-4e7f-8a9b-0c1d2e3f4a5b", "status": "queued", "kind": "match.search_now" },
  "note": "Discovery is running: 3 companies you follow are being checked now and all current jobs are re-checked against your profile. Other employer sites are checked on their own schedule; the oldest check is 6 hours ago." }
```

Task result: `{ "new_matches": 12, "updated_matches": 40, "duration_ms": 2300, "feed_url": "/feed?first_seen_after=2027-02-05T10:00:00Z" }`. Quota counted only on success.

### 3.10 API-APP-05 `POST /applications/{id}/stage`

Request: `{ "stage": "interview", "outcome": "active", "at": "2027-02-10T00:00:00Z", "note": "Phone screen booked" }`. Allowed: any forward or backward stage change while `outcome=active`; outcome change from `active` to any terminal outcome; terminal → `active` only with `reopen: true`. `200` returns the application with the new event. Audit `application.stage_changed`. Idempotency key required (Telegram double taps).

### 3.11 API-TG-01 `POST /integrations/telegram/link-token`

`201`:

```json
{ "token_id": "f0e1d2c3-b4a5-4968-8776-5a4b3c2d1e0f", "expires_at": "2027-02-05T10:10:00Z",
  "deep_link": "https://t.me/JobRadarBot?start=lnk_q3V9xY2kP0aZ8mN4tR6wB1cD",
  "qr_svg_url": "/api/v2/integrations/telegram/link-token/f0e1d2c3-b4a5-4968-8776-5a4b3c2d1e0f/qr.svg" }
```

The token is 128 bits, base64url, prefixed `lnk_` (≤ 64 chars allowed by Telegram deep links); only its sha256 is stored. Creating a new token revokes earlier unused tokens for the user. The bot username shown is the deployment's bot (example name only). Linking flow and failure cases: TELEGRAM_BOT_SPECIFICATION §2.

### 3.12 API-ADM-09 `POST /admin/employer-sources/{id}/permission-review`

```json
{ "decision": "documented_public_api",
  "evidence_urls": ["https://developers.greenhouse.io/job-board.html"],
  "terms_snapshot_sha256": "9f2c…(64 hex)",
  "robots_summary": { "checked_url": "https://boards-api.greenhouse.io/robots.txt", "allows_path": true, "checked_at": "2027-01-20T08:00:00Z" },
  "notes": "Public Job Board API documented for listing jobs on external sites; no login, no scraping of HTML." }
```

`201` returns the review with `expires_at` (+12 months) and the source's new effective status. Audit `source.permission_reviewed`. The example records **how** a review is captured; it is not a claim that any provider has been approved (SOURCE_GOVERNANCE §2).
