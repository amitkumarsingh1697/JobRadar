# JobRadar — Source Feasibility Matrix

Snapshot: 2026-11-30. Every source below was checked against its own documentation pages where they could be read. This file is the authority for which adapters may be built. Terms can change; each adapter stores `terms_checked_at` and the run report warns when it is older than 90 days.

## Status vocabulary

| Status | Meaning |
|---|---|
| **GO** | Documented public interface read today; use for a personal tool is not prohibited by anything read. Eligible for Phase 1. |
| **GO-VERIFY** | Interface widely used and partially documented, but a key fact (official doc page or live endpoint) could not be confirmed today. Build only after Phase 1 confirms it live; otherwise downgrade. |
| **CONDITIONAL** | Legitimate, but needs an owner action (registration, key, paid plan, OAuth consent) and/or has a restriction the owner must accept. Off by default. |
| **DEFERRED** | Feasible but low value or high cost for MVP. |
| **UNSUPPORTED** | No documented permitted interface found, or terms read today prohibit the use. Will not be built. |

"Live" below means the documentation subagent's own HTTP fetch on 2026-11-30, not a JobRadar adapter test. **No JobRadar adapter exists yet; no source is "implemented".**

## Summary table

| # | Source | Category | Status | Auth | Key restriction | India/remote evidence field | Phase |
|---|---|---|---|---|---|---|---|
| 1 | Greenhouse Job Board API | ATS | **GO** | None for GET | Unspecified rate limit ("may be rate limited") | `location.name` free text only; no remote flag | 1 |
| 2 | Ashby Public Job Posting API | ATS | **GO** | None shown | None stated | `isRemote`, `workplaceType`, `location`, `secondaryLocations`; compensation opt-in | 1 |
| 3 | Lever Postings API (`api.lever.co/v0/postings/{site}`) | ATS | **GO-VERIFY** | None (secondhand) | Official doc page not readable today; live test failed from the fetch tool | `categories.location`, `workplaceType` (ASSUMED) | 1 (gate) |
| 4 | SmartRecruiters | ATS | **UNSUPPORTED (as public source)** | API key / OAuth (X-SmartToken) | Posting/feed APIs are customer- or partner-keyed | — | — |
| 5 | Workable public account endpoint (`/api/accounts/{subdomain}`) | ATS | **GO-VERIFY** | None (documented on help article) | Response schema and rate limits not read; per-IP limits reported secondhand | `telecommuting`, `workplace_type`, `country_code` (SPI schema; public schema unverified) | 2 (gate) |
| 6 | Workday | ATS | **UNSUPPORTED** | — | No public candidate API documented; Workday site terms prohibit scraping and "applications that interact with our Sites without our prior written consent" | — | — |
| 7 | Adzuna | Aggregator | **CONDITIONAL** | app_id + app_key (free registration) | ToS: each displayed advert labelled "Adzuna" + link; personal job search permitted; numeric quota only in account; **India coverage not confirmed** | Location text, salary (some estimated, must be labelled) | 2 |
| 8 | Jooble | Aggregator | **DEFERRED** | Per-country key | 100 req/day/key free; `link` goes to Jooble not the employer; site terms restrict copying/bots and API-specific terms not found | — | later |
| 9 | Careerjet | Aggregator | **UNSUPPORTED** | Partner account, declared static IPs | T&C prohibit "Build or maintain an independent job database" and bulk extraction unrelated to displaying to jobseekers; personal tools not a listed purpose; dynamic IPs unsupported | — | — (unless written permission) |
| 10 | JSearch (OpenWeb Ninja) | Aggregator (Google for Jobs data) | **CONDITIONAL (paid beyond 200/mo)** | API key | Free 200 req/month hard limit; Pro $25/mo; terms page not read; apply links often third-party (`is_direct:false`) | `country=in` documented | later, owner approval |
| 11 | SerpApi Google Jobs | Aggregator (paid) | **CONDITIONAL (paid)** | API key | Free 250 searches/mo; Starter $25/mo; legal page not read; Google terms not checked | `gl` param (India not confirmed) | later, owner approval |
| 12 | Remotive | Remote board | **GO** (with limits) | None | Max ~4 calls/day advised; >2/min blocked; 24 h delay; must link back + credit Remotive; no re-submission to other job sites | `candidate_required_location` | 1 |
| 13 | RemoteOK | Remote board | **GO** | None | Must link back (follow) and credit Remote OK, else access suspended; no logo use | `location` free text ("US Only") | 1 |
| 14 | Himalayas | Remote board | **GO** | None (free key raises limits) | Link back + credit; Apply must use `applicationLink`; no redistribution to other boards | `locationRestrictions` (empty = worldwide), `timezoneRestrictions`, salary + period | 1 |
| 15 | We Work Remotely RSS | Remote board | **GO** | None | Attribute links back to WWR | `region` ("USA Only", "Anywhere in the World") | 1 |
| 16 | Working Nomads | Remote board | **UNSUPPORTED** | — | No official API/feed documentation found | — | — |
| 17 | Arbeitnow | Remote/EU board | **DEFERRED** | None | Free; commercial use needs fee; mostly German/EU roles; low relevance for India-eligible remote | `remote` boolean, `location` | later |
| 18 | HN "Who is hiring?" via Algolia | Community | **GO** (low volume) | None | Rate limit not verified (docs page did not render); comments are free text, heavy parsing | Free text ("REMOTE (India OK)") | 2 |
| 19 | Gmail job-alert ingestion | Email | **CONDITIONAL** | OAuth, `gmail.readonly` | Must use Google "Personal" user type or accept 7-day token expiry (see below) | Per-alert parser | 6 |
| 20 | Manual intake (URL / pasted JD) | User | **GO** | n/a | SSRF controls; respect robots/blocks; fall back to paste | Whatever the page/text states | 2 |
| 21 | LinkedIn / Naukri / Indeed / Glassdoor / Instahyre / Foundit / Cutshort / Hirist sites | Restricted | **UNSUPPORTED (scraping)** | — | Prohibited by policy and spec §4F; covered only via the owner's own email alerts (row 19) or pasted JDs (row 20) | — | — |
| 22 | Amazon careers search (`www.amazon.jobs/en/search.json`) | Employer site | **GO-VERIFY (owner override)** | None | No documented public API; the site terms restrict automated access. The owner chose on 2026-12-19 to read it for the candidate instance only: off until `probe` passes and the owner enables it, one request per 3 s, HR terms and chosen countries only, ≤200 results per term. robots.txt allowed `/en/search` on the probe date | `normalized_country_code`, `normalized_location` | candidate instance |

## Per-source notes and evidence

### 1. Greenhouse — GO
- Docs: `docs.greenhouse.io/job-board.html` (302 from developers.greenhouse.io). `GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs` (+ `?content=true`), single job `.../jobs/{id}` (adds `first_published`, `pay_input_ranges` with `pay_transparency=true`).
- Auth: docs say only the application POST requires Basic Auth.
- Live: HTTP 200 JSON for board `stripe` on 2026-11-30.
- Rate limit: "Requests may be rate limited for security and traffic reasons." No numbers → JobRadar self-limits (1 req/s per host, one board list per run, detail fetch only for new/changed IDs).
- Closure: not documented. JobRadar treats "missing from a board list on 2 consecutive successful fetches ≥ 12 h apart" + single-job 404 as `closed`; one missing observation → `unverified`.
- Limitation: no structured remote flag. Remote/India eligibility must be inferred from location text and description and is usually `unknown`.

### 2. Ashby — GO
- Docs: `developers.ashbyhq.com/docs/public-job-posting-api`. `GET https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true`. Returns "all currently published Job Postings".
- Structured fields: `isRemote`, `workplaceType`, `publishedAt` (last published, not original), compensation tiers. `isListed=false` = direct-link only.
- Note `publishedAt` semantics: stored as `source_published_at` with `date_interpretation = last_published`.

### 3. Lever — GO-VERIFY
- Official doc (GitHub `lever/postings-api`) could not be fetched today; the third-party guide describes `GET https://api.lever.co/v0/postings/{site}?mode=json` as open. The live request failed from the documentation tool (client error, no status). This may be the tool's network, not Lever.
- Gate: Phase 1 runs one live probe from the owner's server. If it returns JSON for a known company, promote to GO; otherwise UNSUPPORTED.

### 4. SmartRecruiters — UNSUPPORTED as a public source
- Docs say the Posting API "supports both API Key and OAuth 2.0 Client Credentials", and the feed endpoint uses `X-SmartToken`. These are keyed for customers/partners. No open candidate-side listing was documented on the pages read.
- Re-evaluate only if a public, documented company-postings endpoint is confirmed.

### 5. Workable — GO-VERIFY (Phase 2)
- Help article "Using the Workable API to create a careers page" documents `GET https://www.workable.com/api/accounts/{subdomain}?details=true` without a token, "to get the list of your published jobs only". Intended for the employer's own careers page; using it for third-party monitoring is not addressed. Response schema and rate limits not read.
- Gate: read the readme reference + rate-limit page in Phase 2; probe one company; keep request volume minimal.

### 6. Workday — UNSUPPORTED
- No public candidate-facing API documented. Workday's site terms (updated 2026-08-13) prohibit "data mining, robots or similar data gathering" and "applications that interact with our Sites without our prior written consent". Those terms govern workday.com; customer career sites (`*.myworkdayjobs.com`) are not explicitly addressed, so there is no documented permission. Not built. Workday-hosted roles reach JobRadar only via email alerts or manual intake.

### 7. Adzuna — CONDITIONAL
- Free key on registration; limits "shown in your account". Personal job search is a permitted use. ToS require each displayed advert be labelled "Adzuna" (≥116×23 px) and hyperlinked; salary estimates labelled "Adzuna Jobsworth". On termination, delete all Adzuna data.
- **India not confirmed** on official pages read. Gate: owner registers; Phase 2 calls the country list/`in` endpoint; if India unsupported, use only for international tier 7.
- `redirect_url` points at Adzuna; aggregator listings are never proof of openness (verification state max `likely_open` unless the employer URL is resolved).

### 8. Jooble — DEFERRED
- 100 requests/day/key/country free; `link` is "Direct URL to the job posting on Jooble". API-specific terms were not found and the site terms restrict copying and bots. Low marginal value vs. risk; revisit only with written confirmation.

### 9. Careerjet — UNSUPPORTED
- Careerjet T&C (read today) say the API must not be used to "Build or maintain an independent job database, search index" or bulk-extract listings "for purposes unrelated to displaying them to jobseekers"; personal tools are not listed and require contacting them; static declared IPs required. JobRadar's persistent tracker is an independent job database. Not built without written permission.

### 10. JSearch — CONDITIONAL, paid beyond free tier
- Official page: Free 200 requests/month hard limit, 1000/h; Pro $25/mo (10k); PAYG $0.005/request. `country=in` supported. Terms not read. Sample apply links are LinkedIn/aggregators (`is_direct:false`).
- Requires owner approval (paid) and a terms read. Not MVP.

### 11. SerpApi — CONDITIONAL, paid
- Free 250 searches/mo; Starter $25/mo for 1,000. Scrapes Google Jobs; legal page and Google's terms not checked. Not MVP.

### 12. Remotive — GO with strict limits
- `GET https://remotive.com/api/remote-jobs` (category, company_name, search, limit). "we advise max. 4 times a day"; "more than 2x per minute will be blocked"; "Jobs displayed are delayed by 24 hours". Must "link back to the URL found on Remotive AND mention Remotive as a source". "Please do not submit Remotive jobs to third Party websites".
- Note: the documentation tool's robots check refused the live endpoint; the endpoint is documented for programmatic use. Phase 1 probe confirms.
- Adapter: hard cap 4 fetches/24 h, one request per fetch, attribution in UI and Telegram.

### 13. RemoteOK — GO
- `https://remoteok.com/api` live 200. First array element is legal text: "Please link back (with follow, and without nofollow!) ... and mention Remote OK as a source ... If you do not we'll have to suspend API access." No logo use.
- `salary_min/max` = 0 when absent → JobRadar maps 0 to **unknown**, never zero.

### 14. Himalayas — GO (best remote-eligibility signal)
- Browse `https://himalayas.app/jobs/api` (cursor, ≤20/page), search `/jobs/api/search`, and single-job status `/jobs/api/companies/:company/jobs/:slug` (useful for verification). Live 200 (totalCount 120,255).
- No key required; free key: 60 req/min, 10,000/day.
- `locationRestrictions` empty = worldwide; "India" present = India allowed. `pubDate` = last updated, not original posting. Salary not normalized to annual since 2026-06-08 (`salaryPeriod` must be honoured).
- Docs contradict themselves on refresh (24 h vs 1–2 h); treat as ≤24 h delayed.
- Terms: link back + credit; Apply must use `applicationLink`; no redistribution. JobRadar is private and does not redistribute.

### 15. We Work Remotely — GO
- `https://weworkremotely.com/remote-jobs.rss` and category feeds (e.g. `/categories/remote-programming-jobs.rss`); live 200. "Anyone can use the feed, all we ask is that you attribute the links back". `region` field gives eligibility text. No salary field.

### 16. Working Nomads — UNSUPPORTED
- No official API or feed documentation found; only third-party scrapers. Not built.

### 17. Arbeitnow — DEFERRED
- `https://www.arbeitnow.com/api/job-board-api`, no key; live 200. Commercial use needs a fee; personal use not addressed. Mostly German/EU roles → low value for tiers 1–6.

### 18. HN Who is hiring — GO (Phase 2)
- `https://hn.algolia.com/api/v1/search?tags=ask_hn,author_whoishiring` finds monthly threads (live 200). Comments are fetched by item ID. Rate limits not verified (docs are JS-rendered). One thread per month, cached; parsed deterministically first, LLM fallback with budget cap.

### 19. Gmail alert ingestion — CONDITIONAL (Phase 6)
- Verified from Google's "Manage App Audience" page: apps in **Testing** status issue authorizations that "expire seven days from the time of consent", including refresh tokens, for any scope beyond basic profile. Unusable for an unattended service.
- Verified: a project configured with user type **Personal** limits authorization to "the single Google Account that created the application", and is "not subject to the OAuth user cap or 7-day test user token expiration, and do[es] not display the unverified app screen". The choice is one-time and cannot be changed later.
- Not verified today: whether `gmail.readonly` is classed "restricted" (expected yes; it only matters for External/Production apps, which JobRadar does not use).
- Plan: owner creates a dedicated Google Cloud project with user type Personal, using the same Google account that receives the alerts. If the alerts land in a Workspace account, Internal type is used instead. Documented in DEPLOYMENT.md §Gmail.
- Platforms that send alert emails (LinkedIn, Naukri, Instahyre, Hirist, Foundit, Cutshort): the owner subscribes manually. Email formats are unverified; each parser ships only with owner-supplied redacted fixtures.

### 22. Amazon careers search — GO-VERIFY (owner override, 2026-12-19)
- `GET https://www.amazon.jobs/en/search.json?base_query=<term>&normalized_country_code[]=IND&result_limit=100&offset=<n>&sort=recent` returned JSON on 2026-12-19 (138 HR roles in India). `loc_query` is ignored; the ISO-3 country filter works. robots.txt did not disallow the search path that day.
- Amazon's site terms restrict automated access. The owner read that and chose to proceed for the candidate instance only. The adapter (`amazon_jobs`) ships **disabled**, like every GO-VERIFY source: it needs a passing `jobradar probe --source amazon_jobs` and the owner's enable. It only runs the terms in `JR_CAREERS_SEARCH_TERMS` (≤8) for the countries in `JR_CAREERS_COUNTRY_CODES` (≤4), at most 200 results per term, one request every 3 s. If Amazon blocks or challenges the reader, it is turned off, never worked around.
- Same day, same owner request, **not built**: Workday customer sites (`*.myworkdayjobs.com`, e.g. Deloitte, PwC, Capgemini) answered automated reads with HTTP 429 and a "Security Check" page, and Microsoft careers answered 403/429. Both actively block automated access, so they stay UNSUPPORTED (row 6). Morgan Stanley and Microsoft (Eightfold) and KPMG India (Oracle Recruiting) are reached the supported way: the candidate subscribes to each careers site's job alerts and Gmail ingestion (row 19) reads them. Alerts sent from `myworkday.com`, `eightfold.ai`, `oraclecloud.com` and `amazon.jobs` are classified as job alerts, and HR titles (recruiter, executive, associate, partner, coordinator…) are kept as leads.

### 20. Manual intake — GO
- Security controls in SECURITY.md §SSRF. If the page is blocked, restricted, or JS-only, the user pastes the JD.

## Coverage honesty statement

Given today's evidence, the MVP's direct coverage is: Greenhouse + Ashby (+ Lever if the probe passes) for a curated company list, plus four remote boards (Himalayas, RemoteOK, Remotive, WWR), plus manual intake. Indian product companies on Greenhouse/Lever/Ashby are covered only if they are in the approved catalog. Large Indian employers on Workday, Naukri-only postings and LinkedIn-only postings are **not** covered until Gmail alerts (Phase 6). Expected weekly volume of tier-1 (remote USD, India allowed) Java lead roles is **unknown** and will be measured in Phase 1, not estimated here.

## Sources the owner adds (JR-P2-08)
A public RSS or Atom job feed the owner pastes is read when the site's robots.txt allows it, at most about once an hour. Careers pages are opened only to find a job board or feed they link to. Sites marked manual above stay manual: the check says so and points to alert emails or single jobs.

## Company discovery sources
Company-discovery sources (hiring signals, ATS patterns and probes, official websites, Wikidata, Common Crawl, paid firmographics) have their own feasibility table in COMPANY_DISCOVERY.md §3.

## Initial company catalog approach
No company list is claimed as verified. Phase 1 ships a seed file of ≤25 candidate companies the owner approves. Each entry is probed (board token resolves, returns JSON) before `status=verified`. Discovery (`/addcompany <url>`) detects `boards.greenhouse.io/<token>`, `jobs.lever.co/<site>`, `jobs.ashbyhq.com/<name>` patterns and proposes an entry for approval; it never auto-adds.
