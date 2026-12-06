# Critical Acceptance Scenarios

> AT-01…AT-30 are the brief's required scenarios; AT-31…AT-38 add scenarios this design depends on (self-hosted continuity, interface parity, run-discovery semantics, export, probabilistic wording, rate limits, duplicate-logic migration, salary display consistency). Severity if failed: **S1** blocks release, **S2** blocks the gate unless waived by the product owner in writing, **S3** fix in next release. Automation: **Auto-CI** (every PR), **Auto-nightly**, **Manual** (documented script + evidence). Test data is synthetic; fixtures never contain real personal data.
> Each scenario maps to requirements in the [TRACEABILITY_MATRIX](TRACEABILITY_MATRIX.md) and to detailed cases in the [TEST_PLAN](TEST_PLAN.md).

### AT-01 New user registers and completes onboarding
- **Preconditions:** SaaS mode; email sink (Mailpit) running; taxonomy and countries seeded; ≥ 50 fixture jobs matching backend roles.
- **Test data:** `new.user@example.test`, password `Tr0ub4dor&3-horse`, resume `backend_senior_9y.pdf` (synthetic).
- **Steps:** 1) Register with consents. 2) Open verification link from the sink. 3) Sign in. 4) Upload resume. 5) Review profile and confirm. 6) Approve 2 suggested role families. 7) Enable IN (priority 1) and DE (priority 1). 8) Set salary floor USD 60,000 base. 9) Skip Telegram. 10) Land on Home.
- **Expected:** account `active`, email verified; profile `confirmed` (version 1); 2 approved families; Home shows sections for both families with ≥ 1 job each within 2 minutes of step 9; onboarding state `completed`; audit events for registration, verification, upload, confirmation, role approvals.
- **Severity:** S1 · **Automation:** Auto-CI (Playwright E2E against API + worker with fixtures)

### AT-02 Valid resume upload
- **Preconditions:** Signed-in verified user with 0 resumes.
- **Test data:** One each: PDF (2 pages), DOCX, TXT — all synthetic, 30–300 KB.
- **Steps:** Upload each via API-RES-01 with distinct Idempotency-Keys; poll status.
- **Expected:** `202` each; status reaches `extracted` within 60 s (CI, no LLM) ; file stored encrypted; first upload primary; retrying the same key returns the same resume id.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-03 Invalid or malicious file rejected safely
- **Preconditions:** As AT-02; ClamAV with test signatures in the CI image.
- **Test data:** EICAR test file renamed `.pdf`; DOCX with `vbaProject.bin`; zip bomb DOCX (42.zip-style, bounded); encrypted PDF; 11-page PDF; 5 MiB + 1 byte file; PNG renamed `.docx`; PDF with embedded JavaScript.
- **Steps:** Upload each.
- **Expected:** Specific error (`file_too_large`, `unsupported_media_type`, `resume_rejected` with reason); no extraction task runs for rejected files; nothing executed; worker memory < 512 MiB during processing; no object left in storage for files rejected before storage; PDF with JavaScript is parsed as text only (JS never executed) and accepted if otherwise valid.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-04 Extraction produces an editable profile
- **Preconditions:** Golden resume `backend_senior_9y` with known truth file.
- **Steps:** Upload; open profile review; edit one skill's years; confirm.
- **Expected:** Extracted experience entries match truth (employer, title, months ±1); total experience within ±6 months; ≥ 85 % of truth skills present; every field shows provenance and confidence; edit is saved with provenance `user_entered`; version increments.
- **Severity:** S1 · **Automation:** Auto-CI (golden set subset), Auto-nightly (full golden set)

### AT-05 Multiple role families inferred
- **Preconditions:** Golden resume `backend_ai_hybrid` (Java backend + 2 years LLM work + tech-lead title).
- **Expected:** Suggestions include Backend Engineering (or Java Backend), AI Engineering, Technical Lead, each with ≥ 2 factual reasons; Engineering Manager **not** suggested (no people management evidence) and a caution is available if the user searches for it.
- **Severity:** S2 · **Automation:** Auto-CI

### AT-06 User corrects extracted information
- **Steps:** Reject an extracted skill; add a missing certification; change an experience end date; confirm; re-run extraction.
- **Expected:** Changes persisted with provenance; rejected skill not re-added after re-extraction; profile version incremented once per confirm; rescore task enqueued once (debounced).
- **Severity:** S1 · **Automation:** Auto-CI

### AT-07 Geographic preferences saved correctly
- **Steps:** PUT locations: IN p1 all arrangements; DE Berlin p1 hybrid/onsite relocate + needs sponsorship; NL p2 remote/hybrid; then GET.
- **Expected:** Exact round-trip; invalid country `XX` → 422; 31 items → 422; eligibility recompute task enqueued; a DE on-site job without sponsorship info shows `likely_eligible` with reason "sponsorship not mentioned".
- **Severity:** S1 · **Automation:** Auto-CI

### AT-08 Salary preferences saved correctly
- **Steps:** Set floor EUR 70,000/year base, include undisclosed = true; then INR 3,500,000/year.
- **Expected:** Stored as entered; salary_status for fixture jobs updates (EUR job 85–105k → meets; USD-only job compared in USD with the stored FX); undisclosed jobs remain visible.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-09 New employer discovered and verified
- **Preconditions:** Discovery fixtures: aggregator listing for "Example Robotics" with apply URL on `jobs.ashbyhq.com/examplerobotics`; website fixture with matching JSON-LD name.
- **Steps:** Run discovery; admin opens candidate; approve.
- **Expected:** Employer candidate created with domain, ATS ashby, board token, discovery confidence; facts have provenance; status `active` only after admin approval; no jobs collected before source approval.
- **Severity:** S2 · **Automation:** Auto-CI

### AT-10 Career portal registered and permissions assessed
- **Steps:** Admin registers a Greenhouse source for a fixture employer; attempts refresh (expect refusal); records a provider permission review (fixture evidence); employer check; refresh.
- **Expected:** Refresh refused with `permission_status=unknown`; after review, status `approved`, first run → `active`; review row has evidence URLs, terms hash, reviewer, expiry +12 months; robots.txt summary stored but permission decision unaffected by it.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-11 Supported ATS adapter imports jobs correctly
- **Test data:** Fixture payloads for Greenhouse, Lever, Ashby, Workable with golden outputs.
- **Expected:** All golden fields match (title, locations, remote, compensation, dates with kind, apply URL); counts on `source_run` correct; second identical run produces 0 new, N unchanged and enqueues no match tasks.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-12 Source failure does not close existing jobs
- **Preconditions:** Source with 20 `open_verified` jobs.
- **Steps:** Simulate in sequence: timeout; HTTP 500; 403 challenge page; 429 with Retry-After; malformed JSON; 200 with 0 jobs (suspect empty); then a real complete run listing 19 jobs; then another complete run 13 h later listing 19.
- **Expected:** After each failure: 20 jobs still open (stale after 2× interval); run statuses classified correctly; after the two complete runs 12 h+ apart, exactly 1 job → `removed_from_source`; none `closed` without evidence.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-13 Duplicates across sources identified
- **Test data:** Same posting via employer Lever board and via Himalayas (apply URL → same Lever URL with tracking params).
- **Expected:** One canonical job with two `job_source_record` rows; lifecycle `open_verified`; one `job_match` per user.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-14 Similar but distinct jobs not merged
- **Test data:** Same employer: "Senior Backend Engineer" Berlin R-101; "Senior Backend Engineer" Munich R-102; "Backend Engineer II" Berlin R-103.
- **Expected:** Three jobs; no automatic merge; at most one review candidate (Berlin/Munich pair only if similarity ≥ 90, which location mismatch should prevent); no candidate for the seniority-conflict pair.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-15 Salary keeps original currency and converts to USD correctly
- **Test data:** "€85,000–€105,000 per year base" first seen 2027-02-03; fixture FX 1 USD = 0.9239 EUR dated 2027-02-02; "₹45–60 LPA"; "US$70/hour contract"; "AED 30,000 per month"; "$150k–190k" on a job located in the US with no currency code.
- **Expected:** EUR row: original kept, USD 92,001.30–113,648.66 (rounded to cents, half-even), rate/date/source stored; INR annual 4.5M–6.0M INR converted with that day's INR rate; hourly annualized 145,600 labelled contract; AED via peg 3.6725 → USD 98,025.87 annual (360,000 / 3.6725). The bare-"$" posting gets `currency=NULL`, "Currency not disclosed", no conversion and `not_comparable` (location is not used, PRD-SALARY-010).
- **Severity:** S1 · **Automation:** Auto-CI

### AT-16 Undisclosed salary remains unknown
- **Test data:** Postings with "competitive salary", no salary, "up to 20 % bonus".
- **Expected:** `disclosure_type=not_disclosed`, no amount, `salary_status=not_disclosed`; visible under "Not disclosed" group; not filtered out by default; bonus text kept as note only.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-17 Remote restrictions represented correctly
- **Test data:** "Remote (US only)"; "Remote – EMEA"; "Remote"; "Work from anywhere"; "Remote, must overlap UTC+1 ±3h".
- **Expected:** scopes `countries[US]`, `region[EMEA]`, `unknown`, `worldwide`, `timezone_band[UTC−2…UTC+4]`. For a user resident in IN (UTC+5:30): `ineligible`, `ineligible` (EMEA excludes IN), `unknown`, `eligible`, `ineligible` (offset outside the band), each with the evidence string. For a user in DE (UTC+1): `ineligible`, `likely_eligible`, `unknown`, `eligible`, `likely_eligible`. "Remote" without scope is never labelled worldwide.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-18 User receives only matching jobs
- **Preconditions:** User approved Backend; enabled IN, DE; excluded employer X; floor set; 200 fixture jobs across families/countries.
- **Expected:** Feed contains no jobs from unapproved families (except via parent/child rules), none from excluded employer X, none ineligible; digest and alerts draw from the same set; every included job has eligibility ∈ {eligible, likely_eligible, unknown}.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-19 Role sections display correct jobs
- **Expected:** Sections in priority order; counts equal the number of distinct jobs per section; a job mapped to Backend and Tech Lead appears in both section views but once in "All"; section counts sum ≥ All count (overlap) and the UI states "jobs can appear in more than one section".
- **Severity:** S2 · **Automation:** Auto-CI

### AT-20 Country and salary filters work together
- **Steps:** In Backend section, filter country DE + NL, salary band 100–150k, then group by country then salary band.
- **Expected:** Only DE/NL jobs with USD max in band (or with `not_disclosed` only if included); facet counts consistent; cursors per subgroup page correctly with no duplicates across pages.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-21 New jobs not repeatedly delivered across scheduled runs
- **Steps:** Run ingestion + matching + daily digest on day 1; re-run ingestion (same jobs) and digest on day 2; send an instant alert for a new strong job on day 2 then digest on day 3.
- **Expected:** Day-2 digest excludes day-1 jobs; day-3 digest excludes the instantly alerted job; `notification_item` shows each job once per user.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-22 Telegram linking works securely
- **Steps:** Create link token; simulate `/start lnk_…` from Telegram user T; press Confirm.
- **Expected:** `telegram_account` linked to the user; token `confirmed`; audit event; web shows connected; bot sends confirmation; token hash (not token) stored.
- **Severity:** S1 · **Automation:** Auto-CI (fake Bot API)

### AT-23 Expired or reused linking tokens rejected
- **Steps:** Use a token after 10 min (clock advanced); reuse a confirmed token from another Telegram user; send malformed token 6 times in an hour.
- **Expected:** Generic messages; no link created; rate limit after 5; audit `telegram.link_reuse_attempt`.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-24 Telegram retries do not duplicate notifications
- **Steps:** Fake Bot API returns 502 twice then 200 for an alert; separately, return 429 retry_after=3.
- **Expected:** One `notification` row, one delivered message, attempts = 3 (429 not counted); no second notification for the same dedupe key.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-25 One user cannot access another user's data
- **Steps:** Generated test over the route table: user B calls every user-scoped GET/PATCH/DELETE/POST with user A's ids; Telegram commands with A's refs from B's chat; RLS check with repository filter disabled.
- **Expected:** All 404 (or empty lists); no data from A in any response body, export or notification; RLS returns 0 rows.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-26 Account deletion follows retention policy
- **Steps:** User with resume, matches, applications, Telegram link, consents, a job report → request deletion → advance 7 days → run deletion task twice.
- **Expected:** U rows deleted; resume object 404; audit rows anonymised; consent records retained with hashed id; job report kept with `user_id NULL`; Telegram final message then link removed; second run no-op; sign-in fails.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-27 Migration rollback preserves data
- **Steps:** Self-hosted fixture dump at 0010 → upgrade to head → verify → downgrade to 0010 → verify against original checksums.
- **Expected:** Checksums for all v1 tables identical after the round trip (excluding new-only tables); app at v1 code starts and lists the same jobs and applications.
- **Severity:** S1 · **Automation:** Auto-CI (migration job)

### AT-28 Source-health failures visible to administrators
- **Steps:** Cause 3 consecutive failures on an active source and 1 provider-wide schema change.
- **Expected:** Source health `degraded` then `paused` per rules; health events listed in admin within 1 minute; alert emitted to the ops channel; user-facing freshness notice increments.
- **Severity:** S2 · **Automation:** Auto-CI

### AT-29 Workers recover after interruption
- **Steps:** Start a collection, a match batch and a digest; kill the worker process mid-task (SIGKILL); start a new worker.
- **Expected:** Leases expire (≤ 2 min in test config); tasks re-run and complete; results identical to an uninterrupted run; no duplicate notifications; no stuck `running` rows.
- **Severity:** S1 · **Automation:** Auto-nightly

### AT-30 Concurrent scheduled runs do not corrupt data
- **Steps:** Run 3 scheduler instances and 4 workers for 30 minutes of simulated time with 200 sources, random failures and overlapping manual refreshes.
- **Expected:** At most one active run per source at any time; no duplicate jobs; no lost updates in `job_match`; one digest per user/channel/period; invariants J-1/J-2 hold (checked by a post-run validator).
- **Severity:** S1 · **Automation:** Auto-nightly

### AT-31 Self-hosted owner unaffected by upgrade
- **Preconditions:** Copy of a self-hosted database at 0010 with owner credentials, Telegram link (fake API), schedules, 300 jobs, 12 applications.
- **Steps:** `jobradar backup create` → `jobradar db upgrade` → `jobradar db verify-v2` → start `jobradar api` in self_hosted mode → sign in with the same username/password → open Discover, Applications → trigger scheduled search → Telegram `/status`.
- **Expected:** All checks pass; same counts; schedules fire; bot answers via polling; no SaaS configuration required; no new cost-bearing dependency.
- **Severity:** S1 · **Automation:** Auto-CI (E2E in self-hosted mode)

### AT-32 Web and Telegram capability parity
- **Expected:** Parity registry test passes; for the top 15 journeys (save, apply, stage change, filters, digest settings, pause, disconnect, run discovery) the state after a Telegram action equals the state after the web action.
- **Severity:** S2 · **Automation:** Auto-CI

### AT-33 Run discovery fetches safely and re-matches
- **Steps:** In SaaS, two users who follow the same employer call Run discovery at once; observe outbound requests; repeat within the source's minimum interval; exceed plan quota. In self-hosted, call Run discovery.
- **Expected:** SaaS: at most one priority collection per followed source (coalesced across users, per-source rate limit respected), none if the source was checked within its minimum interval; new matches appear; response states source freshness; quota exceeded → 429 with reset time; second concurrent call by the same user → 409. Self-hosted: configured sources are collected now, as today.
- **Severity:** S2 · **Automation:** Auto-CI

### AT-34 Data export complete and scoped
- **Expected:** Archive contains every file listed in DATA_RETENTION §3; JSON validates against export schemas; zero rows of other users (seeded 3 users); download link single-use, expires after 7 days.
- **Severity:** S1 · **Automation:** Auto-CI

### AT-35 Relevance never presented as hiring probability
- **Expected:** Copy scan over UI strings, bot templates, emails and API docs finds no probability/likelihood-of-hire phrasing; match views show the "not a prediction" note.
- **Severity:** S2 · **Automation:** Auto-CI (static)

### AT-36 Abuse limits enforced
- **Expected:** Login, registration, upload, search-now, export and webhook limits per API_CONVENTIONS §7 return 429 with headers; limits hold across 2 API instances (shared counter).
- **Severity:** S1 · **Automation:** Auto-CI

### AT-37 Duplicate logic migration keeps separate openings separate
- **Steps:** Upgrade a v1 fixture containing jobs grouped by the v1 company-and-title rule (same title in Pune and Berlin; two true duplicates on Greenhouse and the careers page with the same requisition id); open Jobs on the web and `/top` in Telegram.
- **Expected:** No v1 group becomes a merge; Pune and Berlin are two jobs with their own locations and no duplicate label; the true duplicates show as one job "Also posted 1 more time" with both postings and links; no "+N similar" label remains on web or bot (PRD-JOB-012).
- **Severity:** S1 · **Automation:** Auto-CI

### AT-38 Salary shown the same way on web and Telegram, with safe comparisons
- **Test data:** Jobs with: ₹20–25 LPA; €85k–105k per year; €85k–105k with no period; "$150k" with no currency code; no salary; "negotiable". User floor $100k / year.
- **Expected:** Web card, job detail, digest and Telegram card show identical salary strings from the shared formatter: source amount first, conversion separate and labelled approximate with rate date; "Pay period unknown" and "Currency not disclosed" shown and never converted; those jobs are "Not comparable" (not "Below your salary expectation"), stay visible, are excluded from bands and floor checks, and are never ineligible because of salary; band filter results state whether each job matched on source or converted salary (PRD-SALARY-006, -008, -009, -010).
- **Severity:** S1 · **Automation:** Auto-CI
