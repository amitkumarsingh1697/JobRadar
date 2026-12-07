# Security Architecture

Status: **Proposed**. Extends the existing controls in [docs/SECURITY.md](../../SECURITY.md), which stay in force for self-hosted mode. Threats are analysed in [THREAT_MODEL](THREAT_MODEL.md); privacy in [PRIVACY_AND_CONSENT](PRIVACY_AND_CONSENT.md). Requirements: PRD-AUTH-*, PRD-ACCT-*, PRD-SEC-*.

## 1. Principles

1. **Isolation by construction** — user data is reachable only through user-scoped repositories, with PostgreSQL RLS as the second layer.
2. **Least privilege** — separate DB roles, scoped secrets, admin powers granted only via CLI.
3. **Secure by default** — every new endpoint requires authentication and CSRF unless explicitly listed as public.
4. **No secrets in the public repo** — the repository is public; CI secret scanning blocks merges.
5. **Same code, both modes** — self-hosted gets every hardening change; SaaS-only controls are additive.

## 2. Trust boundaries

```mermaid
flowchart LR
    subgraph Internet
        B[Browser]
        T[Telegram servers]
        S[Job sources - untrusted content]
    end
    subgraph App[App tier]
        API[api]
        W[worker]
    end
    subgraph Data[Data tier - private network]
        PG[(PostgreSQL + RLS)]
        O[(Object storage)]
        SM[Secret manager]
    end
    B -- TLS, session cookie + CSRF --> API
    T -- TLS, secret header + path secret --> API
    W -- SafeFetcher, allowlisted egress --> S
    API & W -- app role, SET LOCAL app.user_id --> PG
    API & W -- scoped credentials --> O
    SM -. read at start .-> API & W
```

Every arrow crossing a boundary is authenticated or treats incoming data as untrusted (job content, uploaded files, Telegram updates).

## 3. Authentication

### 3.1 Passwords and sessions

| Control | Rule |
|---|---|
| Hashing | scrypt (`application/auth.py`): N=2^17, r=8, p=1, ~128 MiB, the OWASP minimum (raised from N=2^16 by the [auth security review](AUTH_SECURITY_REVIEW.md) F-1). Parameters are recorded in the hash format; older hashes verify and are rehashed at the next sign-in. The self-hosted owner's hash migrates unchanged (TC-MIG-*) |
| Password policy | 12–128 characters (today 12–256; tightened only for new SaaS passwords), checked against a bundled breached-password list (k-anonymity range file, no network call); no composition rules |
| Sessions | Server-side `user_session` rows; opaque 256-bit token, stored hashed (SHA-256). Self-hosted cookie: `jr_session`, HttpOnly, SameSite=Strict. SaaS: `__Host-jr_session` (AUTH review F-7), HttpOnly, always Secure, SameSite=Lax (so links in digest emails open signed in), with CSRF tokens (`__Host-jr_csrf`) still required on every unsafe method |
| Lifetimes | Idle 7 days, absolute 30 days; rotation on sign-in, privilege change and every 24 h |
| Revocation | Password reset/change revokes all other sessions; user can revoke any session (PRD-AUTH-007) |
| CSRF | Double-submit token header `X-CSRF-Token` + `Origin`/`Sec-Fetch-Site` check on every unsafe method (existing pattern kept) |
| Brute force | RL-AUTH (API_CONVENTIONS §7): per account + per IP prefix; constant-time comparisons; generic failure message |
| 2FA (Beta) | TOTP (RFC 6238) with 10 single-use recovery codes stored hashed; required for admin accounts from day one |
| Google sign-in (Beta) | OIDC with PKCE, `email_verified` required, linked to an existing account only after password confirmation |

### 3.2 Registration, verification and reset without account enumeration

- `POST /api/v2/auth/register` always returns `202 {"status":"check_email"}`. For a new email it creates the account and sends a verification link; for an existing email it sends a "someone tried to register with your address" email instead. Response timing is padded to the same class.
- The `409 email_taken` error (API_ERROR_CATALOG) is only returned on the **email-change** flow for an already-authenticated user, never on public registration.
- Verification and reset tokens: 256-bit random, stored as SHA-256 hashes in `email_token`, single use, 24 h (verify) / 1 h (reset), invalidated when a newer token is issued.
- Unverified accounts can sign in and complete onboarding but cannot enable alerts, link Telegram, submit suggestions or reports (PRD-AUTH-002).

### 3.3 Self-hosted mode

The existing single-owner password login is preserved; the owner becomes `app_user` with role `admin`. Registration endpoints return `404 not_available_in_mode`. Cookies remain non-Secure on `127.0.0.1` only (existing behaviour, loopback binding enforced).

### 3.4 Telegram identity

A Telegram account is linked only via a single-use deep-link token created by a signed-in, verified user (`/start <token>`; 10 min TTL; hash stored; bound to the creating user). Messages from unlinked chats get only `/start` help. Webhook requests must carry `X-Telegram-Bot-Api-Secret-Token` matching the configured secret and arrive on the secret path; anything else gets `401` before parsing. Detail: [TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md).

## 4. Access control

### 4.1 Roles

| Role | Granted by | Can |
|---|---|---|
| `user` | Registration | Own data only |
| `support` | CLI (`jobradar admin grant --role support`) | Admin console read of employers, sources, tasks, job reports; account metadata (email, plan, status) for support; **cannot** read resumes, profiles, matches or applications |
| `admin` | CLI | Everything support can, plus write actions on global data and audited break-glass reads of a user's data with a reason |

Admin writes require re-authentication within the last 15 minutes and TOTP (PRD-ADMIN-005).

### 4.2 Enforcement layers

1. **API dependency** resolves the session to a `Principal(user_id, role)`; route declares required role.
2. **`UserScope` repositories** (TDD §15) take the principal and add `WHERE user_id = :uid` to every query; ids of other users' rows return `404` (never `403`, to avoid probing).
3. **PostgreSQL RLS** on every user-owned table: `USING (user_id = current_setting('app.user_id')::uuid)`; the API sets `SET LOCAL app.user_id` per transaction. The application DB role `jobradar_app` has `NOBYPASSRLS`. Platform workers that must process many users (matching, notifications) use role `jobradar_platform` and run per-user steps inside per-user transactions with `app.user_id` set; the few cross-user reads (candidate selection) are confined to `infrastructure/db/platform_queries.py`, covered by import-linter and review.
4. **Tests**: every user-owned endpoint is exercised by the cross-tenant suite (AT-25, TC-ISO-*), generated from the route table so new endpoints are included automatically.

### 4.3 Entitlements are not security

Plan checks (PRD-BILL-*) control features and quotas; they never replace ownership checks.

## 5. Application security controls

| Area | Control | Req |
|---|---|---|
| Injection | SQLAlchemy bound parameters; sort/filter fields from allowlists (JobFilterV1); no raw SQL with string building | PRD-SEC-005 |
| XSS | React escaping. Today job descriptions are rendered as plain text (no HTML injection path); if rich formatting is added, source HTML must be sanitized server-side to a small tag allowlist before storage and rendered only from that sanitized copy. Telegram uses HTML parse mode with escaping | PRD-SEC-004 |
| Headers | CSP `default-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'`; HSTS (SaaS); `X-Content-Type-Options: nosniff`; `Referrer-Policy: strict-origin-when-cross-origin`; `Permissions-Policy` minimal | PRD-SEC-006 |
| CORS | None: SPA is same-origin; the API sends no CORS headers | — |
| SSRF | All outbound fetches through `SafeFetcher` (public IPs only, DNS pinning, redirect re-validation, size/time caps); user-submitted links are only validated, never fetched synchronously | PRD-SEC-003 |
| Uploads | Content sniffing (magic bytes), size ≤ 5 MiB, ≤ 10 pages, PDF/DOCX/TXT only, reject encrypted/macro/active content, zip-bomb guard (DOCX ratio and entry caps), malware scan (ClamAV in a sandboxed worker, SaaS), parsing in a resource-limited subprocess with timeout | PRD-RESUME-002 |
| Rate limiting | API_CONVENTIONS §7 classes | PRD-SEC-007 |
| Idempotency | `Idempotency-Key` stored in `api_idempotency` | API_CONVENTIONS §6 |
| Errors | Stable codes, no stack traces or SQL in responses; request id returned | API_ERROR_CATALOG |

## 6. Data protection

| Data | At rest | In transit | Notes |
|---|---|---|---|
| Database | Provider encryption (SaaS); local disk (self-hosted) | TLS to managed DB | Backups encrypted (existing data-key sealing self-hosted; provider + separate key SaaS) |
| Resumes and exports | Envelope encryption: per-object data key (AES-256-GCM) wrapped by a KMS key (SaaS) or the local data key (self-hosted) | TLS | Downloads via authenticated API stream, never public URLs |
| Secrets in DB (bot token, Gmail refresh token, TOTP secret) | AES-256-GCM with the data key (existing) | — | Write-only via API |
| Passwords, tokens | Hashed | — | — |

## 7. Secrets management

SaaS: secret manager, injected as files/env at start; rotation runbooks for DB password, data/KMS keys, session secret, official bot token, webhook secret, email/LLM provider keys. Self-hosted: unchanged (`data/secrets/`, `jobradar secrets init`). CI: gitleaks (or equivalent) on every PR; pre-commit hook recommended.

## 8. Supply chain and CI

Locked dependencies (`uv.lock`, `package-lock.json`); `pip-audit` and `npm audit` (critical/high block); Bandit/Ruff security rules; container scan; SBOM; Dependabot-style updates weekly; GitHub Actions pinned by SHA; branch protection on `main` with required checks.

## 9. Logging, audit and detection

Audit events per PRD-ACCT-004 (append-only; app role lacks UPDATE/DELETE). Security alerts: spike in failed logins, RLS violation errors (should be zero), webhook auth failures, admin break-glass use, unusual export volume. Redaction rules in OBSERVABILITY §2.

## 10. Verification

Security test cases TC-SEC-01…14, TC-ISO-*, TC-AUTH-*; external penetration test before public beta (PRD-SEC-009, Gate 6).
