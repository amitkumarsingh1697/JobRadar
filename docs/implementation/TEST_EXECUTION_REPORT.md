# Test Execution Report

Every entry was executed and its output observed. Environment unless stated: cloud Linux container, Python 3.12 (uv, locked), PostgreSQL 16 local service, Node 22.23, headless Playwright Chromium. CI results on GitHub are linked from each milestone's pull request.




## Section B, step 8 (own sources) — 31 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, tsc, eslint, vitest | Pass | |
| pytest, changed areas (feeds, own sources, runs, sources, API, Telegram, CLI, editions, isolation, migrations, unit) | Pass | Run locally; the full suite in both editions is the pull request's CI run |
| Screens: check, sample, add, feeds, one job | Pass | Chromium, 1200 and 390 px wide. Sites were stand-ins |

## Section B, step 7 (AI providers) — 31 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, tsc, eslint, vitest | Pass | |
| pytest, changed areas (providers, materials, doctor, CLI, Telegram, API, editions, isolation, migrations) | Pass | Run locally; the full suite in both editions is the pull request's CI run |
| Screens: AI settings, agreement, setup form | Pass | Chromium, 1360 and 390 px wide. Providers were stand-ins: no real provider was called |

## Section B step 6 and Section C part 2 (Gmail accounts, applications by email) — 31 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, tsc, eslint, vitest | Pass | |
| pytest, changed areas (Gmail, review, apply assist, API, Telegram, editions, isolation, migrations, unit) | Pass | Run locally; the full suite in both editions is the pull request's CI run |
| Screens: application email, draft saved, two Gmail accounts | Pass | Chromium, 1360 and 390 px wide. Google was a stand-in: no real draft was made here |

## Section C, part 1 (saved answers, review, tracking) — 31 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, tsc, eslint, vitest | Pass | |
| pytest, changed areas (answers, review, apply assist, tracker, API, Telegram, editions, isolation, migrations) | Pass | Run locally; the full suite in both editions is the pull request's CI run |
| Real browser on a fixture form | Pass | Text, list and select questions filled with approved answers; free text and personal questions left; nothing submitted |
| Screens: review, submission, saved answers | Pass | Chromium |

## Section B, step 4 (job round-up) — 31 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, tsc, eslint | Pass | |
| pytest, changed areas (round-up, Telegram, official bot, inbox, digests, migrations, editions) | Pass | Run locally; the full suite in both editions is the pull request's CI run |
| Browser: change, save and preview the round-up | Pass | Chromium, 1200 and 390 px wide |

## Section B, step 3 (search profiles, Worth a look, Gmail retry) — 31 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, tsc, eslint | Pass | |
| pytest, `JR_MODE=self_hosted` | 2,169 passed, 2 skipped | Five shards, one database each |
| pytest, `JR_MODE=saas` | CI | Run by the pull request |
| vitest | **78 passed** | |
| Browser check (Chromium) | Pass, no page errors | Worth a look, created a search with its own weights, ran it |

## Section B, step 2 (filters, designation, experience) — 31 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, tsc, eslint | Pass | |
| pytest, `JR_MODE=self_hosted` | **2,151 passed**, 2 skipped | Four shards, one database each |
| pytest, `JR_MODE=saas` | CI | Run by the pull request |
| vitest | **72 passed** | |
| Browser check (Chromium) | Pass, no page errors | Set filters, saved a view, opened it again with the same filters |

## Section B, step 1 (one match score) — 31 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, tsc, eslint | Pass | |
| pytest, `JR_MODE=self_hosted` | **2,140 passed**, 2 skipped | Four shards, one database each |
| pytest, `JR_MODE=saas` | CI | Run by the pull request |
| vitest | **69 passed** | |

## Profile section editing — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| tsc -b, eslint, vitest | Pass, 46 tests | New: entry form round trip, required names, https-only links, current job clears the end, date order, education years, month parsing |
| Browser check (SaaS, Chromium) | Pass, no page errors | Added a certification (http link refused, https accepted), added and edited a project, added a job with "Mar 2014" and "06/2016" (shown as Mar 2014 – Jun 2016) |

## M3.5c prep and hosting report — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy, import-linter | Pass | |
| `unit/test_resume_assist.py` (two new, one extended) + `unit/test_resume.py` | 52 passed | Held-out set fixed and labelled, only redacted synthetic text sent, `--set heldout` CLI |
| `jobradar resume eval --set heldout` (reader alone) | Observed: skill P 1.000, R 0.785, F1 0.879; jobs found 0.434 | Baseline a provider has to beat; golden set still 1.000 |
| `tools/validate_docs.py` | PASS | New HOSTING_AND_EMAIL_COMPARISON.md |

## M5.5b — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy, alembic upgrade + check | Pass | |
| `integration/test_official_bot.py` (one new) | 8 passed (self-hosted), 7 + 1 skipped (SaaS) | |
| Related: test_telegram, notification inbox, digests, migrations, editions, plans | 148 passed + 1 skipped (self-hosted) | Full suites run in CI on the PR |

## M3.4d — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy | Pass | |
| integration test_matching (one new), test_job_match_lifecycle, test_search | 25 passed in each mode | Full suites run in CI on the PR |

## M3.4h — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format; unit test_matching (51, one new) | Pass | |
| integration test_matching + test_search | 19 passed in each mode | Full suites run in CI on the PR |

## M5.5a — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, alembic upgrade + check; frontend tsc, lint, vitest (38), build | Pass | |
| New: `integration/test_official_bot.py` | 6 passed + 1 skipped (SaaS), 7 passed (self-hosted) | |
| Related: test_editions, test_migrations_v2, test_telegram, test_retention, test_api, test_accounts, unit | 1,241 passed (self-hosted), 1,151 passed (SaaS, editions + migrations + unit) | Full suites run in CI on the PR |
| Browser: Settings → Integrations → Telegram, Connect shows a `t.me/<bot>?start=lnk_…` link | Pass | No page errors |

## M5.6 — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator; frontend tsc, lint, vitest (36), build | Pass | |
| New: `integration/test_plans.py` | 1 passed + 1 skipped in each mode (each test belongs to one edition) | |
| Related: test_editions, test_search, test_notification_inbox, test_digests, test_telegram, test_api, resume suites, unit notification rules | 207 passed + 1 skipped (both modes) | Full suites run in CI on the PR |
| Browser (Playwright, SaaS edition over https) | Pass | Settings → Plan and usage shows the three limits and what is always included; no page errors |

## M5.4c — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, upgrade/downgrade/upgrade 0023↔0024, docs validator; frontend tsc, lint, vitest (34), build | Pass | |
| New: `integration/test_dedupe_review.py` | 2 passed (both modes) | |
| Related: test_editions, test_search, test_api, test_migrations_v2, test_isolation, test_source_runs, test_telegram | 199 passed (both modes) | Full suites run in CI on the PR |
| Browser (Playwright, SaaS edition over https, operator) | Pass | Six pairs shown side by side; one merge settled the three pairs that involved the merged job; no page errors |

## M5.4b — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, upgrade/downgrade/upgrade 0022↔0023, docs validator; frontend tsc, lint, vitest (33), build | Pass | |
| New: `integration/test_contributions.py` | 3 passed (self-hosted), 2 passed + 1 skipped (SaaS) | |
| Related: test_editions, test_account_data, test_accounts, test_api, test_admin_ops, test_migrations_v2, test_isolation, test_notification_inbox | 151 passed (self-hosted), 147 passed + 4 skipped (SaaS) | Full suites run in CI on the PR |
| Browser (Playwright, SaaS edition over https) | Pass | Suggestion sent and listed, job report sent, Review tab shows both, employer added, report rejected; no page errors |

## M5.4a — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator; frontend tsc, lint, vitest (30), build | Pass | |
| New: `integration/test_admin_ops.py` | 3 passed (self-hosted), 2 passed + 1 skipped (SaaS) | With test_editions: 46 and 45 + 1 skipped |
| Browser (Playwright, SaaS edition over https, operator account) | Pass | Health numbers, daily upkeep, failed task retried, account suspended and reinstated |

## M5.3 — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, docs validator; frontend tsc, lint, vitest (29), build | Pass | |
| New: `integration/test_digests.py` | 2 passed (both modes) | |
| Related: test_telegram, test_notification_inbox, test_scheduler, test_search, test_migrations_v2 | Pass | 85 + 28 + 158 run; full suites run in CI on the PR |
| Browser (Playwright, SaaS edition over https) | Pass | Empty name refused, create, change to weekly survives a reload, delete |

## M5.2 — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, upgrade/downgrade/upgrade 0020↔0021, docs validator; frontend tsc, lint, vitest (28), build | Pass | |
| New: `unit/test_notification_rules.py` | 14 passed | |
| New: `integration/test_notification_inbox.py` | 8 passed (both modes) | |
| Related: test_editions, test_telegram, test_retention, test_migrations_v2, test_account_data | 145 passed (self-hosted); editions + telegram + inbox 134 passed (SaaS) | Full suites run in CI on the PR |
| Browser (Playwright, SaaS edition over https) | Pass | Bell with 2 unread, suppressed note, mark all read; settings: half quiet window refused, saved values survive a reload |

## M5.1 — 13 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, docs validator; frontend tsc, lint, vitest (25), build | Pass | |
| New: `integration/test_account_data.py` | 6 passed (self-hosted), 5 passed + 1 skipped (SaaS) | |
| CI (PR #81) | **1,878 passed** (self-hosted), **1,879 passed** (SaaS) | Full suites |
| Browser (Playwright, SaaS edition over https) | Pass | Export, download, wrong password refused, delete, keep my account |

## M4.5b, M4.5c, M4.6a — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator; frontend tsc, lint, vitest (22), build | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,872 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,872 passed**, 1 skipped | |
| New: `integration/test_review.py` | 2 passed (both modes) | Four categories in order, empty queue, possible duplicates, applications waiting over 14 days, totals |
| New: `integration/test_api.py::test_missing_data_key_is_a_clear_503` | Pass | |
| New: `frontend ProfilePage.test.ts` | 2 passed | |
| Browser (Playwright, SaaS edition over https) | Pass | New navigation; Profile: upload a text resume, fill profile, add a skill, sections with "not confirmed" badges; Home: review queue first |

## M4.5a — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator; frontend tsc, lint, vitest (20), build | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,869 passed**, 1 skipped | Old grouping tests replaced by TC-DEDUP-08 tests |
| pytest, `JR_MODE=saas` | **1,869 passed**, 1 skipped | |
| Browser (Playwright, SaaS edition over https) | Pass | Job page: pay line with approximate conversion, "Also posted 1 more time" panel with sites and links, possible duplicates with reason; list row shows "Also posted" |

## M4.2–M4.4 — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,872 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,872 passed**, 1 skipped | |
| New: `integration/test_search.py` feed, postings, job detail | 3 passed (both modes) | Role sections, grouping, facets; every posting with its link and place; possible duplicate with reason; detail with pay text, 404 on unknown id |
| New: `integration/test_telegram.py::test_listings_shows_where_a_job_is_posted` | Pass | |
| New: `unit/test_salary_display.py` | 6 passed | lakh/crore, k/M ranges, no currency, no period, approximate conversion line |

## M4.1 — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,861 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,861 passed**, 1 skipped | Includes migrations up and down through 0019 and the RLS guard |
| New: `unit/test_job_filter.py` | 20 passed | Valid filters, JSON round trip, every bad field named, unknown fields refused, salary bands |
| New: `integration/test_search.py` | 4 passed | Text and typo search, filters, paging, bad filters 400, save / dismiss / undo / seen, saved searches CRUD, one default, 409 on a taken name, CSRF |
| `integration/test_cross_tenant.py` (SaaS, probe role) | Pass | Another user's saved jobs, hidden jobs and saved searches are invisible and cannot be deleted |

## M3.5b — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator; frontend lint, vitest (25), build | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,833 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,833 passed**, 1 skipped | |
| New: `test_accounts.py::test_consents_are_logged_and_the_latest_counts`, `::test_api_consents_name_the_ai_service` | Pass | TC-PRIV-01: append-only log, terms not changeable here, CSRF required, bad body 422 |
| New: `test_api.py::test_owner_sees_consents_and_the_ai_reader`; `test_resume_assist.py` +2 | Pass | Both editions |
| Browser check (SaaS, Playwright, https://localhost:8443) | Seen | Settings → Account → Privacy names the AI service, where and what is kept |

## M3.5a — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,828 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,828 passed**, 1 skipped | |
| New: `unit/test_resume_assist.py` | 13 passed | Fake provider: taxonomy-only skills, identifiers and name never sent, 24k cap, failures reported, malformed answers ignored, merge fills gaps only, `worth_it` rule, CLI |
| `jobradar resume eval` (no provider) | Ran | 60 resumes: skill P/R/F1 1.000, entry recall 1.000 |

## M3.4g — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,815 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,815 passed**, 1 skipped | |
| New: `unit/test_geo.py` title restrictions | +12 cases | Country, state, coast and region chunks in titles; ordinary words never count; a title restriction beats "work from anywhere" |
| New: `unit/test_taxonomy.py::test_business_development_is_not_engineering_management` | Pass | Taxonomy v3 |
| New: `integration/test_career.py::test_a_better_reading_replaces_the_old_one` | Pass | Old readings of the same resume dropped; user-edited entry kept |

## M3.4f — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, docs validator | Pass | |
| `integration/test_matching.py`, `test_cli.py`, both editions | 28 passed each | Full suites run in CI on the PR |
| New: `test_matching.py::test_review_lists_both_sides` | Pass | Empty before a run; both sides sorted, ineligible left out, reasons rendered |

## M3.2c — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, docs validator | Pass | |
| pytest unit | **1,027 passed** | Golden set still meets the launch targets |
| `integration/test_resumes.py`, `test_career.py`, both editions | 21 passed each | Full suites run in CI on the PR |
| New: `unit/test_resume.py::test_stacked_titles_keep_the_company_and_cities_stay_out` | Pass | Synthetic resume (no real person's data) |

## M3.4e — 12 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,799 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,799 passed**, 1 skipped | |
| New: `unit/test_geo.py` | +15 cases | The Mac's unresolved remote labels; "join us" is not the US; HQ lines ignored while real restrictions still win (TC-GEO-02) |
| New: `unit/test_matching.py` | +2 tests | Seniority from years when no level is stated; a remote job with an office in your country passes, one elsewhere does not |
| New: `unit/test_open_files.py` | 12 tests | Limit raised within the hard limit and never lowered; open-file count; status file and warning; doctor states; plist limit |
| New: `integration/test_career.py::test_preference_years_become_profile_experience` | Pass | Once only, never over a value the user set |

## M3.4c — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,769 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,769 passed**, 1 skipped | |
| New: `integration/test_matching.py` | +3 tests | Edits to profile, roles and preferences queue one delayed rescore per user (TC-MATCH-08/09); candidate selection by family, parent, other family and excluded employer (TC-MATCH-01); the worker's match lane runs a `match.jobs` task |
| New: `test_cross_tenant.py::test_candidate_selection_crosses_users_but_reads_nothing_else` | Pass | Under the RLS-bound probe role `candidate_role` reads return nothing; `match_candidates` returns only the matching user's id pair |

## M3.4b — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,765 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,765 passed**, 1 skipped | |
| New: `integration/test_matching.py` | 8 tests | Run stores one row per job and versions, a rerun writes nothing, a profile change adds history, given jobs only (TC-MATCH-06); closed jobs skipped; per-user rows; comparison with v1 recorded; role families from v1 targets once; `scoring_config` equals the engine and the Matching check passes; Spearman; migration seed equals the code |
| New: `test_cli.py::test_match_commands_without_jobs` | Pass | Personal edition |

## M3.4a — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest `tests/unit` | **997 passed** | Integration suites not run locally: no database code changed; CI runs both editions |
| New: `unit/test_matching.py` | 48 tests | Strong eligible match with exact core-skill arithmetic (child skill, stale and unconfirmed skills); missing vs unconfirmed explanations; every template resolves and has no hiring-chance wording (TC-MATCH-11/12); 17 eligibility cases (TC-MATCH-02); relocation; excluded place and city priority; missing data never ineligible (TC-MATCH-05); all components unknown (TC-MATCH-04); conditional leadership; role alignment levels; seniority and years; capped equivalents; 8 salary statuses; fit never changes relevance; employment type words |

## M3.3c — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,708 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,708 passed**, 1 skipped | |
| New: `unit/test_search_prefs.py` | 11 tests | Location defaults and cleaning, 8 refused locations, salary amount and time-zone window bounds, search field cleaning |
| New: `integration/test_search_prefs.py` | 6 tests | One-time copy from the document (India and NCR tiers, INR yearly floor, max age, employer choices only in the personal edition) with the verify-v2 Preferences check failing before and passing after; replace locations and 11 refused lists; search settings and 13 refused changes; employer follow/exclude/clear; per-user rows on the owner connection; API flow (200/204/404/422, v1 document unchanged). The verify-v2 assertion was added after the full runs and run on its own in both modes (6 passed each) |
| New: `test_cli.py::test_prefs_where_location_search_employer` | Pass | Personal edition |
| New: `test_cross_tenant.py::test_search_preferences_stay_with_their_owner` | Pass | Two SaaS users through a role that cannot bypass RLS |

## M3.3b — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,689 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,689 passed**, 1 skipped | |
| New: `unit/test_roles.py` | 6 tests | Java backend from titles, skills and years (parent dropped for child); skills alone below threshold; title-only and leadership rules with caution; old titles count for years only; equivalent and child skills; strategy parts |
| New: `integration/test_roles.py` | 5 tests | Suggest, approve, reject, re-suggest keeps decisions; add by hand and 7 invalid updates; strategy for approved families only; per-user rows; API flow (201/409/404/422, priority order) |
| New: `test_cross_tenant.py::test_role_families_stay_with_their_owner` | Pass | Two SaaS users through a role that cannot bypass RLS |

## M3.3a — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,677 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,677 passed**, 1 skipped | |
| New: `unit/test_career.py` | 17 tests | Skill names to taxonomy, golden resume to profile rows, unknown values dropped, entry identity, confirm gate, usable facts |
| New: `integration/test_career.py` | 10 tests | Profile from a resume (±6 months, no email); user facts win and removed items stay removed after re-extraction; stale edit; confirm gate, version and history; skill review; section CRUD and 9 invalid inputs; preferences backfill and the verify-v2 check; two users on the owner connection; API flow (If-Match, 409, 422, 404) |
| New: `test_cross_tenant.py::test_career_profiles_stay_with_their_owner` | Pass | Two SaaS users through a role that cannot bypass RLS |

## M3.2b — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, docs validator | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,649 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,649 passed**, 1 skipped | |
| New: `integration/test_resumes.py` | 10 tests | Encrypted at rest (file differs from the upload, mode 0600) and decrypted back to the owner; no email in the extraction; duplicate upload; rejected PNG and too-short text not stored and audited without the file name; primary moves and delete promotes the newest; re-read; stored and daily limits; two users on the owner connection; API flow, 413/415/422/404 and the Content-Length guard; 401 and CSRF |
| New: `test_cross_tenant.py::test_resumes_stay_with_their_owner` | Pass | Two SaaS users through a role that cannot bypass RLS: list, get, extraction, file, delete and primary of the other's resume are 404; the same file is a separate resume per user |

## M3.2a — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,637 passed**, 1 skipped | Run on the M3.1 base. After merging M3.1b into the branch: `test_resume.py`, `test_taxonomy.py` (unit and integration) re-run, 74 passed |
| pytest, `JR_MODE=saas` | **1,637 passed**, 1 skipped | |
| New: `unit/test_resume.py` | 34 tests | Golden set (60 synthetic resumes: skill F1 1.00, entries 191/191, ±6 months 60/60, no personal identifier in any field); sample resume; 8 date formats and 4 impossible ranges; redaction; no-heading cap; 6 leadership cases; overlap and gap; reader types and 6 refusals; unsafe Word files (macro, bomb, external template); encrypted, 11-page and image-only PDFs; CLI `resume check` |

## M3.1b — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,604 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,604 passed**, 1 skipped | |
| `unit/test_taxonomy.py` | 36 tests | Labelled set grown to 76 titles with six real ones from the Mac; new test: skills never classify non-engineering titles or levels, at most two families from skills |

## M3.1 — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,599 passed**, 4 failed, 1 skipped | The 4 failures were in `test_migrations_v2.py`, which still expected head 0017b. Fixed the constant; the file then passed (11) |
| pytest, `JR_MODE=saas` | **1,599 passed**, 4 failed, 1 skipped | Same 4 tests, same cause; after the fix the file passed (11) |
| Totals after the fix | 1,603 passed, 1 skipped per mode | Full suites plus the re-run file |
| New: `unit/test_taxonomy.py` | 35 tests | 70 labelled titles meet precision ≥ 0.92 and recall ≥ 0.85 (all 70 match); invalid taxonomies refused (10 cases); excluded titles; longer phrase wins; exact vs synonym confidence; skills fallback and no inferred leadership; family exclusions; skill sections, evidence, aliases; seniority (15 cases) |
| New: `integration/test_taxonomy.py` | 4 tests | Seeded reference rows; collection writes families and skills with evidence; backfill and `verify-v2` Roles; `sync` only applies a newer version |
| `alembic check` after 0017c; downgrade to 0017b and upgrade again | Pass | |
| Rehearsal on the 20k synthetic instance | Pass | 0017b → 0017c, backfill 20,605 jobs in about 100 s, `verify-v2` Roles pass |

## M2.5c — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,564 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,564 passed**, 1 skipped | |
| New: `integration/test_shadow.py` | 4 tests | Agreement after collection; stale and removed count as agreement; a disagreement is counted, sampled and recorded; the worker queues one comparison a day after 03:00 UTC |
| Rehearsal on the 20k synthetic instance | Pass | 20,605 jobs, no disagreement, about 5 s |

## M2.5b — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter; eslint, tsc, vite build | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,560 passed**, 1 skipped | |
| pytest, `JR_MODE=saas` | **1,560 passed**, 1 skipped | |
| vitest | **25 passed** | |
| New: `integration/test_fx_daily.py` | 3 tests | Once per working day after 15:30 UTC, also across a restart, not on Saturday; stored and stale flag (TC-SAL-08); failed fetch recorded and raised for retry |
| New: `frontend/src/lib/lifecycle.test.ts` | 3 tests | No badge for open jobs; stale and removed badges; refresh-interval wording |

## M2.5a — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,557 passed**, 1 skipped | The skip is the SaaS-only role test |
| pytest, `JR_MODE=saas` | **1,557 passed**, 1 skipped | |
| New: `integration/test_source_admin.py` | 6 tests | Lists, filters, detail and health; pause/resume/interval validated and audited; refresh 202 → 409 → 429; source runs after a collection; SaaS user gets 403 on Operations and sees only Everyday capabilities; admins keep Operations |

## M0 — 6 Dec 2026

### Baseline (before any change, `main` at `5d7b31f`)

| Test | Result | Notes |
|---|---|---|
| ruff check / format | Pass | 0 findings; 155 files formatted |
| mypy strict | Pass | 104 files |
| import-linter | Pass | 4 contracts kept |
| pytest (unit + integration, PG 16) | **1,120 passed**, 0 failed, 0 skipped | 230 s; line coverage 90 % |
| Alembic upgrade, `check`, downgrade base, upgrade | Pass | No pending model changes |
| pip-audit (runtime) | Pass | No known vulnerabilities |
| Frontend tsc, eslint, vitest, build | Pass | 14 tests; committed build identical |
| npm audit (all, runtime) | Pass | 0 vulnerabilities |
| `tools/validate_docs.py` | PASS | 0 errors, 0 warnings |
| `jobradar api` start | Pass | `/healthz` 200, `/readyz` ready, SPA 200 |

### After the M0 changes

| Test | Result | Notes |
|---|---|---|
| ruff check / format, mypy strict (105 files), import-linter | Pass | |
| pytest, `JR_MODE=self_hosted JR_ENV=test` | **1,148 passed**, 0 failed, 0 skipped | 232 s. +28 tests: config validation (21), CLI config/refusal (2), doctor config and schema state (2), readiness (1), synthetic builder (2) |
| pytest, `JR_MODE=saas JR_ENV=test` (EB-004 leg) | **1,148 passed**, 0 failed | 218 s. The first SaaS-leg run failed one test (`test_doctor::test_cli_prints_report_and_exit_code`): root cause, the doctor CLI test read the ambient mode, so SaaS made its Config line FAIL. Fix: that test pins `mode=self_hosted`, because `jobradar doctor` is a personal-edition report (EDITIONS) |
| Coverage, domain + application layers | 95 % | PRD-NFR-006 target ≥ 85 % |
| Coverage, whole package | 90 % | Unchanged from baseline |
| Alembic downgrade base → upgrade head → check | Pass | |
| `jobradar config check` on defaults (`JR_ENV=development`) | Pass | "Configuration is valid." |
| `jobradar config check` / `jobradar api` with `JR_MODE=saas` | Refused as designed | Exit 1 / exit 2 with "SaaS mode is not available yet … (roadmap V2-1)" |
| `jobradar api` start (self-hosted) | Pass | `/healthz` `{"status":"ok"}`; `/readyz` `{"status":"ready","checks":{"database":"ok","schema":"current"}}`; SPA 200 |
| `backend/.env.example` parses and validates clean | Pass | Unit test |
| `tools/validate_docs.py` | PASS | 0 errors, 0 warnings |
| Frontend | Not re-run | No frontend file changed in M0; baseline result stands |
| Synthetic builder, 150 jobs (CI test) | Pass | 3 runs succeeded; jobs close by the real two-absence rule; no `is_fixture` rows; only synthetic company names and hosts |
| Synthetic builder, 2,000 jobs | Pass | 110 s before the closure step was added; 2,065 jobs, 340 dedupe candidates |
| Synthetic builder, 20,000 jobs | Pass | See below |
| GitHub CI on PR #36 | Pass | backend (self_hosted), backend (saas), frontend, docs and secrets (gitleaks) all green |

### Synthetic 20k build (EB-002)

| Measure | Value |
|---|---|
| First run (load ~20,400 board postings + feed) | 8 min 36 s: dedupe + persist 4 min 51 s, verify 2 min 24 s, eligibility + score 1 min 18 s, fetch/normalize < 3 s |
| Second run (4 % of postings removed) | 7 min 23 s |
| Third run (removed postings close) | 7 min 17 s |
| Whole build | 23 min 24 s; all 3 runs succeeded; database 216 MB |
| Rows | 406 companies, 20,605 jobs (same in identities, observations, scores), 22,232 verification checks, 3,691 dedupe candidates, 816 closed jobs, 755 raw payloads, 197 applications with 389 events, 2 preference revisions, 1,200 audit events |

The persist and verify stages handle jobs one at a time, which is why this is slow (KI-1). It does not affect a personal install's daily runs (tens to hundreds of new jobs), but matters for SaaS and is planned for M2.

### Failures and fixes during M0

| Failure | Root cause | Fix |
|---|---|---|
| Synthetic builder: every source `HTTP 404` | The in-memory handler read `request.url.host`, which is the resolved IP under `SafeFetcher`; the original host is in the `Host` header | Read the `Host` header (as the existing test helpers do) |
| Synthetic builder: no job ever closed | Closure needs two absences ≥ 12 h apart; all runs happened within minutes | A documented simulated clock moves the first absence 13 h back before the third run, so the real rule closes the postings |
| SaaS leg: doctor CLI test | Described above | Test pins the personal edition |

### Remaining limitations

- Amit's Mac, live sources, Telegram, Gmail and Ollama were not exercised (see BASELINE_REPORT §6). M0 needs no Mac action beyond pull and restart.

## M1.1 — 6 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict (107 files), import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,194 passed**, 0 failed | 319 s (the stronger password hash makes each sign-in in the tests slower) |
| pytest, `JR_MODE=saas` | **1,194 passed**, 0 failed | 270 s |
| Coverage, domain + application | 95 % | |
| New: `test_editions.py` | 39 passed | Registry completeness (every route and command owned), path mapping, SaaS 404 `not_available_in_mode` on 11 personal routes, `/auth/me` capabilities per mode, bot menu/help/commands/buttons per mode, identity port refuses account creation |
| New: auth review regressions | 4 tests (+4 parametrised cases) | Hash upgrade at sign-in, malformed hashes never verify, previous session revoked on sign-in, fresh CSRF token on sign-out |

### Failures and fixes during M1.1

| Failure | Root cause | Fix |
|---|---|---|
| SaaS leg: 36 tests failed after the boundary landed | Gmail, apply-assist, materials and own-bot tests ran in SaaS mode, where those features are now correctly absent | These suites are the personal edition's (EDITIONS §2.4, TC-MODE-04): marked `personal`, which pins `JR_MODE=self_hosted` for them in every leg. The boundary itself is tested separately in SaaS mode |

## M1.2 — 6 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,222 passed**, 0 failed (after the fixes below) | 250 s |
| pytest, `JR_MODE=saas` | **1,222 passed**, 0 failed (after the fixes below) | 249 s |
| New: `unit/test_brand.py` | 21 passed | Defaults, every value from settings and from `JR_BRAND_*` variables, 11 invalid values fall back and are reported, warning vs error by mode, logo type/size/content checks |
| New: `integration/test_brand.py` | 7 passed | Public `/brand` before sign-in, page title on `/` and SPA routes, `/auth/me` brand, logo served with its type and `nosniff`, markup in the name never reaches the page, bot `/help`, `/status` and link prompt use the brand, defaults unchanged |
| Frontend: tsc, eslint, vitest, build | Pass; **19 tests** (+5 `capabilities.test.ts`) | Committed build regenerated |
| Browser check (Playwright, Chromium) | Pass | Self-hosted and a SaaS-configured test server side by side: titles, sign-in brand, nav items, settings sections, redirects of personal-only pages; the only API error was the expected 401 from `/auth/me` before sign-in |

### Failures and fixes during M1.2

| Failure | Root cause | Fix |
|---|---|---|
| `test_fills_waits_for_the_owner_and_records_everything` (both legs) | The test looked for the old wording "did not submit" | Test updated to the new wording "Nothing was submitted"; behaviour unchanged |
| `test_bad_brand_is_a_warning_when_self_hosted_and_an_error_in_saas` (SaaS leg) | The self-hosted half read the ambient `JR_MODE=saas` | The test pins `Mode.SELF_HOSTED` |
| `test_create_is_encrypted_private_and_verifiable` (self-hosted leg, once) | Both legs ran at the same time on one PostgreSQL server; the other leg's backup check briefly had its own `jobradar_verify_*` database | Not a code fault: rerun alone, passed. CI runs each leg on its own server |

All three were rerun in both modes: 43 passed each.

## M1.3 — 7 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,230 passed**, 0 failed | 196 s, before the rehearsal fix below |
| pytest, `JR_MODE=saas` | **1,230 passed**, 0 failed | 195 s, same |
| After the fix: `test_migrations_v2.py` + `test_backups.py` | **20 passed** | Re-run of what the fix touches; CI runs everything in both modes |
| New: `test_migrations_v2.py` | 9 tests | Personal-install seed at 0010 → head: owner is user 1 with the same hash and the owner's timezone; sessions, decisions and audit ownership; no user-owned row without `user_id`; pre-existing tables identical after upgrade, after downgrade to 0010 and after re-upgrade; sign-in and sessions carry the user; empty database; mirror on rename and hash upgrade; backup guard refuses / proceeds / can be overridden; `fresh_verified` age rules; backup audit on the 0010 schema |
| Rehearsal, 20,605-job synthetic database | Pass | Built at 0010 with the M1.2 code (15 min). `db upgrade` refused without a backup; `backup create` + `backup verify` (restore test passed, schema 0010); upgrade 0010→0012 in 1.5 s; row counts equal apart from 3 new audit rows written by the backup commands; checksums of `job`, `application`, `company_score`, `preference_revision`, `audit_event` (old rows) identical; owner = user 1, same hash, timezone from schedules; 0 user-owned rows without `user_id`; `alembic downgrade 0010` 0.8 s with identical checksums; re-upgrade 0.7 s |

### Failures and fixes during M1.3

| Failure | Root cause | Fix |
|---|---|---|
| 0012 failed: `column "user_id" of relation "telegram_link" already exists` | That table's `user_id` is the Telegram user id | The owner column for it moves to 0014 with the rename to `telegram_account` (DATABASE_MIGRATIONS §9) |
| Owner timezone test expected `Asia/Kolkata` but got `UTC` | The test database had no schedules | The test seeds a schedule with another zone, proving the value is read, never assumed |
| Checksum test unstable on `audit_event` | Rows with equal first columns came back in varying order | Rows are ordered by every column |
| CI lint failed on the PR (`S608`, SQL built from strings in the migrations) | Locally ruff ran on `src tests` only; CI lints `migrations` too | Migrations use SQLAlchemy table constructs; run `ruff check src tests migrations` locally (DEVELOPMENT_GUIDE) |
| Rehearsal: `backup create` with the new code on the 0010 schema crashed (`audit_event.user_id` does not exist) | The ORM insert names the new audit columns; the backup must be taken *before* the upgrade | Backup commands write audit rows with an insert that names only columns every schema has; regression test on the 0010 schema |


## M1.4a — 7 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff (`src tests migrations`), format, mypy strict, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,240 passed**, 0 failed | 237 s |
| pytest, `JR_MODE=saas` | **1,240 passed**, 0 failed | 232 s, run after the first leg |
| New: `test_isolation.py` | 8 tests | As a role that owns nothing: a user sees and changes only their rows (TC-ISO-01/02); a row for another user is refused by RLS (TC-ISO-03); revision numbers per user (TC-ISO-04); unscoped work with two users sees nothing under `sole_user` and `none`, the owner under `owner` (TC-ISO-05); stamping; rows without a user refused; every user-owned table has exactly one policy; placeholder owner adopted by `set-password` |
| New in `test_doctor.py` | 1 test | "Data isolation" fails in SaaS when the app connects as the tables' owner (TC-ISO-06) |
| Rehearsal, 20k synthetic database | Pass | 0012 → 0013 in 0.8 s; row counts identical; 0 user-owned rows without `user_id`; downgrade 0.7 s; re-upgrade 0.8 s |

### Failures and fixes during M1.4a

| Failure | Root cause | Fix |
|---|---|---|
| Backup tests: `pg_dump` refused (`query would be affected by row-level security policy`) | Forced RLS binds the tables' owner, and `pg_dump` turns row security off for it | RLS enabled, not forced; SaaS connects as a non-owner role (DATABASE_MIGRATIONS §9, M1.4a) |
| 349 errors after `test_migration_round_trip` | The scope cached "`app_user` exists" per pooled connection; after a downgrade to base the fallback query failed | Checked on every unscoped transaction (one catalog lookup) |
| Retention and migration tests | Seeded a `web_session` without a user; asserted head `0012` | Seed the owner; assert the current head |

## M1.4b — 7 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff (`src tests migrations`), format, mypy strict, import-linter, `alembic check` | Pass | Plus a script comparing every constraint and index name in the database with the models: identical |
| pytest, `JR_MODE=self_hosted` | **1,242 passed**, 0 failed | 252 s |
| pytest, `JR_MODE=saas` | **1,242 passed**, 0 failed | 233 s, run after the first leg |
| New in `test_migrations_v2.py` | 2 tests (+ Telegram ownership in the upgrade test) | 0010 seed with a linked Telegram chat → real backup → upgrade: `db verify-v2` all pass; a deleted schedule and a changed hash are caught; no baseline backup fails |
| Rehearsal, 20k synthetic database, Mac path | Pass | At 0012: `backup create`, `backup verify` (restore test passed), `db upgrade` 0012 → 0014 in 1.7 s, `db verify-v2` "Upgrade verified." (10 tables, none smaller), `doctor` schema 0014; downgrade to 0012 0.8 s, re-upgrade 0.9 s |

### Failures and fixes during M1.4b

| Failure | Root cause | Fix |
|---|---|---|
| 8 tests after the rename | Raw SQL in tests and the synthetic builder named old tables; backup manifests counted `company`; `USER_OWNED` still listed `company_score`; a seed row missed a NOT NULL default | Tests use the new names; backups count `employer` (and `company` on older schemas); constant fixed |

## M1.5a — 7 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check`, frontend build + vitest | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,263 passed**, 0 failed | 200 s |
| pytest, `JR_MODE=saas` | **1,263 passed**, 0 failed | 236 s; API tests now talk https with `__Host-` cookie names |
| New: `unit/test_auth_hardening.py` | 15 tests | Trusted-proxy parsing (untrusted peer, spoofed left hops, malformed hop, IPv6), prefixes, bad setting, breached list, password policy per mode |
| New: `integration/test_auth_saas.py` | 6 tests | RL-AUTH windows per account and prefix, prefix-wide hourly limit, reset and purge, two limiter instances share counts, SaaS cookie names and attributes |

### Failures and fixes during M1.5a

| Failure | Root cause | Fix |
|---|---|---|
| SaaS leg: API tests got `csrf_failed` | Secure `__Host-` cookies are not sent over plain http, and tests used the self-hosted cookie names | The SaaS leg uses an https loopback origin (now accepted) and mode-aware cookie names; personal-edition tests read either name |
| Retry-after asserted ≤ 900 s, got 901 | The limiter rounds up by one second | Assertion allows the rounding |

## M1.5b — 7 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,291 passed**, 0 failed | 252 s |
| pytest, `JR_MODE=saas` | **1,290 passed**, 1 skipped, 0 failed | 262 s; the skip is the personal-edition "no sign-up" check |
| New: `integration/test_accounts.py` | 28 tests | TC-AUTH-01..09: registration and consents, bad passwords and stale Terms, email validation, verify link expiry, reuse and replacement, resend limit, no enumeration on register and reset, sign-up limit per network, one failure message, suspended accounts, sign-in limit, reset ends sessions and expires after 1 h, change keeps this session, session list and revoke by owner only, profile validation; API flows over https |

### Failures and fixes during M1.5b

| Failure | Root cause | Fix |
|---|---|---|
| Edition tests: capabilities not offered in self-hosted | The new `accounts` capability is SaaS only | The registry test now names both boundaries (personal only and SaaS only) |
| SaaS leg: personal-edition API tests got 401 | The test sign-in helper picked the login name from the test leg, not from the app under test | The helper reads the app's mode (`app.state.mode`) |
| Registration test counted 1 user | The owner's placeholder account exists in every test database | Count only non-admin accounts |

## M1.5c — 7 Dec 2026

| Test | Result | Notes |
|---|---|---|
| tsc, eslint, vitest, production build | Pass | vitest 22 passed (new `account.test.ts`: device names, password rule) |
| ruff, format, mypy strict | Pass | |
| pytest `test_accounts`, `test_api`, `test_editions`, self-hosted | **104 passed** | Includes the new public `/auth/csrf` test; the full suite runs in CI |
| Same, `JR_MODE=saas` | **103 passed**, 1 skipped | |
| Browser, SaaS over https (Playwright, Chromium) | Pass | Sign up → weak password refused → "Check your email" → verify link from the outbox → sign in → profile saved → devices list → reset in a second browser → the first browser is sent to sign-in. No console errors |
| Browser, self-hosted over http | Pass | Username label, no sign-up link, `/signup` redirects, terminal panel shown, no password-change panel |

## Gate 1 review — 7 Dec 2026

| Test | Result | Notes |
|---|---|---|
| New: `integration/test_cross_tenant.py`, self-hosted leg | 2 passed, 1 xfailed | API as a non-owner `NOBYPASSRLS` role, two SaaS users; the xfail is KI-10 (strict) |
| Same, SaaS leg | 2 passed, 1 xfailed | |

## M2.1 — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,343 passed**, 1 xfailed, 1 failed → fixed | The failure was a test calling the board-selection helper with its old signature; the helper takes the permissions as optional now. `test_discovery.py` 30 passed after the fix |
| pytest, `JR_MODE=saas` | **1,343 passed**, 1 skipped, 1 xfailed | |
| New: `unit/test_source_policy.py` | 36 tests | Every permission and status per edition |
| New: `integration/test_source_governance.py` | 14 tests | Backfill with no invented permission, downgrade, trigger, `verify-v2` Sources, personal edition unchanged, SaaS blocked until both levels are permitted, prohibited stops both editions, review validation, new providers flagged once, fixture runs exempt |
| Rehearsal on the 20k synthetic instance | Pass | 0014 → 0015 in 0.95 s; down and up |

## M2.2a — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,349 passed** | No xfail left: the KI-10 test is a normal test now |
| pytest, `JR_MODE=saas` | **1,348 passed**, 1 skipped | |
| New: `integration/test_application_per_user.py` | 4 tests | Two users on one job through the services (owner connection, RLS inert): status, history, idempotency, job list and detail, exports; untracked user sees "new"; migration round trip with `verify-v2` Applications; downgrade refused for a shared job |
| `integration/test_cross_tenant.py` | 3 passed | KI-10 test: same job and same idempotency key for two users over the API with RLS |
| Rehearsal on the 20k synthetic instance | Pass | 0015 → 0016a in 1.1 s; 197 applications kept; down and up |

## M2.2b — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,410 passed** | |
| pytest, `JR_MODE=saas` | 1,408 passed, 1 skipped, **1 failed → fixed** | The new dual-write test let intake run unscoped with three users; SaaS then has no fallback user and (correctly) writes no match. The test now runs intake as the owner. That file: 5 passed in both modes |
| New: `unit/test_lifecycle.py` | 56 tests | Transitions, refusals, J-1 for every non-successful outcome, J-2 thresholds, reopen, v1 mapping equal to the trigger's, bands, eligibility mapping |
| New: `integration/test_job_match_lifecycle.py` | 5 tests | Lifecycle follows v1 verification with events and reopen count; unrelated updates record nothing; an explicit lifecycle wins; evaluation writes each user's own match; skip/unskip and re-evaluation keep user state; backfill mapping, `verify-v2` checks (pass, then drift caught), downgrade |
| Rehearsal on the 20k synthetic instance | Pass | 0016a → 0016b in 3.6 s; all checks pass; down and up |

## M2.3d — 9 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,548 passed** | Before the worker test was added |
| pytest, `JR_MODE=saas` | **1,547 passed**, 1 skipped | Before the worker test was added |
| New: `integration/test_ingestion.py` | 11 tests | Due queuing once per slot (TC-SRC-08, one worker); unverified sources skipped; transactional hand-off and one active collection per source (AT-30); settle and new/updated/unchanged counts; J-1/J-2 absence; failed fetch; processing crash closes the run; orphan close; pipeline counts; lanes claim only their kinds; worker end to end. Passed with the queue, scheduler and unit tests in both modes (923 each) |

## M2.4b — 9 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,538 passed** | |
| pytest, `JR_MODE=saas` | **1,537 passed**, 1 skipped | |
| New: `unit/test_geo.py` | 54 tests | Locations (TC-GEO-04), remote locations, 18 scope cases (TC-GEO-01, TC-GEO-02), arrangement, visa and relocation (TC-GEO-06), reference data |
| New: `integration/test_geo.py` | 3 tests | Collection writes places and scope, G-1 and not worldwide (TC-GEO-03 at the data level); backfill in batches and the `verify-v2` check; seeded countries and regions |
| Rehearsal on the 20k synthetic instance | Pass | 0017a → 0017b in 2.1 s; backfill 20,605 jobs in 54 s; checks pass; down and up |

## M2.4a — 9 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,481 passed** | |
| pytest, `JR_MODE=saas` | **1,480 passed**, 1 skipped | |
| New: `unit/test_compensation.py` | 24 tests | Structured salary, unknown period never annualized, bad code dropped, text ranges (8 forms), bare `$`, 5 non-pay texts, negotiable, conversion, ECB rebasing, bad ECB files, pegs |
| New: `integration/test_compensation.py` | 5 tests | One row per job and rewrite on change (TC-SAL-01/05); convert and re-convert with the rate kept (TC-SAL-02/03); ECB + pegs, owner rate wins; failed fetch stores nothing; backfill in batches and the `verify-v2` check |
| Rehearsal on the 20k synthetic instance | Pass | 0016e → 0017a in 1.1 s; backfill 20,605 jobs in 31 s; check passes |

## M2.3c — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,452 passed** | |
| pytest, `JR_MODE=saas` | **1,451 passed**, 1 skipped | |
| New: `integration/test_lifecycle_by_code.py` | 5 tests | Removed with evidence and event run id, then reopened (TC-LIFE-02/03); stale after a failed board past the window, open again on listing (TC-LIFE-02); recent complete fetch keeps jobs open and sets `next_due_at`; no stale without source runs; other writers keep the trigger |
| Rehearsal on the 20k synthetic instance | Pass | 0016d → 0016e in 2.0 s; down and up |

## M2.3b — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,447 passed** | |
| pytest, `JR_MODE=saas` | **1,446 passed**, 1 skipped | |
| New: `unit/test_source_runs.py` | 16 tests | Error classes (§13), succeeded/partial/suspect_empty (J-2), health ladder and events |
| New: `integration/test_source_runs.py` | 7 tests | Succeeded run and board health (TC-SRC-09 success path); 10 → 1 is suspect and records no absence (TC-SRC-09); 10 → 7 counts 3 absent; 404 ×3 → failing, 429 → rate_limited, success → recovered (TC-SRC-09); overlap skip; aborted run closes its source runs; retention keeps the last good run |
| Rehearsal on the 20k synthetic instance | Pass | 0016c → 0016d in 0.8 s; down and up |

## M2.3a — 8 Dec 2026

| Test | Result | Notes |
|---|---|---|
| ruff, format, mypy strict, import-linter, `alembic check` | Pass | |
| pytest, `JR_MODE=self_hosted` | **1,424 passed** | |
| pytest, `JR_MODE=saas` | **1,423 passed**, 1 skipped | |
| New: `integration/test_task_queue.py` | 13 tests | Claim/complete/read, priority and due time, 4 concurrent claimers over 20 tasks (each claimed once), retry backoff then dead, non-retryable failure, lease renewal, expiry, reclaim and reap, idempotent enqueue, cancel and validation, retention, a request surviving a restart, 32-hex ids and callbacks, a crashing task not blocking its lane, shared host slots |
| Existing `test_scheduler.py` worker tests | Pass unchanged | Generation, failure redaction and discovery now go through the queue |
| Rehearsal on the 20k synthetic instance | Pass | 0016b → 0016c in 1.3 s; down and up |
