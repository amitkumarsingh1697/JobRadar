# Phase 2 report: filtering, scoring, verification, tracking, exports

Status: built, tested in CI, and run live on the owner's Mac on 1 Dec 2026 (results below). Personal preferences are not imported yet, so Fitness is low-evidence for every job; ranking will sharpen once the owner's skills and pay floor are in.

## What was built

| Area | What it does | Where |
|---|---|---|
| Preferences | Versioned revisions in PostgreSQL (`preference_revision`). YAML import (merge or replace) and export, `set` for one dotted path, history. Validation names the field and the rule, never the submitted value. Personal sections are never written to the audit log. Every change re-evaluates all open jobs. | `application/preferences.py`, `domain/preferences.py` |
| India eligibility | `confirmed` only with explicit India evidence (regions, an Indian location, or a description phrase such as "remote … India"); `likely` with worldwide/APAC evidence; `excluded` with a region list or non-India on-site/hybrid location; otherwise `unknown`. The word "remote" alone never counts. Evidence quotes are stored. | `domain/eligibility.py` |
| Location tiers | 1 remote + India-eligible + USD, 2 remote + India-eligible, 3 Noida, 4 Gurugram, 5 Delhi NCR, 6 rest of India, 7 international on-site/hybrid; unknown when evidence is missing. | `domain/eligibility.py` |
| Hard filters | Reject: blocklisted company, junior or non-engineering title, max experience ≤ 3 years, older than 60 days (unless `allow_stale`), remote with India excluded, international without visa sponsorship. Uncertain (never rejected) for missing data. Every result carries reasons. | `domain/eligibility.py` |
| Scores | Fitness over known components only, with coverage and a low-evidence flag below 60 %. Priority is bounded additive (45/20/10/10/10/5); a Fitness judged on little evidence is weighted toward neutral 50 by its coverage. Confidence is data completeness × source reliability. Unknown pay and unknown dates are neutral, never zero. | `domain/scoring.py`, `application/evaluation.py` |
| Verification | ATS listing → `verified_open`; board listing → `likely_open`. An ATS job missing from a successful, complete board fetch is `unverified`; `closed` needs two absences at least 12 hours apart. Failed fetches and parse errors never count as absence. A job that reappears is open again. Checks are recorded only on state changes. | `domain/verification.py`, run stage `verify` |
| Runs | New stages `verify`, `eligibility`, `score`, `export` run in every discovery run. An export failure is recorded on the stage and never fails the run. | `application/runs.py` |
| Tracker | 12 statuses with an append-only history. Idempotency keys (for Telegram buttons later) never apply twice. Setting the same status is a no-op. First `applied` date is kept. JobRadar never applies for the owner. | `application/tracker.py` |
| Exports | XLSX and CSV of ranked jobs, written under the data directory with mode 600 and recorded with a SHA-256. Spreadsheet formulas from job text are neutralized (CSV injection). Markdown run report. | `application/exports.py` |
| Manual intake | By URL (fetched only through SafeFetcher; schema.org `JobPosting` JSON-LD first, page text as fallback) or pasted text. LinkedIn, Naukri, Indeed, Glassdoor and similar sites are refused before any request and after redirects; the owner pastes text instead. | `domain/intake.py`, `application/intake.py` |

New CLI commands: `prefs show|set|import|export|history`, `jobs list` (ranked, rejected hidden by default), `jobs explain`, `jobs status`, `jobs reevaluate`, `applications list|show`, `export`, `runs report`, `intake url|text`.

Migration `0002` adds the tables `preference_revision`, `job_score`, `verification_check`, `application`, `application_event`, `export`, and evaluation columns on `job` with check constraints. Upgrade, downgrade and `alembic check` were run.

## Tests

350 tests pass (159 from Phase 1, 191 new): 141 unit tests for eligibility, tiers, experience parsing, filters, scoring, verification, preference validation, intake parsing and spreadsheet safety; 50 integration and CLI tests on PostgreSQL. Coverage 95 %. ruff, mypy (strict), import-linter contracts and pip-audit are clean.

Notable negative and edge cases covered: "Indiana" is not India; "remote" alone is never India; JavaScript skill does not match Java; missing dates and pay are neutral; a 503 board fetch never closes a job; absences less than 12 hours apart never close a job; YAML with Python object tags is refused; SQL-like text in a preference path is refused; naive datetimes are refused; formula text in a job title is neutralized in both XLSX and CSV; `javascript:`, `file:`, credentials-in-URL and private IP addresses are refused for intake.

## Not done in Phase 2, and why

| Item | Status |
|---|---|
| Reviewed sample of 20 real jobs with explanations | Partly done: the top 25 and 5 full explanations were reviewed from the first live run (below). A full review of 20 is repeated after the owner's preferences are imported. |
| HN "Who is hiring", Workable, Adzuna gates | Moved to Phase 2B with company discovery: Workable is a per-company ATS like Greenhouse, HN is a monthly thread, and Adzuna needs a free API key that the owner must register for. |
| Single-job endpoint check before closing | Not called yet; closure evidence says "single-job endpoint not checked". Planned with the scheduler (Phase 4) so rechecks run without a discovery run. |
| Projects component of Fitness | Needs the claim profile (Phase 3). It is reported as unknown, so it lowers coverage and never the score. |
| Personal preferences | Not in the repository by design. The owner imports them on the Mac from a private file (example: `docs/examples/prefs.example.yaml`). |


## First live run (owner's Mac, 1 Dec 2026, 04:33 UTC)

All 7 sources, with Stripe (Greenhouse), OpenAI (Ashby) and Palantir (Lever) as verified boards. 350 tests passed on the Mac first.

- Run succeeded in 74 s: 2,638 postings normalized, 2,605 distinct jobs (33 were the same job on two sources), 0 source failures.
- Eligibility: **372 eligible, 765 uncertain, 1,468 rejected**. Top rejection reasons: role outside engineering (298), remote restricted to regions without India (176), junior or intern (66), then postings older than 60 days.
- Verification: 2,605 listed; none closed. Export: 1,137 rows to XLSX.

Review of the top 25 and five full explanations found four problems, fixed in the follow-up PR:

| Found | Fix |
|---|---|
| "Senior Software Engineer (Java) - US Remote" was eligible because the aggregator said "Anywhere in the World" | A region named next to "remote"/"only"/"based" in the title now excludes India (the title wins over a generic region list). "US" must be written as a country code, so the word "us" does not trigger it. |
| RemoteOK text showed "youâll" (double-encoded UTF-8) | Text is repaired piece by piece at parse time; correct text (São Paulo, ₹) is untouched. |
| The word "be" counted as a B.E. degree in the education component | Degrees need their dotted or explicit form. |
| The run report and `jobs list` ordered tied priorities differently; the CLI label "dedup" was unclear | Same tie-break everywhere; the label is now `already_known` (jobs seen in an earlier run). |
