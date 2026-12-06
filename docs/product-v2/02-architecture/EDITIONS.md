# Editions: Personal (self-hosted) and SaaS

Status: **Confirmed** (DEC-12, DEC-05, 6 Dec 2026). One codebase, two editions, selected by `JR_MODE` (ADR-V2-002). This page is the boundary of record: if a feature is not listed for an edition, it is not in that edition.

## 1. Feature boundary

| Capability | Personal / self-hosted (`self_hosted`) | SaaS (`saas`) |
|---|---|---|
| Job discovery, matching, feed, search, applications | Yes | Yes |
| Resume upload and profile | Yes (plus the existing YAML claim profile) | Yes |
| Telegram | Owner's own BotFather bot, long polling | One official, centrally operated JobRadar bot, webhook; linking by single-use deep link |
| AI | Local Ollama ($0) | Paid provider only after approval (DEC-01); deterministic otherwise |
| Gmail sync (read-only) | **Yes — preserved** | **No** (not offered, no Google scopes requested) |
| Apply assist (fills forms; owner presses Submit) | **Yes — preserved** | **No** |
| Claim-cited tailored resumes and cover letters | Yes | No at launch (later decision) |
| Accounts | One owner | Registration, verification, reset, sessions |
| Plans and limits | Unlimited | One free `beta` plan with fair-use limits (DEC-07) |
| Admin console | Owner is admin | Admin/support roles via CLI |
| Cost | $0 | Within ₹5,000/month until approved otherwise (DEC-06) |

## 2. Enforcement

1. **Capability registry** (`application/capabilities`) declares each feature's editions. API routes, SPA navigation, onboarding steps and bot commands read it; a SaaS request to a personal-only endpoint returns `404 not_available_in_mode` (PRD-MODE-005, TC-MODE-06).
2. **No Gmail scopes in SaaS.** The Google OAuth client and Gmail settings are not loaded in `saas`; the SaaS onboarding (SCR-03..SCR-08) has no Gmail or apply-assist step.
3. **No browser automation in SaaS.** Playwright is a main dependency today (`backend/pyproject.toml`); v2 moves it to an optional `personal` extra so the SaaS image does not include it, and the apply-assist service refuses to start in `saas`.
4. **CI keeps both.** The existing Gmail, apply-assist and materials test suites run in `self_hosted` mode on every PR (TC-MODE-04), so v2 work cannot break them silently.

## 3. Configuration separation

| Concern | Personal | SaaS |
|---|---|---|
| Settings source | `backend/.env` and `data/` on the owner's Mac | Environment variables from the platform; no `.env` files in images |
| Secrets | `data/secrets/` (data key, Gmail client JSON, bot token encrypted in DB) | Secret manager; separate secrets per environment (dev, staging, production) |
| Profile data | `data/profile/*.yaml` (never committed) | Database only, per user |
| Brand | Defaults (JobRadar) | `JR_BRAND_NAME`, `JR_BRAND_URL`, `JR_BRAND_SUPPORT_EMAIL`, `JR_BRAND_BOT_USERNAME`, `JR_BRAND_LOGO_PATH` (PRD-MODE-006; public `GET /api/v1/brand`) |
| Database | Local PostgreSQL in Docker | Managed PostgreSQL |

A personal configuration value is never read in SaaS mode and vice versa; `bootstrap.py` validates at start-up that no personal-only setting (for example a Gmail client file path) is present when `JR_MODE=saas`.

## 4. Changing the boundary

Moving a personal-only feature into SaaS is a new owner decision. Gmail would also need Google's restricted-scope verification and an annual security assessment; apply assist would need a design that does not run a browser on our servers.
