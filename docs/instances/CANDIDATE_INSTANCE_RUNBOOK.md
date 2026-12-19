# Candidate instance runbook (Phase 1)

How to install, upgrade, check and remove a second JobRadar install on the owner's Mac.
Design and decisions: [CANDIDATE_INSTANCE_PHASE0.md](CANDIDATE_INSTANCE_PHASE0.md).

Nothing here touches the owner's install (`~/JobRadar`, port 8765, container
`jobradar-postgres`, agent `com.jobradar.server`). Values in `<angle brackets>` are chosen
at install time and kept only in the instance's git-ignored `.env` and `data/` folder.

## What Phase 1 adds to the code

| Setting | Default (owner) | Candidate instance | Effect |
|---|---|---|---|
| `JR_INSTANCE_ID` | empty | `candidate-campaign` | Auto-start agent `com.jobradar.server.candidate-campaign`; `service install/uninstall/status` and `doctor` only ever name that agent |
| `JR_TAXONOMY_PACKS` | empty | `hr` | Adds HR Operations, HR Generalist, HR Management, Talent Acquisition, IT Recruiting and Business Analysis (transition) families and HR skills. Unknown names fail `config check` |
| `JR_ROLE_PRIORITY_STEP` | 0 | 0.1 | Approved role families rank by their priority: priority 1 counts fully for role alignment, 2 counts 0.9, 3 counts 0.8 (floor 0.4). 0 ignores priorities, as before |
| (HR pack v3, taxonomy 3003) | — | — | When the role part of a title (before the first comma, dash or bracket) names an engineering job ("Software Dev Engineer I, Amazon University Talent Acquisition"), HR and analyst families named only by the team part are not given. `db upgrade` re-classifies open jobs |
| `JR_REQUIRE_ROLE_FAMILY` | false | true | When on and role families are approved, a job whose title maps to none of the taxonomy families scores 0 for role alignment (reason "The title is not one of your role families") instead of unknown, so unrelated jobs stop ranking as good. Off keeps today's behaviour |
| `JR_ROLE_FAMILY_GATE` | false | true | Once role families are approved, a job whose title maps to none of them (or their parent/child families) is ineligible and hidden from the default lists, and a job search does not store new postings with such titles (postings already stored keep updating). Self-hosted only; shared SaaS ingestion is never gated |
| `JR_EXPERIENCE_MAX_YEARS` | unset | 2 | A job asking for more years of experience than this is ineligible. Jobs that state no requirement stay eligible |
| `JR_CAREERS_SEARCH_TERMS` | empty | `HR,Human Resources,Recruiter,Talent Acquisition,People Operations` | Search terms for employer careers-site sources (today only `amazon_jobs`). At most 8 are used. Empty means the source fetches nothing |
| `JR_CAREERS_COUNTRY_CODES` | empty | `IND` | ISO-3 country codes those searches are limited to (at most 4) |
| `JR_API_PORT` | 8765 | 8766 | Web app and API |
| `JR_DATABASE_URL`, `JR_DB_CONTAINER` | owner's | own container on 127.0.0.1:5545 | Separate data, backups |

The branch `instance/candidate-campaign` is fast-forwarded to `main` by
`.github/workflows/sync-instance-branch.yml` on every push to `main`. Never commit to it
directly: the workflow refuses to overwrite such a commit and fails.

## Install (once)

```bash
# 1. Code: a second checkout of the instance branch
git clone --branch instance/candidate-campaign https://github.com/amitkumarsingh1697/JobRadar.git ~/JobRadar-candidate
cd ~/JobRadar-candidate/backend
uv sync

# 2. Database: its own container, loopback only
docker run -d --name jobradar-candidate-campaign-postgres --restart unless-stopped \
  -e POSTGRES_USER=jr_candidate -e POSTGRES_PASSWORD='<db-password>' -e POSTGRES_DB=jobradar \
  -p 127.0.0.1:5545:5432 -v jobradar_candidate_pgdata:/var/lib/postgresql/data postgres:16

# 3. Configuration (git-ignored, owner-only)
umask 077
cat > .env <<'ENV'
JR_INSTANCE_ID=candidate-campaign
JR_API_HOST=127.0.0.1
JR_API_PORT=8766
JR_DATABASE_URL=postgresql+psycopg://jr_candidate:<db-password>@127.0.0.1:5545/jobradar
JR_DB_CONTAINER=jobradar-candidate-campaign-postgres
JR_TAXONOMY_PACKS=hr
JR_ROLE_PRIORITY_STEP=0.1
JR_REQUIRE_ROLE_FAMILY=true
JR_ROLE_FAMILY_GATE=true
JR_EXPERIENCE_MAX_YEARS=2
JR_CAREERS_SEARCH_TERMS=HR,Human Resources,Recruiter,Talent Acquisition,People Operations
JR_CAREERS_COUNTRY_CODES=IND
JR_BRAND_NAME=JobRadar Career Accelerator
ENV
uv run jobradar config check

# 4. Schema, keys, sign-in
uv run jobradar db upgrade
uv run jobradar secrets init        # its own data/secrets/data_key; keep a private copy
uv run jobradar auth set-password   # the candidate instance's own web sign-in

# 5. Profile: claims copied from her resumes, imported as a draft (not approved)
mkdir -p data/profile && cp <private profile.yaml> data/profile/profile.yaml
uv run jobradar profile import data/profile/profile.yaml

# 6. Auto-start (its own agent)
uv run jobradar service install
uv run jobradar service status      # "Installed and loaded (com.jobradar.server.candidate-campaign)"
```

Open http://127.0.0.1:8766.

## Isolation checks (run after install and after every upgrade)

```bash
# Owner untouched
cd ~/JobRadar/backend && uv run jobradar service status && uv run jobradar doctor
# Candidate
cd ~/JobRadar-candidate/backend && uv run jobradar service status && uv run jobradar doctor
# Everything on loopback only
lsof -nP -iTCP:8765 -iTCP:8766 -iTCP:5544 -iTCP:5545 -sTCP:LISTEN
```

Expected: two agents with different labels; each instance's doctor reports its own
database and data key; every listener is on 127.0.0.1.

## Upgrade

```bash
cd ~/JobRadar-candidate/backend
git pull --ff-only
uv sync
uv run jobradar backup create        # before any migration
uv run jobradar db upgrade
launchctl kickstart -k gui/$(id -u)/com.jobradar.server.candidate-campaign
```

## Pause, remove, roll back

```bash
# Pause everything (keeps all data)
cd ~/JobRadar-candidate/backend && uv run jobradar service uninstall
# Remove the instance entirely (after a backup)
docker rm -f jobradar-candidate-campaign-postgres   # the volume stays until removed explicitly
```

The owner's install is unaffected by any of these.

## HR contact emails

A job's detail view shows any application email the posting itself publishes (for example "send your CV to hr@company.in"), HR mailboxes first. Nothing is guessed, looked up or scraped, and nothing is sent. To list every shown, non-dismissed job with such an email:

```
uv run jobradar jobs contacts --csv data/exports/hr-contacts.csv
```

The CSV is written owner-only. It holds contact data, so never commit it.

## Big-employer careers sites

Amazon is read by the `amazon_jobs` source (off until probed and enabled; see SOURCE_FEASIBILITY row 22):

```
uv run jobradar probe --source amazon_jobs
uv run jobradar sources enable amazon_jobs
```

Workday sites (Deloitte, PwC, Capgemini), Microsoft, Morgan Stanley and KPMG block or do not offer automated reading. For those, the candidate creates a job alert on each careers site (keywords such as "HR", "Talent Acquisition", location India) sent to the Gmail account connected to this instance. `gmail sync` files those mails as job alerts and keeps the listed jobs as leads.
