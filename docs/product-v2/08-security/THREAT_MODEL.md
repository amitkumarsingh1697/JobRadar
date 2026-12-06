# Threat Model

Status: **Proposed**. Method: STRIDE per asset and entry point, ranked by likelihood × impact (H/M/L). Controls reference [SECURITY_ARCHITECTURE](SECURITY_ARCHITECTURE.md) (SA) and test ids. Re-run this model at each release gate and whenever a new entry point is added.

## 1. Assets

| Asset | Why it matters | Class |
|---|---|---|
| Resumes and candidate profiles | Personal career history; identity theft and embarrassment risk | Highest |
| Job-search activity (matches, saves, applications, notes) | Reveals that someone is job hunting — can harm current employment | High |
| Preferences incl. salary expectations, work authorization | Sensitive negotiation and immigration information | High |
| Credentials and sessions | Account takeover | High |
| Telegram links | Alerts delivered to the wrong person | High |
| Platform secrets (DB, KMS, bot token, webhook secret) | Total compromise | Critical |
| Global job data and source reputation | Legal exposure, provider bans, user trust | Medium |
| Availability of alerts | Core value | Medium |

## 2. Actors

Anonymous internet users; registered users (curious or malicious); compromised user accounts; malicious employers/sources (hostile content); insiders with support/admin roles; supply-chain attackers; automated abuse (credential stuffing, scraping our API).

## 3. Entry points

| Id | Entry point | Auth |
|---|---|---|
| EP-1 | Web API `/api/v2/*` | Session + CSRF |
| EP-2 | Auth endpoints (register, sign-in, reset, verify) | Public, rate-limited |
| EP-3 | Resume upload | Session |
| EP-4 | Telegram webhook | Secret header + path secret |
| EP-5 | Source responses fetched by workers | Untrusted content |
| EP-6 | Email links (verify, reset, unsubscribe) | Single-use tokens |
| EP-7 | Admin console | Admin role + TOTP + re-auth |
| EP-8 | CI/CD and dependencies | GitHub permissions |
| EP-9 | Self-hosted localhost (127.0.0.1:8765) | Owner password; loopback only |

## 4. Threats and mitigations

| Id | STRIDE | Threat | L | I | Mitigations | Verified by |
|---|---|---|---|---|---|---|
| T-01 | Information disclosure | IDOR: user A reads user B's match/application/resume by id | M | H | `UserScope` repositories, RLS, 404 for foreign ids, generated cross-tenant suite | AT-25, TC-ISO-01..06 |
| T-02 | Information disclosure | Bug in a platform query leaks rows across users | L | H | Cross-user queries confined to one module; RLS on per-user transactions; review rule | TC-ISO-05 |
| T-03 | Spoofing | Credential stuffing / brute force | H | H | RL-AUTH, breached-password check, TOTP (Beta), sign-in alerts | TC-AUTH-05, TC-SEC-08 |
| T-04 | Information disclosure | Account enumeration via register/reset | M | M | Uniform responses and timing (SA §3.2) | TC-AUTH-04 |
| T-05 | Tampering | CSRF on state changes | M | M | Double-submit token + Origin check | TC-SEC-03 |
| T-06 | Spoofing | Session theft via XSS | L | H | Plain-text rendering of source content, CSP without inline scripts, HttpOnly cookies | TC-SEC-05, TC-SEC-07 |
| T-07 | Elevation | Malicious resume (parser exploit, zip bomb, macro, polyglot) | M | H | Content sniffing, size/page caps, sandboxed subprocess with limits, malware scan, no macro execution | AT-03, TC-RES-02, TC-SEC-10 |
| T-08 | Spoofing | Forged Telegram webhook updates | M | H | Secret header + path secret, reject before parsing, `update_id` dedupe | TC-TG-* |
| T-09 | Spoofing | Linking someone else's Telegram (token leak or replay) | M | H | Single-use 10-min hashed token bound to creator; reuse rejected; unlink from web | AT-22, AT-23 |
| T-10 | Information disclosure | Alerts sent to an old chat after unlink or account deletion | L | M | Unlink deletes `telegram_account`; outbox checks link status at send time | TC-TG-*, AT-26 |
| T-11 | Elevation | SSRF via source configuration or user-submitted URLs | M | H | SafeFetcher only; user URLs validated not fetched; admin-reviewed sources | TC-SEC-04 |
| T-12 | Tampering | Hostile job content (HTML/JS, Telegram markup injection, prompt injection into LLM) | H | M | Text rendering, escaping, LLM used only for extraction with schema validation and never for decisions; job text never mixed with user data in one prompt | TC-SEC-05, TC-PRIV-04 |
| T-13 | Information disclosure | LLM provider retains or leaks resume data | M | H | Consent, PII scrub before calls, provider with no-training/zero-retention terms, per-user calls | TC-PRIV-01, TC-PRIV-02 |
| T-14 | Information disclosure | Logs or error reports contain PII/secrets | M | M | structlog redaction, scrubbing in error tracking, tests | TC-PRIV-06 |
| T-15 | Elevation | Insider (support/admin) browses user data | L | H | Support cannot read resumes/profiles; admin break-glass with reason, audited, reviewed weekly | TC-ADM-05 |
| T-16 | Denial of service | API abuse, heavy "Run discovery" (each call can request source refreshes), upload floods | M | M | Rate limits, plan quotas, task fairness caps; refreshes coalesced per source and bounded by per-source rate limits | AT-36 |
| T-17 | Denial of service | Source outage or poisoned payload causing mass closures | M | H | Lifecycle invariant J-1, quarantine, completeness flag | AT-12 |
| T-18 | Repudiation | User disputes an action (deleted resume, stage change) | L | L | Audit events with request ids | TC-AUD-* |
| T-19 | Tampering | Supply-chain compromise of a dependency or GitHub Action | L | Critical | Lockfiles, audits, pinned actions, SBOM, review of updates | TC-SEC-09 |
| T-20 | Information disclosure | Secret committed to the public repo | M | Critical | Secret scanning in CI, pre-commit, no secrets in examples; rotation runbook | TC-SEC-01 |
| T-21 | Legal / reputation | Collecting from sources that prohibit it, or presenting robots.txt as permission | M | H | SOURCE_GOVERNANCE permission reviews; robots.txt obeyed but never treated as authorization; no bypass of logins/CAPTCHAs | AT-10, TC-SRC-02 |
| T-22 | Information disclosure | Export file intercepted or guessed | L | H | Authenticated download, random id, 7-day expiry, encrypted at rest | AT-34 |
| T-23 | Information disclosure | Self-hosted server exposed beyond localhost | L | H | Bind 127.0.0.1 by default; doctor warns on non-loopback bind | TC-MODE-* |
| T-24 | Tampering | Webhook/notification replay causing duplicate messages | M | L | Dedupe keys, `update_id` table | AT-24 |

## 5. Residual risks accepted for beta

- Rare duplicate Telegram message on a crash between provider success and commit (NOTIFICATION_SYSTEM §3); measured.
- Deterministic extraction misses unusual resume layouts; mitigated by the editable profile, not a security issue.
- Malware scanning is signature-based; sandboxed parsing is the primary control.

## 6. Abuse cases specific to a job platform

| Case | Response |
|---|---|
| Fake job reports to suppress an employer | Reports need a verified account, are rate-limited, and only hide a job for the reporter until reviewed |
| Employer suggestion spam | Verified accounts only, 10/day, admin review before anything becomes global |
| Using JobRadar as a scraping proxy | No user-triggered fetching of arbitrary URLs; collection is platform-scheduled only |
| Bulk export of the global job database via the API | Per-user read limits; pagination caps; no bulk export of global data |
