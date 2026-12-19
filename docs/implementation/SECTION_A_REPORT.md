# Section A — Phase 1 report (JR-P1-01 … JR-P1-06)

Status on 19 Dec 2026: **all six issues are resolved, merged to `main` and running on the Mac** (code `ded00d5`, schema `0030`). Section B and Section C are not started and wait for the owner's go.

Detailed per-PR notes are in [IMPLEMENTATION_STATUS §64–§67](IMPLEMENTATION_STATUS.md); this page is the summary the brief asks for.

## 1. Issues, root causes and fixes

| Issue | Root cause found | Fix | PR | Result on the Mac |
|---|---|---|---|---|
| JR-P1-01 Needs Review overload | Lists, counts and Home read the old v1 `job.eligibility`; the new matching (the source since M3.4d) already settled most of those jobs. Remote jobs that never say where they hire had no evidence to go on. No way to give your own verdict | Lists and counts read an effective eligibility (your verdict → matching → v1). Soft remote evidence (`domain/remote_evidence.py`). "I can apply" / "Not for me" per job, stored in `job_eligibility_override`, audited, kept across re-runs; Telegram `/review`, `/canapply`, `/notforme` | #97 | Needs Review 3,354 → 819 |
| JR-P1-02 Manual email classification | Every status-like email was queued as pending, even with no matching job. Applications made outside JobRadar never matched. Nothing was applied automatically | Automatic status update only when high confidence, tied to one job and moving forward (never backwards, never an offer), with Undo. New kinds `info_request`, `position_closed`, `promotional`. "Needs your action" flag for interviews, tests, offers, detail requests. Gmail stays read-only | #98 | Routine updates applied; only items that need you wait for review |
| JR-P1-03 Company coverage and intelligence | 98% of companies had no website (aggregators give none; Wikidata was only asked for companies with a known domain). No tiers, no directory | Free CC0 registry from the Wikidata Query Service (`company_registry`), tiers from stated facts only (`domain/company_tier.py`), recognition by domain or unique name, official website only from the registry, never invented. Directory tab. Tier 1–2 companies you never decided on are added to Watch (setting `discovery.registry_auto_watch_tiers`, `[]` turns it off) | #99, #100 | 23,914 companies (T1 2,466, T2 16,361, T3 5,087), incl. 2,645 Indian; 443 linked to your companies |
| JR-P1-04 Bulk actions | Decisions were one company at a time; the list was filtered in the browser | `POST /companies/decisions` (≤200, per-company result, safe retry, audited), checkboxes, select page, confirm dialog, Retry failed, server-side search and paging; multi-id Telegram commands | #99 | Working (checked end to end in the UI) |
| JR-P1-05 Profile fields | Profile had no full name, phone, city, current CTC, notice period or saved cover letter | Added to the profile with edit screens and cover-letter upload; audit stores field names only, never values; CTC is never shown outside your own account | #96 | Working |
| JR-P1-06 Expected salary | The live pay floor had no screen; the Settings floor only fed the old evaluator | Salary minimum, target, flexibility and negotiable on one screen; matching shows "meets target" and "near your minimum"; unknown pay period or currency stays "not comparable", never "below" | #96 | Working |

Fix PR #100: a search cut off by the Mac sleeping is now freed after 30 minutes without progress (checked every 5 minutes while the server runs), and the India registry query is split in three so it no longer times out.

## 2. Database migrations (all additive, nothing deleted)

| Migration | Adds |
|---|---|
| 0027 `profile_salary` | profile contact, CTC, notice period, cover letter; salary target, flexibility, negotiable; new `salary_status` values |
| 0028 `eligibility_override` | `job_eligibility_override` (user-owned, RLS) |
| 0029 `email_routing` | automatic state with undo, `needs_action`, `kind_source`, new email kinds |
| 0030 `company_registry` | `company_registry` (reference data); `employer.tier`, `tier_evidence`, `registry_qid`; `website_verified='registry'` |

Mac upgrade 0026 → 0030 ran on 13 Dec with a verified backup (`jobradar-20261213T181425Z.jrbk`); `verify-v2` passed every check, and job, application and company counts were preserved.

## 3. Files and modules changed

77 files, about 6,000 lines added. Main areas: `application/` (runs, matching reads, profile details, email routing, discovery, company directory, runs recovery, worker), `domain/` (remote evidence, email routing, company tier, preferences, salary status), `infrastructure/enrich/wikidata_registry.py`, API routes and capabilities, CLI `companies registry …`, Telegram commands, frontend `features/companies`, `profile`, `discover`, `applications`, `settings`, and four migrations.

## 4. Tests

- Every PR passed CI: backend in both editions (self-hosted and SaaS), migration round trip and `alembic check`, ruff, ruff format, mypy, import-linter, frontend vitest, tsc, eslint and bundle freshness, docs validator, gitleaks.
- Last full local runs: self-hosted 2,020 passed; SaaS 2,014 passed (6 editions-only skips).
- New test files: `unit/test_remote_evidence.py`, `unit/test_email_routing.py`, `unit/test_company_registry.py`, `integration/test_eligibility_review.py`, `integration/test_profile_details.py`, `integration/test_company_directory.py`, plus additions to matching, Gmail, API, Telegram, scheduler and discovery tests and frontend tests for each screen.
- Regression: the full suites run on every PR; the SaaS isolation tests cover the new user-owned table; on the Mac `doctor` and `verify-v2` pass after each deploy.
- UI walkthrough: bulk select → confirm → "2 approved", Directory search and Add, tier badges with evidence, Needs Review actions and the salary screen were checked in the browser.

## 5. Repository and Mac status

- `main` at `ded00d5` (PRs #96–#100, squash merged; no force-push to `main`). No open PRs.
- Mac `~/JobRadar` at `ded00d5`, clean tree, schema `0030`, `doctor` all good, Telegram connected, Gmail read-only and syncing.
- Last searches (15 Dec): Job Search kept 13,737 jobs; Company Search succeeded in every stage with 16 new suggestions.

## 6. Limitations and follow-ups

- The Mac sleeps after 1 minute, which stretches searches over hours. #100 recovers cut-off runs; to keep them fast, turn off sleep on power (`sudo pmset -c sleep 0`, owner's choice).
- One Greenhouse board (Cribl) returns 404; the run is marked partial for that board only.
- Wikidata lists only organisations that state an official website; smaller companies without one stay unlinked and keep their own website check.
- Auto-watch and the registry website are self-hosted only; SaaS needs per-user lists first.
- Emails needing your action (interviews, requests for details) still wait for you by design.
