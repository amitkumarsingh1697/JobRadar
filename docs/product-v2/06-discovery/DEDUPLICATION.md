# Deduplication

> Decision: ADR-V2-013. Existing code: `domain/dedupe.py` (fuzzy candidates ≥ 90, never auto-merge), `ux_job_canonical_url_hash`, `source_job_identity`. Requirements: PRD-JOB-005…007. Tests: AT-13, AT-14, `TC-DEDUP-*`.

## 1. Layers

| Layer | Key | Action | Example |
|---|---|---|---|
| L1 source identity | `(provider, source_job_id)` | Same job (update) | Greenhouse id 4012345 seen again |
| L2 canonical URL | sha256 of canonicalized apply/posting URL (tracking params stripped, host lowercased, trailing slash removed — existing `domain/urls.py`) | Merge into existing job | Same Lever URL found via Himalayas and Lever |
| L3 requisition | `(employer_id, requisition_id)` | Merge | ATS requisition "R-10293" on both the employer's Greenhouse board and an employer feed |
| L4 cross-source link | Aggregator record whose apply URL resolves (redirect chain, existing safe fetch) to an L2 key | Merge | Remotive → company Ashby URL |
| L5 fuzzy | Same employer; title token-set ratio, location overlap, description shingle Jaccard | **Candidate only** (`dedupe_candidate`), admin review | "Senior Backend Engineer" vs "Sr. Backend Engineer (Payments)" same city |

L1–L4 are deterministic and automatic. L5 never merges automatically.

## 2. Canonicalization

- URL: scheme https, lowercase host, drop `utm_*`, `gh_src`, `lever-source`, `ref`, `source`, fragment; keep path and job-identifying query params per provider allowlist.
- Title: `normalized_title` (DATA_NORMALIZATION §2.1).
- Description shingles: 5-word shingles over the first 2,000 normalized characters; MinHash (128 permutations) stored for candidate search.

## 3. Fuzzy candidate scoring (L5)

```python
def similarity(a, b) -> float:
    if a.employer_id != b.employer_id:
        return 0.0                                     # never across employers
    title = token_set_ratio(a.norm_title, b.norm_title) / 100
    loc = 1.0 if overlap(a.countries_cities, b.countries_cities) else (0.5 if overlap(a.countries, b.countries) else 0.0)
    desc = minhash_jaccard(a.shingles, b.shingles)
    seniority_conflict = a.seniority != b.seniority and "unknown" not in (a.seniority, b.seniority)
    score = 100 * (0.45 * title + 0.20 * loc + 0.35 * desc)
    return 0.0 if seniority_conflict else score
```

Candidate threshold 90 (existing constant). Blocking: compare only jobs with the same employer and first-seen within 60 days.

## 4. Distinct jobs that look similar (must not merge)

- Same title in different cities with different requisition ids → distinct (L3 says so; L5 location score drops).
- Same title, different seniority ("Software Engineer II" vs "Senior Software Engineer") → distinct (seniority conflict).
- Re-posted job after closure with a new requisition id → new job; the UI may show "A role with this title closed on …" (not a duplicate and not labelled "similar", CANONICAL_DEFINITIONS §14).
- Multi-location single requisition → one job with several `job_location` rows.

## 5. Merge mechanics

- Survivor = oldest `first_seen_at`; losers' `job_source_record`/`job_source_identity` rows move to the survivor; `job_event(kind='merged')` on both; loser row kept 30 days with `merged_into_id` for redirects, then deleted.
- User data: `job_match`, `application`, saved state move to the survivor (if both exist for a user, keep the one with an application, else the higher stage).
- Split (undo): admin action re-creates the loser from its source records (events allow reconstruction).

## 6. Display-level grouping

Display follows CANONICAL_DEFINITIONS §14 and PRD-JOB-012 (DEC-10.8, replacing the v1 "+N similar" grouping):

- **Merged duplicates** (deterministic keys): one card labelled "Also posted N more times"; expanding it lists every posting with source, link, location as posted, first seen and last verified.
- **Possible duplicates** (`dedupe_candidate`, not yet confirmed): each job keeps its own card with a "Possible duplicate" note and the reason ("same company, title and city; posted on two sources"); the pair appears in the review queue under Needs verification.
- **Same title, different city, seniority or requisition**: separate jobs, no duplicate label.

**Retired in M4.5 (12 Dec 2026).** Lists on the web and in Telegram now show every job on its own, with "Also posted N more times" for postings merged by a deterministic key and "Possible duplicate" with the reason for fuzzy pairs; `/others` is an alias of `/listings`. History of the limitation, kept for reference: The v1 list groups jobs by company and normalized title, regardless of location (`application/runs.py`), shows the first and hides the rest behind "+N similar" on the web and "(+N similar)" in Telegram. These groups can contain separate openings in different cities and are **not** confirmed duplicates. The rule is retired in V2-4 (EB-074). Until then: the hidden jobs stay in the database and in exports, each keeps its own location, and nothing treats a v1 group as a duplicate. The upgrade never converts v1 groups into merges (PRD-JOB-012, AT-37, TC-DEDUP-08). A smaller interim fix for the Mac app (show the other locations instead of a bare count) is possible before V2-4 if Amit asks for it.

**Interim visibility fix (DEC-10.10, approved by Amit on 6 Dec 2026; interim only).** The Mac app keeps the v1 grouping unchanged and stores nothing new. Each grouped entry now lists every other stored posting with the same company and title. Each one keeps its own job id, location (or "Remote" / "Location not stated"), remote type, source, original posting link, apply link, eligibility and tracker status.
- **Web:** the row says "Also listed in Berlin, London ×2 +1 more". The detail pane has an expandable list where each posting opens as its own job.
- **Telegram:** `/jobs` shows the same summary, and `/job` and `/top` cards list up to three. The new `/others <id> [page]` command pages through all of them.
- **Labelling:** everywhere it says "Grouped by company and title only. These may be separate openings". It never says duplicate, similar or same opening.
- **Scope:** this is not duplicate detection. EB-074 in V2-4 remains the final implementation, AT-37 and TC-DEDUP-08 are unchanged in scope, and `/others` is retired when `/listings` arrives.
