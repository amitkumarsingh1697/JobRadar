# JobRadar

**Your private career command center.** Discover smarter, prioritise better, move faster.

JobRadar is a self-hosted, single-user job discovery and application tracker. It runs on your own
computer at no cost. It finds jobs from permitted sources (public ATS APIs, documented remote-job
feeds, your own alert emails and anything you paste in), scores each job against your profile and
preferences, and explains every score. It tracks your applications and writes tailored resumes and
cover letters, using only facts you have approved. It never submits an application: the optional
apply assist fills a form in a window on your Mac, and you check it and press Submit yourself.

![Overview](docs/screenshots/overview.png)

<sub>All screenshots use the sample data from the test fixtures, not real applications.</sub>

## Contents

- [What it does](#what-it-does)
- [Screenshots](#screenshots)
- [How it works](#how-it-works)
- [Setup guide](#setup-guide)
- [User guide](#user-guide)
- [Command line reference](#command-line-reference)
- [Operations: updates, backups, health](#operations)
- [Configuration](#configuration)
- [Development](#development)
- [Privacy and security](#privacy-and-security)
- [Documentation](#documentation)

## What it does

| | |
|---|---|
| **Discover** | Pulls jobs from company boards on Greenhouse and Ashby, from remote-job feeds (Remotive, Himalayas, RemoteOK, We Work Remotely), from your own job-alert emails and from anything you paste in. Lever, Workable and Hacker News "Who is hiring" are built in but stay off until a live probe passes (`jobradar probe`, then `jobradar sources enable`). Duplicates are merged, and closed or stale postings are flagged. |
| **Score and explain** | Every job gets a Match score (0–100) built from fit with your profile, location, pay, freshness, whether you can apply from India, and the company. Each part is shown with its evidence, and a low-evidence warning appears when too little could be checked. |
| **Track** | A pipeline from Saved through Applied, Assessment, Interview and Offer, with follow-up reminders, notes and history. Replies in Gmail become suggested status updates that you accept or dismiss. |
| **Write** | Tailored resumes (India two-page and US one-page) and cover letters as DOCX. Every sentence cites a claim from your approved profile, and anything it can't back up is rejected. The language model runs locally through Ollama, or with your own key at a provider you choose. |
| **Find companies** | Company discovery finds employers that hire for your profile, locates their job boards, scores their relevance and suggests them. Nothing is searched until you approve it. |
| **Apply assist** (optional, off by default) | Opens a job's Greenhouse, Lever or Ashby application form in a browser window on your Mac, fills in your name, contact details, links and the resume and cover letter you reviewed, and stops. You answer the screening questions and press Submit. It never submits, signs in, creates accounts or gets past a CAPTCHA, and it never opens LinkedIn, Naukri, Indeed, Instahyre or other sites whose terms forbid automation. |
| **Automate** | Scheduled searches, an hourly Gmail sync, nightly encrypted backups with a restore test, and Telegram alerts for strong matches. |
| **Everywhere** | A web app on your Mac (desktop, tablet and phone layouts), a full Telegram bot, and a command line. All three use the same services and data. |

## Screenshots

**Discover:** quick views, filters and a split list with the job's full analysis.
![Discover](docs/screenshots/discover.png)

**Applications:** drag cards through the pipeline, or switch to a table.
![Applications](docs/screenshots/applications.png)

| Command palette (⌘K / Ctrl K) | Company detail |
|---|---|
| ![Command palette](docs/screenshots/command-palette.png) | ![Company detail](docs/screenshots/company-detail.png) |
| **Automation** | **Settings: match score weights** |
| ![Automation](docs/screenshots/automation.png) | ![Settings](docs/screenshots/settings.png) |
| **Resume Studio** | **Companies** |
| ![Resume Studio](docs/screenshots/resume-studio.png) | ![Companies](docs/screenshots/companies.png) |

<p align="center"><img src="docs/screenshots/discover-mobile.png" alt="Discover on a phone" width="300"></p>

## How it works

```
 Sources (ATS APIs, feeds, Gmail, manual)
        │  fetch → normalise → deduplicate → verify links
        ▼
 PostgreSQL ── eligibility, scoring, company relevance ── preferences (versioned)
        │
        ├── Web app (React, served by FastAPI on 127.0.0.1:8765)
        ├── Telegram bot (your own bot, your account only)
        ├── Command line (`jobradar …`)
        └── Scheduler + worker (searches, Gmail sync, backups, alerts)

 Materials: approved claim profile ──► local LLM (Ollama) ──► provenance check ──► DOCX
```

Everything runs in one Python process (`jobradar api`) next to PostgreSQL. There are no paid APIs,
no cloud services and no telemetry. More detail is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Setup guide

These steps are for macOS (they were written on an Apple-silicon MacBook). Linux works the same
way except for the launch-at-login step.

### 1. Install the prerequisites

| Tool | Why | Install |
|---|---|---|
| Python 3.12 and [uv](https://docs.astral.sh/uv/) | Runs JobRadar | `brew install uv` |
| PostgreSQL 16 | The database | Docker Desktop (below), or `brew install postgresql@16` |
| [Ollama](https://ollama.com) (optional) | Local model for resumes and cover letters | `brew install ollama && ollama pull llama3.1:8b` |
| LibreOffice (optional) | Checks page counts of generated documents | `brew install --cask libreoffice` |

You don't need Node unless you want to change the web app, because the built web app is committed
to this repository.

### 2. Get the code and start the database

```bash
git clone https://github.com/amitkumarsingh1697/JobRadar.git ~/JobRadar
cd ~/JobRadar/backend
uv sync

# PostgreSQL in Docker, reachable only from this Mac
docker run -d --name jobradar-postgres --restart unless-stopped \
  -e POSTGRES_USER=jobradar -e POSTGRES_PASSWORD='<choose-a-password>' -e POSTGRES_DB=jobradar \
  -p 127.0.0.1:5544:5432 -v jobradar_pgdata:/var/lib/postgresql/data postgres:16

# Tell JobRadar where it is: put this line in backend/.env (git-ignored)
echo "JR_DATABASE_URL=postgresql+psycopg://jobradar:<choose-a-password>@127.0.0.1:5544/jobradar" >> .env
```

In Docker Desktop, turn on **Settings → General → Start Docker Desktop when you sign in**, so the
database comes back after a restart.

### 3. Create the database and your sign-in

```bash
uv run jobradar db upgrade          # tables and the source registry (later upgrades of a
                                    # database with data need a verified backup first)
uv run jobradar secrets init        # the key that encrypts stored secrets (data/secrets/data_key)
uv run jobradar auth set-password   # web sign-in: a username and a password of 12+ characters
```

Keep a private copy of `data/secrets/data_key` (for example in a password manager). Backups and
stored tokens can't be read without it.

### 4. Start JobRadar

```bash
uv run jobradar service install     # macOS: start at login and restart if it stops
# or, in the foreground:
uv run jobradar api
```

Open **http://127.0.0.1:8765** and sign in. The server also runs the scheduler: by default it runs a
job search every 6 hours, company discovery on Sundays at 7 AM, a Gmail sync every hour and a
backup every night at 2:30 AM (Asia/Kolkata time).

### 5. Tell JobRadar about you

Personal data never goes in the repository. Keep it in git-ignored files under `backend/data/`.

```bash
# Preferences: target roles, locations, pay floor, skills (start from the example)
mkdir -p data/profile
cp ../docs/examples/prefs.example.yaml data/profile/prefs.yaml   # then edit it
uv run jobradar prefs import data/profile/prefs.yaml

# Claim profile: the facts your resumes may use (start from the example)
cp ../docs/examples/profile.example.yaml data/profile/profile.yaml   # then edit it
uv run jobradar profile import data/profile/profile.yaml
uv run jobradar profile approve 1   # only the approved revision is used
```

After that, the numbers (pay floor, experience, freshness, match weights and alerts) can be changed
in the web app under **Settings**.

### 6. Connect Telegram (optional, recommended)

JobRadar never creates bots. You create one: in Telegram, open **@BotFather**, send `/newbot`,
choose a name and a username ending in `bot`, and copy the token.

In the web app, go to **Settings → Integrations → Telegram → Set up the bot** and paste the token.
Then choose **Link your Telegram**, open the link on your phone and tap Start. If the check phrase
matches, confirm the link. From the terminal, use
`uv run jobradar telegram set-token`, then `uv run jobradar telegram pair`.

### 7. Connect Gmail (optional)

JobRadar asks Google for **read-only** access (`gmail.readonly`). It never sends, changes, labels
or deletes mail. With `--drafts` it also asks for `gmail.compose`, to save application emails you
approved in your Drafts folder. Google words that one "Manage drafts and send emails"; JobRadar has
no code that sends.

1. In your own Google Cloud project, enable the Gmail API. On the consent screen, add the
   `gmail.readonly` scope (and `gmail.compose` if you want drafts) and each Gmail address you will
   connect as a test user. Then create an OAuth client of type
   **Desktop app** and save its JSON as `backend/data/secrets/gmail_client.json`.
2. Run `uv run jobradar gmail connect` on the Mac, and approve access in the browser. Run it
   again for each further account (up to five).

A personal Gmail account can only use the "External" audience, and the app stays in "Testing", so
Google ends the sign-in after 7 days. When that happens, JobRadar tells you on Telegram, and you run
`gmail connect` again. That reuses the client saved (encrypted) at the first connect, so the JSON
file is not needed again once you have connected. Google shows a client's secret only when the
client is created, so if you ever need a new file, create a new Desktop client.

### 8. Check everything

```bash
uv run jobradar doctor
```

`doctor` prints one line per check (database, data key, server, schedules, backups, Telegram,
Gmail, Ollama and disk space) and gives a hint for anything that needs attention.

## User guide

### A typical day

1. **Overview** shows what changed: new jobs since your last visit, follow-ups that are due,
   your best matches, your pipeline and recent searches.
2. **Discover** is where you triage. Start with **Top matches** or **New**. For each job, read the
   analysis, then **Save** it (S) or **Dismiss** it (X), or open the posting (O). Move between jobs
   with J and K. Dismissing shows an Undo.
3. **Applications** holds everything you saved or applied to. When you apply, choose
   **Mark applied** on the job, optionally with a follow-up date. Drag cards as things move
   forward. **Email updates** lists replies JobRadar found in Gmail, each with a suggested status
   to accept or dismiss.
4. **Resume Studio** tailors a resume and cover letter for a saved or applied job. You can also do
   it from the job's *Application & resume* tab. Each document shows which keywords it covers
   and which are missing from your profile.

5. **Apply assist** (optional). In **Settings → Apply assist**, turn it on. Then, on a job's
   *Application & resume* tab, mark the resume (and cover letter) you've read as **Reviewed** and
   choose **Open and fill on my Mac**. A browser window opens with the form filled; the tab and
   Telegram list what was filled and what is left for you, with a screenshot. Check everything,
   answer the remaining questions and press Submit yourself, then choose **I submitted it**.

### Screens

| Screen | What it's for |
|---|---|
| **Overview** | Today at a glance. Nothing here is a placeholder: every number links to the list behind it. |
| **Discover** | Quick views: *Top matches* (eligible and not yet acted on), *New* (first seen since your last visit), *Needs review* (India eligibility unclear), *Saved* and *All*. Filters for work mode, location fit, posted date, match score, source and text are kept in the URL, so you can bookmark or share a view. |
| **Applications** | Board or table, a follow-up-due filter and the email suggestions. Each application has notes, history and follow-ups. |
| **Automation** | Your scheduled searches: create, edit, pause, run now or delete. *Run history* shows each run, and its detail page shows every stage and every source's result. |
| **Resume Studio** | Profile status, tailoring for a job, and every generated document (download as DOCX). |
| **Companies** | *Watchlist* (companies whose boards every search checks), *Suggestions* (from company discovery, waiting for your decision) and *Rejected*. A company page shows open roles over time, why it is relevant, its boards, facts with sources, and your decisions. |
| **Settings** | Search preferences, match score weights, alerts, Telegram and Gmail, theme (dark, light or system) and account. |

### What the Match score means

The Match score is a weighted average of fit with your profile, location, pay, freshness,
eligibility from India and the company. The weights are in **Settings → Match score**. Bands:
**80+ strong**, **65+ good**, below that **fair**. *Location fit* reads like "Remote, India OK",
"Noida · hybrid" or "Abroad". When less than 60% of a job's score could be checked, the job is
marked as low evidence.

### Keyboard shortcuts

| Keys | Action |
|---|---|
| ⌘K / Ctrl K | Search jobs and companies, run commands |
| / | Filter the current list |
| J / K (or ↓ / ↑) | Next / previous job |
| S · X · O | Save · dismiss · open the posting |
| G then O, D, A, R, M, C, S | Go to Overview, Discover, Applications, Automation, Resume Studio, Companies, Settings |
| ? | Show all shortcuts |

### Telegram

The bot answers only your linked account, in a private chat. Send `/help` for the full list. Some
examples:

- `/status`, `/run` and `/top` show the server status, start a search and list your best matches.
- `/jobs`, `/job <id>` and `/why <id>` list and explain jobs.
- `/listings <id>` lists every site and link where a job is posted, and possible duplicates with the reason (never merged). `/others <id>` still works as another name for it. Jobs with the same company and title are no longer grouped: each opening is its own job.
- `/applied <id>` and the other status commands update your tracker.
- `/materials <id>` sends a resume and cover letter as DOCX files.
- `/schedules`, `/companies`, `/approve`, `/addcompany <url>` and `/discover` manage searches and companies.
- `/emails`, `/email <id>` and `/gmail` show suggested updates from Gmail, with buttons to accept or dismiss.
- `/reviewed <id>` marks a job's latest documents as reviewed, and `/assist <id>` opens and fills
  its application form on the Mac (`/assist <id> stop` closes the window). You submit it yourself.
- `/prefs set alerts.min_priority 80` changes a preference.

After each search you get a short summary and an alert for each new job above your alert threshold
(70 by default).

### On your phone

Telegram is the main way to use JobRadar away from the Mac. The web app also works at phone width,
with bottom navigation and filters in a sheet, wherever it can reach the Mac (it listens on
127.0.0.1 only).

## Command line reference

Every command takes `--help`. These are the ones you'll use most:

```bash
# Searches and jobs
uv run jobradar run                              # search all enabled sources now
uv run jobradar run --fixtures tests/fixtures/sources   # offline demo with labelled sample data
uv run jobradar jobs list                        # ranked by Match score; rejected jobs hidden
uv run jobradar jobs explain <job-id>            # eligibility evidence and the score breakdown
uv run jobradar jobs status <job-id> applied --note "referral"
uv run jobradar intake url https://careers.example.com/jobs/123
uv run jobradar intake text --title "Java Lead" --company "Acme" < posting.txt
uv run jobradar export --format xlsx             # written to data/exports (mode 600)

# Companies
uv run jobradar companies add "Stripe" --ats greenhouse --board stripe
uv run jobradar discover run | list | show <id> | approve <id> --as priority | reject <id> --reason no_india

# Preferences and profile
uv run jobradar prefs show | set freshness.flag_days 21 | history | export
uv run jobradar profile import <file> | approve <revision> | show

# Your own sources
uv run jobradar feeds check <link> | add <link> [--company "Acme"] | list | pause|resume|remove <id>

# Materials
uv run jobradar materials llm                    # is the AI in use reachable?
uv run jobradar ai status | use local|claude|openai|gemini|kimi|custom   # keys: web, Settings > AI
uv run jobradar materials generate <job-id> [--no-llm]

# Schedules (Asia/Kolkata by default)
uv run jobradar schedules list | add "Evening search" "0 19 * * *" | pause|resume|delete <id>

# Integrations
uv run jobradar telegram set-token | pair | test | status | unlink | disconnect
uv run jobradar gmail connect [--drafts] | status | sync [--account <email>] | emails --review | accept <id> | dismiss <id> | disconnect

# Server and operations
uv run jobradar api | service install|status|uninstall
uv run jobradar auth set-password | sign-out-all
uv run jobradar backup create | list | verify | restore <file> --i-understand
uv run jobradar doctor | purge
```

Schedule presets: `hourly`, `every_3_hours`, `every_6_hours`, `every_12_hours`, `daily_9am`,
`twice_daily`, `weekdays_9am`, `weekly_sunday_7am`, or any 5-field cron (at most every 30 minutes).
If the Mac was asleep through a slot, that schedule runs once when it wakes.

## Operations

### Updating

```bash
cd ~/JobRadar && git pull
cd backend && uv sync && uv run jobradar db upgrade
uv run playwright install chromium   # only for apply assist, and only if Google Chrome isn't installed
launchctl kickstart -k gui/$(id -u)/com.jobradar.server   # or restart `jobradar api`
```

### Backups

Every night at 2:30 AM, JobRadar writes an encrypted backup to `data/backups/`. It then restores
that backup into a throwaway database to prove it works. It keeps 7 daily, 4 weekly and 6 monthly
backups, and a failure is sent to you on Telegram. Backups are encrypted with
`data/secrets/data_key`, which is never included in a backup. Copy `data/backups/` to another disk
now and then.

### Health and housekeeping

`jobradar doctor` only reads, and it exits with code 1 when something is broken. `jobradar purge`
removes only data that is temporary by design:
- raw source payloads and cached model answers, after they expire
- email excerpts and finished Telegram messages, after 30 days
- pairing codes, after 7 days
- schedule history, after 90 days
- expired web sessions

Your jobs, applications, materials, profile, preferences and audit trail are never touched.

## Configuration

Settings come from environment variables with the `JR_` prefix, or from `backend/.env`.

| Variable | Default | Meaning |
|---|---|---|
| `JR_MODE` | `self_hosted` | Edition. `saas` is refused until the multi-user work lands |
| `JR_ENV` | `production` | `development`, `test`, `staging` or `production` (labels logs; SaaS checks are stricter outside development) |
| `JR_BRAND_NAME`, `JR_BRAND_URL`, `JR_BRAND_SUPPORT_EMAIL`, `JR_BRAND_BOT_USERNAME`, `JR_BRAND_LOGO_PATH` | `JobRadar`, empty | Product name, links and logo shown in the web app, bot replies, alerts and reports. A value that fails its check falls back to the default and `jobradar config check` names it |
| `JR_DATABASE_URL` | — | PostgreSQL connection URL (required) |
| `JR_DATA_DIR` | `data` | Exports, materials, backups and secrets |
| `JR_API_HOST` / `JR_API_PORT` | `127.0.0.1` / `8765` | Where the web server listens |
| `JR_LLM_ENABLED` | `true` | Use the local model for materials |
| `JR_LLM_BASE_URL` / `JR_LLM_MODEL` | `http://localhost:11434` / `llama3.1:8b` | Ollama (remote model servers are refused here; other providers are set up in Settings > AI) |
| `JR_LLM_COVER_LETTERS` | `false` | Let the model write one extra cover-letter paragraph |
| `JR_TELEGRAM_ENABLED` | `true` | Run the bot inside the server |
| `JR_APPLY_BROWSER_CHANNEL` | `chrome` | Browser for apply assist: your installed Chrome, or empty for Playwright's Chromium |
| `JR_DB_CONTAINER` | `jobradar-postgres` | Container used for `pg_dump` when the client tools aren't installed |
| `JR_LOG_LEVEL` / `JR_LOG_JSON` | `INFO` / `false` | Logging |

`backend/.env.example` lists every setting. `jobradar config check` validates the configuration
(it also runs before `jobradar api` starts, and `jobradar doctor` shows the result).

## Development

```bash
cd backend
uv run ruff check src tests migrations && uv run ruff format --check src tests migrations
uv run mypy                 # strict
uv run lint-imports         # module boundaries (docs/ARCHITECTURE.md §2)
JR_TEST_DATABASE_URL=postgresql+psycopg://...@localhost:5432/jobradar_test uv run pytest
```

Integration tests need a real PostgreSQL (`JR_TEST_DATABASE_URL`). Without it, they are skipped.
The suite empties every table, so it refuses a database whose name does not contain `test`.
CI runs everything on every pull request, twice: once with `JR_MODE=self_hosted` and once with
`JR_MODE=saas`. The full developer guide (setup from scratch, conventions, the synthetic
20,000-job database for migration rehearsals) is
[docs/implementation/DEVELOPMENT_GUIDE.md](docs/implementation/DEVELOPMENT_GUIDE.md).

### Web app (`frontend/`)

The web app uses React 19, TypeScript (strict), Vite, Tailwind CSS, Radix, TanStack Query and
React Router. Its build is committed into `backend/src/jobradar/interfaces/api/static/`, so running
JobRadar needs no Node. You need Node 22 only to change the UI:

```bash
cd frontend
npm ci
npm run dev       # http://localhost:5173, API calls proxied to 127.0.0.1:8765
npm run lint && npm test
npm run build     # type check, then build into the backend's static folder; commit the result
```

CI fails when the committed build doesn't match the source. The design system and screen specs
are in [docs/DESIGN_SYSTEM.md](docs/DESIGN_SYSTEM.md) and [docs/SCREEN_SPECS.md](docs/SCREEN_SPECS.md).

## Privacy and security

- **Local only.** The server listens on 127.0.0.1. Sign-in uses an HttpOnly, SameSite=Strict
  session cookie, every write needs a CSRF token and must come from the same origin, and failed
  sign-ins are rate-limited. The password can be set only from the host's shell.
- **Strict browser policy.** The Content Security Policy allows only scripts from this server
  (`script-src 'self'`), with no CDNs and no inline scripts. Fonts are self-hosted.
- **Secrets encrypted at rest.** Telegram and Google tokens are encrypted with your data key.
- **This repository is public.** Never commit secrets, `.env` files, your resume, profile data,
  pay details or probe reports with live data. `.gitignore` blocks the common paths.

## Documentation

| Topic | Document |
|---|---|
| Design and plan | [PHASE0_REPORT](docs/PHASE0_REPORT.md), [PLAN](docs/PLAN.md), [ARCHITECTURE](docs/ARCHITECTURE.md), [DATA_MODEL](docs/DATA_MODEL.md), [DECISIONS](docs/DECISIONS.md) |
| What each phase built | [Phase 1](docs/PHASE1_REPORT.md), [2](docs/PHASE2_REPORT.md), [2B](docs/PHASE2B_REPORT.md), [3](docs/PHASE3_REPORT.md), [4](docs/PHASE4_REPORT.md), [7](docs/PHASE7_REPORT.md), [8](docs/PHASE8_REPORT.md) |
| Sources and companies | [SOURCE_FEASIBILITY](docs/SOURCE_FEASIBILITY.md), [COMPANY_DISCOVERY](docs/COMPANY_DISCOVERY.md) |
| Telegram | [TELEGRAM_SETUP](docs/TELEGRAM_SETUP.md), [TELEGRAM_INTERFACE](docs/TELEGRAM_INTERFACE.md) |
| Security and testing | [SECURITY](docs/SECURITY.md), [TEST_STRATEGY](docs/TEST_STRATEGY.md), [API_CONVENTIONS](docs/API_CONVENTIONS.md) |
| Web app | [DESIGN_SYSTEM](docs/DESIGN_SYSTEM.md), [SCREEN_SPECS](docs/SCREEN_SPECS.md), [UI_SITEMAP](docs/UI_SITEMAP.md) |
| v2 plan: SaaS-ready evolution (proposed; self-hosted mode stays as is) | [docs/product-v2](docs/product-v2/README.md): PRD, TDD, data model, API, security, roadmap, release gates |
