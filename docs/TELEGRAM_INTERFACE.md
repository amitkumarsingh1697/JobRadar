# JobRadar — Telegram as a First-Class Interface

Status: owner requirement of 1 Dec 2026 (mandatory). ADR-031. This document defines **what** the bot does. TELEGRAM_SETUP.md still defines how the owner's single BotFather-created bot is connected, secured, paired, rotated and tested.

## 1. Principle
Telegram and the web UI are two equal interfaces to one product. Neither is a reduced version of the other.

- **One backend.** Both interfaces call the same `application` services, with the same `Actor` authorization, audit log, database, scheduler and job engine. The bot never holds business logic. Handlers only parse input, call a service and format the result.
- **Feature parity is enforced, not hoped for** (see §6). A capability added for the web UI cannot ship without a Telegram handler or an explicit, documented web fallback.
- **One source of truth.** PostgreSQL. An action in Telegram is visible in the web UI on its next poll (≤ 10 s on open screens, ADR-014) and vice versa. There is no per-interface cache of domain state.
- **Independent operation.** The bot process, scheduler and worker run without any browser session. Alerts and commands keep working with the web UI closed.

## 2. Capability matrix (web ↔ Telegram)

| # | Capability | Telegram form | Web fallback needed? |
|---|---|---|---|
| 1.1 | Run discovery now | `/run` or "run my search now" → immediate ack, then a live progress message that is edited per stage | No |
| 1.2 | Schedules: create, modify, pause, resume, cancel | `/schedules` list with inline buttons; "every morning at 9 AM" → parsed to cron, echoed back, confirm | No |
| 1.3 | View runs (active, completed, failed, scheduled) | `/runs` paginated; tap a run for its stage table and per-source counts | No |
| 1.4 | Progress + completion/failure notifications | Outbox-driven messages; progress edits one message rather than spamming | No |
| 3.4 | Review, approve and open an application form, or save an application email as a Gmail draft; saved answers; record a submission | `/assist`, `/answers`, `/submitted` | Changing an answer: web |
| 1.8 | Check and add a careers page or job feed; list, pause, resume and remove feeds | `/addsource <link>`, `/addsource <link> add [company]`, `/feeds` | No |
| 1.7 | See and switch the AI that words documents | `/ai`, `/ai use local`, `/ai use claude` | Keys and the first agreement: web |
| 1.6 | Job round-up: on, off, how often, lowest match, reminders, send now | `/roundup` | No |
| 1.5 | Dashboard, stats, insights | `/dashboard`: text summary + a PNG chart rendered server-side (matplotlib) | No |
| 2.1 | Search, filter, rank, shortlist | `/jobs` with filter chips as inline buttons; natural language ("Java Lead roles from the last 24 hours") | No |
| 2.2 | Full job details | `/job <id>`: header card, then description sections split at paragraph boundaries into ≤ 3,500-character messages | No |
| 2.3 | Original posting + apply link | URL buttons on every job card | No |
| 2.4 | Pagination / more results | ◀ ▶ buttons, "more" | No |
| 2.5 | Scores and why included/excluded | "Why?" button → Fitness/Priority/Confidence breakdown with evidence quotes | No |
| 2.6 | Status updates (interesting, shortlist, ignore, applied, rejected…) | Buttons on job cards; `/status <id> <state>` | No |
| 3.1 | Tailored resume + cover letter | "Generate" button or "generate a tailored resume for job 123" → async with progress | No |
| 3.2 | Download documents | Sent as **DOCX file attachments** (and PDF when LibreOffice is enabled); never only a link | No |
| 3.3 | Generation status, past materials | `/materials` list, `/materials <job>` versions; re-send any version | No |
| 3.4 | Same profile + provenance rules | Same service; validator failures are reported, invalid documents are not sent | No |
| 3.5 | Edit claim profile / templates | Review and approve claims via buttons; free-text claim editing is long-form | **Yes**, for bulk editing (secure web link) |
| 4.1 | Add company by name + careers URL | "monitor this career portal: <url>" → SSRF-checked, ATS detected, vacancies listed | No |
| 4.2 | Enable, disable, prioritize, block, update companies | Buttons on company cards; `/companies` | No |
| 4.3 | Request company discovery | `/discover` with filters; results go to the suggestion queue with Approve/Reject buttons | No |
| 4.4 | Company jobs, monitoring status, last scan | Company card | No |
| 5.1 | Continuous alerts on new high-match jobs | After every run, without being asked | No |
| 5.2 | Run summaries, failures, integration warnings | Outbox notifications | No |
| 5.3 | Notification prefs, thresholds, quiet hours, frequency | `/alerts` settings menu; "only send jobs above 80" | No |
| 5.4 | No duplicate alerts | Unique `(job_id, kind)` key in `notification_sent` | No |
| 6.1 | Pipeline summary, application records | `/applications`, `/applications <id>` | No |
| 6.2 | Status, dates, notes, interviews, recruiter, follow-ups | Buttons + guided multi-step prompts (ConversationHandler) | No |
| 6.3 | History, upcoming interviews and follow-ups | `/upcoming` | No |
| 6.4 | Reminders | "remind me to follow up with Acme on Friday" → reminder row + scheduled notification | No |
| 7.x | Preferences (roles, tiers, comp floor, weights) | `/prefs` menus with validated values and an impact preview | Bulk weight tuning: optional web link |
| 7.y | Exports (XLSX/CSV) | Sent as file attachments | No |
| — | Telegram token entry, pairing, rotation, password/TOTP | **Not available in Telegram by design** (security: a stolen phone session must not be able to re-pair or rotate) | **Yes**, web UI or CLI |

"Web fallback" links use the configured web URL. On the Mac this is `http://localhost:…`; from the phone it works only if Tailscale is enabled (DEPLOYMENT.md §6). The bot says which, rather than sending a dead link.

## 3. Natural language
The owner must not need to memorize commands. Design:

1. **Deterministic parser first** for common shapes: commands, "run now", job IDs, URLs, times ("every day at 9 AM", "last 24 hours"), score thresholds, status words.
2. **Local LLM intent parser** (Ollama, ADR-016) only when (1) does not match. It must return JSON matching a closed `Intent` schema (one of a fixed list of intents, each with typed arguments). Anything that fails validation is rejected.
3. The bot **echoes the interpreted intent** ("Search: title ~ Java Lead, posted ≤ 24 h, India-eligible. Run it?") before anything that changes state, costs time or sends data out. Reads run immediately.
4. Every intent maps to exactly one application service call. The LLM never calls services, never sees secrets and has no tools (SECURITY.md §8).
5. If the LLM is unavailable, the bot says so and offers the menu. Commands always work.

## 4. Long-running work
- Every expensive action (run, discovery, materials, export) is a Celery task. The bot replies within 1 s with an acknowledgement and a task card.
- Progress is shown by **editing that one message** (stage, counts, elapsed). Edits are throttled to ≤ 1 per 3 s per message.
- Completion sends the result (top jobs, files) and a final edit. Failures say what failed, what was kept, and offer Retry.
- Cancel button on running tasks (cooperative cancellation at stage safe points).

## 5. Platform constraints and how they are handled
| Constraint | Handling | Status |
|---|---|---|
| Message text limit (4,096 chars) | Split at paragraph/sentence boundaries into ≤ 3,500-char chunks; "Show more" for very long JDs | ASSUMED limit; verify in Phase 4 |
| Callback data ≤ 64 bytes | Buttons carry a short opaque token mapped server-side to `(action, args, owner, expiry)`; expired tokens answer "this menu expired, refreshing" | ASSUMED limit; verify in Phase 4 |
| File upload limit for bots | DOCX/PDF/XLSX are far below it; larger exports fall back to a web link | Verified in Phase 0 (TELEGRAM_SETUP §1) |
| Rate limits | Outbox sender with a token bucket (≈ 1 msg/s to one chat), retry on 429 using `retry_after` | Verified guidance (Phase 0) |
| Polling and webhook are exclusive | Long polling only | Verified |
| Updates kept ≤ 24 h while the bot is offline | Missed commands older than that are lost; noted in DEPLOYMENT availability | Verified |

## 6. Parity enforcement (how "feature parity" is guaranteed)
- Each application service command is registered in a **capability registry** with: id, web route/endpoint, Telegram handler, or `telegram_fallback = "web_link" + reason`.
- A CI test fails if any registered capability has neither a Telegram handler nor a documented fallback, or if a web endpoint is not mapped to a capability.
- Contract tests run the same scenario through the API client and through the bot handler (with a fake Telegram transport) and compare resulting DB state.

## 7. Security
Unchanged from TELEGRAM_SETUP.md and SECURITY.md, plus:
- Every update is checked against the linked numeric user ID **and** private-chat type before any handler runs. Anything else gets a generic reply and an audit row.
- State-changing callbacks need a fresh server-side token (§5), so a forwarded or old button cannot replay an action.
- Destructive actions (delete schedule, block company, bulk status change) need a second "Confirm" tap.
- Messages never contain the token, pairing codes, CTC or other secrets. Logs redact message bodies by default.

## 8. Data-model additions
`application_event` (interview, call, offer, note; with datetime and timezone), `contact` (recruiter name, company, channel, notes; personal data, never sent to LLMs), `reminder` (due_at, text, job/application link, status), `notification_pref` (thresholds, quiet hours, frequency, per-kind toggles), `notification_sent` (unique `(job_id, kind)`), `tg_callback_token` (token, action, args, expires_at, used_at). Details go into DATA_MODEL.md when Phase 2/4 start.

## 9. Where this lands in the plan
- Phase 1–3 services are written interface-agnostic and registered in the capability registry from day one.
- **Phase 4** builds the bot with handlers for every capability that exists by then (runs, schedules, jobs, materials, companies, tracking, alerts, NL intents) and the parity test.
- **Phase 5** (web UI) and later phases must ship both interfaces per capability. The parity test blocks merges otherwise.

## 10. Acceptance (Phase 4/5 exit, executed from a real phone)
The owner, using only Telegram, can: start and schedule searches; monitor runs; find, inspect and filter jobs; open posting and apply links; add a company by careers URL and see its jobs; generate and receive a tailored resume and cover letter as files; update application status with notes, interviews and follow-ups; change alert thresholds and quiet hours; and receive unprompted alerts after scheduled runs with the web UI closed. Each step is recorded with timestamps in the phase report. A bot that only sends notifications or runs a few commands does not pass.
