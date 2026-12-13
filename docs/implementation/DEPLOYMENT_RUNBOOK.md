# Deployment Runbook

Two editions, two very different deployments ([DEPLOYMENT_ARCHITECTURE](../product-v2/02-architecture/DEPLOYMENT_ARCHITECTURE.md)). Today only the self-hosted edition exists.

## 1. Self-hosted (Amit's Mac) — the only production today

Standing authorization: merged releases are deployed to the Mac, provided the self-hosted regression check passes first (AT-31) and nothing in the release needs a manual data step. Full operations (launchd, backups, Telegram, Gmail) are in [docs/DEPLOYMENT.md](../DEPLOYMENT.md) and the [README](../../README.md#operations).

### Deploy a release

```bash
cd ~/JobRadar && git fetch origin && git checkout main && git pull --ff-only
cd backend && uv sync --locked
uv run jobradar config check          # must print "Configuration is valid."
uv run jobradar backup create         # only when the release has a migration
uv run jobradar backup verify         # restores it into a throwaway database
uv run jobradar db upgrade            # no-op when there is no migration; from 0011 on it
                                      # refuses without a backup verified in the last 24 h
launchctl kickstart -k gui/$(id -u)/com.jobradar.server
uv run jobradar doctor                # all OK (a Gmail sign-in WARN is known)
curl -s http://127.0.0.1:8765/readyz  # {"status":"ready",...}
```

### Roll back

1. `git checkout <previous tag or commit>` in `~/JobRadar`, then `uv sync --locked`.
2. If the release had a migration: `uv run alembic downgrade <previous revision>` (every revision before 0022 is reversible), or restore the backup taken before the upgrade (`jobradar backup restore`).
3. Restart with `launchctl kickstart -k …` and run `jobradar doctor`.

### Release notes per milestone

| Release | Mac action |
|---|---|
| M0 | Pull and restart only (no migration, no new setting needed; defaults keep `JR_MODE=self_hosted`). `jobradar doctor` gains a "Config" line, and `/readyz` now also checks the schema |
| M1.1 | Pull and restart only. The next web sign-in rewrites the stored password hash with the stronger parameters (same password). Existing sessions stay valid |
| M1.3 | **Migrations 0011 and 0012** (expand only). Take and verify a backup first (`backup create`, `backup verify`); `db upgrade` refuses otherwise. Then restart. Expected: `doctor` all OK with schema at 0012; sign-in with the same username and password. Roll back: previous commit, then `uv run alembic downgrade 0010` (restores the exact previous shape and data; tested) |
| M2.1 | **Migration 0015** (expand). Backup create + verify, `db upgrade` (0014a → 0015), restart, then `uv run jobradar db verify-v2` (Sources must pass: every provider reviewed, collected boards unchanged) and `doctor`. Expected: the next scheduled run collects the same sources and boards. Roll back: previous commit (ad563b7 or the Gate 1 commit), `uv run alembic downgrade 0014a`, restart |
| M2.2a | **Migration 0016a** (expand). Same steps as M2.1; if 0015 is not yet applied, one `db upgrade` applies both (0014a → 0016a). `verify-v2`: Sources and Applications must pass (every application kept, one per user and job). Roll back: previous commit, `uv run alembic downgrade 0015` (or `0014a`), restart |
| M2.2b | **Migration 0016b** (expand). Amit chose to batch: one `db upgrade` applies 0015, 0016a and 0016b (0014a → 0016b) after a verified backup. `verify-v2`: Sources, Applications, Job and match, and Lifecycle must pass. Expected: nothing visible changes; jobs, applications and evaluations are kept. Roll back: previous commit, `uv run alembic downgrade 0014a`, restart |
| M3.2a | Pull, `uv sync` (adds pypdf), restart; `uv run jobradar resume check --help` as a smoke test. No migration |
| M3.2b | **Migration 0018a** (two new tables, `resume` and `resume_extraction`). `uv sync` (adds python-multipart), backup create + verify, `db upgrade` (0017c → 0018a), restart, `doctor` (Data isolation must pass), `jobradar resume list` (empty). Expected: nothing visible changes. Roll back: previous commit, `uv run alembic downgrade 0017c`, restart |
| M3.3a | **Migration 0018b** (eight new tables for the career profile). Can go with 0018a in one `db upgrade` (0017c → 0018b) after a verified backup; it then copies the preference skills to the career profile. Restart, `verify-v2` (Career profile must pass), `doctor`, `jobradar career show`. Expected: nothing visible changes. Roll back: previous commit, `uv run alembic downgrade 0017c` (or `0018a`), restart |
| M3.3b | Code only (needs 0018b on the database): pull, restart, `jobradar career roles --suggest` |
| M3.4a | Code only, nothing visible: pull and restart |
| M3.4g | No migration. Pull, backup create + verify, `db upgrade` (rereads every job's locations, `PROCESSING_VERSION` 3, and reclassifies with taxonomy v3), restart, `career from-resume` (drops the old readings), `match run`, `match compare --record`, `match review --out data/shadow/match_review.md` |
| M3.5a | No migration. Pull and restart. Smoke test: `uv run jobradar resume eval --provider ollama` (60 synthetic resumes through the local model; about 10 to 30 minutes) |
| M3.5b | No migration. Pull and restart. Settings → Account shows a Privacy panel naming the local model |
| M4.1 | **Migration 0019** (`pg_trgm`, generated `job.search_tsv` with GIN and trigram indexes, `saved_search`, RLS guard). Backup create + verify, `db upgrade` (0018e → 0019; the generated column rewrites the job table once, expect under a minute for about 11,000 jobs), restart, `doctor`. Smoke test: `curl` is not needed; the new search API is used by the next web screens. Roll back: previous commit, `uv run alembic downgrade 0018e`, restart |
| M4.2–M4.6a | Code only (no migration). Pull, restart, `doctor`. The web list now shows each job on its own; `/others` still answers as `/listings` |
| M4.6b | **Migration 0019a** (`candidate_profile.links` JSONB, default empty, at most 10). Backup create + verify, `db upgrade` (instant), restart, `doctor`. Can go together with 0019 in one upgrade (0018e → 0019a). Roll back: previous commit, `uv run alembic downgrade 0019`, restart |
| M5.5b | **Migration 0026** (function `jobradar_telegram_outbox`). Backup create + verify, `db upgrade` (instant), restart, `doctor`. Nothing changes on the Mac: the official bot is online-edition only. Roll back: previous commit, `uv run alembic downgrade 0025`, restart |
| Section A PR 1 | **Migration 0027** (additive profile and salary columns; `job_match.salary_status` check widened). Backup create + verify, `db upgrade`, restart, `doctor`, `verify-v2`. Then `match run` so salary statuses pick up the new values. Roll back: previous commit, `uv run alembic downgrade 0026` (meets_target → meets_floor, near_floor → below_floor), restart |
| Section A PR 2 | **Migration 0028** (`job_eligibility_override`, RLS). Backup create + verify, `db upgrade`, restart, `doctor`, `verify-v2`, then `match run` (remote evidence). Roll back: previous commit, `uv run alembic downgrade 0027`, restart, `match run` |
| Section A PR 3 | **Migration 0029** (`email_message` routing columns; `review_state` gains `auto`). Backup create + verify, `db upgrade`, restart, `doctor`, then `gmail reclassify` to route stored emails again. Roll back: previous commit, `uv run alembic downgrade 0028` (auto → accepted; new kinds → other), restart |
| Section A PR 4 | **Migration 0030** (`company_registry`; `employer.tier`, `tier_evidence`, `registry_qid`; `website_verified` gains `registry`). Backup create + verify, `db upgrade`, restart, `doctor`, then `jobradar companies registry refresh` (about 9 queries, a few minutes; needs query.wikidata.org) and `jobradar companies registry stats`. Roll back: previous commit, `uv run alembic downgrade 0029` (registry websites stay as `high`), restart |
| M3.4d | Code only: pull, restart, `match run` (publishes every open job to the lists). Way back: `JR_MATCH_SOURCE=v1` in the environment, restart, `jobs reevaluate` |
| M3.4h | Code only: pull, restart, `match run`, `match compare --record`, `match review --out data/shadow/match_review.md` |
| M5.5a | **Migration 0025** (`telegram_update`, function `jobradar_telegram_owner`). Backup create + verify, `db upgrade` (instant), restart, `doctor`. Nothing changes on the Mac: the official bot is online-edition only. Roll back: previous commit, `uv run alembic downgrade 0024`, restart |
| M5.6 | Code only (no migration). Pull, restart, `doctor`. Settings → Plan and usage says the personal edition has no limits |
| M5.4c | **Migration 0024** (`job.merged_into_id`, `job.merged_at`, function `jobradar_merge_user_rows`). Backup create + verify, `db upgrade` (instant; the columns are empty), restart, `doctor`. Nothing changes until a pair is merged under Operations → Review. Roll back: split any merges first, previous commit, `uv run alembic downgrade 0023`, restart |
| M5.4b | **Migration 0023** (`employer_suggestion`, `job_report`; both empty and used only by the online version). Backup create + verify, `db upgrade` (instant), restart, `doctor`. Roll back: previous commit, `uv run alembic downgrade 0022`, restart |
| M5.4a | Code only (no migration). Pull, restart, `doctor`. Operations → Health shows the queue and any failed tasks |
| M5.3 | **Migration 0022** (`notification_item`, `saved_search.last_alert_at`). Backup create + verify, `db upgrade` (instant), restart, `doctor`. Nothing is sent until a saved search has an alert mode. Roll back: previous commit, `uv run alembic downgrade 0021`, restart |
| M5.2 | **Migration 0021** (notification inbox columns, per-user alert key, `notification_preference`). Backup create + verify, `db upgrade` (instant), restart, `doctor`. Smoke test: the bell lists recent Telegram messages. Roll back: previous commit, `uv run alembic downgrade 0020`, restart |
| M5.1 | **Migration 0020** (`data_export` table, empty). Backup create + verify, `db upgrade` (instant), restart, `doctor`. Can go in one upgrade from 0018e. Smoke test: Settings → Account → Your data → Export my data, then Download. Roll back: previous commit, `uv run alembic downgrade 0019a`, restart |
| M3.4f | Code only: pull, restart, `jobradar match run`, `jobradar match review --out data/shadow/match_review.md` |
| M3.2c | Code only: pull, restart, then `jobradar resume reread <id>` and `jobradar career from-resume` (adds what was missing; never overwrites your edits) |
| M3.4e | No new migration, but needs 0018e (so it goes with the M3.4c upgrade). Pull, backup create + verify, `db upgrade` (rereads every job's locations, `PROCESSING_VERSION` 2, and fills the profile's years once), `jobradar service install` once (plist asks for 4096 open files), restart, `doctor` ("Open files" shows the new limit after 5 minutes), then `jobradar match run` and `jobradar match compare --record`. Roll back: previous commit, restart (the reread data is harmless to v1) |
| M3.4c | **Migration 0018e** (one function). Goes with 0018a–d in one `db upgrade` (0017c → 0018e) after a verified backup; same checks as M3.4b. After the restart the server rescores the owner after each search and records a match comparison daily. Roll back: previous commit, `uv run alembic downgrade 0017c` (or `0018d`), restart |
| M3.4b | **Migration 0018d** (`job_match_score`, `scoring_config`). Can go with 0018a–c in one `db upgrade` (0017c → 0018d) after a verified backup; it then copies skills, search preferences and role targets. Restart, `verify-v2` (Career profile, Preferences and Matching must pass), `doctor`, then `jobradar match run` and `jobradar match compare --record`. Expected: nothing visible changes. Roll back: previous commit, `uv run alembic downgrade 0017c` (or `0018c`), restart |
| M3.3c | **Migration 0018c** (three new tables for locations, search settings and employer choices). Can go with 0018a and 0018b in one `db upgrade` (0017c → 0018c) after a verified backup; it then copies the preference skills and the search preferences. Restart, `verify-v2` (Career profile and Preferences must pass), `doctor`, `jobradar prefs where`. Expected: nothing visible changes. Roll back: previous commit, `uv run alembic downgrade 0017c` (or `0018b`), restart |
| M3.1b | Pull, then `uv run jobradar db upgrade` (no schema change; it loads taxonomy version 2 and re-classifies every job), restart, `jobradar roles stats`. Roll back: previous commit and restart; jobs keep their version 2 families (harmless), and changed postings are classified with version 1 again |
| M3.1 | **Migration 0017c** (role taxonomy reference tables, `job_skill`, `job_role_mapping`, `job.taxonomy_version`). Backup create + verify, `db upgrade` (0017b → 0017c; it then classifies every job, about 100 s for 20k jobs, so under 1 min on the Mac), restart, `verify-v2` (Roles must pass), `doctor`, `jobradar roles stats`. Expected: nothing visible changes; scores are unchanged. Roll back: previous commit (2fa01e2), `uv run alembic downgrade 0017b`, restart |
| M2.4b | **Migration 0017b** (new tables and columns, seeded countries). Goes with 0016e and 0017a in one `db upgrade` (0016d → 0017b) after a verified backup; it then reads every job's pay and locations (about 15 s for 5k jobs). Restart, `verify-v2` (Compensation and Locations must pass), `doctor`. Roll back: previous commit, `uv run alembic downgrade 0016d`, restart |
| M2.4a | **Migration 0017a** (new tables `job_compensation`, `fx_rate`). Batched with 0016e (Amit's choice): backup create + verify, `db upgrade` (0016d → 0017a; it then reads every job's pay), restart, `verify-v2` (Compensation must pass), `doctor`. Optional: `jobradar fx refresh` for ECB rates. Roll back: previous commit, `uv run alembic downgrade 0016d`, restart |
| M2.3c | **Migration 0016e** (trigger functions only). Backup create + verify, `db upgrade` (0016d → 0016e), restart, `verify-v2`, `doctor`. Expected: no visible change; later runs record removed and stale jobs. Roll back: previous commit, `uv run alembic downgrade 0016d`, restart |
| M2.3b | **Migration 0016d** (new tables `source_run`, `source_health_event`; new `employer_source` columns). Can go with 0016c in one `db upgrade` (0016b → 0016d) after a verified backup; restart, `verify-v2`, `doctor`. Expected: the next run collects the same boards; `source_run` gets a row per board. Roll back: previous commit, `uv run alembic downgrade 0016b`, restart |
| M2.3a | **Migration 0016c** (new tables `task`, `host_rate`). Backup create + verify, `db upgrade` (0016b → 0016c), restart, `verify-v2`, `doctor`. Expected: generation, discovery and Gmail sync from the web page and Telegram behave as before; a request made just before a restart finishes after it. Roll back: previous commit, `uv run alembic downgrade 0016b`, restart |
| M1.5c | Pull and restart only (no migration). Settings → Account gains a "Signed-in devices" list |
| M1.5b | Pull and restart only (no migration). Self-hosted sign-in is unchanged; the new account routes for SaaS answer 404 here |
| M1.5a | **Migration 0014a** (`auth_failure`, additive; used only in SaaS). Goes with the M1.4 upgrade if that has not run yet. Nothing changes for the owner: same cookie names, same sign-in |
| M1.4b | **Migrations 0013 and 0014** together (the Mac skips a separate M1.4a deploy). Backup create + verify, `db upgrade` (0012 → 0014), restart, then `uv run jobradar db verify-v2` (must end "Upgrade verified.") and `doctor`. Expected: schema 0014, Data isolation skipped, Telegram still linked, sign-in unchanged. Roll back: previous commit (M1.3 = c171f54), `uv run alembic downgrade 0012`, restart; or restore the pre-upgrade backup |
| M1.4a | **Migration 0013** (constraints, per-user uniques, row-level security). Backup create + verify first (`db upgrade` refuses otherwise), then upgrade and restart. Expected: `doctor` all OK with schema at 0013 and "Data isolation" skipped (single-user edition); sign-in, Telegram and runs unchanged. Roll back: previous commit, then `uv run alembic downgrade 0012` (tested) |
| M1.2 | Pull and restart only. No new setting is needed: without `JR_BRAND_*` the app is still "JobRadar". The web build is committed, so no `npm` step on the Mac |

## 2. SaaS — not deployable yet

Everything still needed to put the online version on a server (picks, sign-ups, engineering, approvals, costs and exact steps) is in [ONLINE_LAUNCH_RUNBOOK](ONLINE_LAUNCH_RUNBOOK.md).

- `JR_MODE=saas` is refused at start-up until M1 delivers accounts and isolation (`jobradar config check` explains why).
- Staging (Stage A) waits for the hosting comparison (EB-044) and Amit's approval of provider, region and monthly cost (EB-045, DEC-03, ₹5,000/month ceiling). Production deployments and production migrations always need explicit approval.
- When it exists, every SaaS deployment must pass `jobradar config check` with `JR_ENV=staging|production`: an https public origin, a non-loopback database, secure cookies, the data key from the secret manager, JSON logs, no personal-edition settings and no LLM until a provider is approved.
- Backup/restore, PITR and the DR drill for SaaS are specified in [INCIDENT_RESPONSE_AND_RECOVERY](../product-v2/10-operations/INCIDENT_RESPONSE_AND_RECOVERY.md) and will be filled in here when staging is provisioned.
