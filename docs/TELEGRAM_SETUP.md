# JobRadar — Telegram Integration: Setup, Secure Linking, Testing and Recovery

Audience: the owner, starting from a clean install. Nothing here requires changing application code. Phase 0 status: **design and draft guide**. Each step is marked *(verify in Phase 4/5)* until it has been run end to end. No step has been run yet.

Revised 2026-12-01 to match the owner's integration requirements: the token is entered in Settings, validated, and stored encrypted.

## 0. Scope: what JobRadar does and does not do
- **The owner** creates **exactly one** bot by hand with the official **@BotFather** and copies its Bot API token. That is the only manual Telegram step.
- **JobRadar never creates, registers or generates bots.** It never talks to BotFather and never asks for more than one bot.
- **JobRadar integrates with that existing bot.** It accepts the token in Settings → Integrations → Telegram, validates it against the official Bot API (`getMe`), stores it encrypted, runs the bot with long polling, pairs the owner's numeric Telegram user ID, and provides status, test, disconnect, reconnect and token-rotation controls.
- No bot token and no Telegram user ID is hard-coded anywhere. Both are runtime configuration.

## 1. Facts this design relies on

| Fact | Status | Source |
|---|---|---|
| A bot receives updates either by `getUpdates` long polling or by a webhook. The two are mutually exclusive, and polling does not work while a webhook is set. | Verified 2026-11-30 | core.telegram.org/bots/api, bots/faq |
| `getMe` returns the bot's own identity (id, username) and checks the token | Long-standing Bot API method; exact response fields to be confirmed in Phase 4 | core.telegram.org/bots/api |
| Deep-link `/start` parameter: characters `A-Z a-z 0-9 _ -`, at most 64 characters | Verified | bots/features |
| Bots can send files up to 50 MB and download files up to 20 MB | Verified | bots/faq |
| Send no more than about one message per second per chat; exceeding limits returns 429 | Verified | bots/faq |
| BotFather can issue a new token for an existing bot (`/token`); the old one stops working | Verified (summary of the features page) | bots/features |
| Regenerating a token keeps the same bot account (same bot user ID and username), so users who already started the bot stay reachable | **Assumed**; confirmed in Phase 4 by comparing `getMe.id` before and after | — |
| A bot can message a user only after that user has pressed Start | Start button verified; "cannot message first" **assumed** from long-standing behaviour | bots/features |
| Text limit 4096 characters; `callback_data` 1–64 bytes | **Assumed** | confirm in Phase 4 |
| Bot API 10.5 (2026-11-22). python-telegram-bot 22.8 may lag new features; JobRadar uses only long-standing methods (`getMe`, `deleteWebhook`, `getUpdates`, `setMyCommands`, `sendMessage`, `sendDocument`, `answerCallbackQuery`, `editMessageText`, `leaveChat`) | Verified | core.telegram.org/bots/api, PyPI |

## 2. How the token is protected

```mermaid
sequenceDiagram
  actor O as Owner (browser, signed in)
  participant API as JobRadar API
  participant TG as api.telegram.org
  participant DB as PostgreSQL
  participant BOT as bot process
  O->>API: POST /integrations/telegram/token {token} + password re-check + CSRF
  API->>API: format check, rate limit, request body never logged
  API->>TG: getMe (token in memory only)
  TG-->>API: bot id, username, first_name (or 401)
  API->>DB: store AES-256-GCM ciphertext(token), nonce, key_id, fingerprint, bot identity, config_version+1, audit_event
  API-->>O: 200 {bot_username, bot_id, fingerprint, status:"connecting"} (token never returned)
  BOT->>DB: sees config_version changed (poll every 5 s / LISTEN)
  BOT->>BOT: decrypt in memory, stop old poller, deleteWebhook, setMyCommands, start getUpdates
  BOT->>DB: status=connected, heartbeat
```

| Control | Detail |
|---|---|
| Write-only secret | Entered once in a password-type field. No API response, page, export, log or error ever contains it. The UI shows only bot identity and a fingerprint: the first 8 hex characters of HMAC-SHA256(server key, token). The fingerprint lets you recognise a token without revealing it. |
| Encryption at rest | AES-256-GCM with a random 96-bit nonce per write, using the data key `JR_DATA_KEY`. That key is a Docker secret file on the host, created by `jobradar secrets init`, and is **not** stored in the database. A stolen database dump or backup alone does not reveal the token. Each ciphertext carries a `key_id` so the data key can be rotated (`jobradar secrets rotate-data-key` re-encrypts). |
| Who can decrypt | **Only the `bot` process** at runtime. The API decrypts nothing: it validates the plaintext from the request once and then encrypts it. The worker never holds the token. Notifications go into a `notification` outbox table and the bot process sends them. Only one long-running process ever has the token in memory. |
| Setting it | Signed-in owner only. Requires re-entering the password (and the TOTP code if enabled) within the last 5 minutes. Requires CSRF. Rate limit: 5 attempts per hour. Every attempt is written to `audit_event` with outcome (`saved`, `invalid_token`, `network_error`) and never with the value. |
| Logging | Request-body logging is off for this route. The `httpx`, `httpcore` and `telegram` loggers are set to WARNING because httpx logs request URLs, and Bot API URLs contain `/bot<token>/`. A redaction processor masks anything matching `\d{6,}:[A-Za-z0-9_-]{30,}`. Tests assert that the value never appears in logs, error envelopes, audit details, OpenAPI examples or run logs. |
| Transport | Browser → API over HTTPS (Tailscale Serve certificate). API/bot → Telegram over HTTPS. |
| Error messages | Generic: "Telegram rejected this token" or "Could not reach Telegram, try again". They never echo the token. |
| Headless/CLI path | `jobradar telegram set-token` reads the token from hidden stdin and uses the same validate → encrypt → store service. It exists for Phase 4 (before the web UI) and for recovery. It is not a second storage location. |

## 3. Part A — Create your bot with BotFather (owner, about 3 minutes, done once)
1. In Telegram, open **@BotFather**. Check the verified badge and the exact handle.
2. Send `/newbot`. Choose a display name (e.g. "JobRadar") and a username ending in `bot` (e.g. `amit_jobradar_bot`).
3. BotFather replies with the token (looks like `123456789:AA…`). Treat it like a password: don't share it or paste it anywhere except JobRadar's Telegram settings page.
4. Recommended in BotFather (`/mybots` → your bot → Bot Settings): **Allow Groups → off.** JobRadar works only in a private chat with you and leaves any group it is added to.
5. You do not need to set commands, a description or a webhook in BotFather. JobRadar sets commands on connect and removes any webhook.

## 4. Part B — Connect the bot in JobRadar
*(verify in Phase 5; the CLI equivalent is in Phase 4)*
1. Sign in to JobRadar → **Settings → Integrations → Telegram**. Status: "Not configured".
2. Click **Connect bot**, paste the token, enter your password, click **Validate & save**.
3. JobRadar calls `getMe`.
   - **Valid:** the page shows "✅ @amit_jobradar_bot (id 123456789) · fingerprint 3a9c51e2 · Connecting…". Within about 10 s it changes to **Connected · polling**.
   - **Invalid:** "Telegram rejected this token. Copy it again from BotFather." Nothing is stored.
   - **Network error:** "Could not reach Telegram." Nothing is stored. Retry.
4. The bot process picks up the new configuration **without a container restart**. It runs `deleteWebhook` (keeping pending updates) so polling works, sets the command list with `setMyCommands`, and starts `getUpdates` long polling with `allowed_updates=["message","callback_query","my_chat_member"]`.
CLI equivalent: `docker compose exec api jobradar telegram set-token`, then `jobradar telegram status`.

## 5. Part C — Link your Telegram account (secure pairing)
The bot trusts nothing in a message. Only one numeric Telegram user ID is authorized: the active `telegram_account` row (`telegram_link` before migration 0014). That row is created only when **both** of these happen:
(1) the person on Telegram presents a fresh single-use pairing code that JobRadar showed only in the signed-in UI or the host CLI; and
(2) the owner confirms that exact Telegram account in the signed-in UI or CLI. They see its name, numeric ID and a check phrase.
Usernames are never used for authorization.

### C1. Web flow
1. **Settings → Integrations → Telegram → Link my Telegram account** (password re-check if the session is older than 15 minutes).
2. JobRadar issues a pairing code. It is 128 random bits, base64url (22 characters), valid for **10 minutes**, single use, stored only as a SHA-256 hash, and never logged. Issuing a new code revokes older unconfirmed codes. The page shows a **deep link and QR code** (`https://t.me/<bot_username>?start=<code>`), the fallback `/start <code>`, and a countdown.
3. On your phone, open the link and tap **Start**. The bot marks the code `claimed` by your numeric user ID and replies: "Pairing request received. Confirm in JobRadar. Check phrase: **amber-falcon-42**." Nothing is authorized yet. An invalid, expired or used code gets one generic reply and counts toward rate limits.
4. The page changes to: "Telegram account **Amit K** · ID **123456789** · check phrase **amber-falcon-42** wants to link." → **Confirm** or **Reject**.
5. On Confirm, JobRadar creates the `telegram_account` row and an `audit_event`, the bot sends "✅ Linked to JobRadar", and the setup checks (Part D) run.

### C2. CLI flow (Phase 4 and recovery)
`docker compose exec api jobradar telegram pair` prints the link and QR and waits for the claim. It then shows the name, ID and check phrase and asks "Link this account? [y/N]". It uses the same `PairingService`. Shell access to the host is the owner's credential.

### Pairing protections
| Control | Value |
|---|---|
| Code | 128-bit, 10 min, single use, hashed at rest, never logged |
| Claim attempts | 5 per Telegram user per 15 min, 20 per hour globally, then `/start` payloads are ignored for 1 h |
| Code issuance | 5 per hour |
| Confirmation | Always required in the authenticated UI or CLI |
| Existing link | A new confirmed link replaces the old one atomically, and the old account is told it was unlinked |

## 6. Part D — Connection status and setup checks
The Settings page shows:
- **Bot**: status (`not_configured`, `connecting`, `connected`, `invalid_token`, `unreachable`, `conflict`, `disconnected`), bot username and ID, fingerprint, connected since, last `getUpdates` heartbeat, last error (generic text).
- **Linked account**: name snapshot, numeric ID, linked at, last interaction. Delivery status `ok` or `unreachable` (the user blocked the bot).
- **Run checks** (also `jobradar telegram check`):
  1. Token valid (`getMe` returns the stored bot ID)
  2. No webhook set and polling active (heartbeat < 60 s)
  3. Linked user present
  4. **Send test notification** delivered (message ID recorded)
  5. `/help` received from the linked user
  6. `/status` received from the linked user
  7. Test document delivered (CSV under 1 KB)
  Each item shows pass or fail with a fix-it hint.

## 7. Part E — Disconnect, reconnect, rotate
| Action | What happens | Link with your user ID |
|---|---|---|
| **Disconnect** (button, confirm) | The bot stops polling. The stored encrypted token is **deleted** (`config_version+1`, audit). Status becomes `disconnected`. Pending notifications stay queued for 24 h, then are marked expired. | Kept, but inactive until reconnected |
| **Reconnect** | Same as Part B: paste the token, validate, save. If `getMe.id` equals the previously linked bot's ID, the existing link resumes. If it is a **different bot**, JobRadar warns "This is a different bot (@new_bot). Your link will be reset and you must pair again", because a new bot cannot message you until you press Start. | Kept for the same bot; reset for a different bot |
| **Rotate token** | 1) In BotFather: `/mybots` → your bot → **API Token** → **Revoke current token** (or `/token`), and copy the new token. *(Exact menu labels to be confirmed in Phase 4.)* 2) In JobRadar: **Rotate token**, paste the new one, password check. 3) JobRadar validates it with `getMe` and requires the **same bot ID**; a different bot is refused here (use Disconnect → Reconnect for that). 4) It encrypts and swaps the token atomically. The bot hot-reloads within about 10 s. 5) The run checks start automatically. | Kept |
| **Unlink account** (web, `/unlink` in Telegram, or `jobradar telegram unlink`) | `telegram_account.unlinked_at` set. From then on that user is treated as a stranger. | Removed; pair again to relink |
When to rotate: if the token was ever exposed, if someone else had access to the host, or routinely (e.g. yearly). Rotation in BotFather invalidates the old token immediately, so a leaked token is useless after step 1 even before JobRadar is updated.

## 8. Part F — Daily use
- After each run: a summary (run ID, new/eligible counts, source health, errors, LLM cost), then paginated top jobs with **Shortlist · Applied · Skip · Materials · Open** buttons.
- Every command and callback checks that the sender is the linked numeric user ID. The callback query ID is the idempotency key, so a double tap changes status only once.
- Files (tracker XLSX, materials DOCX) are sent when under 50 MB. Otherwise JobRadar sends a link to the web UI (login required).
- Sending is queued at ≤1 message/second per chat and honours 429 retry delays. Progress updates edit one message instead of sending many.
- Strangers get "This is a private bot." once per 10 minutes and never any data.

## 9. Part G — Commands
`/run` · `/search <text>` (echoes the interpreted filters and asks for confirmation if ambiguous) · `/schedule` · `/schedule add <preset|cron> [tz]` · `/schedule pause|resume|delete <id>` · `/status` · `/top [n]` · `/sheet` · `/job <id>` · `/materials <id>` · `/shortlist|/applied|/skip|/interview|/rejected <id>` · `/prefs` · `/prefs set <key> <value>` (validated, confirm) · `/addcompany <careers url>` (proposes only) · `/stats` · `/help` · `/unlink` · `/start <code>` (pairing only).
A bare URL starts manual intake after SSRF validation and a confirmation button. Token management and pairing are **not** available in Telegram, by design. They require the web UI or CLI.

## 10. Part H — Troubleshooting
| Symptom | Likely cause | Fix |
|---|---|---|
| "Telegram rejected this token" | Copied incompletely, or the token was revoked | Copy again from BotFather (`/mybots` → API Token) and paste |
| Status `conflict` | Another program is polling the same bot (an old JobRadar copy, a script, another server) | Stop the other program, or rotate the token so only JobRadar has it |
| Status `connected`, but the bot is silent | A webhook was set by another tool | Click **Reconnect polling** (runs `deleteWebhook`) or restart the bot container |
| `/start <code>` says "not valid" | Expired (10 min), already used, or replaced by a newer code | Create a new code |
| Pairing blocked | Rate limit | Wait 1 h, or run `jobradar telegram reset-limits` |
| Delivery `unreachable` (403) | You blocked the bot or deleted the chat | Unblock the bot and send `/start`. The status clears after the next successful send. |
| Notifications delayed | 429 rate limiting or a backlog | Runs → notification log. Each message retries 3 times, then is marked failed without failing the run. |
| Bot down | Container crash or host restart | `restart: unless-stopped`. On start, the bot decrypts the token from the DB and resumes. Pending notifications from the last 24 h are delivered once; older ones are summarised. |
| `JR_DATA_KEY` lost or changed | The token cannot be decrypted | Status `invalid_token` (decrypt failure). Re-enter the token in Settings. Nothing else is affected except other encrypted secrets (Gmail token, TOTP), which also need re-entry. |
| No web access | — | CLI: `jobradar telegram status | set-token | disconnect | unlink | pair`, `jobradar owner reset-password` |

## 11. Part I — Automated tests required (Phase 4/5)
- **Token handling:** a valid token is stored only as ciphertext (DB row inspection). API responses never contain it (contract test over every Telegram endpoint). Invalid or network-error paths store nothing. Password re-check and CSRF are enforced. The 5/hour limit applies. The value is absent from logs, audit and error envelopes, including httpx debug output. A wrong `JR_DATA_KEY` gives `invalid_token`, not a crash.
- **Hot reload:** changing `config_version` makes the bot stop the old poller and start a new one with no duplicate pollers; the old token is no longer used.
- **Rotation:** same bot ID accepted and link kept; different bot ID refused on rotate and causes a link reset on reconnect.
- **Disconnect:** polling stops, ciphertext deleted, notifications queue and then expire.
- **Authorization:** every command and callback from a non-linked user is rejected without data (parametrised over all handlers).
- **Pairing:** valid claim is pending until confirmed; expired, reused and revoked codes; reject path; brute-force limits; relink replaces atomically.
- **Restart recovery:** pending notifications delivered exactly once after a bot restart.
- **Idempotent callbacks:** the same callback query ID twice produces one status event.
- **Send rate:** ≤1 msg/s per chat; 429 retry delays honoured.
- **Groups:** the bot leaves groups and never answers in them.
- All of these run against a fake Bot API server (PTB `base_url` pointed at a local stub). CI never calls real Telegram. One manual end-to-end check with the owner's real bot is part of the Phase 4/5 acceptance report.

## 12. Definition of done
From a clean install, without touching code: the owner creates one bot in BotFather, pastes the token in Settings, sees the bot identity and **Connected**, pairs their account, passes all Part D checks, receives a test notification, uses the documented commands, and can disconnect, reconnect and rotate the token. The phase report will list each step as verified or not, with evidence.
