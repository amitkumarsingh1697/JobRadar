# Job Matching Engine

> Vocabulary: CANONICAL_DEFINITIONS §5. Data: `job_match`, `job_match_score`, `scoring_config`. API: API-MATCH-*, API-JOB-02. Requirements: PRD-MATCH-*.
> Today: `domain/scoring.py` computes Fitness (coverage-aware weighted mean over known components), Priority (bounded additive) and Confidence for one owner. v2 keeps the method and generalizes inputs.

## 1. Stages (strictly separated)

```mermaid
flowchart LR
    C[Candidate selection<br/>index pre-filter] --> E[Hard eligibility<br/>eligible / likely / unknown / ineligible]
    E --> R[Relevance<br/>weighted, coverage-aware]
    R --> P[Preference fit]
    P --> K[Rank score + band + confidence]
    K --> X[Explanation from templates]
    X --> S[(job_match upsert<br/>+ job_match_score history)]
```

1. **Candidate selection** decides which (user, job) pairs are evaluated at all (§3).
2. **Hard eligibility** answers "can this user plausibly apply?" Never uses relevance.
3. **Relevance** answers "how well do requirements match the profile?" Never uses preferences.
4. **Preference fit** answers "how well does this match what the user wants?" (location priority, arrangement, salary floor, employer preference).
5. **Confidence** is about data completeness and source reliability.
6. **Missing information** is explicit: each component is `known` or not; each eligibility rule can be `unknown`.

## 2. Evaluation of the proposed weights

Brief's hypothesis: core skills 25 %, role/responsibility 20 %, seniority/experience 15 %, architecture/depth 10 %, domain 10 %, leadership 10 %, location/arrangement 5 %, compensation 5 %.

| Issue | Why it matters | Recommendation |
|---|---|---|
| Location and compensation inside relevance | They are user **preferences**, not qualifications; mixing them makes "relevance" mean two things and double-counts (location is also a hard filter) | Move them to **preference fit**; relevance covers qualifications only |
| Leadership always weighted | For IC roles that don't ask for leadership, a non-leader would lose 10 points unfairly; a leader gains points that mean nothing | Make leadership **conditional**: known only when the job asks for leadership or the family has `leadership_expected ≠ none`; otherwise excluded and redistributed (coverage-aware method already does this) |
| Domain at 10 % for everyone | Many postings name no domain; scoring 0 for unknown would punish good matches | Domain counts only when the job states a domain requirement; unknown is excluded, not zero (existing v1 rule) |
| No treatment of required vs preferred skills | "Nice to have" gaps should not weigh like "must have" gaps | Core skill score uses importance weights: required 1.0, preferred 0.4, mentioned 0.15 |
| No equivalence | AWS vs GCP, Spring vs Micronaut are partially transferable | Use `skill_equivalence` strengths, capped at 0.7 credit |

**Recommended initial relevance weights** (`scoring_config` version `m2.0`; hypotheses to calibrate, §9):

| Component | Weight | Known when | Score 0–1 |
|---|---|---|---|
| core_skills | 0.30 | Job has ≥ 2 extracted skills | Importance-weighted coverage of job skills by candidate skills (with equivalence and recency decay: skill last used > 5 years ago counts 0.6) |
| role_alignment | 0.20 | Job has a role mapping | 1.0 if job maps to an approved family via canonical/synonym title; 0.7 via child/parent; 0.5 via skills-only mapping; 0.2 if it maps only to a rejected family |
| seniority_experience | 0.15 | Job states years or seniority | Band fit: inside range 1.0; one level above 0.6 (stretch); one below 0.7; further 0.2. Years: candidate ≥ min → 1.0; within 1 year below → 0.7; else linear to 0 at 3 years below |
| technical_depth | 0.10 | Job mentions architecture/system-design concepts | Overlap of architecture concepts (distributed systems, event-driven, scalability, system design, cloud architecture) |
| domain | 0.10 | Job states a domain | 1.0 domain match; 0.5 adjacent domain; 0.0 none |
| leadership | 0.10 | Job/family expects leadership | Candidate leadership level vs required (mentor < tech_lead < people_manager < manager_of_managers) |
| education_certs | 0.05 | Job requires a degree/cert | 1.0 meets, 0.5 equivalent experience stated in posting, 0 otherwise |

Relevance = `100 × Σ(w·s over known) / Σ(w over known)`; coverage = `Σ(w over known)`. When coverage < 0.6 the match is flagged **low evidence** (existing threshold `low_evidence_coverage`) and confidence is at most `medium`.

**Preference fit** (0–100): location priority (priority 1 → 100, 2 → 75, 3 → 50; remote-eligible counts as priority of the user's residence country) 40 %, arrangement fit (exact preferred 100, acceptable 70) 25 %, salary vs floor (SALARY_INTELLIGENCE §6; undisclosed → 60, neutral-positive so undisclosed jobs are not buried) 25 %, employer preference (followed 100, neutral 60) 10 %.

**Rank score** = `0.75 × relevance_adj + 0.25 × preference_fit`, with `relevance_adj = relevance × coverage + 50 × (1 − coverage)` (pull toward neutral when evidence is thin; this is v1's "weighted toward neutral" rule). Freshness is a tie-breaker in sorting (`first_matched_at`), not a score input, so old strong matches are not hidden.

Users may override relevance weights within ±50 % of each default and must keep the total at 1.0 (API-PREF-09); the override is versioned via `prefs_revision`.

## 3. Candidate selection (scaling the per-user step)

Evaluating every job against every user is wasteful. Each user has an **interest key set** derived from approved roles and preferences:

- `role_family_ids` (approved, plus parents/children),
- `country_codes` (enabled) plus `remote_ok` flag,
- `excluded_employer_ids`.

A job's **routing key set**: `job_role_mapping.role_family_id`s, `job_location.country_code`s, and remote scope.

```sql
-- users to evaluate for a batch of newly processed jobs (one query per batch)
SELECT DISTINCT cr.user_id, j.job_id
FROM unnest(:job_ids) AS j(job_id)
JOIN job_role_mapping jrm ON jrm.job_id = j.job_id
JOIN candidate_role cr ON cr.role_family_id = jrm.role_family_id AND cr.state = 'approved'
JOIN app_user u ON u.id = cr.user_id AND u.status = 'active'
WHERE EXISTS (                                   -- location or remote compatibility
        SELECT 1 FROM user_location_preference ulp
        LEFT JOIN job_location jl ON jl.job_id = j.job_id AND jl.country_code = ulp.country_code
        WHERE ulp.user_id = cr.user_id AND ulp.enabled
          AND (jl.job_id IS NOT NULL OR EXISTS (SELECT 1 FROM job WHERE id = j.job_id AND work_arrangement = 'remote')))
  AND NOT EXISTS (SELECT 1 FROM user_employer_preference e JOIN job jj ON jj.id = j.job_id
                  WHERE e.user_id = cr.user_id AND e.employer_id = jj.employer_id AND e.preference = 'exclude');
```

Indexes used: `candidate_role(role_family_id) WHERE state='approved'`, `job_role_mapping(role_family_id, job_id)`, `user_location_preference(country_code) WHERE enabled`. Jobs with no role mapping are evaluated only for users with an approved family whose core skills overlap the job's skills ≥ 50 % (skill index fallback, `candidate_skill(skill_id)`), so unclassified jobs are not lost.

## 4. Triggers and batching

| Trigger | Work | Batching / debounce |
|---|---|---|
| New or content-changed job (process stage) | `match.job_batch`: candidate selection → evaluate pairs | Batches of ≤ 500 jobs per task, enqueued at the end of each processed source run |
| Job lifecycle change only | Update `job_match` visibility fields; no rescoring | Same batch |
| Profile confirmed / skills changed / role approved | `match.user_rescore`: re-evaluate all open jobs selected for the user | Debounce 60 s per user (idempotency key `rescore:{user}:{profile_version}:{prefs_revision}`) |
| Location/salary/arrangement preference change | `match.user_reeligibility`: recompute eligibility + preference fit + rank only (relevance unchanged) | Debounce 30 s |
| Scoring config version change | `match.rescore_all`: users in pages of 200, low priority | Rolling, rate-limited |
| Run discovery (API-SRCH-06) | `match.search_now`: same as user_rescore but only jobs first seen since the user's last evaluation + changed jobs; in SaaS also enqueues coalesced priority collection for followed employers' sources not checked within their minimum interval | Quota per plan; per-source rate limits |

Upsert rule: `INSERT … ON CONFLICT (user_id, job_id) DO UPDATE` only when any score input version changed or values changed; unchanged rows are skipped so `first_matched_at` and `user_state` are preserved. A history row is appended to `job_match_score` only when the score changes by ≥ 1 point or a version changes.

## 5. Hard eligibility rules

| Rule | Pass | Unknown | Fail (ineligible) |
|---|---|---|---|
| Location / remote scope | Job office country enabled by user, or remote scope covers user's residence country | Remote with `remote_scope=unknown`; ambiguous location | Office-only in countries the user did not enable and user not willing to relocate there; remote restricted to countries excluding the user |
| Work authorization | User authorized in job country, or job offers sponsorship and user needs it | Posting silent and user needs sponsorship | Posting says "no sponsorship" / "must be authorized" and user stated needs sponsorship |
| Seniority | Within user range ±1 level | No seniority signal | ≥ 2 levels outside the user's range |
| Employment type | In user's accepted types | Unknown type | Not accepted |
| Excluded employer / location / title | — | — | Matches a user exclusion |
| Lifecycle | `open_*`, `stale`, `restricted` | — | `closed`, `expired`, `removed_from_source` (kept for saved/applied views) |
| Freshness | first seen within user's `freshness_max_days` | No dates | Older than the limit |

Result: any fail → `ineligible`; else any unknown on location/authorization → `unknown` (if location) or `likely_eligible` (if only authorization is unknown); else `eligible`. Missing data never produces `ineligible` (v1 rule kept, PRD-MATCH-004).

## 6. Explanation generation

Templates keyed by component and outcome, filled only with facts from `job_skill`, `candidate_skill`, `job_location`, `job_compensation`, `candidate_profile`. Examples:

- `core_skills.matched`: "{n} of {m} required skills match: {list}".
- `core_skills.missing_required`: "{skill} is required; not on your profile".
- `core_skills.uncertain`: "{skill} is on your resume but not confirmed".
- `eligibility.authorization.unknown`: "You need sponsorship in {country}; the posting does not mention visa sponsorship".
- `salary.not_disclosed`: "Salary not disclosed by the employer".

A unit test asserts that every explanation string's placeholders resolve from stored facts (no free text) and that the phrase "chance of being hired" or similar probabilistic wording never appears (PRD-MATCH-008).

## 7. Cost model (launch-year workload assumptions)

| Assumption | Value |
|---|---|
| Active users | 10,000 (year-one target, hypothesis) |
| Approved families per user | 2.5 average |
| Open canonical jobs | 300,000 (≈ 5,000 sources × 60 open jobs) |
| New or changed jobs / day | 20,000 |
| Users selected per new job (after pre-filter) | ≈ 300 average (roles × countries) |
| Pair evaluations / day | ≈ 6M from new jobs + rescoring (≈ 2,000 profile/pref changes × 3,000 jobs = 6M) → ≈ 12M |
| Cost per evaluation (pure Python, precomputed skill sets) | ≈ 0.1–0.3 ms (to be benchmarked) |
| CPU per day | ≈ 20–60 CPU-minutes |

Conclusion: deterministic matching fits in one worker process with headroom; no LLM calls in matching; the bottleneck is DB write volume (≈ 12M upserts/day → mitigated by the "skip unchanged" rule, expected to cut writes by > 70 %).

## 8. Explainability and fairness guardrails

- No protected attributes (age, gender, nationality, photo, marital status) are extracted, stored or used (RESUME_INTELLIGENCE §4).
- Graduation year is not used as an age proxy; experience is computed from work entries.
- Explanations always show missing and uncertain items, not only positives.

## 9. Calibration and evaluation

- **Golden set:** 300 (synthetic profile, real public posting) pairs labelled by two reviewers as strong / good / partial / weak; disagreements resolved. Target: Spearman ρ ≥ 0.6 between relevance and labels; ≥ 80 % of pairs labelled strong get band strong or good; ≤ 5 % of pairs labelled weak get band strong.
- **Online signals:** save rate, dismiss rate by reason, apply rate per band (only aggregate, no individual review). A weekly report compares bands; weight changes ship as a new `scoring_config` version with a before/after golden-set report.
- **Regression:** `TC-MATCH-*` include fixed fixtures whose scores must not change across refactors unless the scoring version changes.
