# JobRadar — Company Discovery Engine (design)

Added on 2026-12-01 at the owner's request. **Implemented in Phase 2B** (CLI first); see PHASE2B_REPORT.md for what was built, the deviations from this design and what is still open.

## 1. Goals and non-goals

**Goals**
- Find companies continuously instead of relying only on a fixed list. Main sources are public hiring activity (jobs the system already sees), the ATS ecosystems JobRadar can read legitimately, official company websites and open company data.
- For each company, resolve and store, with evidence and a last-verified time: official website, careers URL, HQ and operating regions, industry, company type, ATS provider and board ID, and India-hiring evidence.
- Rank companies by relevance to the owner's profile and propose them for approval. **Nothing enters the approved catalog automatically.**
- Run incrementally: process new signals and companies that are due for a re-check. Never rebuild the whole catalog.

**Non-goals / hard constraints**
- No claim of "global coverage" or of any company count. The UI shows only the counts actually discovered and verified, with the source of each.
- No scraping of restricted sites. LinkedIn, Glassdoor, AmbitionBox, Wellfound, Crunchbase web pages, Naukri and NASSCOM directories are not crawled.
- Remote ≠ India. India eligibility needs explicit evidence (§6).
- Company discovery and job discovery are **separate workflows** with separate runs, schedules, tables and budgets. Job discovery reads only companies whose status is `approved`, `priority` or `watch`.

## 2. Where it sits

```mermaid
flowchart LR
  subgraph JD["Job discovery (existing pipeline)"]
    JR[Job runs] -->|emits company signals| SIG[(discovery_signal)]
  end
  subgraph CD["Company discovery (new, separate workflow)"]
    H[Harvest signals] --> N[Normalize & resolve entity]
    N --> V[Verify website & careers page]
    V --> A[Detect ATS + board id]
    A --> P[Probe public listings: counts only]
    P --> C[Classify type & industry]
    C --> R[Hiring regions & India evidence]
    R --> S[Relevance score + confidence]
    S --> Q[Suggestion queue]
  end
  SIG --> H
  EXT1[(Wikidata, CC0)] --> C
  EXT2[(Common Crawl index, rate-limited)] -.later phase.-> H
  OWN[Owner: /addcompany, URL, CSV import] --> H
  Q -->|explicit approve| CAT[(company: approved / priority / watch)]
  CAT --> JR
```

Processes: no new container. Discovery runs as Celery tasks on the existing worker, triggered by its own `schedule` rows (`kind=company_discovery`). The scheduler, budgets, audit and source-health machinery are shared.

## 3. Source strategy and feasibility

Status vocabulary as in SOURCE_FEASIBILITY.md.

| # | Discovery source | What it yields | Status | Limits / cost | Phase |
|---|---|---|---|---|---|
| D1 | **Hiring signals from enabled job sources** (Himalayas, RemoteOK, Remotive, WWR, HN, later Adzuna) | Company name, apply URL (often reveals the ATS and board token), job titles, locations | **GO** (same terms as the job sources: attribution, no redistribution) | Free. No extra requests: signals are captured during job runs. | 2B (capture starts in Phase 1) |
| D2 | **ATS URL pattern detection** on apply/careers URLs | `boards.greenhouse.io/<t>`, `job-boards.greenhouse.io/<t>`, `jobs.lever.co/<s>`, `jobs.ashbyhq.com/<n>`, `apply.workable.com/<sub>`, `*.myworkdayjobs.com`, `jobs.smartrecruiters.com/<c>` | **GO** (string parsing only) | Free | 2B |
| D3 | **Official ATS probe** (Greenhouse / Ashby / Lever / Workable public endpoints) | Proof that a board exists, open-role count, titles, locations, pay ranges where published | **GO / GO-VERIFY**, exactly as in SOURCE_FEASIBILITY | Self-imposed: ≤1 req/s per ATS host, ≤300 probes per discovery run (configurable) | 2B |
| D4 | **Company website and careers page** (homepage + one careers page, robots.txt respected, `safe_fetch`) | Official domain confirmation, careers link, ATS embed scripts, schema.org `Organization` / `JobPosting` JSON-LD | **GO**, with conditions: robots allow, no login or JS rendering, ≤3 pages per company per check | ≤2 fetches per company per check, 30 s timeout | 2B |
| D5 | **Wikidata** (SPARQL / entity API) | Official website (P856), HQ location/country (P159/P17), industry (P452), parent/subsidiary (P749/P355), stock exchange (P414), employee count (P1128) | **GO**. Verified 2026-11-30: data is CC0; must send a descriptive User-Agent; on 429 "stop sending further requests for a while". Numeric limits not stated on the page read. | Free. Batched lookups, ≤1 req/s, back off on 429. Coverage is uneven: many Indian mid-size firms have no entry. | 2B |
| D6 | **Owner input**: `/addcompany <url>`, web "Add from URL", CSV import of names/domains the owner supplies | Seeds | **GO** | — | 2B |
| D7 | **Common Crawl URL index** (find `boards.greenhouse.io/*`, `jobs.lever.co/*`, `jobs.ashbyhq.com/*` URLs seen on the web) | Board tokens of companies not yet seen in hiring signals | **GO-VERIFY**. Verified: data offered "for the purpose of research and analysis"; the CDX API is "heavily rate limited" and says "Please sleep between calls". The separate Terms of Use page was **not read**. Index data is weeks to months old. | Free but slow. At most a few queries per monthly crawl, single thread. Every token must still pass the D3 probe. | Later (post-MVP) |
| D8 | Adzuna company field / top companies | Company names hiring in a region | **CONDITIONAL** (needs Adzuna key; India coverage unconfirmed) | Free tier quota | Later |
| D9 | Gmail job-alert emails (Phase 6) | Company names from LinkedIn/Naukri/Instahyre alerts | **CONDITIONAL** (Phase 6 OAuth) | — | 6 |
| D10 | GitHub organisations (REST API) | Tech-stack signal (public Java repos) | **DEFERRED**: weak signal; needs a token; rate-limited | Free with token | Later |
| D11 | Crunchbase, Tracxn, PitchBook, Clearbit-type APIs | Firmographics | **NOT EVALUATED** (paid; pricing and terms not checked). Needs owner approval before any evaluation. | Paid | — |
| D12 | LinkedIn company pages, Glassdoor, AmbitionBox, Wellfound, NASSCOM/YC directory pages | — | **UNSUPPORTED**: restricted or no documented API. The spec forbids scraping. | — | — |

**Coverage limitation (stated in the UI):** companies whose roles are posted only on Workday, in-house portals, Naukri or LinkedIn, with no public ATS board, are found only through D5/D6/D9. For many large Indian service companies JobRadar can identify the careers site and detect "Workday (unsupported for job fetching)", but cannot list their vacancies. The UI shows the careers link for a manual check.

## 4. Discovery algorithm

### 4.1 Signal harvest (incremental)
Every job run already writes `discovery_signal` rows: `(source_key, company_name_raw, apply_url, careers_url, job_title, locations, observed_at, signal_hash)`, with `UQ(signal_hash)`. A discovery run processes only signals whose `processed_at IS NULL`, plus companies with `next_check_at <= now()`. Owner inputs enter as high-priority signals.

### 4.2 Normalization
- **Domain** is the primary identity key. URL → registrable domain (eTLD+1) using `tldextract` 5.4.0 (V-REG) with its **bundled** public-suffix snapshot and live list fetching disabled (no surprise network calls). ATS, job-board and URL-shortener domains (greenhouse.io, lever.co, ashbyhq.com, workable.com, myworkdayjobs.com, smartrecruiters.com, himalayas.app, remoteok.com, bit.ly, …) are on a denylist so they can never become a company's domain.
- **Name**: Unicode NFKC, casefold, strip punctuation, collapse whitespace, remove legal suffixes (`inc, llc, ltd, limited, pvt, private, plc, gmbh, ag, sa, bv, corp, co, llp, pte`). Do **not** strip meaningful words such as "Technologies", "Labs" or "Systems". Those are kept and only down-weighted in fuzzy matching.

### 4.3 Entity resolution and dedupe
Matching order. It stops at the first deterministic match:
1. Same ATS board ID (`ats`, `board_token`) → same company.
2. Same registrable domain → same company.
3. Same Wikidata QID → same company.
4. Known alias in `company_alias`.
5. Fuzzy name (rapidfuzz `token_set_ratio` ≥ 92) **and** at least one corroborating signal (same domain family, same HQ country or same ATS). This creates a `company_merge_candidate` for owner review. It is never merged automatically.

Subsidiaries and brands are kept as **separate** companies linked by `parent_company_id` (from Wikidata P749/P355 or owner action). Reason: hiring regions and ATS boards often differ (e.g. an Indian subsidiary hires in India while the parent does not). Blocking a parent offers to block its subsidiaries, but does not do it silently. The CLOUDSUFI block applies to all of its aliases and domains.

### 4.4 Verification of website and careers page
| Field | Verified when | Confidence |
|---|---|---|
| Official website | Domain resolves over HTTPS **and** one of: Wikidata P856 matches; homepage JSON-LD `Organization.name` or `<title>` fuzzy-matches the company name; the ATS board page links to this domain | high = 2 independent agreeing sources; medium = 1; low = inferred from an email or apply domain only |
| Careers URL | Found on the official domain (link text or path like careers/jobs), or an ATS board whose company name matches and which links back to the official domain | as above |
| HQ / operating regions | Wikidata P159/P17, JSON-LD `address`, or office locations listed on the official careers page | Each value stored with source + quote |
Each verified field gets a `last_verified_at`. Failed verification leaves the field `unknown`. Values are never guessed.

### 4.5 ATS detection
1. URL patterns (D2) on every known apply or careers URL.
2. Embed detection on the careers page: script/iframe src matching Greenhouse embed, Lever, Ashby embed, Workable widget, SmartRecruiters, Workday hosts.
3. Probe the official public endpoint (D3). Status values: `detected_supported_verified`, `detected_supported_unverified`, `detected_unsupported` (Workday, SmartRecruiters, iCIMS, Taleo, SuccessFactors, in-house …), `not_detected`, `probe_failed`.
Only `detected_supported_verified` boards can be used by job runs after approval.

### 4.6 Public listing discovery (counts, not ingestion)
For supported boards, the probe stores a **snapshot**: total open roles, roles matching the owner's role keywords, senior/lead/staff/EM roles, remote roles, roles with India locations or explicit India eligibility, and roles with published pay. Snapshots power the vacancy count and hiring trends. Job records are created only once the company is approved, so job discovery stays separate.

### 4.7 Classification (type and industry)
- Deterministic first: Wikidata industry (P452) mapped to JobRadar categories (`product`, `saas`, `fintech`, `banking_financial_services`, `consulting`, `it_services_outsourcing`, `enterprise_software`, `staffing_agency`, `other`). Keyword rules apply to the homepage meta description and job titles (e.g. "staff augmentation", "our clients" → services or staffing).
- Optional LLM fallback (off by default, budget-capped) on the homepage text excerpt (≤2 KB). It must return the category plus a supporting quote, and the quote is checked to exist verbatim in the excerpt. Output is labelled "classified by model". Low-confidence classifications are shown as such.
- Staffing agencies and recruiters are flagged separately, because their postings often hide the real employer.

### 4.8 Hiring regions and India eligibility evidence (company level)
Evidence ladder. The highest level with stored evidence wins, and each level stores a quote, source and date:

| Level | Evidence | Example |
|---|---|---|
| `india_confirmed` | ≥1 currently open role located in an Indian city, **or** an official careers page listing an India office, **or** Wikidata/JSON-LD India address for this entity | Greenhouse job location "Bengaluru, India" |
| `india_remote_explicit` | Open remote role whose structured restrictions include India (Himalayas `locationRestrictions` contains India) or whose text explicitly says India/IST/APAC including India | "Remote — India" |
| `remote_region_unclear` | Remote roles with no country list, or "Anywhere"/"Worldwide" text without further evidence | Shown as **unknown**, not as India |
| `excluded_regions_only` | All open roles restricted to other countries (e.g. "US only") | — |
| `unknown` | No evidence | — |
"Worldwide" from a structured field (Himalayas empty `locationRestrictions`) is recorded as `remote_worldwide_structured`. It counts as **likely** India-eligible, never confirmed, because payroll and contract terms are not known.

### 4.9 Re-check cadence (incremental)
| Company state | Re-check |
|---|---|
| priority / approved | Through normal job runs (board fetch); company profile fields every 30 d |
| watch | Snapshot weekly |
| suggested (pending) | Snapshot weekly while pending; suggestion expires after 60 d without a decision (kept in history) |
| rejected | Not re-proposed for 180 d unless relevance rises by ≥20 points **and** new evidence appears |
| blocked | Never checked |
| dormant (no open roles 3 checks in a row) | Monthly |

## 5. Company relevance score

Company Relevance (0–100) is separate from job Fitness and Priority. Weights are configurable and normalized. Unknown components are excluded and the score is re-normalized, with `coverage` shown, as for job Fitness. Unknown is never 0.

| Component | Default weight | Calculation (deterministic) |
|---|---|---|
| Tech-stack fit | 25 | Share of open roles whose title/requirements match the owner's skill taxonomy (Java, Spring Boot, full stack, cloud, AI/LLM/agentic). Weighted by match strength, 0–100. |
| Senior-role hiring activity | 20 | Number of open matching roles at Senior/Lead/Staff/Principal/EM in the last 30 d: `min(100, 40·log2(1+n))` |
| India-hiring evidence | 20 | Ladder §4.8: confirmed 100 · remote_explicit 90 · remote_worldwide_structured 60 · remote_region_unclear 30 · unknown → component unknown · excluded_regions_only 0 |
| Remote availability | 10 | Share of matching roles that are remote (structured or explicit) |
| Compensation transparency & alignment | 10 | Published ranges on ≥1 matching role: 50 for transparency, + up to 50 for alignment with the floor (normalized annual). No data → unknown. |
| Business category fit | 5 | Owner's category preferences (default all = 100). Staffing agency default 40. |
| Credibility / official-source verification | 10 | Official website verified (40) + ATS verified (30) + Wikidata entity (15) + careers page on the official domain (15). Popularity and size are **not** used. |

**Confidence** (low/medium/high) comes from field-level verification and evidence freshness. It is shown next to the score.
**Hiring trend**: a 4-week and 12-week change in matching open roles from snapshots. It is shown only with ≥4 snapshots; otherwise "Not enough history".
Thresholds (configurable): relevance ≥ 60 enters the suggestion queue; ≥ 80 is highlighted; below 60 is kept as `discovered_low` (searchable, not suggested).

## 6. Data model additions

Extends DATA_MODEL.md. The existing `company`, `company_board` and `company_suggestion` tables are replaced or extended as below.

```mermaid
erDiagram
  COMPANY ||--o{ COMPANY_ALIAS : "known as"
  COMPANY ||--o{ COMPANY_DOMAIN : owns
  COMPANY ||--o{ COMPANY_BOARD : "ATS boards"
  COMPANY ||--o{ COMPANY_FACT : "field values with evidence"
  COMPANY ||--o{ COMPANY_SNAPSHOT : "hiring snapshots"
  COMPANY ||--o{ COMPANY_SCORE : scored
  COMPANY ||--o{ COMPANY_DECISION : "approve/reject history"
  COMPANY }o--o| COMPANY : "parent_company_id"
  DISCOVERY_RUN ||--o{ DISCOVERY_SIGNAL : processes
  DISCOVERY_SIGNAL }o--o| COMPANY : "resolved to"
  COMPANY ||--o{ COMPANY_MERGE_CANDIDATE : "possible duplicate"
```

| Table | Key columns | Constraints |
|---|---|---|
| `company` (extended) | + `status` (`suggested/approved/priority/watch/blocked/rejected/discovered_low/dormant`), `company_type`, `industry`, `hq_country`, `primary_domain`, `wikidata_qid`, `parent_company_id`, `relevance_score_id`, `ats_status`, `active_vacancies`, `matching_vacancies`, `last_checked_at`, `last_success_at`, `next_check_at`, `first_discovered_at`, `discovered_via` | UQ(primary_domain) WHERE NOT NULL; UQ(wikidata_qid) WHERE NOT NULL; IX(status, next_check_at) |
| `company_alias` | company_id, alias_normalized, source | UQ(alias_normalized, company_id) |
| `company_domain` | company_id, domain, role (`primary/careers/redirect/subsidiary`), verified_at | UQ(domain) |
| `company_board` (extended) | + `ats_status`, `detected_via`, `last_probe_at`, `last_probe_http`, `open_roles` | UQ(ats, board_token) |
| `company_fact` | id, company_id, field (`website/careers_url/hq/region/industry/type/india_evidence/…`), value (jsonb), source_key, source_url, quote (≤500 chars), confidence, observed_at, last_verified_at, superseded_at | IX(company_id, field) WHERE superseded_at IS NULL |
| `company_snapshot` | company_id, taken_at, total_open, matching, senior_matching, remote_matching, india_matching, pay_published, source | PK(company_id, taken_at) |
| `company_score` | id, company_id, scoring_version, prefs_revision_id, relevance, coverage, confidence, components (jsonb) | UQ(company_id, scoring_version, prefs_revision_id) |
| `company_decision` | id, company_id, at, from_status, to_status, actor_kind, reason, idempotency_key | UQ(idempotency_key) |
| `company_merge_candidate` | a, b, similarity, signals, status | UQ(least(a,b), greatest(a,b)) |
| `discovery_signal` | id, signal_hash, source_key, company_name_raw, apply_url, careers_url, job_title, locations (jsonb), observed_at, run_id, processed_at, resolved_company_id, outcome | UQ(signal_hash); IX(processed_at) WHERE processed_at IS NULL |
| `discovery_run` | Reuses `run` with `kind='company_discovery'`; per-stage counts in `run_stage` | — |
| `discovery_settings` | Part of `preference_revision.body.discovery`: frequency, geographic scope (India / regions / global), categories include/exclude, max probes per run, max website fetches per run, enable Wikidata / Common Crawl / LLM classification, thresholds | — |

Retention: signals 180 d after processing; snapshots 2 y (small rows); facts kept with supersession history; fetched homepage text is not stored beyond the extracted excerpt (≤2 KB, 30 d).

## 7. Workflow configuration (defaults)

| Setting | Default |
|---|---|
| Signal harvest | Every job run (no extra cost) |
| Discovery run | Weekly, Sunday 10:00 IST, plus on demand |
| Geographic scope | India + Global remote (configurable list of regions) |
| Categories | All, staffing agencies flagged |
| Max ATS probes per run | 300 |
| Max website fetches per run | 200 |
| Wikidata enrichment | On |
| Common Crawl seeding | Off (later phase, GO-VERIFY) |
| LLM classification | Off; if enabled, shares the monthly LLM cap with a sub-cap (default US$1/month) |
| Suggestion threshold | 60 |

## 8. UI workflow (extends SCREEN_SPECS §8 Companies)

`/companies` tabs: **Suggested** (review queue) · **Approved** · **Priority** · **Watchlist** · **Blocklist** · **Rejected** · **Discovery** (runs, sources, settings).

- **Suggested queue**: sorted by relevance. Card or row shows name, domain (verified ✓ / unverified), type and industry (with "model-classified" tag if applicable), ATS status, matching / total open roles, India evidence badge with a quote tooltip, relevance (meter + coverage) and confidence, first discovered via (source), trend sparkline (only with ≥4 snapshots). Actions: **Approve → Approved / Priority / Watch**, **Reject** (reason: not relevant / no India / services / other; suppression 180 d), **Block**, **Open details**. Bulk select is allowed, but every approval is explicit and audited.
- **Company detail drawer**: profile facts, each with source, quote, confidence and last verified; domains and aliases; ATS boards with probe status; open roles (from the latest snapshot, linking to the board); hiring trend; relevance breakdown; decision history; merge candidates (Merge / Keep separate); parent/subsidiaries.
- **Approved / Priority / Watchlist / Blocklist tabs**: ATS detection status, active vacancy count, matching vacancies, last successful check, last check error, hiring trend, move-between-lists actions.
- **Discovery tab**: run history (signals processed, companies created/updated, probes, failures, rate-limit events, cost), per-source health, settings form (§7) with impact explanation, and "Run discovery now".
- **Telegram**: optional weekly digest "7 new companies suggested", top 5 with Approve-as-Watch / Reject / Open buttons (each an explicit action), and `/companies` to list the queue.
- **Dashboard**: KPI "Companies awaiting review" when > 0.

API additions (API_CONVENTIONS style): `GET /companies?status=suggested&sort=-relevance`, `GET /companies/{id}` (facts, boards, snapshots, score, decisions), `POST /companies/{id}/decision` {to_status, reason, Idempotency-Key}, `POST /companies/merge-candidates/{id}/resolve`, `GET /discovery/runs`, `POST /discovery/runs`, `GET/PUT /discovery/settings`, `GET /discovery/sources`.

## 9. Costs and rate limits

| Item | Estimate | Basis |
|---|---|---|
| Network | A weekly run with 300 probes + 200 small page fetches is a few MB | Assumption; measured in Phase 2B |
| Wikidata | Free; batched (≤50 entities per query), ≤1 req/s | Verified licence + 429 guidance |
| ATS probes | Free; ≤1 req/s per ATS host | Self-imposed (no documented numbers for Greenhouse/Ashby) |
| LLM classification (optional) | ~200 companies × ~1.5k input tokens with the cheapest model. At Claude Haiku 5.5 list price ($0.10/M input, $0.50/M output) ≈ US$0.03–0.05 per run. | Prices verified 2026-11 (Anthropic cached table). Token count is an estimate. |
| Common Crawl (later) | Free; slow by design | Verified "heavily rate limited" |

## 10. Risks specific to discovery
| Risk | Mitigation |
|---|---|
| Wrong entity merge (e.g. two "Nova" companies) | Deterministic keys only; fuzzy matches go to review |
| Recruiter/staffing posts mislead about the employer | Staffing flag; employer unknown is shown as unknown |
| Stale "India" evidence | Evidence has dates; india_confirmed decays to `unknown` after 90 d without a fresh signal |
| Discovery noise floods the queue | Threshold 60, rejection suppression, weekly cadence, max-per-run caps |
| Hidden scraping creep | All fetches go through `safe_fetch` with robots check and the restricted-domain denylist; source registry lists only the sources in §3 |
| Terms change at a source | `terms_checked_at` per source; the report warns after 90 d |

## 11. Delivery plan
- **Phase 1**: job runs write `discovery_signal` rows (capture only). ATS URL pattern parser with unit tests.
- **Phase 2B (new, after Phase 2)**: discovery workflow CLI-first (`jobradar discover run|list|approve|reject`): normalization, resolution, website verification, ATS detection + probes, snapshots, Wikidata enrichment, India evidence ladder, relevance score, suggestion queue, decisions and audit. Fixture tests cover dedupe, aliases, subsidiaries, India ladder, scoring with unknowns, and incremental processing (idempotent re-runs).
- **Phase 4**: Telegram digest + `/addcompany` approval buttons.
- **Phase 5**: Companies UI as in §8.
- **Post-MVP**: Common Crawl seeding (after reading its Terms of Use page), optional LLM classification, Adzuna company signals, GitHub tech signal.

**Acceptance for Phase 2B:** fixture tests demonstrate correct dedupe/merge proposals, no auto-approval, correct India evidence levels, incremental idempotent runs, and source failures recorded. A live run reports real counts per source with no extrapolation.

## 12. Seed list: tech employers hiring in India

`docs/seeds/india_tech_employers.csv` (name, domain, category) holds about 380 employers with large India offices or India-remote hiring: global product companies, global capability centres (banks, payments, retail, pharma), Indian SaaS and startups (including LinkedIn's 2025 Top Companies and Top Startups India lists), IT services, and the Big Four and strategy consultancies. It is public company information only.

Import it as discovery seeds; the next run checks each website for a supported careers board (Greenhouse, Lever, Ashby, Workable). Nothing is approved automatically.

```
uv run jobradar discover import ../docs/seeds/india_tech_employers.csv
uv run jobradar discover run --no-wikidata --max-probes 600
uv run jobradar discover list --status suggested --limit 200
```

Many of the largest employers (TCS, Infosys, Accenture, Deloitte, Microsoft, the banks) run Workday, SuccessFactors, Oracle, Eightfold or their own portals, which JobRadar does not read (SOURCE_FEASIBILITY rows 6 and 22). Those stay in the directory without a board; their jobs arrive through careers-site job-alert emails once Gmail is connected.
