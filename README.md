# JobRadar
Your AI-Powered Career Command Center - Discover smarter | Prioritize better | Move faster

JobRadar is a self-hosted, single-user job discovery and application tracker. It runs on
your own machine at no cost, uses only permitted sources (public ATS APIs, documented
remote-job feeds, your own alert emails and manual input), and never applies on your behalf.

> **Status:** Phase 1 (discovery foundation). The CLI can fetch, normalize, deduplicate
> and store jobs from 7 sources. The scheduler, API, Telegram bot and web UI arrive in
> later phases (see `docs/PLAN.md`).

## Quick start (development)

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), PostgreSQL 16.

```bash
cd backend
uv sync
export JR_DATABASE_URL=postgresql+psycopg://jobradar:<password>@localhost:5432/jobradar
uv run jobradar db upgrade            # migrations + source registry
uv run jobradar sources list

# Try it offline with the labelled synthetic fixtures (stored as FIXTURE, never shown as live)
uv run jobradar run --fixtures tests/fixtures/sources

# Live: add a company board, verify it, then run
uv run jobradar companies add "Stripe" --ats greenhouse --board stripe
uv run jobradar companies verify
uv run jobradar run
uv run jobradar jobs list                       # ranked by Priority; rejected jobs hidden
uv run jobradar jobs explain <job-id>           # why: eligibility evidence, Fitness, Priority, Confidence
uv run jobradar runs report <run-id>
```

Preferences, tracking, exports and manual intake (Phase 2):

```bash
# Personal values live in a private file outside the repo (see docs/examples/prefs.example.yaml)
uv run jobradar prefs import ~/jobradar-private/prefs.yaml
uv run jobradar prefs set freshness.flag_days 21
uv run jobradar jobs status <job-id> applied --note "referral"
uv run jobradar applications list
uv run jobradar export --format xlsx            # written to data/exports (mode 600)
uv run jobradar intake url https://careers.example.com/jobs/123
uv run jobradar intake text --title "Java Lead" --company "Acme" < posting.txt

# Company discovery (Phase 2B): find, verify and score companies; you approve
uv run jobradar discover run                    # harvest signals, look up ATS boards, probe them, websites, Wikidata, score
uv run jobradar discover list                   # review queue, by relevance (nothing is auto-approved)
uv run jobradar discover show <company-id>      # facts with sources and quotes, relevance breakdown
uv run jobradar discover approve <company-id> --as priority
uv run jobradar discover reject <company-id> --reason no_india
uv run jobradar discover add https://jobs.lever.co/<company>   # seed a company yourself
uv run jobradar discover merges                 # possible duplicates to merge or keep separate

# Career materials (Phase 3): only facts from your approved claim profile
uv run jobradar profile import data/profile/profile.yaml   # private; see docs/examples/profile.example.yaml
uv run jobradar profile approve 1               # only the approved revision feeds materials
uv run jobradar materials llm                   # is the local model (Ollama) reachable?
uv run jobradar materials generate <job-id>     # India 2-page + US 1-page resume + cover letter (DOCX)
uv run jobradar materials generate <job-id> --no-llm   # your approved wording only, no model
# Cover letters use your own paragraphs (ranked for the job). Set JR_LLM_COVER_LETTERS=true
# to let the local model write one extra paragraph as well.
uv run jobradar materials eval --top 10         # top eligible jobs, one per company, with a summary

# Web (Phase 4): http://127.0.0.1:8765, this machine only
uv run jobradar auth set-password               # once; asks for a username and a 12+ char password
uv run jobradar api                             # serves the API (/api/v1), the owner page and the scheduler
uv run jobradar auth sign-out-all               # end every browser session
uv run jobradar service install                 # macOS: start at login, restart if it stops
uv run jobradar service status | uninstall

# Schedules (Asia/Kolkata by default; run by the server while it is up)
uv run jobradar schedules list                  # defaults: job search every 6 h, company discovery Sun 7 AM
uv run jobradar schedules add "Evening search" "0 19 * * *"
uv run jobradar schedules pause|resume|delete <id>
uv run jobradar schedules preview every_6_hours # next 5 times
```

Presets: hourly, every_3_hours, every_6_hours, every_12_hours, daily_9am, twice_daily,
weekdays_9am, weekly_sunday_7am, or any 5-field cron (at most every 30 minutes). If the Mac
was asleep through a slot, the schedule runs once when it wakes. Only one scheduler is
active at a time, and runs left running by a crash are marked failed at the next start.

## Telegram (your own bot)

JobRadar never creates bots. Create one yourself in Telegram: open **@BotFather**, send
`/newbot`, pick a name and a username ending in `bot`, and keep the token private. Then on
the machine that runs JobRadar:

```bash
uv run jobradar secrets init        # once: the key that encrypts stored secrets (data/secrets/)
uv run jobradar telegram set-token  # paste the token (hidden); checked with Telegram, stored encrypted
uv run jobradar telegram pair       # open the link on your phone, tap Start, confirm here
uv run jobradar telegram test       # a test message
uv run jobradar telegram status | disconnect | unlink
uv run jobradar telegram set-token --rotate   # after /revoke in BotFather (same bot only)
```

The bot runs inside `jobradar api` and answers only your linked Telegram account, in a
private chat. Send `/help` for the commands: `/status`, `/run`, `/top`, `/jobs`, `/job`, `/why`,
status changes such as `/applied <id>`, `/materials <id>` (files sent as DOCX), `/schedules`,
`/companies`, `/approve`, `/addcompany <url>`, `/discover`, `/prefs`, `/sheet`. After each run
you get a summary and alerts for new jobs at priority 70+ (change it with
`/prefs set alerts.min_priority 80`).

The web server listens on 127.0.0.1 only (change the port with `JR_API_PORT`). Sign-in uses
an HttpOnly, SameSite=Strict session cookie; every write needs a CSRF token and a same-origin
request; failed sign-ins are rate limited. The password can only be set from the host shell.

Every generated sentence must cite claims from your profile. Numbers, employers and
technologies it names must appear in those claims; anything else is rejected and replaced
by your approved wording. The model runs locally (`JR_LLM_BASE_URL`, default
`http://localhost:11434`, model `JR_LLM_MODEL`, default `llama3.1:8b`); remote model
servers are refused. LibreOffice, if installed, checks page counts; otherwise pages are
reported as "not checked".

Live probe of every source (writes a timestamped report to `probe-reports/`):

```bash
uv run jobradar probe --board greenhouse:stripe --board ashby:<company> --board lever:<company>
```

## Gmail (read-only)

JobRadar can read your job-alert emails and replies from employers. It asks Google only
for **read-only** access (`gmail.readonly`): it can never send, change, label or delete
mail. It keeps a label, the evidence for it and a short redacted excerpt (deleted after
30 days); unrelated emails leave only their Gmail id behind.

1. In your own Google Cloud project: enable the Gmail API, set up the consent screen with
   only the `gmail.readonly` scope and yourself as a test user, create an OAuth client of
   type **Desktop app** and save its JSON as `data/secrets/gmail_client.json`. A personal
   Gmail account can only use the "External" audience, and an app stays in "Testing"
   unless it has its own website and privacy page, so Google ends the sign-in after
   7 days. JobRadar then tells you on Telegram; run `gmail connect` again.
2. `uv run jobradar gmail connect` opens Google's sign-in page; approve read-only access.
3. `uv run jobradar gmail sync` checks now; the server also checks every hour
   (schedule "Gmail sync"). `jobradar gmail emails --review` lists emails that suggest a
   tracker change; `gmail accept <id>` or `gmail dismiss <id>` decides. Telegram offers
   the same as buttons, plus `/emails`, `/email <id>` and `/gmail`.

Jobs in foundit, Cutshort and Wellfound emails are read with their title, company,
location, experience and salary; other alerts give a title and link. Links are never
opened by JobRadar, and tracking or automatic sign-in links are not kept. Mail from job
boards and newsletters never suggests a tracker change (only employers and their
applicant-tracking systems do), and recruiters' names in job-board mail are not stored.

```bash
uv run jobradar gmail parse saved.eml   # how JobRadar reads a saved email (nothing stored)
uv run jobradar gmail reclassify        # label stored emails again after a rules update
```

## Backups

Every night at 2:30 AM (schedule "Nightly backup") JobRadar writes an encrypted backup to
`data/backups/` and proves it can be restored by restoring it into a throwaway database.
It keeps 7 daily, 4 weekly and 6 monthly backups. A failed backup or restore test is sent
to you on Telegram.

```bash
uv run jobradar backup create         # back up now (and run a restore test)
uv run jobradar backup list           # backups and the last successful restore test
uv run jobradar backup verify         # restore test of the newest backup
uv run jobradar backup restore <file> --i-understand   # replaces ALL data; stop the server first
```

Backups are encrypted with your data key (`data/secrets/data_key`), which is never put in
a backup. Keep a private copy of that key elsewhere (for example in a password manager),
and copy `data/backups/` to another disk now and then: a backup on the same disk does not
survive a disk failure. On a Mac without the PostgreSQL client tools, backups run
`pg_dump` inside the `jobradar-postgres` container (`JR_DB_CONTAINER`).

## Health check and housekeeping

```bash
uv run jobradar doctor   # database, data key, server, schedules, backups, Telegram, Gmail, Ollama, disk
uv run jobradar purge    # delete expired transient data now (also runs before each nightly backup)
```

`doctor` only reads. It prints one line per check (OK, WARN, FAIL or `--` for "not set up")
with a hint for anything that needs attention, and exits with code 1 when something is
broken. `purge` removes only data that is temporary by design: raw source payloads and
cached model answers after they expire, email excerpts after 30 days, finished Telegram
messages after 30 days, pairing codes after 7 days, schedule history after 90 days and
expired web sessions. Your jobs, applications, materials, profile, preferences, exports
and the audit trail are never touched.

## Development

```bash
cd backend
uv run ruff check src tests migrations && uv run ruff format --check src tests migrations
uv run mypy                 # strict
uv run lint-imports         # module boundaries (ARCHITECTURE.md §2)
JR_TEST_DATABASE_URL=postgresql+psycopg://...@localhost:5432/jobradar_test uv run pytest
```

Integration tests need a real PostgreSQL (`JR_TEST_DATABASE_URL`); they are skipped otherwise.

### Web app (`frontend/`)

React + TypeScript + Vite + Tailwind. The built files are committed into
`backend/src/jobradar/interfaces/api/static/`, so running JobRadar needs no Node: after
`git pull`, restart `jobradar api`. Node 22 is only needed to change the UI:

```bash
cd frontend
npm ci
npm run dev                 # http://localhost:5173, API calls proxied to 127.0.0.1:8765
npm run lint && npm test
npm run build               # type check + build into the backend's static folder; commit it
```

CI fails when the committed build doesn't match the source.

## Privacy

This repository is public. Never commit secrets, `.env` files, your resume, profile data,
compensation details or probe reports with live data. `.gitignore` blocks the common paths.

## Documentation

Start with `docs/PHASE0_REPORT.md` (design), then `docs/PHASE1_REPORT.md` and
`docs/PHASE2_REPORT.md` (what each phase built and what is verified).
