# Security Review: Existing Authentication and Sessions

| | |
|---|---|
| Status | **Complete** (6 Dec 2026), milestone M1.1 |
| Scope | Code on `main` at `1d04fda`: `application/auth.py` (owner account, password hashing, sessions, failure limiter), the auth routes and CSRF/origin middleware in `interfaces/api/app.py`, session cookies, the owner password re-check, Telegram pairing and message authorization (`application/telegram.py`, `interfaces/telegram/handlers.py`), audit and log redaction |
| Required by | DEC-02.2, PRD-SEC-010, EB-010: review before any new authentication feature (registration, verification, reset) is built |
| Method | Line-by-line reading against OWASP ASVS 4.0 V2 (authentication), V3 (sessions), V4.2.2 (CSRF) and the [THREAT_MODEL](THREAT_MODEL.md) entries T-03..T-06, T-09, T-14; existing tests read for each control; new regression tests added for every fix |

## 1. Result

**No critical or high findings.** The design is sound for a single owner on a loopback or VPN address. One medium finding (password hash cost) and two low findings were fixed in M1.1. The remaining findings concern the multi-user SaaS edition only. They must be fixed in M1.4, before SaaS registration and sign-in are enabled, and are tracked there.

## 2. Controls verified

| Control | Finding | Evidence |
|---|---|---|
| Password storage | scrypt with a random 16-byte salt; parameters in the stored format; constant-time comparison | `hash_password`, `verify_password`; `test_sign_in_sets_a_strict_http_only_cookie` |
| Password policy | 12–256 characters, must differ from the username; set only from the host shell (CLI actor), never over the network | `set_password`; `test_password_rules` |
| User enumeration and timing | One generic failure message; the username is compared in constant time and the password is always verified, against a dummy hash when no owner exists | `login`; `test_wrong_credentials_get_one_generic_answer` |
| Brute force | Per-client (5 per 15 min) and global (20 per hour) failure limits; `429` with `Retry-After`; the password re-check shares the limiter | `FailureLimiter`; `test_sign_in_is_rate_limited`, `test_failure_limiter_windows` |
| Session tokens | 256-bit random, only SHA-256 stored, new token at every sign-in (no fixation) | `login`; `test_sign_in_sets_a_strict_http_only_cookie` |
| Session lifetime | Idle 7 days, absolute 30 days, last-seen touched every 5 minutes; expired rows purged after 30 days | `authenticate`; `test_sessions_expire_when_idle` |
| Revocation | Sign-out revokes the session; a password change revokes every session | `test_sign_out_ends_the_session`, `test_changing_the_password_signs_everyone_out` |
| Cookies | Session cookie HttpOnly, SameSite=Strict, Secure whenever the server is not on loopback; HSTS when Secure | `create_app`; `test_health_and_security_headers` |
| CSRF | Every unsafe `/api` request needs an allowed `Origin` and a double-submit token compared in constant time; the sign-in request itself is covered (no login CSRF) | `guard` middleware; `test_writes_need_the_csrf_token_and_a_same_origin` |
| Headers | Strict CSP without inline scripts, `frame-ancestors 'none'`, nosniff, no-referrer, COOP, `no-store` | `SECURITY_HEADERS` |
| Errors and logs | Error envelope without internals; validation details carry no input values; credentials and tokens redacted in every log line | `_invalid`, `observability/logging.py`; `test_logging_redaction.py` |
| Audit | Sign-in, sign-out, password change, session revocation and Telegram pairing are audited, without secrets | `audit.record` calls |
| Telegram identity | Pairing codes are 128-bit, single use, stored hashed, short-lived and confirmed in the signed-in web app; every message is authorized by the linked Telegram user id, never the username; group chats are left | `TelegramService.claim/confirm`, `Dispatcher.handle`; `test_telegram.py` |

## 3. Findings

| Id | Severity | Finding | Status |
|---|---|---|---|
| F-1 | Medium | scrypt cost N=2^16 is below the OWASP minimum (N=2^17, r=8, p=1), and there was no way to upgrade stored hashes | **Fixed (M1.1).** N=2^17 with `maxmem` 256 MiB; `needs_rehash()` and a transparent rehash at the next successful sign-in; malformed or memory-exhausting stored parameters never verify. Tests: `test_old_password_hashes_are_upgraded_at_sign_in`, `test_malformed_stored_hashes_never_verify` |
| F-2 | Low | Signing in again from a browser that still held a live session left the old session valid until it expired | **Fixed (M1.1).** The session the browser presents is revoked when a new one is issued. Test: `test_signing_in_again_revokes_the_session_the_browser_held` |
| F-3 | Low | Sign-out kept the CSRF token of the ended session | **Fixed (M1.1).** Sign-out issues a fresh CSRF cookie. Test: `test_sign_out_issues_a_fresh_csrf_token` |
| F-4 | Medium (SaaS only) | The failure limiter lives in process memory and has one global bucket: with several processes it under-counts, and with many users one attacker could lock everyone out of sign-in | **Fixed (M1.5a), SaaS.** `DbFailureLimiter`: failures in PostgreSQL (`auth_failure`, migration 0014a), 5 per 15 min per account from one IP prefix and 20 per hour per prefix, no global bucket and no account-wide lock; accounts stored as hashes. Self-hosted keeps the in-memory limiter. Tests: `test_auth_saas.py` |
| F-5 | Medium (SaaS only) | The client key is the socket peer address; behind a reverse proxy every user would share the proxy's address | **Fixed (M1.5a).** `JR_TRUSTED_PROXIES`; `X-Forwarded-For` counts only from those peers, and the client is the right-most hop that is not a trusted proxy. Rate limits key on the /24 or /56 prefix. Tests: `unit/test_auth_hardening.py` |
| F-6 | Low (SaaS only) | No breached-password check for new passwords | **Fixed (M1.5a), SaaS.** Bundled list of 46,981 64-bit SHA-1 prefixes of leaked 12+ character passwords (SecLists, MIT; `tools/build_breached_list.py`), no network call; SaaS passwords 12–128 characters. Self-hosted rule unchanged |
| F-7 | Low (SaaS only) | Cookie names lack the `__Host-` prefix | **Fixed (M1.5a), SaaS.** `__Host-jr_session` (HttpOnly, Secure, SameSite=Lax, Path=/) and `__Host-jr_csrf`; SaaS cookies are always Secure. Self-hosted keeps `jr_session`/`jr_csrf`, so nobody is signed out |
| F-8 | Info | `/auth/csrf` says whether an owner password exists (first-run hint) | Accepted for self-hosted. **Fixed (M1.5a)** for SaaS: the field is omitted |
| F-9 | Info | Users cannot list or revoke individual sessions | Fixed in M1.5b: `GET/DELETE /me/sessions` (API-AUTH-13/14), both editions; tests in `integration/test_accounts.py` |

## 4. Residual risk

With F-1..F-3 fixed, the self-hosted edition has no open finding above Info. F-4..F-8 are closed for SaaS (M1.5a). `JR_MODE=saas` stays refused at start-up until SaaS registration, verification and reset land (M1.5b).
