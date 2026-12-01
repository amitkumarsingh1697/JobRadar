# Phase 2B report: company discovery

Status: built, tested in CI with mocked HTTP, and run live on the owner's Mac on 2026-12-01 (results below). A follow-up adds the board lookup stage, whose live counts come from the next run.

## What was built

| Area | What it does | Where |
|---|---|---|
| Discovery run | A separate run (`kind=company_discovery`) with its own stages: harvest, probe, website, wikidata, score. Only one run can be active at a time. A failed stage is recorded with a redacted error, and the later stages still run. | `application/discovery.py` |
| Harvest | Turns new hiring signals from job runs into companies. Matching tries, in order: the same ATS board, the same domain, then the same name or alias. Conflicting evidence never merges automatically; it becomes a merge candidate. A fuzzy name match (score ≥ 92) needs a second clue: the same domain label, the same HQ country or a similar board on the same ATS. Two unrelated names on one apply domain mean a shared host, not the same company. Each signal is processed once, so re-runs are idempotent. | `_harvest`, `_resolve` |
| Identity | The registrable domain (eTLD+1) comes from tldextract's bundled list, with no network access. ATS, job-board, social, shortener and restricted domains can never become a company domain. Names are compared with legal suffixes stripped. | `domain/companies.py` |
| Board lookup (follow-up) | Companies that came only through job boards (Himalayas, RemoteOK, We Work Remotely) have no website, domain or ATS board, because those boards hide the employer's links. This stage guesses up to 3 board tokens from the name ("Grafana Labs" gives `grafanalabs`, `grafana-labs`, `grafana`) and tries Greenhouse, Ashby and Lever. A board is accepted only when one of its open roles has exactly the title of a role already seen for that company. A board that another company owns becomes a merge candidate. Each company is tried once per 30 days, 40 companies per run by default. Turn it off with `--no-lookup` or a budget of 0. | `_lookup` |
| ATS probe | Fetches the official public endpoints of Greenhouse, Ashby, Lever and Workable for discovered companies. It stores open-role snapshots (counts only), verifies boards and sets the ATS status. Workday, SmartRecruiters and similar ATSs are recorded as "detected, unsupported". A 503 or a timeout never counts as "no roles", and a 404 marks the board failed. The default budget is 300 probes per run. A company is re-checked weekly, unless it is new. | `_probe` |
| Websites | Reads the homepage and at most one careers page, through SafeFetcher with robots.txt respected (RFC 9309: a 5xx or 429 means "disallowed"). It verifies the official site when the page title or schema.org Organization names the company, and finds the careers link on the same domain, ATS links and embeds, the HQ country from schema.org, and a category from keyword rules. Restricted sites are refused before and after redirects. The default budget is 200 companies per run. | `_websites`, `infrastructure/enrich/robots.py` |
| Wikidata | Searches by name, but accepts an entity only when its official website (P856) has the same registrable domain as a domain already held for the company. It stores the QID, HQ, industry and parent, each with a quote. On a 429 it stops for the rest of the run, as Wikidata asks. | `_wikidata`, `infrastructure/enrich/wikidata.py` |
| India evidence | The §4.8 ladder: `india_confirmed` > `india_remote_explicit` > `remote_worldwide_structured` > `remote_region_unclear` > `excluded_regions_only` > `unknown`. Each level keeps its quote. "Remote" alone is "unclear", never India. Some excluded roles plus some silent ones give `unknown`, not "excluded only". Evidence older than 90 days decays. | `india_ladder` |
| Relevance | The §5 components and weights, computed over known parts only, with coverage shown. As with job Priority, a score judged on little evidence is pulled toward the neutral 50. Staffing agencies score 40 on category. Credibility comes only from official-source verification. Confidence (low, medium or high) reflects verification and freshness. The hiring trend is shown only once there are 4 or more snapshots. | `relevance`, `hiring_trend` |
| Review queue | A company enters `suggested` only when relevance ≥ 60 **and** it has at least one open role matching the owner's targets. A suggestion falls back after 60 days without a decision or when relevance drops. After 3 checks with no open roles a company becomes `dormant`. A rejected company stays out for 180 days, and returns only if relevance rose by 20 points or more and new roles appeared. The system changes only `discovered_low`, `suggested` and `dormant`. | `_system_transition` |
| Owner decisions | Approve (as approved, priority or watch), reject (with a reason), or block, all with idempotency keys and an audit trail. System and scheduler actors are refused. Blocking a parent lists its subsidiaries for the owner to block too; it never blocks them silently. Job runs read only verified boards of approved, priority and watch companies. | `decide` |
| Merges | Merge or keep separate. A merge moves jobs, boards, domains, facts, decisions and signals to the surviving company and keeps the old names as aliases, so later job runs route to the survivor. A block carries over. | `resolve_merge` |
| Owner seeds | `discover add <url>` takes an ATS or company URL, and `discover import file.csv` takes up to 1,000 rows. LinkedIn and other restricted sites, private IPs and non-HTTP URLs are refused. | `add_seed`, `import_csv` |
| New sources | Workable (ATS) and Hacker News "Who is hiring" via the Algolia HN API (board). Both are **off until a live probe passes**, because their field names are not verified yet. HN posts that do not follow the "Company \| Role \| Location" line are rejected with a reason, never guessed. | `infrastructure/sources/workable.py`, `hackernews.py` |

Changes outside discovery:

- Job runs now create unknown companies as `discovered_low` (migration `0003` converts the old auto-created `suggested` rows), so only a discovery run fills the review queue.
- Job runs resolve a company through its aliases.
- Signals now record the job and the company domain.
- `companies list` shows only the owner's catalog.

Migration `0003` adds these tables: `company_alias`, `company_domain`, `company_fact`, `company_snapshot`, `company_score`, `company_decision` and `company_merge_candidate`. It also adds discovery columns on `company`, `company_board` and `discovery_signal`, and a one-active-discovery-run index. Upgrade, downgrade and `alembic check` were run.

New preferences section `discovery`: thresholds, per-run budgets, website/Wikidata switches, category scores, relevance weights and suppression windows. All are validated.

## Live run on the Mac (2026-12-01)

Main at fc543fd with migration 0003 applied; 457 tests passed on the Mac.

| Step | Result |
|---|---|
| Job run | Succeeded, 2,637 jobs kept. Hacker News and Workable were skipped (off until their live gates pass). |
| Harvest | 1,837 signals: 1,165 matched an existing board, 672 matched a name, 0 new companies. |
| Probe | 0 boards due (all were checked by the job run). |
| Website / Wikidata | 1 company checked, 1 Wikidata match. Almost no company had a known domain. |
| Score | 281 scored, 12 moved to the review queue. |
| Status counts | approved 3, blocked 1, discovered_low 266, suggested 12. Merge candidates: 0. |
| Hacker News gate | PASS: 118 jobs parsed from the latest thread; 117 posts rejected (no "Company \| Role \| Location" first line, or no engineering role in it). |
| Workable gate | Not run: no Workable board token was known to test with. Stays off. |

Review queue: Airbnb, Celonis, Customer.io, Grafana Labs (70.0); BeyondTrust, CircleCI (67.6); Affirm, Discord, Gemini, Maven Clinic, Pinterest, Reddit (63.3). All 12 had `remote_worldwide_structured` India evidence, no ATS board, no verified website and credibility 0. The board lookup stage was added to close that gap.

## Tests

470 tests pass (366 before Phase 2B, 104 new), and coverage is 94 %. ruff, mypy (strict) and the import-linter contracts are clean.

New negative and edge cases:

- ATS hosts, LinkedIn, Indeed, shorteners, IPs and unknown TLDs never become company domains.
- A name prefix ("Nova" vs "Novartis") does not verify a website.
- One shared apply host does not merge two companies.
- A fuzzy name with no second clue does not create a merge candidate.
- A blocked company gets no new boards.
- A 503 or 404 probe is recorded and never counts as "no roles".
- robots.txt disallow means the page is never requested.
- A Wikidata entity with another website is refused.
- A Wikidata 429 stops the stage.
- A crashed stage is recorded with secrets redacted.
- A second concurrent discovery run is refused.
- A system actor cannot approve or merge.
- An SQL-like company id is refused.
- Rejected companies stay suppressed.
- Board lookup: a board whose roles share no title with the company is refused; a board owned by another company becomes a merge candidate; a company is not looked up again within 30 days; the stage can be switched off; the board fetched by the lookup is not fetched again by the probe in the same run.
- A CSV formula as a company name is stored as text.

## Not done, and why

| Item | Status |
|---|---|
| Live counts for the board lookup stage | Come from the next `jobradar discover run` on the Mac. |
| Workable and HN live gates | Probe on the Mac: `jobradar probe --source hackernews` and `--board workable:<company>`. They are enabled only after a pass. |
| Weekly schedule (Sunday 10:00 IST) and Telegram digest | Phase 4 (scheduler and Telegram). Run `jobradar discover run` by hand until then. |
| Companies UI (§8) | Phase 5. |
| Optional LLM classification, Common Crawl seeding, Adzuna and GitHub signals | Post-MVP, as planned. Classification uses deterministic keyword and Wikidata rules only. |
| Retention clean-up (signals 180 d, excerpts 30 d) | No homepage text is stored (only quotes ≤ 500 chars). Signal clean-up comes with the Phase 4 scheduler. |
| Two employers with the same name | Job runs have keyed companies by normalized name since Phase 1, so same-name employers share one row until the owner splits them by hand. Boards and domains that conflict are flagged for review. |
