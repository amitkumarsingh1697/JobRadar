# Candidate instance (Career Accelerator) — Phase 0 audit and readiness

Status: **Approved by the owner on 2026-12-19** (design, fast path). Phase 1 is in
[CANDIDATE_INSTANCE_RUNBOOK.md](CANDIDATE_INSTANCE_RUNBOOK.md).

Scope: run a second, fully isolated JobRadar instance on the owner's Mac for one other
candidate (an HR / Talent Acquisition job seeker), from the same repository, without changing
the owner's instance, its data or JobRadar's approved behaviour.

> Privacy: this repository is public. Nothing candidate-specific (name, contact details,
> resume claims, salary, mailbox, bot token) is committed here. The candidate's source
> resumes and profile draft live only in the private project folder and, at run time, in the
> candidate instance's own database and data folder.

Baseline audited: `main` at `3a4a93c` (PR #101), schema head `0030`.

## 1. Summary

| Question | Answer |
|---|---|
| Can a second instance run from this codebase? | Yes. All runtime state is driven by `JR_*` settings (database URL, data folder, port, data key), and secrets (Telegram token, Gmail tokens) live encrypted in each instance's own database. |
| What blocks it today? | Two small things: the macOS auto-start agent has one fixed label (`com.jobradar.server`), so a second `jobradar service install` would **replace the owner's agent**; and the role taxonomy only knows engineering families, so HR, recruiting and BA jobs are never classified or matched. |
| Biggest new build | Outreach: Gmail **send** (today JobRadar asks for `gmail.readonly` only), verified recruiter contacts, approval queue, outbox, follow-ups. Nothing of this exists yet. |
| Biggest feasibility risk | Job supply. HR roles in Noida / Gurgaon / Delhi NCR are mostly posted on Naukri, LinkedIn and Indeed, which JobRadar never scrapes. The permitted paths are the candidate's own job-alert emails (already parsed as leads), manual URL intake, and ATS boards (Greenhouse / Lever / Ashby / Workable) of companies hiring in NCR. |
| Deviation from the blueprint | The blueprint assumes Celery + Redis. JobRadar has neither: background work runs on a PostgreSQL task queue inside the server process (`application/worker.py`, advisory-lock scheduler). Isolation therefore needs only a separate database; there is no Redis namespace to configure. |

## 2. Reuse matrix

| Blueprint capability | In JobRadar today | Reuse for the candidate instance | Gap |
|---|---|---|---|
| FastAPI backend, shared services | Yes (`interfaces/api`, `application/*`) | As is | — |
| PostgreSQL + Alembic | Yes, head 0030 | Own database, same migrations | — |
| Celery / Redis | **No** (PG task queue, in-process worker) | Not needed | Blueprint deviation, documented |
| Source adapters (Greenhouse, Lever, Ashby, Workable, Remotive, RemoteOK, WWR, Himalayas, HN) | Yes | Yes; mostly tech-company boards | Low HR volume in NCR (§5) |
| Job-alert email ingestion (LinkedIn, Naukri, Indeed, foundit, iimjobs, Instahyre…) | Yes: `domain/email.py` `ALERT_SENDERS`, leads recorded, links never fetched | Yes, from the candidate's Gmail (read-only) | Leads carry title/company/location, not full descriptions |
| Manual job URL / text intake | Yes (`application/intake.py`) | Yes | — |
| Normalisation, dedupe, source attribution | Yes | As is | — |
| Company registry and tiers | Yes (0030) | Yes | Seed NCR HR-hiring employers |
| Evidence-based eligibility + match (separate concepts) | Yes (`MatchService`, `job_match`) | Engine as is | **Taxonomy is engineering-only** (7 families: engineering, eng. management, data/AI, infra/cloud, architecture, quality, security). `domain/taxonomy.py` also rejects titles with *recruit, talent, hr, people*. |
| Salary handling (unknown stays unknown, no invented conversion) | Yes (`compensation.py`, `salary_display.py`, 0027 floor) | Yes, monthly INR floor as preference | Confirm gross-fixed vs take-home with the candidate |
| Geography (Noida, Gurgaon/Gurugram, Delhi) | Yes (`geo_data.py`) | Yes | — |
| Remote eligibility evidence | Yes (`remote_evidence.py`) | Yes | — |
| Profile, resume variants, claims with provenance | Yes (`resumes.py`, `claims.py`, `profile_details.py`) | Yes | Claim extraction is tuned on engineering resumes (`resume/golden.py`); add an HR golden set |
| Materials / cover letters | Yes (owner paragraphs; LLM optional) | Yes | HR/TA/BA templates |
| Apply assist (Playwright, owner submits; Greenhouse/Lever/Ashby only) | Yes (Phase 8) | Yes, own browser profile under its data folder | — |
| Telegram bot (full parity) | Yes; token entered in Settings, stored encrypted in the instance DB | Yes, the candidate's own bot | — |
| Gmail OAuth | Yes, **read-only scope only** | Yes for reading alerts/replies | Send scope, outbox, approvals: new |
| Recruiter / contact discovery | No | — | New module |
| Outreach, approvals, follow-ups, suppression | No | — | New modules |
| Interview preparation | No | — | New module (LLM via local Ollama) |
| Audit log | Yes (`application/audit.py`) | Yes; extend event kinds | Small |
| Backups / doctor / health | Yes | Yes, per instance | Backups target the instance's own DB container |
| LLM (local Ollama) | Yes (`infrastructure/llm`) | Shared Ollama server, read-only resource | Both instances queue on the same model; acceptable |

## 3. Isolation design

One code checkout per instance, one database container per instance, one data folder per
instance. The owner's instance is not touched at any point.

```text
Owner (unchanged)                         Candidate (new)
~/JobRadar/backend                        ~/JobRadar-candidate/backend   (second git checkout)
  .env                                      .env  (own values, chmod 600)
  data/  (key, materials, browser)          data/ (own key, materials, browser profile)
127.0.0.1:8765                            127.0.0.1:8766
launchd com.jobradar.server               launchd com.jobradar.server.<instance-id>
branch main                               branch instance/candidate-campaign (= main)
postgres container jobradar-postgres      postgres container jobradar-<instance-id>-postgres
  127.0.0.1:5544, db jobradar               127.0.0.1:5545, db jobradar, own role/password
Telegram: owner's bot                     Telegram: candidate's own bot (BotFather)
Gmail: owner's mailbox (read-only)        Gmail: candidate's mailbox, her own consent
                 \                       /
                  shared, read-only: Ollama on localhost:11434
```

Why a second checkout instead of a second `.env` in the same folder: the auto-start agent
runs `uv run --project <backend>` with the backend as working directory, so `.env` and
`data/` are per folder. A second checkout also lets the candidate instance be upgraded or
rolled back without restarting or migrating the owner's instance.

Why a second database container: stronger isolation than a second database in the same
cluster (separate superuser, separate volume, separate backups via `JR_DB_CONTAINER`), at
the cost of ~100 MB RAM.

### Candidate `.env` (values shown are placeholders)

```text
JR_INSTANCE_ID=candidate-campaign
JR_API_HOST=127.0.0.1
JR_API_PORT=8766
JR_DATABASE_URL=postgresql+psycopg://jr_candidate:<secret>@127.0.0.1:5545/jobradar
JR_DB_CONTAINER=jobradar-candidate-campaign-postgres
JR_DATA_DIR=data
JR_TAXONOMY_PACKS=hr
JR_LLM_BASE_URL=http://localhost:11434
JR_BRAND_NAME=JobRadar Career Accelerator
```

The data key is generated by `jobradar secrets init` into the instance's own `data/secrets/data_key`
(never shared with the owner's). The web password, Telegram token and Gmail OAuth tokens are
set inside the candidate instance and stored encrypted in its own database.

### Code changes Phase 1 needs for isolation (small, default-preserving)

1. `JR_INSTANCE_ID` setting (default empty = today's behaviour).
2. `interfaces/cli/launchd.py`: label `com.jobradar.server` when the id is empty, else
   `com.jobradar.server.<id>`; the plist log path follows `data_dir`. `service install`
   refuses to touch an agent whose label is not its own. Doctor reports the right label.
3. `JR_TAXONOMY_PACKS` setting: empty (default, the owner's) or `hr`. A pack is additive
   (`domain/taxonomy_pack_hr.yaml`): new families and skills appended to the released
   taxonomy, never a change to a released row. The owner's taxonomy, seeds and match results
   do not change. HR families are title-only, so the engineering-only skills fallback is
   untouched.
4. Scheduler advisory lock and task queue are already per database, so no change.

### Acceptance checks for isolation (Phase 1)

- Owner instance: `doctor` all good, same job/match counts and same `launchctl` agent before
  and after the candidate install.
- Candidate instance: no rows from the owner's database, different data key, different port,
  different agent, different Postgres container; `lsof -i :8765 -i :8766 -i :5544 -i :5545`
  shows each bound to 127.0.0.1 only.
- Tests: launchd label/plist per instance; taxonomy pack selection keeps `v1` byte-identical;
  HR pack classification (HR Ops, TA, BA) positive, negative and edge cases.

## 4. Role tracks as a taxonomy pack (`hr`)

Families (in priority order, used for ordering and the track filter):

| Track | Priority | Example titles |
|---|---|---|
| `hr_operations` | P0 first | HR Executive, HR Operations Executive, HR Coordinator, HR Generalist, People Operations Associate, Employee Lifecycle Executive, HR Shared Services Associate |
| `talent_acquisition` | P0 second | Talent Acquisition Specialist / Executive / Coordinator, IT Recruiter, Technical Recruiter, Recruitment Specialist / Executive |
| `ba_transition` | P1 | Junior / Associate Business Analyst, HR Business Analyst, Recruitment Operations Analyst, HRIS Analyst, People Operations Analyst |

Exclusions: senior and lead titles beyond the candidate's 1.5 years (HR Manager, Head of TA,
HRBP Lead, Director…), payroll-accounting and sales roles that only mention "recruitment"
as a duty. Skills: HRMS tools (greytHR, Zoho People, Darwinbox, Keka…), onboarding, exits,
attendance, MIS, sourcing tools (LinkedIn Recruiter, Naukri RMS), Boolean search, Excel.
The BA track is always labelled as a transition track; materials never claim BA employment.

## 5. Source feasibility for HR roles in NCR

| Path | Permitted | Expected value | Plan |
|---|---|---|---|
| Candidate's job-alert emails (LinkedIn, Naukri, Indeed, foundit, iimjobs, Instahyre) | Yes, read-only from her own mailbox; links recorded, never fetched | **Highest** for NCR HR roles | She sets up alerts for the role tracks and cities; JobRadar reads them |
| Manual URL / text intake (web + Telegram) | Yes | High, low volume | She or the owner forwards interesting posts |
| ATS boards (Greenhouse, Lever, Ashby, Workable) | Yes, public APIs | Medium: tech companies with NCR offices hire HR/TA too | Seed NCR employers into the registry |
| Remote boards (Remotive, RemoteOK, WWR, Himalayas) | Yes | Low–medium (remote recruiter roles; India eligibility must be evidenced) | Keep on, filter by remote evidence |
| Naukri / LinkedIn / Indeed pages | **No scraping** | — | Never |

Expected throughput is a few dozen verified HR/TA openings per day, not thousands. The
48-hour interview target depends mostly on her applying through alerts promptly.

## 6. Gmail and outreach

Today: OAuth client entered in Settings, scope `gmail.readonly`, tokens encrypted.

For the candidate:

- Reading (alerts, replies): reuse as is, with her own consent in her own browser.
- Sending is new and needs scope `gmail.send` (a Google "sensitive" scope). With the owner's
  Google Cloud OAuth client in **Testing** mode and her address added as a test user, the
  consent screen shows an "unverified app" warning and refresh tokens expire after 7 days
  (same as the owner's Gmail today). Verification would remove that but takes weeks.
- Outreach build (Phase 3): contact records with provenance (only addresses published by the
  employer or in the posting; no guessed patterns), message drafts bound to recipient + exact
  content hash on approval, transactional outbox with idempotency keys, daily cap, suppression
  list, bounce/reply/opt-out detection via the read scope, follow-ups at 3 and 6–7 business
  days (Asia/Kolkata calendar, UTC storage), global pause checked at send time.
- No live sends in CI (Gmail API stubbed, as `JR_GMAIL_API_BASE` already allows).

## 7. Phase plan adjusted to the codebase

| Phase | Deliverable | Est. | Needs from people |
|---|---|---|---|
| 1 Isolated workspace | `JR_INSTANCE_ID`, per-instance launchd, `hr_v1` taxonomy pack, candidate checkout + DB container + `.env` on the Mac, profile from her resumes (claims unapproved until she reviews) | ~1 day | Owner's go to install on the Mac; her web password |
| 2 Job intelligence | Track scoring and ordering, NCR employer seeds, alert ingestion from her Gmail (read-only), review queue | ~1 day | Her Gmail consent (read), her bot token |
| 3 Outreach engine | Contacts, drafts, approvals, outbox, send, follow-ups, pause | 2–3 days | Test mailbox for verification; her consent to `gmail.send` |
| 4 Application operations | HR/TA resume selection, screening-answer bank, tracker evidence | ~1 day | Her answers to common screening questions |
| 5 Interview prep | Company briefs, question banks, her approved examples | ~1 day | — |
| 6 Operations | Backup/restore drill, runbook, final security review | ~0.5 day | Her sign-off on sending and apply policies |

Fast path: after Phase 2 she already has a ranked, verified HR/TA queue in her own web
instance and Telegram, and can apply with existing apply assist, while Phase 3 is built.

## 8. Risks

| # | Risk | Mitigation |
|---|---|---|
| R1 | Second `service install` overwrites the owner's auto-start agent | Per-instance label (Phase 1 change 2) before anything is installed |
| R2 | Candidate data committed to the public repo | All candidate data in the private project folder and the instance DB; `.env`, `data/` already git-ignored; secret scan in CI |
| R3 | Low HR job volume from permitted sources | Alert-email ingestion + manual intake as primary; set expectations |
| R4 | Gmail send in Testing mode: 7-day token expiry, unverified-app screen | Reconnect reminder (exists); consider verification later |
| R5 | Sender reputation damage from outreach | Low daily cap, approval per first message, suppression, no guessed addresses |
| R6 | Both instances share Ollama; slower LLM tasks | LLM use is optional and queued; deterministic logic first |
| R7 | Mac sleeps (1-minute sleep on power) | Same as the owner's instance: `sudo pmset -c sleep 0` recommended |
| R8 | BA track overstating experience | Track labelled "transition"; claim validator blocks BA-employment claims |
| R9 | She can only reach the web UI on the owner's Mac | Telegram bot is her main interface; private Tailscale only if explicitly set up |

## 9. Gate decisions (owner, 2026-12-19)

1. Isolation design approved. The instance runs from its own branch,
   `instance/candidate-campaign`, which a workflow fast-forwards to `main` on every push
   (`.github/workflows/sync-instance-branch.yml`).
2. Gmail: the owner signs the candidate's account in on the Mac and her mail is synced the
   same way as the owner's (read-only first).
3. Salary floor: answered; stored only in the candidate instance, not in this repository.
4. Fast path approved: Phase 1 and 2 first, then outreach.
