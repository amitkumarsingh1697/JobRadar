# JobRadar v2 — Product Requirements Document (PRD)

| | |
|---|---|
| Status | **Draft for owner review** (5 Dec 2026); updated 6 Dec 2026 with the owner's decisions |
| Decisions | [OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md) — each decision classed Confirmed, Deferred or Approval Required |
| Owner | Amit (product owner) |
| Scope | Evolve the self-hosted, single-user JobRadar into a multi-user SaaS **while keeping self-hosted mode working unchanged** |
| Companion | [TDD](../02-architecture/TDD.md) (how), [CANONICAL_DEFINITIONS](../CANONICAL_DEFINITIONS.md) (vocabularies), [TRACEABILITY_MATRIX](../09-quality/TRACEABILITY_MATRIX.md) |
| Requirement count | 210 numbered requirements (§9), each mapped to tests |

Conventions: **MVP** = required for private beta; **Beta** = required for public beta (Gate 6); **Later** = after public beta. Phases `V2-0`…`V2-6` are defined in [IMPLEMENTATION_ROADMAP](../11-execution/IMPLEMENTATION_ROADMAP.md). Values marked *(hypothesis)* are starting points to validate with data, not promises.

---

## 1. Executive summary

JobRadar today is a working, well-tested personal job-search system: it collects jobs from permitted ATS APIs and remote-job feeds, scores them with explainable, coverage-aware scoring, tracks applications, writes claim-cited tailored resumes, and runs fully on the owner's Mac at zero cost with a web app, CLI and a full Telegram bot ([CURRENT_ARCHITECTURE](../02-architecture/CURRENT_ARCHITECTURE.md)).

v2 turns it into **"Your Personal Global Career Intelligence Platform"**: upload a resume once; JobRadar understands the profile, proposes role families, monitors a curated global employer registry through permitted sources, matches every new job against each user's approved roles and preferences, and delivers organized, explained opportunities with verified application links on the web and through one official Telegram bot.

The core architectural move is **shared ingestion, per-user matching**: jobs are collected and normalized once, globally; each user only adds a cheap, deterministic matching step. The product must win on trust — accurate matching, honest uncertainty (unknown remote scope, undisclosed salary, stale data), source compliance and privacy — not on raw job volume.

## 2. Product vision

> "Upload your resume once. JobRadar understands your professional profile, discovers relevant employers worldwide, continuously monitors their career opportunities, identifies roles that match your skills and career goals, and delivers organized opportunities with verified application links."

Detailed in [PRODUCT_VISION](PRODUCT_VISION.md).

## 3. Problem statement

Experienced technology professionals searching internationally face five problems:

1. **Discovery is manual.** Good employers post on their own ATS boards; aggregators miss many and duplicate others; job seekers maintain company lists by hand.
2. **Keyword search is brittle.** A "Java Lead" also fits "Technical Lead", "Senior Backend Engineer", "Staff Engineer"; keyword alerts either flood or miss.
3. **Eligibility is opaque.** "Remote" often means "remote in the US"; sponsorship and relocation are buried in text.
4. **Compensation is incomparable.** Ranges come in different currencies, periods and components, or not at all.
5. **Alerts are noisy and stale.** Repeated listings, closed roles and unexplained "matches" waste time.

## 4. Target customers

**Initial audience (DEC-04, Confirmed):** software engineers and technology professionals **in India** looking for roles in India, global remote and international markets — Java and backend engineers, full-stack engineers, technical leads and engineering managers, senior/staff/principal engineers, and AI, ML and agentic-AI engineers. Other technology professionals follow as the platform evolves (Deferred). Not targeted at launch: recruiters, employers, non-technical roles.

**Global by design:** the audience is India-first, the product is not. Nothing is hard-coded for Indian job seekers or employers; countries, currencies, remote eligibility and location restrictions are per-user settings from day one (PRD-GEO-*, PRD-SALARY-*, PRD-PREF-*). See [TARGET_USERS_AND_PERSONAS](TARGET_USERS_AND_PERSONAS.md).

## 5. User personas (summary)

| Persona | Snapshot | Key needs |
|---|---|---|
| **Arjun — Senior backend engineer, Bengaluru** | 9 years Java/Spring/Kafka; wants India hybrid or global remote; needs sponsorship for EU | Role breadth (backend, tech lead), remote scope truth, salary in INR and USD, Telegram alerts |
| **Lena — Staff engineer, Berlin** | Considering DE, NL, CH; strict on salary floor | Country × salary grouping, verified postings, no noise |
| **Maya — ML engineer pivoting to LLM work, Toronto** | Mixed profile | Role inference with honest gaps, transferable skills |
| **Priya — Agentic AI engineer, Hyderabad** | 5 years backend + 2 years LLM/agent systems; wants global remote and India roles | Emerging-title recognition ("AI engineer", "agent engineer"), skills over titles, remote scope truth |
| **Rahul — Engineering manager, Gurugram** | People manager; wants EM roles only | Leadership-aware matching, exclusions |
| **Amit — Self-hosting owner** | Runs JobRadar on his Mac for free | Nothing breaks; local LLM; own bot |

## 6. Product goals

| # | Goal | Measure *(hypothesis targets for beta)* |
|---|---|---|
| G1 | Fast time to value | Median time from sign-up to first relevant job ≤ 10 min; onboarding completion ≥ 70 % |
| G2 | Relevant results | ≥ 60 % of "strong" matches saved or opened by users in a week; "wrong role" dismissals ≤ 10 % of dismissals |
| G3 | Trustworthy data | 0 known cases of a job closed due to source failure; ≥ 90 % of verified jobs re-verified within 24 h |
| G4 | Useful automation | ≥ 50 % of weekly active users use Telegram or digests; repeated-delivery complaints = 0 |
| G5 | Privacy and safety | 0 cross-tenant data exposures; deletion completed within 7 days for 100 % of requests |
| G6 | Sustainable cost | Infrastructure + AI cost per active user tracked monthly; self-hosted mode stays $0 |

## 7. Non-goals (v2)

- Automatic application submission (never in SaaS; self-hosted keeps the owner-controlled apply assist).
- Scraping that bypasses authentication, CAPTCHAs or anti-bot controls; collecting from sources without a recorded permission review.
- Recruiter/employer-side features, job posting, candidate marketplace.
- Probability-of-hire predictions.
- Estimated salary intelligence at launch (modelled, hidden).
- Gmail sync, apply assist and tailored materials in SaaS at launch (self-hosted keeps them; ADR-V2-018).
- Native mobile apps (responsive web + Telegram instead).
- Microservices, Kubernetes, dedicated search engine at launch.

## 8. Competitive differentiation

| Capability | Typical job boards / aggregators | JobRadar v2 |
|---|---|---|
| Company coverage | Whatever employers post or what is scraped | Curated employer registry + career-portal discovery through permitted sources |
| Search input | Keywords and filters | Resume → confirmed profile → approved role families → strategy |
| Matching | Keyword relevance, opaque "match %" | Separate eligibility, relevance, preference fit; coverage and missing items shown |
| Remote | "Remote" tag | Remote scope with evidence; unknown stays unknown |
| Salary | Mixed currencies or estimates | Original + USD with dated FX; components separated; "Not disclosed" group |
| Freshness | Often stale | Lifecycle with verification timestamps; failures never close jobs |
| Delivery | Email alerts | Role-sectioned digests and instant alerts on Telegram and email, deduplicated |
| Privacy | Data-for-ads models common | Private by default, export/delete, no selling of data |

## 9. Functional requirements

Every requirement has a unique id, release class, phase and acceptance tests. Mapping to stories, screens, modules, entities, endpoints and workflows is in the [TRACEABILITY_MATRIX](../09-quality/TRACEABILITY_MATRIX.md). Tests are defined in [ACCEPTANCE_CRITERIA](../09-quality/ACCEPTANCE_CRITERIA.md) (`AT-*`) and [TEST_PLAN](../09-quality/TEST_PLAN.md) (`TC-*`).

<!-- GENERATED:REQUIREMENTS:BEGIN -->
### 9.1 Deployment modes and self-hosted continuity (`PRD-MODE-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-MODE-001 | Self-hosted single-user mode keeps working after every v2 release: the existing Mac setup (launchd, local PostgreSQL, web UI on 127.0.0.1:8765, owner-created Telegram bot via polling, local Ollama) runs with no new paid dependency and no manual data migration beyond `jobradar db upgrade`. | MVP | V2-1 | AT-31, TC-MODE-01, TC-MODE-02 |
| PRD-MODE-002 | One codebase and one schema serve both modes; `JR_MODE` (default `self_hosted`) selects adapters at start-up; features unavailable in a mode return `404 not_available_in_mode` and are hidden in the UI and bot. | MVP | V2-1 | TC-MODE-03 |
| PRD-MODE-003 | Upgrading a self-hosted database to v2 preserves all existing jobs, applications, events, materials, preferences, schedules, Telegram link and sign-in credentials (row counts and values verified by `jobradar db verify-v2`). | MVP | V2-1 | AT-27, AT-31, TC-MIG-01, TC-MIG-02, TC-MIG-03, TC-MIG-04, TC-MIG-05, TC-MIG-06, TC-MIG-07 |
| PRD-MODE-004 | Self-hosted-only capabilities (Gmail sync, apply assist, claim-cited tailored materials) remain available in self-hosted mode with unchanged behaviour. | MVP | V2-1 | TC-MODE-04 |
| PRD-MODE-005 | The edition boundary is enforced: in `saas` mode Gmail sync, apply assist and tailored materials are absent from onboarding, navigation, API (404 not_available_in_mode) and bot commands, and no Gmail OAuth scope or browser automation is ever requested; personal (self-hosted) and SaaS configuration live in separate settings and secret stores (EDITIONS). | MVP | V2-1 | TC-MODE-06 |
| PRD-MODE-006 | Product name, logo, support address, public URL and official bot username are configuration (`JR_BRAND_*`), so a branding change needs no code change; self-hosted keeps the owner's bot. | MVP | V2-1 | TC-MODE-07 |

### 9.2 Authentication and identity (`PRD-AUTH-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-AUTH-001 | Visitors can register with email and password (12–128 characters, not in the bundled breached-password list) and must accept the current Terms and Privacy versions. | MVP | V2-1 | AT-01, TC-AUTH-01, TC-AUTH-02 |
| PRD-AUTH-002 | A new account must verify its email via a single-use link valid 24 h before alerts, Telegram linking, suggestions or reports are allowed. | MVP | V2-1 | AT-01, TC-AUTH-03 |
| PRD-AUTH-003 | Registration and password reset never reveal whether an email is registered (same response and timing class for both cases). | MVP | V2-1 | TC-AUTH-04 |
| PRD-AUTH-004 | Users sign in with email and password; failed attempts are limited to 5 per 15 minutes per account and per IP prefix, returning 429 with Retry-After. | MVP | V2-1 | TC-AUTH-05, TC-SEC-08 |
| PRD-AUTH-005 | Sessions are server-side, opaque, HttpOnly, Secure cookies with CSRF protection on every state-changing request; idle timeout 7 days, absolute 30 days, rotated on sign-in and refresh. | MVP | V2-1 | TC-AUTH-06, TC-SEC-03 |
| PRD-AUTH-006 | Users can reset a forgotten password with a single-use link valid 1 hour; a reset revokes all sessions and sends a security email. | MVP | V2-1 | TC-AUTH-07 |
| PRD-AUTH-007 | Signed-in users can change their password (current password required), see active sessions and revoke any session. | MVP | V2-1 | TC-AUTH-08 |
| PRD-AUTH-008 | Users can edit display name, timezone, residence country and locale; timezone drives digests and quiet hours. | MVP | V2-1 | TC-AUTH-09 |
| PRD-AUTH-009 | Optional TOTP two-factor authentication and Google sign-in are offered before public beta. | Beta | V2-6 | TC-AUTH-10 |

### 9.3 Account, isolation, export, deletion, audit (`PRD-ACCT-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-ACCT-001 | Every user-owned record carries the owner's user id; no API, bot command, export or notification can read or change another user's records; requests for another user's resource ids return 404. | MVP | V2-1 | AT-25, TC-ISO-01, TC-ISO-02, TC-ISO-03 |
| PRD-ACCT-002 | Users can request a full data export (JSON + original resumes) at most once per 24 h; it is ready within 1 hour and downloadable for 7 days. | MVP | V2-5 | AT-34, TC-ACCT-01 |
| PRD-ACCT-003 | Users can delete their account after re-entering their password; deletion completes within 7 days (grace period, cancellable) or immediately on request, following DATA_RETENTION §4. | MVP | V2-5 | AT-26, TC-ACCT-02, TC-ACCT-03 |
| PRD-ACCT-004 | Important actions (sign-in, password and email changes, resume upload/deletion, profile confirmation, role approval, Telegram link/unlink, application stage changes, export, deletion, admin actions) write an audit event with actor, target, time and request id, without sensitive content. | MVP | V2-1 | TC-AUD-01, TC-AUD-02 |
| PRD-ACCT-005 | Users can view and withdraw consents (AI processing, Telegram alerts, email alerts, marketing); withdrawing AI-processing consent stops LLM-assisted extraction for that user. | MVP | V2-1 | TC-PRIV-01 |

### 9.4 Resume ingestion (`PRD-RESUME-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-RESUME-001 | Users can upload a resume in PDF, DOCX or plain text up to 5 MiB and 10 pages; type is decided by file content, not extension. | MVP | V2-3 | AT-02, TC-RES-01 |
| PRD-RESUME-002 | Invalid, oversized, encrypted, macro-bearing, zip-bomb, image-only or malware-positive files are rejected with a specific reason and are never parsed further or stored as active resumes. | MVP | V2-3 | AT-03, TC-RES-02, TC-RES-03, TC-SEC-10 |
| PRD-RESUME-003 | Original resume files are encrypted at rest, stored privately, and downloadable only by their owner through an authenticated request. | MVP | V2-3 | TC-SEC-11, TC-ISO-04 |
| PRD-RESUME-004 | Text extraction and section detection run asynchronously; status moves scanning → extracting → extracted\|failed\|rejected and is visible in web and Telegram within 5 seconds of change. | MVP | V2-3 | TC-RES-04 |
| PRD-RESUME-005 | Extraction produces experience entries with dates and date precision, total and relevant experience, skills (tier, years, last used), education, certifications, projects and measurable achievements, each with a confidence value and evidence. | MVP | V2-3 | AT-04, TC-RES-05, TC-RES-06 |
| PRD-RESUME-006 | Uncertain values (confidence < 0.7) are flagged for review and are not used as core skills until confirmed. | MVP | V2-3 | TC-RES-07 |
| PRD-RESUME-007 | Personal identifiers (email, phone, address, date of birth, photo, gender, nationality) are not stored in the candidate profile and are removed before any LLM call. | MVP | V2-3 | TC-PRIV-02, TC-RES-08 |
| PRD-RESUME-008 | Users can keep up to the plan limit of resumes, choose one primary resume, delete any resume, and re-run extraction. | MVP | V2-3 | TC-RES-09 |
| PRD-RESUME-009 | Uploading a new resume shows a diff against the confirmed profile and never overwrites confirmed or user-entered facts without the user's acceptance. | MVP | V2-3 | TC-RES-10 |
| PRD-RESUME-010 | Resume extraction quality meets the launch targets in RESUME_INTELLIGENCE §8 on the golden set before Gate 2. | MVP | V2-3 | TC-RES-11 |

### 9.5 Candidate profile (`PRD-PROFILE-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-PROFILE-001 | Each user has one candidate profile with headline, total and relevant experience, seniority, leadership level, summary, skills, experience, education, certifications and projects. | MVP | V2-3 | AT-04, TC-PRO-01 |
| PRD-PROFILE-002 | Every profile field shows its provenance (resume-extracted, AI-inferred, user-confirmed, user-entered, unknown); only user-confirmed or user-entered facts are labelled verified. | MVP | V2-3 | TC-PRO-02 |
| PRD-PROFILE-003 | Users can add, edit, confirm, reject and delete any profile item; rejected extracted skills are not re-added by later extraction. | MVP | V2-3 | AT-06, TC-PRO-03, TC-PRO-04 |
| PRD-PROFILE-004 | Confirming a profile increments its version and triggers rescoring of the user's matches within 10 minutes (p95). | MVP | V2-3 | TC-PRO-05, TC-MATCH-08 |
| PRD-PROFILE-005 | Profile edits use optimistic concurrency; a stale edit is rejected with 409 and the current version. | MVP | V2-3 | TC-PRO-06 |
| PRD-PROFILE-006 | Work authorization and sponsorship needs are optional, per country, default unknown, and used only for eligibility. | MVP | V2-3 | TC-GEO-06, TC-PRIV-03 |
| PRD-PROFILE-007 | The career profile is created and maintained entirely in the app (web and core actions in Telegram): profile versions are kept with history, the original resume is preserved, suggested changes from a new resume can be accepted or rejected one by one with a clear diff, and YAML or JSON import/export is optional, never a prerequisite. | MVP | V2-3 | AT-06, TC-PRO-07 |

### 9.6 Role families and search strategy (`PRD-ROLE-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-ROLE-001 | A versioned global role taxonomy (categories, families with parent/child, canonical titles, synonyms, exclusions, seniority levels, related skills) is maintained as reviewed seed data. | MVP | V2-3 | TC-ROLE-01 |
| PRD-ROLE-002 | After profile extraction the system suggests up to 6 role families with a score, factual reasons and cautions; families requiring leadership are not suggested without leadership evidence. | MVP | V2-3 | AT-05, TC-ROLE-02, TC-ROLE-03 |
| PRD-ROLE-003 | Users approve, reject, add, prioritize and set a seniority range for role families; at least one approved family is required to finish onboarding. | MVP | V2-3 | TC-ROLE-04 |
| PRD-ROLE-004 | Users can add custom titles and excluded titles per role family. | MVP | V2-3 | TC-ROLE-05 |
| PRD-ROLE-005 | Every processed job is classified into zero or more role families with confidence and method; excluded titles never map to the excluded family. | MVP | V2-2 | AT-19, TC-ROLE-06, TC-ROLE-07 |
| PRD-ROLE-006 | For each approved family the user can see the generated search strategy (titles, alternative titles, skill and domain keywords, seniority variants, exclusions). | MVP | V2-3 | TC-ROLE-08 |

### 9.7 Preferences (`PRD-PREF-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-PREF-001 | Users set countries (and optional cities) with priority 1–3, enabled flag, accepted work arrangements and relocation willingness; defaults follow GEOGRAPHIC_INTELLIGENCE §1. | MVP | V2-3 | AT-07, TC-PREF-01 |
| PRD-PREF-002 | Users set remote mode (remote only, remote preferred, any, on-site preferred), excluded locations and an optional time-zone window. | MVP | V2-3 | TC-PREF-02 |
| PRD-PREF-003 | Users set a salary floor (amount, currency, period, component) and whether to include jobs without disclosed salary (default include). | MVP | V2-3 | AT-08, TC-PREF-03 |
| PRD-PREF-004 | Users set accepted employment types, minimum relevance and maximum job age. | MVP | V2-3 | TC-PREF-04 |
| PRD-PREF-005 | Users can follow or exclude employers; excluded employers' jobs never appear in feeds, digests or alerts. | MVP | V2-4 | TC-PREF-05 |
| PRD-PREF-006 | Changing location, remote, salary or employment preferences recomputes eligibility and preference fit for affected matches within 5 minutes (p95) without re-running relevance. | MVP | V2-3 | TC-MATCH-09 |
| PRD-PREF-007 | Advanced users can override relevance weights within ±50 % of defaults; overrides are versioned and shown in explanations. | Later | V2-4 | TC-MATCH-10 |

### 9.8 Geographic targeting and remote eligibility (`PRD-GEO-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-GEO-001 | Each job stores work arrangement (remote, hybrid, on-site, unknown) and, for remote jobs, remote scope (worldwide, countries, region, time-zone band, unknown) with evidence. | MVP | V2-2 | AT-17, TC-GEO-01, TC-GEO-02 |
| PRD-GEO-002 | A remote job with no stated scope is never shown or filtered as worldwide; it is labelled 'Scope not stated'. | MVP | V2-2 | AT-17, TC-GEO-03 |
| PRD-GEO-003 | Job locations are normalized to country (ISO 3166-1), region and city with confidence; multi-location postings keep every location. | MVP | V2-2 | TC-GEO-04 |
| PRD-GEO-004 | Per-user geographic eligibility (eligible, likely eligible, unknown, ineligible) is computed from the user's countries, residence, relocation and authorization settings with reasons. | MVP | V2-3 | AT-17, AT-18, TC-GEO-05 |
| PRD-GEO-005 | Visa sponsorship and relocation offered/not offered/unknown are extracted from postings and shown on the job. | MVP | V2-2 | TC-GEO-06 |
| PRD-GEO-006 | Default market priorities seed new users (priority 1 and 2 lists); Bangladesh and Pakistan are not defaults but any supported country can be added. | MVP | V2-3 | TC-GEO-07 |

### 9.9 Employer discovery and registry (`PRD-EMP-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-EMP-001 | JobRadar maintains a global employer registry with canonical name, aliases, verified domain, category, sub-industry, HQ, operating countries, size band with provenance, careers URL, quality signals, registry status, discovery confidence and fact provenance. | MVP | V2-2 | AT-09, TC-EMP-01 |
| PRD-EMP-002 | New employer candidates are created from hiring signals, curated seeds, open data and user suggestions, and only become active after identity validation and review. | MVP | V2-2 | AT-09, TC-EMP-02 |
| PRD-EMP-003 | Employers with conflicting identity evidence become merge candidates for admin review and are never merged automatically. | MVP | V2-2 | TC-EMP-03 |
| PRD-EMP-004 | Users can browse and search employers and see each employer's open job count, countries and data freshness. | MVP | V2-4 | TC-EMP-04 |
| PRD-EMP-005 | Verified users can suggest an employer or careers URL (max 10 per day) and see the suggestion's status. | MVP | V2-4 | TC-EMP-05 |
| PRD-EMP-006 | Employers whose jobs cannot be collected through a permitted mechanism are labelled 'manual only' on their page. | MVP | V2-4 | TC-EMP-06 |
| PRD-EMP-007 | Companies is an everyday workspace: users follow and block companies, explore each company's careers page, hiring locations, roles and open jobs, add a company by name and careers URL (self-hosted: added after validation; SaaS: a suggestion per PRD-EMP-005), and see relevant companies discovered automatically from hiring activity. | MVP | V2-4 | TC-EMP-07 |

### 9.10 Career portals and source management (`PRD-SOURCE-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-SOURCE-001 | Each collectable endpoint is an employer source with provider, board token, validated config, status, permission status, refresh interval, parser version, health and last successful collection. | MVP | V2-2 | AT-10, TC-SRC-01 |
| PRD-SOURCE-002 | No source is collected automatically unless its permission status is collectable and its status is approved, active or degraded; permission reviews record evidence and expire after 12 months. | MVP | V2-2 | AT-10, TC-SRC-02, TC-SRC-03 |
| PRD-SOURCE-003 | Career portal discovery identifies the employer's careers page and ATS (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, Workday and others recorded as unsupported) and proposes sources. | MVP | V2-2 | AT-10, TC-SRC-04 |
| PRD-SOURCE-004 | Rediscovery runs when a board returns 404 twice, returns suspect empty results, the careers page shows a different ATS, or quarterly for employers without an active source; an ATS change never closes existing jobs. | MVP | V2-2 | TC-SRC-05 |
| PRD-SOURCE-005 | Adapters exist for Greenhouse, Lever, Ashby and Workable at launch (plus the existing aggregators); each has a config schema, pagination, rate policy, retry policy, timeouts, parser version and fixture tests. | MVP | V2-2 | AT-11, TC-SRC-06, TC-SRC-07 |
| PRD-SOURCE-006 | Sources are collected on their own refresh interval (defaults: stable ATS API 6 h, feeds 6–12 h, permitted custom portals 24 h, unstable 24–48 h), never faster than the provider's rate policy. | MVP | V2-2 | TC-SRC-08, TC-SCH-01 |
| PRD-SOURCE-007 | A failed, partial, blocked, rate-limited or suspect-empty collection never closes, expires or removes any job (Invariant J-1, J-2). | MVP | V2-2 | AT-12, TC-SRC-09, TC-LIFE-03 |
| PRD-SOURCE-008 | Source failures are classified (CANONICAL §13), retried with exponential backoff, and degrade/pause sources automatically; blocked sources pause immediately without retry storms. | MVP | V2-2 | AT-28, TC-SRC-10 |
| PRD-SOURCE-009 | Admins see source health (status, last success, failures, error kinds, freshness) and are alerted when a provider fails or an important source is degraded for more than 24 h. | MVP | V2-5 | AT-28, TC-OPS-01 |
| PRD-SOURCE-010 | Every job keeps source attribution: which sources listed it, when, with which adapter version; provider attribution text is shown where required. | MVP | V2-2 | TC-SRC-11 |
| PRD-SOURCE-011 | A provider-wide kill switch stops all collection for that provider within 1 minute; employer removal requests are honoured within 2 working days. | MVP | V2-5 | TC-SRC-12 |

### 9.11 Job ingestion, deduplication and lifecycle (`PRD-JOB-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-JOB-001 | One shared ingestion pipeline fetches, normalizes, validates, resolves employers, normalizes locations and compensation, extracts requirements and skills, classifies role families, deduplicates and updates lifecycle — once per source run, never per user. | MVP | V2-2 | TC-ING-01, TC-PERF-02 |
| PRD-JOB-002 | Records missing title, employer or a valid http(s) URL are rejected with a reason counted on the source run. | MVP | V2-2 | TC-ING-02 |
| PRD-JOB-003 | Each canonical job is stored once regardless of how many users match it. | MVP | V2-2 | TC-ING-03 |
| PRD-JOB-004 | Jobs keep employer publication date with its meaning, first seen, last seen, last verified and last source update timestamps. | MVP | V2-2 | TC-LIFE-01 |
| PRD-JOB-005 | Duplicates across sources are merged automatically only on deterministic keys (source identity, canonical URL, employer + requisition id, resolved apply URL). | MVP | V2-2 | AT-13, TC-DEDUP-01, TC-DEDUP-02 |
| PRD-JOB-006 | Similar but distinct jobs (different city, seniority or requisition) are never merged; fuzzy matches only create review candidates. | MVP | V2-2 | AT-14, TC-DEDUP-03, TC-DEDUP-04 |
| PRD-JOB-007 | Merges are recorded and reversible; user saves and applications follow the surviving job. | MVP | V2-2 | TC-DEDUP-05 |
| PRD-JOB-008 | Job lifecycle follows CANONICAL_DEFINITIONS §3 exactly, with reopen events and closure evidence. | MVP | V2-2 | TC-LIFE-02, TC-LIFE-04 |
| PRD-JOB-009 | Users can report incorrect job information; reports go to an admin queue and confirmed fixes are applied to the canonical job. | MVP | V2-4 | TC-JOB-01 |
| PRD-JOB-010 | Unchanged re-sightings update only seen/verified timestamps and do not trigger matching or notifications. | MVP | V2-2 | TC-ING-04 |
| PRD-JOB-011 | Application links point to the employer's official application page when known; aggregator links are labelled. | MVP | V2-2 | TC-JOB-02 |
| PRD-JOB-012 | Duplicate postings (the same job advertised more than once, possibly on different sources) are one canonical job labelled 'Also posted N more times'; users can inspect every posting with its source, link, location as posted, first seen and last verified. Unconfirmed fuzzy matches are labelled 'Possible duplicate' with the reason and go to the review queue under Needs verification. Jobs that differ in city, seniority or requisition are separate jobs and never shown as duplicates. Upgrading from v1 never turns v1 title groupings into confirmed duplicates. Duplicate postings and similar jobs are different concepts (CANONICAL_DEFINITIONS §14). | MVP | V2-4 | AT-37, TC-DEDUP-06, TC-DEDUP-07, TC-DEDUP-08 |

### 9.12 Job matching (`PRD-MATCH-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-MATCH-001 | Matching runs per user against shared canonical jobs; new jobs are evaluated only for users whose approved role families, countries/remote settings and exclusions make them candidates. | MVP | V2-3 | AT-18, TC-MATCH-01, TC-PERF-03 |
| PRD-MATCH-002 | Hard eligibility (location/remote scope, authorization, seniority, employment type, exclusions, lifecycle, freshness) is computed separately from relevance and returns eligible, likely eligible, unknown or ineligible with reasons. | MVP | V2-3 | AT-18, TC-MATCH-02 |
| PRD-MATCH-003 | Relevance (0–100) is a coverage-aware weighted score over known components (core skills, role alignment, seniority/experience, technical depth, domain, leadership, education) using a versioned scoring configuration. | MVP | V2-3 | TC-MATCH-03, TC-MATCH-04 |
| PRD-MATCH-004 | Missing data never causes ineligibility or a zero component; unknown components are excluded and reported as coverage; coverage below 60 % is flagged low evidence. | MVP | V2-3 | TC-MATCH-05 |
| PRD-MATCH-005 | Each match stores relevance, coverage, preference fit, rank score, band, confidence, role families, salary status and the versions (scoring, profile, preferences) used. | MVP | V2-3 | TC-MATCH-06 |
| PRD-MATCH-006 | Every match explanation lists matched skills, relevant experience, missing required items, uncertain items, location eligibility verdict and salary availability, and distinguishes requirements genuinely missing from the profile from those not yet verified in it. | MVP | V2-3 | TC-MATCH-07, TC-MATCH-16 |
| PRD-MATCH-007 | Explanations are generated only from stored profile and job facts via templates; no free-form AI text is shown as an explanation. | MVP | V2-3 | TC-MATCH-11 |
| PRD-MATCH-008 | No screen, message or API field presents relevance as a probability of being hired, interviewed or selected. | MVP | V2-3 | AT-35, TC-MATCH-12 |
| PRD-MATCH-009 | Users can see score history for a job across profile, preference and scoring versions. | Later | V2-4 | TC-MATCH-13 |
| PRD-MATCH-010 | Scoring weights and thresholds are versioned; a new version is shipped only with a golden-set evaluation report meeting JOB_MATCHING_ENGINE §9 targets. | MVP | V2-3 | TC-MATCH-14 |
| PRD-MATCH-011 | A user receives in feeds, digests and alerts only jobs that are not ineligible under their approved preferences, unless they explicitly include ineligible jobs in a filter. | MVP | V2-3 | AT-18, TC-MATCH-15 |
| PRD-MATCH-012 | Match quality is communicated first as a band (Strong, Good, Partial) with the factors that produced it (skills, experience, preferences); eligibility is a separate indicator shown beside it on cards, job detail and Telegram, never folded into the band, so a Strong match can show an eligibility issue; the numeric score is secondary information; default weights need no user tuning, and manual weights live in Advanced. | MVP | V2-4 | TC-MATCH-16, TC-MATCH-17, AT-35 |

### 9.13 Salary intelligence (`PRD-SALARY-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-SALARY-001 | Each compensation component is stored as a separate record with original min/max, currency, period, component type, disclosure type, confidence and evidence. | MVP | V2-2 | AT-15, TC-SAL-01 |
| PRD-SALARY-002 | Annualized and USD-normalized values are computed with a dated FX snapshot; the rate, date and source are stored with every converted value. | MVP | V2-2 | AT-15, TC-SAL-02, TC-SAL-03 |
| PRD-SALARY-003 | Base, total cash, total compensation, equity, hourly and contract rates are never combined into one number without a displayed formula. | MVP | V2-2 | TC-SAL-04 |
| PRD-SALARY-004 | Jobs without disclosed compensation are classified 'not disclosed', remain visible by default and appear in their own group. | MVP | V2-2 | AT-16, TC-SAL-05 |
| PRD-SALARY-005 | The first public release displays only employer-disclosed compensation; estimated or inferred values are hidden behind a flag and always labelled with source and confidence. | MVP | V2-2 | TC-SAL-06 |
| PRD-SALARY-006 | Users can filter, group and sort by salary bands computed with one conversion logic shared by bands, filters, web cards and the bot. The original amount and currency are always shown first; a converted amount is shown separately and labelled as an approximate conversion with its rate and conversion date-time; unknown currencies are never converted; filters and comparisons show whether a job matched on its source salary or on a converted value. | MVP | V2-4 | AT-20, AT-38, TC-SAL-07, TC-SAL-13 |
| PRD-SALARY-007 | Daily FX snapshots are fetched from ECB reference rates plus documented pegs; missing currencies show the original amount with 'no conversion available'. | MVP | V2-2 | TC-SAL-08 |
| PRD-SALARY-008 | A salary status is computed per user and shown on cards with distinct labels: meets expectation, below your salary expectation, not comparable (pay period unknown, currency not disclosed or a different pay component) and salary not disclosed. Not comparable and not disclosed are never treated as below expectation or as a failed eligibility condition; jobs with an unknown pay period stay visible, are marked 'Pay period unknown' and are excluded from salary-band comparisons and salary-floor checks. | MVP | V2-3 | AT-38, TC-SAL-09, TC-SAL-14 |
| PRD-SALARY-009 | One shared salary formatter produces every salary string in the web app, digests, emails and the Telegram bot. It always shows the pay period and never infers one (unknown period reads 'pay period not stated' and is never annualized for display); keeps the original amount and currency (labelled 'source' when a conversion is also shown); distinguishes ranges, fixed amounts, minimum-only and maximum-only; labels undisclosed pay 'Salary not disclosed'; never converts currency without a visible conversion label; and shows negotiable, commission-based and unspecified compensation as such. | MVP | V2-4 | TC-SAL-10, TC-SAL-11 |
| PRD-SALARY-010 | Currency is taken only from an explicit currency code given by the source (structured field or text such as USD, EUR, INR) or from a symbol whose meaning is unambiguous in the source context (for example €, £, ₹, US$). An ambiguous symbol such as $ without such context, or no currency at all, is stored as unknown and displayed as 'Currency not disclosed'; the job's location is never the basis for assigning a currency. | MVP | V2-2 | AT-15, TC-SAL-12 |

### 9.14 Role-based discovery experience (`PRD-DISC-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-DISC-001 | The feed is organized into named sections generated from the user's approved role families in their priority order, with new/total/strong counts. | MVP | V2-4 | AT-19, TC-FEED-01 |
| PRD-DISC-002 | A job mapped to several approved families is one canonical record; in the 'All' view it appears once under its primary section, and inside a section view it appears once. | MVP | V2-4 | AT-19, TC-FEED-02 |
| PRD-DISC-003 | Within a section users can group by country, city/region, remote status, salary band, employer, seniority, employment type or industry, and then by a second dimension (e.g. country then salary). | MVP | V2-4 | AT-20, TC-FEED-03 |
| PRD-DISC-004 | Users can switch to the reverse view (group by country, then by role). | MVP | V2-4 | TC-FEED-04 |
| PRD-DISC-005 | Filters (country, city, arrangement, remote scope, eligibility, salary range/status, seniority, employment type, employer, industry, skills, band, relevance, posted date, first seen, last verified) combine with AND across facets and OR within a facet, and facet counts reflect the other active filters. | MVP | V2-4 | AT-20, TC-FEED-05 |
| PRD-DISC-006 | Feed and search pages return the first page in under 800 ms p95 at the modelled load. | MVP | V2-4 | TC-PERF-01 |
| PRD-DISC-007 | Users can save, unsave, dismiss (with optional reason) and undo dismiss from any job card, in web and Telegram. | MVP | V2-4 | TC-FEED-06 |
| PRD-DISC-008 | Job detail (layout per PRD-UX-016) shows canonical fields, all locations, remote scope, compensation via the shared formatter with conversion details, lifecycle and freshness, every source posting, employer link, the match explanation and the official apply link. | MVP | V2-4 | TC-FEED-07 |
| PRD-DISC-009 | Freshness is visible: each job shows last verified time; the feed shows how many sources are delayed; stale jobs carry a warning. | MVP | V2-4 | TC-FEED-08 |
| PRD-DISC-010 | Full-text search over all open jobs supports typos in titles and employer names and shows the user's match overlay. | MVP | V2-4 | TC-FEED-09 |
| PRD-DISC-011 | Users can mark jobs as seen in bulk; 'new' counts reflect unseen matches. | MVP | V2-4 | TC-FEED-10 |

### 9.15 Scheduling, automation and search (`PRD-SCHED-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-SCHED-001 | Global source collection, job processing, matching and notification delivery are independent workflows on a durable task queue with retries, backoff, dead letters, leases and idempotency keys. | MVP | V2-5 | AT-29, AT-30, TC-WRK-01, TC-WRK-02 |
| PRD-SCHED-002 | Overlapping runs are prevented: at most one active collection per source, one search-now per user, one digest per user/channel/period. | MVP | V2-5 | AT-30, TC-WRK-03, TC-WRK-04 |
| PRD-SCHED-003 | Workers recover after interruption: expired leases are reclaimed, tasks are retried, no task is lost and none is executed twice with side effects. | MVP | V2-5 | AT-29, TC-WRK-05 |
| PRD-SCHED-004 | Users can Run discovery: self-hosted collects from configured sources now; SaaS re-matches the user against the current index and asks for a priority refresh of the sources of employers they follow, within source rate limits; progress is shown and plan quotas apply. | MVP | V2-4 | AT-33, TC-SCH-02 |
| PRD-SCHED-005 | Users can create, edit, pause, resume and delete daily and weekly digest schedules per channel in their own timezone (DST-safe). | MVP | V2-5 | TC-SCH-03, TC-SCH-04 |
| PRD-SCHED-006 | Users can create, edit and delete saved searches (filters + grouping + alert mode + channels). | MVP | V2-4 | TC-SCH-05 |
| PRD-SCHED-007 | Per-source rate limits and per-user quotas are enforced across all worker processes. | MVP | V2-5 | TC-WRK-06, TC-BILL-02 |

### 9.16 Notifications (`PRD-NOTIF-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-NOTIF-001 | Users receive instant alerts for new matches at or above their minimum band, daily or weekly digests, and application reminders, on the channels they enable. | MVP | V2-5 | TC-NOT-01 |
| PRD-NOTIF-002 | A job is delivered to a user at most once across scheduled runs, alerts and digests (unless materially changed, at most once per 7 days). | MVP | V2-5 | AT-21, TC-NOT-02 |
| PRD-NOTIF-003 | Delivery retries never create duplicate notifications (unique dedupe keys; leases). | MVP | V2-5 | AT-24, TC-NOT-03 |
| PRD-NOTIF-004 | Quiet hours, per-day caps and pause/resume are honoured; account security messages are always sent. | MVP | V2-5 | TC-NOT-04, TC-NOT-05 |
| PRD-NOTIF-005 | Blocked bots, bounced emails and deleted accounts suppress further sends on that channel and inform the user in the web app. | MVP | V2-5 | TC-NOT-06 |
| PRD-NOTIF-006 | Users have an in-app notification inbox. | MVP | V2-5 | TC-NOT-07 |
| PRD-NOTIF-007 | Email alerts and digests include one-click unsubscribe and a plain-text part. | Beta | V2-6 | TC-NOT-08 |

### 9.17 Telegram (`PRD-TELEGRAM-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-TELEGRAM-001 | SaaS uses one official JobRadar bot; users never create bots or provide tokens; the token lives only in the platform secret store. | MVP | V2-5 | TC-TG-01, TC-SEC-12 |
| PRD-TELEGRAM-002 | Linking uses a one-time token (128-bit, 10-minute expiry, hash stored) delivered by deep link and confirmed in the bot; expired, reused or unknown tokens are rejected with a generic message. | MVP | V2-5 | AT-22, AT-23, TC-TG-02, TC-TG-03 |
| PRD-TELEGRAM-003 | A Telegram user can be linked to only one JobRadar account at a time and vice versa; relinking replaces the old link and informs the old chat. | MVP | V2-5 | TC-TG-04 |
| PRD-TELEGRAM-004 | The webhook verifies Telegram's secret header and path secret, processes each update_id at most once, and always acknowledges authenticated updates. | MVP | V2-5 | TC-TG-05, TC-SEC-13 |
| PRD-TELEGRAM-005 | Bot commands cover start/link, help, status, today, top, roles, role sections, filters (country, salary, remote, band), browse and search, run discovery, refresh, job, why, saved, save/unsave, applied, applications and stage changes, profile summary and edits, resume status, companies (follow, block, add with careers URL, list openings), review queue, alerts settings, digest schedule, quiet hours, pause/unpause, settings and disconnect. | MVP | V2-5 | TC-TG-06, TC-TG-07 |
| PRD-TELEGRAM-006 | Every user capability is available in Telegram or listed as a documented web-only exception; a CI test enforces the parity registry. | MVP | V2-5 | AT-32, TC-TG-12 |
| PRD-TELEGRAM-007 | Job messages show title, employer, location, remote status and scope, salary from the shared formatter (original amount, currency and pay period, plus a labelled conversion when available), match band and score, a separate eligibility line, top reasons, important gaps, posted/first-seen/verified dates, 'Also posted N more times' when there are duplicate postings, and the official application link. | MVP | V2-5 | TC-TG-08 |
| PRD-TELEGRAM-008 | Messages stay under Telegram's size limit; digests are paginated; sending respects global and per-chat rate limits and Telegram retry_after. | MVP | V2-5 | TC-TG-09 |
| PRD-TELEGRAM-009 | Inline buttons (save, applied, why, not for me, paging, filters) are idempotent per callback id and answered within 10 seconds. | MVP | V2-5 | TC-TG-10 |
| PRD-TELEGRAM-010 | The bot refuses group chats and never reveals another account's details. | MVP | V2-5 | TC-TG-11 |
| PRD-TELEGRAM-011 | Users can see connection status, send a test message, pause and disconnect from the web app. | MVP | V2-5 | TC-TG-13 |

### 9.18 Application tracking (`PRD-APP-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-APP-001 | Users can save a job and create an application with stage saved or applied, application date and the resume used. | MVP | V2-4 | TC-APP-01 |
| PRD-APP-002 | Applications have a stage (saved, applied, assessment, interview, offer) and an outcome (active, rejected, withdrawn, no response, offer accepted, offer declined) per CANONICAL_DEFINITIONS §9, with every change recorded as an event. | MVP | V2-4 | TC-APP-02, TC-APP-03 |
| PRD-APP-003 | Users can add notes, follow-up dates, interview dates, cover letter references and a private salary expectation. | MVP | V2-4 | TC-APP-04 |
| PRD-APP-004 | Follow-up and interview dates create reminders on the user's channels. | MVP | V2-5 | TC-APP-05 |
| PRD-APP-005 | The tracker offers a board (stage columns + closed) and a table with filters, in web; Telegram offers list and stage change. | MVP | V2-4 | TC-APP-06 |
| PRD-APP-006 | JobRadar never submits applications in SaaS; links open the employer's official page. | MVP | V2-4 | TC-APP-07 |
| PRD-APP-007 | Applications and their history survive job closure, merges and source changes. | MVP | V2-4 | TC-APP-08 |

### 9.19 Security (`PRD-SEC-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-SEC-001 | PostgreSQL row-level security is enabled on every user-owned table as a second isolation layer; the application role cannot bypass it. | MVP | V2-1 | AT-25, TC-ISO-05 |
| PRD-SEC-002 | Secrets (bot token, DB credentials, encryption keys, provider keys) are stored in a secret manager (SaaS) or encrypted host files (self-hosted), never in the repository, logs or API responses. | MVP | V2-1 | TC-SEC-01, TC-SEC-02 |
| PRD-SEC-003 | All network access by source adapters and user-URL intake goes through the SSRF-safe fetcher. | MVP | V2-2 | TC-SEC-04 |
| PRD-SEC-004 | Output encoding prevents XSS in web (no raw HTML from sources rendered) and in Telegram (HTML escaped); job descriptions are sanitized to an allowlist. | MVP | V2-4 | TC-SEC-05 |
| PRD-SEC-005 | All SQL uses bound parameters through SQLAlchemy; dynamic sort/filter fields come from allowlists. | MVP | V2-1 | TC-SEC-06 |
| PRD-SEC-006 | Security headers (CSP without unsafe-inline scripts, HSTS, frame-ancestors none, nosniff, referrer policy) are set on all responses. | MVP | V2-1 | TC-SEC-07 |
| PRD-SEC-007 | Rate limits per API_CONVENTIONS §7 protect authentication, uploads, heavy operations and the webhook. | MVP | V2-1 | AT-36, TC-SEC-08 |
| PRD-SEC-008 | Dependency audit, static analysis and secret scanning run in CI; critical findings block release. | MVP | V2-1 | TC-SEC-09 |
| PRD-SEC-009 | An external penetration test covering tenant isolation, auth, uploads and the webhook is completed with no open critical/high findings before public beta. | Beta | V2-6 | TC-SEC-14 |
| PRD-SEC-010 | A documented security review of the existing authentication and session code is completed, and its high and critical findings fixed, before new authentication features (registration, verification, reset) are built; the identity layer sits behind an `IdentityProvider` port so an external provider can be added later. | MVP | V2-1 | TC-SEC-15 |

### 9.20 Privacy (`PRD-PRIV-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-PRIV-001 | Users give explicit consent before resume data is processed by any external AI provider; without consent, extraction is deterministic only. | MVP | V2-3 | TC-PRIV-01 |
| PRD-PRIV-002 | No LLM request contains data from more than one user, and LLM caches are user-scoped for private inputs. | MVP | V2-3 | TC-PRIV-04 |
| PRD-PRIV-003 | Data retention follows DATA_RETENTION §2 and is enforced by a daily task with counted results. | MVP | V2-5 | TC-PRIV-05 |
| PRD-PRIV-004 | Logs and error reports never contain resume text, passwords, tokens, full emails or salary expectations (redaction tested). | MVP | V2-1 | TC-PRIV-06 |
| PRD-PRIV-005 | Privacy policy, terms, and DPAs with processors are reviewed by qualified counsel before public beta. | Beta | V2-6 | TC-REL-01 |
| PRD-PRIV-006 | No SaaS request is sent to a paid external AI provider until a documented provider comparison (privacy, retention, security, accuracy, cost, structured output) and its expected monthly cost are approved by the product owner; the provider is selected by configuration behind the `LlmProvider` port and is disabled by default. | MVP | V2-3 | TC-PRIV-07 |

### 9.21 Compliance (`PRD-COMP-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-COMP-001 | Source approval follows SOURCE_GOVERNANCE (documented API/feed/licence/permission; robots.txt obeyed but never treated as permission); no bypass of access controls. | MVP | V2-2 | AT-10, TC-SRC-02, TC-SRC-13 |
| PRD-COMP-002 | Republished job content is limited to facts, a short extract and the official link unless the provider allows full display; provider attribution is shown. | MVP | V2-4 | TC-SRC-11 |
| PRD-COMP-003 | Every provider used in SaaS has a recorded, unexpired permission review for public redistribution before public beta. | Beta | V2-6 | TC-REL-02 |

### 9.22 Subscription readiness (`PRD-BILL-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-BILL-001 | Plans (Free, Pro, Premium, self-hosted unlimited) define limits for resumes, role families, saved searches, search-now per day, alert channels/frequency, job history and AI processing. | Beta | V2-6 | TC-BILL-01 |
| PRD-BILL-002 | Usage is metered per user and period; exceeding any limit (beta fair-use limits or later plan limits) returns 429 quota_exceeded with the reset time and is shown in the UI and bot. | Beta | V2-6 | TC-BILL-02 |
| PRD-BILL-003 | Entitlement checks are isolated from discovery and matching code (no plan names in core modules). | Beta | V2-6 | TC-BILL-03 |
| PRD-BILL-004 | Payment collection is integrated only when paid tiers launch, via a hosted checkout. | Later | Later | TC-BILL-04 |
| PRD-BILL-005 | Security, privacy, export, deletion and account notifications are available on every plan. | Beta | V2-6 | TC-BILL-05 |
| PRD-BILL-006 | During alpha and beta every SaaS user is on one free `beta` plan: no payment gateway, no subscriptions, no paid-plan restrictions; only uniform abuse- and cost-protection limits apply, and they are shown in the UI and bot. | MVP | V2-5 | TC-BILL-06 |

### 9.23 Administration (`PRD-ADMIN-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-ADMIN-001 | Admins manage employers (create, edit, merge, status) and review employer suggestions. | MVP | V2-5 | TC-ADM-01 |
| PRD-ADMIN-002 | Admins manage sources (register, configure, review permissions, pause/resume/retire, refresh now). | MVP | V2-5 | TC-ADM-02 |
| PRD-ADMIN-003 | Admins see failed and dead tasks and can retry or cancel them. | MVP | V2-5 | TC-ADM-03 |
| PRD-ADMIN-004 | Admins review job reports and dedupe candidates. | MVP | V2-5 | TC-ADM-04 |
| PRD-ADMIN-005 | Admin access requires the admin role and recent re-authentication for writes; every admin read of user-related data and every admin write is audited; support staff cannot read resumes or profiles. | MVP | V2-5 | TC-ADM-05, TC-ISO-06 |

### 9.24 Operations (`PRD-OPS-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-OPS-001 | Structured JSON logs with request/task ids, metrics for API, queues, sources, matching and notifications, and error tracking with PII scrubbing are in place. | MVP | V2-5 | TC-OPS-02 |
| PRD-OPS-002 | SLOs in OBSERVABILITY §3 are measured and alerted. | Beta | V2-6 | TC-OPS-03 |
| PRD-OPS-003 | Backups with point-in-time recovery (SaaS) or encrypted nightly backups (self-hosted) are taken, and a restore is tested monthly. | MVP | V2-6 | TC-OPS-04 |
| PRD-OPS-004 | Users see when data is stale (delayed sources, last verification times) instead of silent gaps. | MVP | V2-4 | TC-FEED-08 |
| PRD-OPS-005 | An incident response process with severity levels, on-call contact and a status page is defined before public beta. | Beta | V2-6 | TC-REL-03 |
| PRD-OPS-006 | Recurring costs are tracked per category (infrastructure, database, storage, AI API, email, other) each month against a configurable ceiling (initially ₹5,000/month for dev, test and early beta); alerts fire at 50 %, 80 % and 100 %, and metered AI and email usage stops at its configured monthly limit rather than exceed the ceiling. | MVP | V2-4 | TC-OPS-06, TC-OPS-07 |

### 9.25 User experience (`PRD-UX-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-UX-001 | A public landing page explains the product, privacy stance and plans, with sign-up and sign-in entry points. | Beta | V2-6 | TC-UX-01 |
| PRD-UX-002 | New users complete onboarding in at most 7 steps (resume, profile review, roles, locations, salary, Telegram optional, done) with progress saved between sessions; median completion under 10 minutes in usability tests. | MVP | V2-4 | AT-01, TC-UX-02 |
| PRD-UX-003 | Navigation follows the three functional layers (ADR-V2-023): the everyday primary navigation is Home, Jobs, Applications, Companies and Profile, with Settings (account, alerts and notifications, appearance, connections) in the account menu; Operations and Advanced are separate areas; no capability is removed to simplify navigation. | MVP | V2-4 | TC-UX-03, TC-UX-11 |
| PRD-UX-004 | Every screen defines loading, empty, error and partial-data states; no blank screens and no fake data. | MVP | V2-4 | TC-UX-04 |
| PRD-UX-005 | The web app meets WCAG 2.2 AA (automated axe: 0 violations; keyboard-only flows for onboarding, feed, job detail and tracker). | MVP | V2-4 | TC-UX-05 |
| PRD-UX-006 | Layouts work at 360, 768, 1024 and 1440 px widths with no horizontal scroll and touch targets ≥ 44 px on mobile. | MVP | V2-4 | TC-UX-06 |
| PRD-UX-007 | Motion is limited to state transitions ≤ 200 ms and disabled under prefers-reduced-motion; no decorative charts. | MVP | V2-4 | TC-UX-07 |
| PRD-UX-008 | Help and support: in-app help pages, a contact form, and a 'report a problem' action that includes the request id. | Beta | V2-6 | TC-UX-08 |
| PRD-UX-009 | Subscription and usage screen shows plan, limits and current usage. | Beta | V2-6 | TC-BILL-02 |
| PRD-UX-010 | The visual design is premium and dark-first: dark is the default theme (light remains available), with one design system across screens, strong typography and hierarchy, subtle depth, and motion only where it aids feedback. | MVP | V2-4 | TC-UX-09 |
| PRD-UX-011 | User-facing wording uses plain, distinct terms: Browse jobs (explore jobs already in JobRadar with search and filters), Run discovery (fetch new jobs from configured sources now), Refresh (re-check configured sources for updates) and Alerts (scheduled deliveries) are separate labelled actions; finding new employers is labelled Find companies; internal terms (pipeline, run origin, kept/rejected counts) and fixed country names do not appear as product concepts. | MVP | V2-4 | TC-UX-10 |
| PRD-UX-012 | Operations (integrations and their sync controls, Gmail sync, backups, system schedules, run history, sources, system health) and Advanced configuration (match weights, scoring rules, discovery controls, advanced preferences) are kept out of everyday screens: in SaaS, platform operations are admin-only and users see only their own connections; in self-hosted they are Settings → Operations and Settings → Advanced, where every existing capability stays reachable. | MVP | V2-4 | TC-UX-11 |
| PRD-UX-013 | Home is an action page, not an analytics dashboard: it shows new alerts and important notifications, new jobs since the last visit, strong and good matches, applications needing attention with their status, review-queue items, failed integrations or source-sync problems relevant to the user, and upcoming scheduled activities; every item links straight to its screen or action. | MVP | V2-4 | TC-UX-12 |
| PRD-UX-014 | A review queue holds only items that need a human: Needs my decision, Needs verification, System issue and Awaiting external response are separate categories; routine notifications never appear in it. | MVP | V2-4 | TC-UX-13 |
| PRD-UX-015 | Personal notifications and system operations are separate features: alerts are consumed on Home and in Telegram and configured in Settings → Notifications (preferences, channels, frequency, delivery rules); discovery-run schedules and system jobs are configured in Operations → Schedules; they have separate screens, API resources, stored settings and bot commands, and changing one never changes the other. | MVP | V2-4 | TC-UX-14 |
| PRD-UX-016 | Job detail has a fixed header that stays visible while navigating the page: title, company, location, salary, and two separate indicators, Match (how closely the job fits the profile, as a band) and Eligibility (whether the stated mandatory criteria are met, with the reason when not), never combined into one score or status; and Apply, Save and Track. Below it, three tabs: Job details (description, responsibilities, requirements and skills, each requirement shown with its match status, plus the match explanation), Company (company information and hiring context) and Application (resume and documents, application assistance where the edition offers it, application status and tracking). Requirements and match analysis are one view; the match explanation is never removed or hidden in a secondary place. | MVP | V2-4 | TC-UX-15, TC-MATCH-17 |

### 9.26 Non-functional requirements (`PRD-NFR-*`)

| ID | Requirement | Release | Phase | Acceptance |
|---|---|---|---|---|
| PRD-NFR-001 | API availability SLO 99.5 % monthly during beta (excluding announced maintenance ≤ 4 h/month). | Beta | V2-6 | TC-OPS-03 |
| PRD-NFR-002 | At the modelled load (10k users, 300k open jobs, 50 req/s peak), p95 latency: feed/search ≤ 800 ms, job detail ≤ 400 ms, writes ≤ 300 ms. | Beta | V2-6 | TC-PERF-01 |
| PRD-NFR-003 | New-job-to-match latency p95 ≤ 30 minutes after the job is processed; instant alert p95 ≤ 15 minutes after the match. | MVP | V2-5 | TC-PERF-03 |
| PRD-NFR-004 | Job freshness SLO: ≥ 90 % of open_verified jobs from active ATS sources were verified within the last 24 h. | Beta | V2-6 | TC-OPS-05 |
| PRD-NFR-005 | Recovery objectives (SaaS): RPO ≤ 15 minutes, RTO ≤ 4 hours; self-hosted: RPO ≤ 24 hours. | Beta | V2-6 | TC-OPS-04 |
| PRD-NFR-006 | Backend unit-test line coverage stays ≥ 85 % for domain and application layers; every PRD requirement has at least one automated or documented manual test. | MVP | V2-1 | TC-REL-04 |
| PRD-NFR-007 | The system runs for self-hosted users on a laptop with 8 GB RAM (excluding the optional LLM). | MVP | V2-1 | TC-MODE-05 |

<!-- GENERATED:REQUIREMENTS:END -->

## 10. Non-functional requirements (summary)

The measurable NFRs are `PRD-NFR-*` and `PRD-SEC-*` above. Workload assumptions behind them: 10,000 active users, 300,000 open canonical jobs, 5,000 employer sources, 20,000 new/changed jobs per day, 50 API requests/s peak *(hypotheses; see [SCALABILITY_AND_RELIABILITY](../02-architecture/SCALABILITY_AND_RELIABILITY.md) §2)*. Performance targets are re-baselined after the first 30 days of beta traffic.

## 11. User stories

102 user stories in 23 epics are listed in [EPICS_AND_USER_STORIES](../11-execution/EPICS_AND_USER_STORIES.md), each linked to the requirements above.

## 12. User journeys

Six end-to-end journeys (A onboarding, B daily discovery, C manual search, D preference change, E Telegram, F source failure) with actors, flows, error paths, backend interactions, data changes, APIs and acceptance criteria are in [USER_JOURNEYS](USER_JOURNEYS.md).

## 13. Screen-level requirements

The screen catalogue (`SCR-01`…`SCR-28`), navigation model, states and design system are in [INFORMATION_ARCHITECTURE](INFORMATION_ARCHITECTURE.md). Summary of the most important screens:

| Screen | Must show | Must allow |
|---|---|---|
| SCR-09 Home (action page) | New jobs, strong and good matches, applications needing attention, review queue, sync problems, upcoming scheduled activities | Jump to section, Run discovery, open review queue, resume onboarding |
| SCR-10/11/12 Jobs (role sections + grouping) | Section tabs, filter bar, grouping control, job cards with band, salary status, remote scope, verified time | Filter, group (2 levels), reverse view, save, dismiss, open detail, save search |
| SCR-13 Job detail | All canonical fields, compensation with conversion details, lifecycle/freshness, sources, eligibility checks, relevance components, gaps, official apply link | Save, mark applied, report issue, why-this-job |
| SCR-05 Profile review | Extracted values with provenance, confidence, evidence | Confirm, edit, reject, add |
| SCR-06 Role families | Suggestions with reasons/cautions, approved list with priority, search strategy | Approve, reject, reorder, add titles/exclusions |
| SCR-16 Applications | Board (5 stages + Closed) and table | Change stage/outcome, notes, reminders |
| SCR-19 Telegram connection | Link status, delivery state | Connect (deep link + QR), test, pause, disconnect |

## 14. Role-based discovery

Sections come from approved role families (PRD-DISC-001…004); a job is one canonical record that can belong to several families; "All" shows it once under its primary family; group/regroup by country, salary and other facets in either order. Taxonomy and inference: [ROLE_TAXONOMY](../05-intelligence/ROLE_TAXONOMY.md).

## 15. Geographic targeting

Default market priorities (priority 1: IN, US, DE, GB, NL, CH, IE, CA, AU, SG; priority 2: SE, DK, NO, FI, FR, JP, KR, NZ, AE, LU) seed preferences; users can add any supported country. Remote scope is explicit; unknown is never worldwide. Details: [GEOGRAPHIC_INTELLIGENCE](../05-intelligence/GEOGRAPHIC_INTELLIGENCE.md); requirements PRD-GEO-*, PRD-PREF-001/002.

## 16. Salary intelligence

Original currency kept; USD normalization with dated FX; components separated; disclosure types; "Not disclosed" visible. Launch shows employer-disclosed only. Details: [SALARY_INTELLIGENCE](../05-intelligence/SALARY_INTELLIGENCE.md); requirements PRD-SALARY-*.

## 17. Employer discovery

Global registry, controlled discovery workflow, career-portal and ATS detection, permission review before collection, manual-only fallback. Details: [EMPLOYER_DISCOVERY](../06-discovery/EMPLOYER_DISCOVERY.md), [SOURCE_GOVERNANCE](../06-discovery/SOURCE_GOVERNANCE.md); requirements PRD-EMP-*, PRD-SOURCE-*.

## 18. Resume intelligence

PDF/DOCX/TXT upload with safety checks; deterministic extraction with optional LLM assist under consent; confidence and provenance; correction workflow. Details: [RESUME_INTELLIGENCE](../05-intelligence/RESUME_INTELLIGENCE.md); requirements PRD-RESUME-*, PRD-PROFILE-*.

## 19. Job matching

Eligibility, relevance (coverage-aware), preference fit, rank, confidence and template-based explanations; recommended weights differ from the brief's hypothesis (location and compensation move out of relevance; leadership and domain become conditional). Details and rationale: [JOB_MATCHING_ENGINE](../05-intelligence/JOB_MATCHING_ENGINE.md) §2; requirements PRD-MATCH-*.

## 20. Scheduling

Four independent workflows (global collection, processing, personalized matching, notifications) on a PostgreSQL-backed durable queue; per-source refresh intervals; per-user digests in local time; Run discovery re-matches and, in SaaS, requests a coalesced priority refresh of followed employers' sources within rate limits (self-hosted collects now). Details: [BACKGROUND_WORKFLOWS](../02-architecture/BACKGROUND_WORKFLOWS.md); requirements PRD-SCHED-*.

## 21. Telegram

One official bot (SaaS), webhook, secure deep-link linking, full command set with inline actions, parity registry; self-hosted keeps the owner bot. Details: [TELEGRAM_BOT_SPECIFICATION](../07-integrations/TELEGRAM_BOT_SPECIFICATION.md); requirements PRD-TELEGRAM-*.

## 22. Application tracking

Stage + outcome model, events, notes, reminders, board and table, no auto-submission in SaaS. Requirements PRD-APP-*; vocabulary CANONICAL_DEFINITIONS §9.

## 23. Privacy and security requirements

Tenant isolation (app scoping + RLS), encrypted resumes, consent for AI processing, no identifiers in profile or logs, export and deletion, audit. Requirements PRD-ACCT-*, PRD-SEC-*, PRD-PRIV-*. Architecture: [SECURITY_ARCHITECTURE](../08-security/SECURITY_ARCHITECTURE.md), [THREAT_MODEL](../08-security/THREAT_MODEL.md), [PRIVACY_AND_CONSENT](../08-security/PRIVACY_AND_CONSENT.md).

## 24. Compliance requirements

Source approval policy (robots.txt is not permission), limited republication with attribution, recorded permission reviews with expiry, counsel review of terms, privacy policy and DPAs before public beta. Requirements PRD-COMP-*, PRD-PRIV-005.

## 25. Subscription readiness

**Alpha and beta are free (DEC-07, Confirmed).** Every SaaS user is on a single `beta` plan with the same fair-use limits, which exist only to protect against abuse and to keep within the cost ceiling (DEC-06): no payment gateway, no subscriptions and no paid-plan restrictions (PRD-BILL-006). The entitlement and metering framework is built so that plans can be introduced later without a rewrite, but it must not delay the core product. Introducing payments or paid restrictions is **Approval Required**.

**Beta fair-use limits** *(hypothesis; tuned to the budget)*: 1 resume (+2 history), 5 approved role families, 10 countries, 5 saved searches, "Run discovery" 10/day, instant alerts 20/day, digests daily + weekly, job history 1 year, AI resume extractions 3/month (only once a paid provider is approved; deterministic extraction is unlimited), unlimited application tracking. Security, privacy, export and deletion are never limited.

**Possible later plans** *(Deferred, hypotheses only; prices not set)*:

| Dimension | Free | Pro | Premium | Self-hosted |
|---|---|---|---|---|
| Resumes stored | 1 | 3 | 5 | unlimited |
| Approved role families | 2 | 5 | 8 | unlimited |
| Countries enabled | 5 | 15 | unlimited | unlimited |
| Saved searches | 2 | 10 | 30 | unlimited |
| Run discovery per day | 3 | 20 | 50 | unlimited |
| Instant alerts per day | 5 | 30 | 60 | unlimited |
| Digests | weekly + daily | daily + weekly | daily + weekly + custom times | all |
| Job history (closed jobs visible) | 30 days | 1 year | 2 years | unlimited |
| Application tracking | 25 active | unlimited | unlimited | unlimited |
| AI resume re-extractions per month | 2 | 10 | 30 | local (free) |
| Estimated salary insights (later) | — | — | yes | — |
| Security, privacy, export, deletion | **all plans** | all | all | all |

Cost implications (all spend within the ₹5,000/month ceiling unless approved, DEC-06): per-user marginal cost is dominated by (a) AI resume extraction (one-time per upload, bounded by the limits above), (b) email volume, (c) storage of match rows. Matching compute is negligible (JOB_MATCHING_ENGINE §7); Telegram is free. The global ingestion cost is fixed per source, not per user. Limits are designed so a Free user costs a small fixed amount per month; exact numbers depend on the hosting (Deferred to V2-4, DEC-03) and AI provider (Approval Required, DEC-01) decisions.

## 26. Analytics and success metrics

Privacy-preserving, first-party product analytics (event table, no third-party trackers; aggregated reporting; opt-out honoured).

| Metric | Definition |
|---|---|
| Activation | % of verified sign-ups with confirmed profile + ≥ 1 approved family + ≥ 1 job viewed within 24 h |
| Time to first relevant job | Sign-up → first job detail view with band ≥ good |
| Match quality | Save rate and apply-click rate per band; dismiss reasons distribution |
| Alert quality | % of alert cards with an action (open/save/applied) within 48 h |
| Engagement | Weekly active users; Telegram-active users |
| Retention | W1, W4 retention of activated users |
| Data quality | Freshness SLI; % jobs with resolved country, arrangement, ≥ 3 skills, role family |
| Reliability | SLO attainment (OBSERVABILITY §3) |
| Trust | Job reports per 1,000 views; resolution time |

## 27. Prioritization

MoSCoW and sequencing in [FEATURE_PRIORITIZATION](FEATURE_PRIORITIZATION.md). Critical path: identity & isolation → global/user data split → source governance → resume extraction + taxonomy → matching → feed UX → queue + Telegram webhook → public-beta hardening.

## 28. Dependencies

Counsel review starting in V2-3 (DEC-11); hosting region and provider decided at V2-4 (DEC-03, ADR-V2-017); AI provider comparison and approval (DEC-01, ADR-V2-011); transactional email provider; official bot username and domain after availability checks (DEC-05); approval of each recurring cost within the ₹5,000/month ceiling (DEC-06); repository made private before SaaS code lands (DEC-09, Approval Required). Full map: [DEPENDENCY_MAP](../11-execution/DEPENDENCY_MAP.md).

## 29. Risks

Top risks: source terms prohibit public redistribution for key providers; coverage of large employers on non-API portals; resume extraction quality; cross-tenant leak; AI cost; Gmail restricted-scope verification; single-maintainer capacity. Register with mitigations: [RISKS_AND_ASSUMPTIONS](../11-execution/RISKS_AND_ASSUMPTIONS.md).

## 30. Assumptions

Workload model above; users accept a web-first onboarding; Telegram is a primary channel for the initial audience; English-language postings dominate at launch; ATS public APIs remain available; ECB rates suffice for FX; beta users accept that some employers are "manual only". Each has an "if wrong" consequence in RISKS_AND_ASSUMPTIONS §2.

## 31. Acceptance criteria

Release acceptance = all `S1` scenarios in ACCEPTANCE_CRITERIA pass, gate criteria in [RELEASE_GATES](../09-quality/RELEASE_GATES.md) are met with evidence, and every requirement in §9 for the release class has passing tests (traceability check).

## 32. Release plan

No release that needs paid infrastructure, a paid AI provider, a domain or the official bot proceeds until the related Approval Required item in [OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md) is approved. R0 needs no approval and no spend.

| Release | Contents (phases) | Audience | Entry criteria |
|---|---|---|---|
| R0 Self-hosted v2 foundation | V2-1 (identity, isolation, renames, migrations) — Amit's instance upgraded | Amit only | Gate 1 + AT-27, AT-31 |
| R1 Private alpha | V2-2, V2-3, V2-4 (discovery engine, candidate intelligence, discovery UX) | Amit + ≤ 10 invited users on a staging SaaS | Approvals: hosting and its cost (DEC-03.3, DEC-06.5), repository visibility (DEC-09.3). Gates 2 and 4 (partial: no public redistribution yet; invited users acknowledge alpha terms) |
| R2 Private beta | V2-5 (automation, official Telegram bot, notifications, admin) | ≤ 200 invited users | Gates 3 and 5, and Gate 4 in full (permission reviews for redistribution) |
| R3 Public beta | V2-6 (fair-use limits, landing, hardening, monitoring, DR, legal) | Public sign-up, free, with fair-use limits | Gate 6 |
| R4 Paid tiers | Payments, estimated salary insights | Public | Approval Required (DEC-07.5) |
