# Telegram Bot Specification (v2)

> Merges the brief's `TELEGRAM_BOT_SPECIFICATION.md`, `TELEGRAM_COMMANDS.md` and `04-api/TELEGRAM_WEBHOOK_API.md`. Builds on the implemented bot (`interfaces/telegram/handlers.py`, 24 commands, polling, single owner) and [`docs/TELEGRAM_INTERFACE.md`](../../TELEGRAM_INTERFACE.md). Decisions: ADR-V2-007 (transport), ADR-V2-020 (parity). Requirements: PRD-TELEGRAM-*.

## 1. Modes

| | Self-hosted (today, unchanged) | SaaS |
|---|---|---|
| Bot | Owner creates via @BotFather; token entered in Settings, encrypted in DB (ADR-030) | One official JobRadar bot; token in the platform secret manager; users never create bots |
| Transport | Long polling thread | Webhook `POST /api/v2/telegram/webhook/{path_secret}` |
| Linking | Deep-link code + confirmation in the web UI with check phrase (ADR-008) | Deep-link token created by a signed-in, verified user + "Confirm" button in the bot (§2) |
| Users | Exactly one linked Telegram user; strangers refused | Many; each Telegram user linked to at most one JobRadar account at a time |
| Commands | v1 set + v2 set (§4) | v2 set; self-hosted-only commands hidden |

Both modes share one `Dispatcher` (application services, same authorization), so behaviour is identical apart from transport and linking.

## 2. Account linking (SaaS)

```mermaid
sequenceDiagram
    actor U as User
    participant W as Web app
    participant API
    participant DB
    participant T as Telegram
    participant B as Bot webhook (API)
    U->>W: Settings → Telegram → Connect
    W->>API: POST /integrations/telegram/link-token (Idempotency-Key)
    API->>DB: revoke older unused tokens, insert telegram_link_token(hash, expires 10 min)
    API-->>W: deep_link t.me/<bot>?start=lnk_xxx, QR
    U->>T: open link → /start lnk_xxx
    T->>B: update (secret header)
    B->>DB: telegram_update(update_id) insert-or-skip
    B->>DB: find token by hash, status=issued, not expired → status=claimed, store tg user/chat
    B->>T: "Link this Telegram account to the JobRadar account d***@example.com?" [Confirm] [Cancel]
    U->>T: Confirm
    T->>B: callback_query (lk:ok:<token_id>)
    B->>DB: same tg user as claimer? token claimed & unexpired? → telegram_account insert, token confirmed
    B->>T: "Connected. You'll get alerts per your settings. /help"
    B->>DB: audit telegram.linked, notification to web (in-app)
```

Failure handling:

| Case | Behaviour |
|---|---|
| Expired token | Bot: "This link expired. Create a new one in JobRadar → Settings → Telegram." Token → `expired`. |
| Reused token (already confirmed/claimed by another Telegram user) | Bot: "This link was already used." No details. Audit `telegram.link_reuse_attempt`. |
| Unknown/malformed token | Same generic message as reused; rate-limit per Telegram user (5/hour). |
| Telegram user already linked to another JobRadar account | Bot: "This Telegram account is linked to another JobRadar account. Disconnect it there first (or send /disconnect here)." No email shown for the other account. |
| JobRadar account already linked to a different Telegram user | Confirming replaces the old link: old `telegram_account.unlinked_at` set, old chat gets "This JobRadar account was connected to another Telegram account." |
| Multiple JobRadar accounts, one person | Allowed, but each Telegram user can link to one account at a time (unique partial index). |
| Disconnected (`/disconnect` or web) | `unlinked_at` set; pending notifications for that channel `suppressed`; bot replies with re-link instructions. |
| User blocked the bot | Send returns 403 "bot was blocked by the user" → `telegram_account.delivery='blocked'`, notifications `suppressed`, web shows "Telegram blocked — unblock the bot and press Test". Not an error alert. |
| Chat not found / deactivated | Same as blocked with `delivery='chat_not_found'`. |
| Telegram API failure (5xx, network) | Notification `retrying` with backoff (NOTIFICATION_SYSTEM §4). Webhook handler still returns 200 after recording the update to avoid redelivery storms; processing retried from the `task` queue. |
| Opt-out of Telegram alerts | `notification_preference(channel=telegram).enabled=false`; commands keep working. |
| Account deletion | Final message, then `telegram_account` deleted (DATA_RETENTION §4). |

Self-hosted linking keeps ADR-008 (web confirmation with check phrase), because there the web session proves ownership of the only account and the bot is private.

## 3. Webhook API

`POST /api/v2/telegram/webhook/{path_secret}`

- `path_secret`: 32 random bytes base64url, from configuration; registered with Telegram `setWebhook` together with `secret_token` (1–256 chars, `A-Za-z0-9_-`).
- Verification: request must carry header `X-Telegram-Bot-Api-Secret-Token` equal to the configured `secret_token` (constant-time compare) **and** the path secret must match; otherwise `401` with no body. Optional defence: accept only Telegram's published source IP ranges at the edge.
- Body: Telegram `Update` JSON (≤ 1 MiB; larger → 413).
- Idempotency: `INSERT INTO telegram_update(update_id) ON CONFLICT DO NOTHING`; if it already exists, return `200 {}` without processing (Telegram redelivers on non-2xx/timeouts).
- Processing: handlers that respond within 2 s answer inline; anything slower (run discovery, digests) enqueues a task and replies "Working on it…", then edits the message with the result (existing progress-message pattern).
- Response: always `200 {}` for authenticated, well-formed updates, including those that fail business validation (the user gets an error message in chat).
- Rate limits: platform-wide send limiter (≈ 25 messages/s to stay under Telegram's ~30/s broadcast guidance), per-chat ≥ 1 s between messages (existing `SEND_GAP_S=1.05`), 429 `retry_after` honoured.

Example update and the resulting action:

```json
{ "update_id": 900000123,
  "message": { "message_id": 55, "date": 1770288000,
    "from": { "id": 123456789, "is_bot": false, "first_name": "Dev", "language_code": "en" },
    "chat": { "id": 123456789, "type": "private" },
    "text": "/start lnk_q3V9xY2kP0aZ8mN4tR6wB1cD",
    "entities": [ { "offset": 0, "length": 6, "type": "bot_command" } ] } }
```

Group chats: the bot refuses to operate in groups/channels ("JobRadar works in private chats only") because job data is personal.

## 4. Commands (v2 canonical list)

Command names: short, lowercase, Telegram-valid (`[a-z0-9_]{1,32}`). `BotCommand` list registered per language. Self-hosted-only commands keep their v1 names.

| Command | Purpose | Inline actions | Web equivalent | Mode |
|---|---|---|---|---|
| `/start [token]` | Welcome; link account when a token is present | Confirm / Cancel | Settings → Telegram | both |
| `/help` | Command list and tips | — | Help | both |
| `/status` | Dashboard: new matches by role section, last digest, source freshness, alerts paused? | Open sections | Dashboard | both |
| `/today` | Today's new matches (digest now), grouped by role section | Section buttons, page ◀ ▶ | Discover (new) | both |
| `/top [n]` | Best open matches (default 5, max 10) | Save / Applied / Why / Not for me | Discover sorted by rank | both |
| `/roles` | My role sections with counts | Open section | Role sections | both |
| `/role <name>` | Jobs in one role section | Filter, page | Discover section | both |
| `/filter` | Interactive filters: country, remote, salary band, min match band | Toggle buttons, Apply | Filter bar | both |
| `/search <text>` | Full-text search with my match overlay (alias: `/jobs`) | Page | Search | both |
| `/discovery` | Run discovery: fetch new jobs (self-hosted: collect configured sources now; SaaS: re-match and coalesced refresh of followed employers' sources; quota) | — | Jobs → Run discovery | both |
| `/refresh` | Re-check configured sources for updates to known jobs | — | Jobs → Refresh | both |
| `/job <ref>` | One job card | Save / Applied / Why / Open link | Job detail | both |
| `/why <ref>` | Requirements with match status and the match explanation | — | Job detail → Job details | both |
| `/listings <ref>` | Every posting of a job: source, link, location, first seen, last verified | Open link | Job detail → Also posted | both |
| `/saved` | Saved jobs | Unsave / Applied | Saved jobs | both |
| `/save <ref>` / `/unsave <ref>` | Save / unsave | — | Save button | both |
| `/applied <ref>` | Mark applied (creates application, stage applied) | Set follow-up | Tracker | both |
| `/apps [stage]` | Application tracker (alias `/applications`) | Change stage | Applications | both |
| `/stage <ref> <stage|outcome>` | Change stage/outcome | — | Stage menu | both |
| `/profile` | Profile summary: headline, top skills, roles, countries, salary floor | Open web to edit | Profile | both |
| `/resume` | Resume status; send a file to upload a new resume | — | Resumes | both |
| `/changes` | Suggested profile changes from the latest resume, one at a time | Accept / Reject | Profile → review changes | both |
| `/skill add|remove <name>`, `/floor <amount> <currency>`, `/country add|remove <code>` | Quick profile edits | — | Profile editor | both |
| `/review [category]` | Review queue: needs my decision, needs verification, system issue, awaiting response | Open / Done | Home → Review queue | both |
| `/companies [following|blocked|discovered]` | Companies with hiring locations and open roles | Follow / Block / Openings | Companies | both |
| `/company <name>` | One company: careers page, locations, roles, open jobs | Follow / Block | Company page | both |
| `/follow <name>` / `/block <name>` | Follow or block a company | — | Companies | both |
| `/addcompany <name> <careers URL>` | Add a company (self-hosted: validated and added; SaaS: suggestion) | — | Companies → Add | both |
| `/findcompanies` | Find relevant companies from hiring activity (alias `/discover` in self-hosted, its v1 name) | — | Companies → Find companies | both |
| `/alerts` | Notification settings: instant/daily/weekly, min band, quiet hours, per-day cap | Toggles | Settings → Notifications | both |
| `/digest daily|weekly|off [HH:MM]` | When my digest is delivered (a personal notification rule, not a discovery schedule) | — | Settings → Notifications | both |
| `/quiet HH:MM-HH:MM` | Quiet hours | — | Notification settings | both |
| `/pause [1d|1w|off]` / `/unpause` | Pause / resume all alerts | — | Pause alerts | both |
| `/settings` | Account settings summary + link to web for sensitive changes | — | Account | both |
| `/disconnect` | Unlink this Telegram account (alias `/unlink`) | Confirm | Settings → Telegram | both |
| `/run`, `/runs`, `/schedules`, `/materials`, `/docs`, `/reviewed`, `/assist`, `/prefs`, `/sheet`, `/emails`, `/email`, `/gmail` | v1 commands, unchanged; Operations-layer commands (`/runs`, `/schedules` for discovery runs and system jobs, `/gmail`) stay available to the owner (ADR-V2-023) | as v1 | as v1 | self |

`/companies`, `/company` and `/addcompany` keep their v1 names and gain the v2 behaviour above; `/discover` remains a self-hosted alias of `/findcompanies`.

**Web-only by design (documented exceptions, ADR-V2-020):** long-form profile editing such as rewriting experience entries (the bot handles resume upload, suggested-change review and quick edits, and links to the web page for the rest), password/email changes, account export and deletion (re-authentication), admin console.

Natural-language input (ADR-031) remains a later enhancement: plain text that is not a command is treated as `/search <text>` and the bot says so.

## 5. Callback data

≤ 64 bytes, format `<verb>:<arg>` with short refs resolved **within the caller's scope** (existing `application/refs.py` pattern): `sv:<ref>` save, `us:<ref>` unsave, `ap:<ref>` applied, `wy:<ref>` why, `nf:<ref>` not for me, `pg:<view>:<page>` paging, `f:<facet>:<value>` filter toggle, `lk:ok:<token_id>` link confirm. Every callback is answered (`answerCallbackQuery`) within 10 s; state-changing callbacks use `callback_query.id` as the idempotency key so double taps do nothing twice.

## 6. Message design

Job card (HTML parse mode, escaped):

```text
<b>Senior Backend Engineer (Java)</b> — Example Payments GmbH
📍 Berlin, Germany · Hybrid
💶 €85k–105k / year base (source) · ≈ $92k–114k / year (approx. conversion) · employer disclosed
🎯 Match: Strong (84) · high confidence
🛂 Eligibility: issue — requires 10+ years (you have 8)
✅ Java, Spring Boot, Kafka, PostgreSQL
⚠️ Missing: Go (required) · Sponsorship not mentioned
🗓 Posted 3 Feb · First seen 3 Feb · Verified 5 Feb
🔁 Also posted 1 more time · /listings 12
[Apply on employer site] [Save] [Applied] [Why?] [Not for me]
```

Salary lines come from the same shared formatter as the web app (PRD-SALARY-009), so text is identical.

Rules: ≤ 4,096 characters per message (Telegram limit) — cards are ≈ 500 chars; digests send at most 10 cards per message group (header message + one message per card, or a compact list of 10 with "Open" buttons, user's choice), then "Show more" pagination; per-user cap per day (default 30 alert cards) and quiet hours honoured; remote scope always shown ("Remote · Scope not stated"); salary shows "Not disclosed" explicitly; links point to the employer's application page when known (`apply_url_kind=employer_ats|employer_site`), else to the JobRadar job page.

Digest header:

```text
JobRadar daily digest — 5 Feb
14 new matches: Backend Engineer 9 · Engineering Manager 3 · AI Engineer 2
Freshness: 412 employer sources checked in the last 24 h (3 delayed)
```

## 7. Parity registry (ADR-V2-020)

`capabilities.py` lists each capability → web route → API endpoint → Telegram command or documented exception. `TC-TG-12` fails CI when a capability lacks one of the three.
