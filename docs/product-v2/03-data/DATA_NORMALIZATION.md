# Data Normalization — the job processing pipeline

> This document is the canonical description of **job normalization** (it also serves as `06-discovery/JOB_NORMALIZATION.md` from the brief, merged here to avoid two versions). Deduplication is in [DEDUPLICATION](../06-discovery/DEDUPLICATION.md); salary details in [SALARY_INTELLIGENCE](../05-intelligence/SALARY_INTELLIGENCE.md); geography in [GEOGRAPHIC_INTELLIGENCE](../05-intelligence/GEOGRAPHIC_INTELLIGENCE.md).

## 1. Pipeline stages

The existing pipeline (`application/runs.py`) already does fetch → parse → normalize → dedupe → verify → score for one user. v2 splits it into global stages, each idempotent and versioned (`job.processing_version`).

```mermaid
flowchart LR
    A[collect.employer_source<br/>fetch raw payloads] --> B[parse<br/>adapter.parse → NormalizedJob]
    B --> C{validate}
    C -- invalid --> R[rejected record<br/>counted on source_run]
    C -- valid --> D[resolve employer]
    D --> E[identity + dedupe<br/>deterministic keys]
    E --> F[normalize fields<br/>title, location, remote, comp, dates, type]
    F --> G[extract<br/>skills, seniority, experience]
    G --> H[classify<br/>role families]
    H --> I[lifecycle update<br/>+ job_event]
    I --> J[emit match.job_batch task]
```

| Stage | Input → output | Deterministic? | Failure behaviour |
|---|---|---|---|
| Parse | `RawPayload` → `NormalizedJob` / `RejectedRecord` | Yes (pure, fixture-tested) | Parse exception for one record → reject that record (`parse_error`); > 20 % rejects → `source_run.status = partial` + health event `schema_change_suspected` |
| Validate | Required: title (2–300 chars), employer resolvable, a URL that is http(s), not a non-job post | Yes | Reject with reason |
| Resolve employer | Board → employer (ATS sources); aggregator name/domain → employer via `employer_alias`/`employer_domain` | Yes | Unresolved → `discovery_signal` (existing), job held as `discovered` until resolved or 7 days |
| Identity/dedupe | `(provider, source_job_id)`, canonical URL hash, `(employer, requisition_id)` | Yes | — |
| Normalize | See §2 | Yes | Unknown values stay `unknown` |
| Extract | Skills (dictionary + aliases), seniority, experience years | Deterministic first; optional LLM assist for requirement extraction (cached per `description_sha256`, global, no user data) | LLM failure → deterministic result only |
| Classify | Role families (ROLE_TAXONOMY §5) | Deterministic | Unclassified → `job_role_mapping` empty; job still searchable |
| Lifecycle | CANONICAL §3 | Yes | — |

## 2. Field normalization rules

### 2.1 Title
- Repair mojibake (existing `repair_mojibake`), collapse whitespace, strip trailing location/requisition fragments (`"Senior Engineer - Berlin (R-1234)"` → title `Senior Engineer`, location hint `Berlin`, requisition `R-1234`).
- `normalized_title` = lowercase, accent-folded (`fold()`), punctuation → space, common abbreviations expanded (`sr` → senior, `eng` → engineer, `mgr` → manager, `swe` → software engineer).
- Seniority detected from title tokens first (`intern, junior, associate, senior, staff, principal, lead, manager, director, head of, vp`), then from experience requirement; conflict → title wins, confidence medium.

### 2.2 Location
- Split multi-location strings on `;`, `|`, ` / `, ` or `, and newlines (not on commas, which separate city and country).
- Resolve each part with a GeoNames-derived gazetteer table (cities ≥ 50k population, country names, ISO codes, common aliases: "Bengaluru/Bangalore", "Gurugram/Gurgaon", "NYC", "SF Bay Area").
- Result rows in `job_location` with `kind=office` and `confidence` (exact city+country 0.95, city only unique 0.8, ambiguous city 0.5 → country left null).
- Region words (EMEA, APAC, EU, "Europe", "Americas", "LATAM") → `geo_region_code`, not a country.
- Remote evidence → `job_remote_eligibility` (GEOGRAPHIC_INTELLIGENCE §3).

### 2.3 Work arrangement
Priority of evidence: structured ATS field (`workplaceType`, `isRemote`, Ashby `isRemote`) → location string ("Remote", "Hybrid") → description phrases. Conflicts are resolved toward the **more restrictive** value and recorded in evidence.

### 2.4 Employment type
Structured field → title tokens (`intern`, `contract`, `contractor`, `part-time`, `temporary`, `fixed-term`) → description. Default `unknown`, never `full_time` by assumption.

### 2.5 Dates
- `posted_at` with `posted_at_kind` (`original`, `last_published`, `last_updated`, `unknown`) — kept from v1 because several ATSs report update time, not publication.
- `valid_through` only from structured data (schema.org `JobPosting.validThrough` or ATS field).
- `first_seen_at` set once; `last_seen_at` on every listing; `last_verified_at` only on official-source listing.

### 2.6 Compensation
Structured ATS compensation first (Ashby `compensation`, Greenhouse pay transparency fields where present, Lever `salaryRange`), then text patterns. Each detected range becomes a `job_compensation` row with component, period, disclosure type and evidence; see SALARY_INTELLIGENCE §3.

### 2.7 Skills
Tokenize title + requirements section; match n-grams (1–4) against `skill_alias`; importance `required` if within a "requirements/must have/you have" section, `preferred` if within "nice to have/bonus", else `mentioned`. The existing `TECH_TERMS` vocabulary in `domain/scoring.py` seeds the `skill` table (migration 0017) so v1 behaviour is a subset of v2.

### 2.8 Experience
Existing `ExperienceReq` extraction (`domain/eligibility.py`) is kept: "5+ years" → min 5; "3–5 years" → 3..5; multiple statements → the one nearest to the role's core skill.

## 3. Change detection

`description_sha256` and a normalized field hash decide whether a sighting is `unchanged`, `content_changed` (new `job_event`, re-extract, re-match) or `new`. Unchanged sightings only update `last_seen_at` / `last_verified_at` and do not enqueue matching (PRD-JOB-010).

## 4. Versioning and reprocessing

- Each stage has a version constant. `job.processing_version` stores the composite version.
- A version bump enqueues `process.reprocess` tasks in batches of 1,000 open jobs ordered by `first_seen_at DESC`, rate-limited so live ingestion keeps priority.
- Reprocessing never changes `first_seen_at` and never closes jobs.

## 5. Data quality metrics (per provider, per day)

Share of jobs with: resolved country (target ≥ 90 % for ATS sources), known work arrangement (≥ 85 %), at least 3 skills (≥ 80 %), at least one role family (≥ 75 %), salary disclosed (reported, no target), valid apply URL (100 %). Drops of > 10 percentage points day-over-day raise a `source_health_event` of kind `schema_change_suspected`. These targets are initial hypotheses to validate on the first 30 days of data.
