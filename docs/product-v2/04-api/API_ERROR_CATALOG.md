# API Error Catalog (v2)

Envelope (unchanged from v1, implemented in `interfaces/api/app.py::_error`):

```json
{
  "error": {
    "code": "validation_failed",
    "message": "One or more fields are invalid.",
    "request_id": "req_01JQ7Z3V9K6M2P",
    "details": [
      { "loc": ["body", "salary_floor", "amount"], "code": "too_small", "message": "Must be 0 or more." }
    ]
  }
}
```

`message` is safe to show to users. `details` is present only for field-level problems. No stack traces, SQL or internal hostnames are ever returned.

| HTTP | Code | When | Client action |
|---|---|---|---|
| 400 | `bad_request` | Malformed JSON, unknown query param value | Fix request |
| 400 | `invalid_cursor` | Cursor tampered with or expired (> 24 h) | Restart from first page |
| 401 | `not_authenticated` | No/invalid session | Go to sign-in |
| 401 | `session_expired` | Idle/absolute timeout | Go to sign-in, keep return URL |
| 401 | `invalid_credentials` | Wrong email/password (same message for unknown email) | Show generic message |
| 403 | `csrf_failed` | Missing/mismatched CSRF token or Origin | Refetch `/auth/csrf`, retry once |
| 403 | `email_not_verified` | Action needs a verified email (alerts, Telegram link) | Show verify banner |
| 403 | `forbidden` | Role insufficient (admin endpoints) | — |
| 403 | `reauth_required` | Sensitive action needs a password within 15 min | Prompt for password |
| 403 | `account_suspended` | Account suspended by admin | Contact support |
| 404 | `not_found` | Missing **or not owned** resource | — |
| 404 | `not_available_in_mode` | Feature not offered in this deployment mode | Hide feature |
| 409 | `conflict` | Generic state conflict | Refetch |
| 409 | `email_taken` | Registration with an existing email (only after verification step; see SECURITY_ARCHITECTURE §3.2) | — |
| 409 | `stale_revision` | `If-Match` revision is old | Refetch and reapply |
| 409 | `idempotency_key_reused` | Same key, different body | New key |
| 409 | `already_linked` | Telegram account already linked to another JobRadar account | Disconnect there first |
| 409 | `task_already_active` | A search-now for this user is already running | Show existing task |
| 409 | `invalid_transition` | e.g. application outcome change not allowed | — |
| 410 | `token_expired` | Email/link token expired | Request a new one |
| 410 | `token_used` | Single-use token already used | — |
| 413 | `file_too_large` | Upload > 5 MiB | — |
| 415 | `unsupported_media_type` | Not PDF/DOCX/TXT by magic bytes | — |
| 422 | `validation_failed` | Field validation | Show `details` |
| 422 | `resume_rejected` | File failed scanning/extraction checks (`details.reason`: `malware`, `encrypted_pdf`, `no_text`, `too_many_pages`) | Show reason |
| 429 | `rate_limited` | Burst limit | Wait `Retry-After` |
| 429 | `quota_exceeded` | Plan quota used up | Show `details.reset_at`, upgrade hint |
| 503 | `dependency_unavailable` | DB, object store or queue unavailable | Retry with backoff |
| 503 | `maintenance` | Planned maintenance | Show banner |
| 500 | `internal_error` | Unexpected | Show request id |
