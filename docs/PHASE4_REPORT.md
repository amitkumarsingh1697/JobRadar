# Phase 4 report: web API, scheduler, Telegram

**Status:** built, tested in CI and deployed on the owner's Mac on 2026-12-01.

- The web server runs at `http://127.0.0.1:8765` and starts at login through launchd.
- The scheduler runs inside the server.
- The Telegram bot is built. Its end-to-end check needs the owner's own BotFather token, so it is listed under "Owner steps" until the owner has done it.

## What was built

| Area | What it does | Where |
|---|---|---|
| Web API | `/api/v1` with owner sign-in. Details in the next table. | `interfaces/api/app.py`, `application/auth.py` |
| Scheduler | Schedules and their events, with a small PostgreSQL scheduler. Details below. | `application/schedules.py` |
| Worker | Runs scheduled and queued work in the background. Details below. | `application/worker.py` |
| Auto-start | `jobradar service install` writes a per-user launchd agent (`com.jobradar.server`): it starts at login, restarts the server if it exits (30 s throttle), and logs to `data/server.log`. No admin rights are needed. | `interfaces/cli/launchd.py` |
| Telegram | Integration with the owner's own bot, which JobRadar never creates. Details below. | `application/telegram.py`, `interfaces/telegram/`, `infrastructure/telegram/client.py`, `infrastructure/crypto.py` |
| Alerts | A notification outbox. Details below. | `application/notifications.py` |
| Eligibility | New rules for remote roles limited to one region, and for duplicate postings. Details below. | `domain/eligibility.py`, `RunService.list_jobs(group=True)` |

### Web API

**Sign-in and sessions**

- The password is scrypt-hashed and is set only from the host shell.
- Sessions use a 256-bit opaque cookie, HttpOnly and SameSite=Strict, and only its SHA-256 is stored.
- A session ends after 7 days idle or 30 days in total.
- Failed sign-ins are rate limited.

**Protection on every request**

- Every write needs a double-submit CSRF token and a same-origin `Origin`.
- Strict security headers, including a CSP that allows no inline scripts.
- Errors come back in one envelope with a request id.

**Endpoints**

- Jobs, tracker, runs, companies, preferences and schedules.
- Background tasks for discovery and for materials.
- The Telegram integration.

### Scheduler

- Schedules and their events are stored in `schedule` and `schedule_event`.
- A schedule is a preset or a 5-field cron expression with an IANA timezone, so it is DST-safe. It may run at most every 30 minutes.
- Due slots are claimed with `FOR UPDATE SKIP LOCKED`.
- Slots missed while the Mac slept collapse into one catch-up run.
- There are two defaults: job search every 6 hours, and company discovery on Sundays at 7 AM, both in India time.

### Worker

- Only one scheduler is active, enforced by a PostgreSQL advisory lock.
- Job search, company discovery and document generation each run in their own lane.
- At start, runs left "running" by a crash are marked failed.
- Tasks can be followed at `/tasks/{id}`.

### Telegram

**The token**

- The owner creates exactly one bot in @BotFather. JobRadar never creates, registers or generates bots.
- The token is checked with `getMe` and stored with AES-256-GCM. The data key lives outside the database, in `jobradar secrets init`.
- It is never returned, logged or audited; only an 8-character fingerprint is shown.
- It can be rotated (same bot only) or disconnected.

**Pairing**

- A single-use 128-bit code is shown only to the signed-in owner. It is hashed and expires in 10 minutes.
- The owner confirms the claimed account in the CLI or the web page.

**Who the bot answers**

- Private chats only. It leaves any group.
- Only the linked numeric user id gets an answer.
- Buttons are idempotent.

**Commands** cover status, runs, jobs, reasons, tracker statuses, materials sent as DOCX, schedules, companies, discovery, preferences, an XLSX export and pasted links.

### Alerts

- After each run the owner gets a summary, plus a card for each new job at or above `alerts.min_priority`: 70 by default, at most 10 per run.
- Each alert is sent once. Failed sends are retried, and a 429 response is honoured.
- Alerts expire after 24 hours.

### Eligibility

- A remote role tied to one region is excluded for India. That covers a location like "Remote, USA" or "Canada (Remote)", or a location line in the description such as "Headquarters: Remote, USA", "US - Remote Eligible" or "remote within the United States".
- Any mention of India still wins.
- Listings fold postings with the same company and title, such as Wrike "Staff Software Engineer", into one entry with "+N similar".
- The scoring version is now 2.4.0.

## Tests

- **855 tests pass** (609 at the end of Phase 3).
- ruff, mypy `--strict` and import-linter's 4 contracts are clean.
- Nothing in CI calls Telegram or a job site.

New test areas:

**Scheduler**

- Presets.
- Bad and too-frequent cron expressions.
- Bad timezones, including path-like values.
- India-time and DST previews.
- Claiming, catch-up, overlap and failure events.
- Leader exclusivity.
- Crash recovery.

**API**

- CSRF, 401, 422 and 404 on every new route.
- SQL-like and script-like inputs.
- Unsafe company URLs: loopback, private addresses, `file:` and `javascript:`.
- `HEAD /`.

**Telegram**

- The token never appears in DB rows, the audit log, responses, OpenAPI or error text.
- Bad and rejected tokens store nothing.
- Rate limits, rotation rules, and a lost data key.
- Pairing: claim then confirm; expired, revoked and reused codes; brute-force limits; relink.
- **Every command and every button is refused for a stranger.**
- The bot leaves groups.
- Owner commands.
- Outbox dedupe, retries and expiry.
- Poll loop: offsets, exactly-once delivery, documents (a path that escapes the folder is refused), 401, 409, hot reload, 429 and 403.

**Eligibility:** 13 new region cases.

## Deployed on the Mac

| Check | Result |
|---|---|
| `/healthz`, `/readyz`, `HEAD /` | ok, ready, 200 |
| Database | Docker `jobradar-postgres`, restart policy `unless-stopped`, migrations at head |
| Auto-start | `service status`: loaded, running |
| Schedules | 2 defaults, both on |
| Owner web login | Set by the owner on 2026-12-01 |

## Changes from the Phase 0 design

1. **No Celery or Redis.** One machine runs everything, so the worker and scheduler run inside the server process. Durable state is still all in PostgreSQL: runs, schedules, events and the outbox. A PostgreSQL advisory lock keeps a single scheduler. This removes two services and their configuration at no cost to the guarantees. In-memory task status is lost on restart, but documents are cached and can be regenerated.
2. **No python-telegram-bot.** A small httpx client uses only long-standing Bot API methods and scrubs the token from errors. The poll loop runs as a thread of the server, which is the only process that decrypts the token.
3. **No Compose file for the app.** On the Mac, the app runs under launchd, and Docker runs only PostgreSQL. A Compose setup for a server or VPS stays in Phase 7.

## Not done in Phase 4

All of these are reachable another way today, through commands, buttons or the CLI.

- Telegram natural-language intents through the local model. Today "run my search now", pasted links, "top" and "status" are recognised without a model.
- PNG charts in `/dashboard`.
- Live per-stage progress edits.
- Quiet hours.
- Guided multi-step tracker dialogs (interview dates, recruiter).
- Reminders ("remind me on Friday").

## Owner steps

1. **Docker Desktop at login:** Settings → General → "Start Docker Desktop when you sign in". Without it, the database is off after a reboot.
2. **Create the bot in @BotFather** (`/newbot`), then run these on the Mac in `~/JobRadar/backend`:
   - `uv run jobradar secrets init`
   - `uv run jobradar telegram set-token`
   - `uv run jobradar telegram pair`
   - `uv run jobradar telegram test`

## Known limits

- The Mac must be on and awake for schedules to run. Slots missed while it sleeps catch up once on wake.
- The web page is a first version. The owner finds it poor and confusing. A full UI redesign is Phase 5, and will be discussed with the owner after all phases.
