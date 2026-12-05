# Geographic Intelligence and Remote Eligibility

> Vocabulary: CANONICAL_DEFINITIONS §7. Data: `country`, `geo_region*`, `job_location`, `job_remote_eligibility`, `user_location_preference`. Requirements: PRD-GEO-*.
> Today: eligibility is computed from **India's** perspective (`india_eligibility`: confirmed / likely / unknown / excluded) with Noida/Gurugram/NCR location tiers. v2 generalizes to any user country while keeping the evidence ladder.

## 1. Default market priorities (configurable seed, not restrictions)

| Priority | Countries |
|---|---|
| 1 (core) | IN, US, DE, GB, NL, CH, IE, CA, AU, SG |
| 2 (additional) | SE, DK, NO, FI, FR, JP, KR, NZ, AE, LU |
| 3 (other) | Any supported country the user adds |

New users get their residence country at priority 1 (enabled), plus the priority-1 list **disabled but pre-listed** so onboarding shows them as one-tap options. Bangladesh and Pakistan are not defaults; any supported country can be added by the user. These defaults are product choices about likely user demand, not judgements about any country or its employers.

## 2. Location evidence ladder (per job, per user country)

| Level | Meaning | Example evidence |
|---|---|---|
| `explicit_country` | Office or remote-eligible country equals the user's | "Remote – India", "Bengaluru, India" |
| `explicit_region` | A region that contains the user's country | "Remote – APAC", "EMEA" |
| `timezone_band` | A time-zone requirement that covers the user's offset | "UTC+3 to UTC+8 overlap" |
| `worldwide_explicit` | Explicit worldwide wording or structured worldwide flag | "Work from anywhere", Himalayas `locationRestrictions=[]` with worldwide label |
| `unknown` | Remote with no scope; location missing | "Remote" |
| `excluded` | Explicit restriction excluding the user's country | "Remote (US only)", "Must reside in the EU" for a non-EU user |

This is the existing India ladder (`domain/eligibility.py`, `domain/companies.py::india_ladder`) parameterized by the user's country instead of hard-coded India.

## 3. Remote scope extraction

Inputs: ATS structured fields (Ashby `isRemote` + location; Lever `workplaceType`; Greenhouse location strings), location strings, description sentences containing remote keywords.

Patterns (case-insensitive, after folding):
- `remote\s*[-–(,]\s*(?P<place>…)` → place resolved to country or region.
- "(only|must be) (based|located|reside) in X" → restriction to X.
- "authorized to work in X" → authorization requirement (§4), not remote scope.
- "(within|overlap with) (UTC|GMT)\s*([+-]\d+)" ranges → `timezone_band`.
- "anywhere", "worldwide", "global" near "remote" → `worldwide` (only if no restriction pattern also matches; restriction wins).

Conflict rule: the most restrictive evidence wins; all evidence strings are stored in `job_remote_eligibility.evidence` and shown in the explanation.

## 4. Work authorization, sponsorship, relocation

- Job side (`job.visa_sponsorship`, `job.relocation`): `offered` when the posting says so ("visa sponsorship available", "relocation package"), `not_offered` for explicit negatives ("unable to sponsor", "no visa sponsorship", "must have the right to work"), else `unknown`.
- User side (per country in `user_location_preference`): `work_authorized` and `needs_sponsorship` are **voluntary**, default `unknown`, explained in onboarding as used only for filtering, never shared, deletable at any time (PRIVACY_AND_CONSENT §4).
- Eligibility combination: see JOB_MATCHING_ENGINE §5.

## 5. Per-user geo eligibility result

```python
def geo_eligibility(job, user) -> tuple[str, list[str]]:
    reasons = []
    countries = user.enabled_countries()                  # with relocation flags
    if job.work_arrangement in ("onsite", "hybrid"):
        offices = {l.country_code for l in job.locations if l.kind == "office" and l.country_code}
        if not offices: return "unknown", ["office location not identified"]
        if offices & countries.keys(): return "eligible", [f"office in {c}" for c in offices & countries.keys()]
        return "ineligible", [f"office only in {', '.join(sorted(offices))}"]
    if job.work_arrangement == "remote":
        level = ladder(job.remote_eligibility, user.country_code, user.timezone)
        return {"explicit_country": "eligible", "explicit_region": "likely_eligible",
                "timezone_band": "likely_eligible", "worldwide_explicit": "eligible",
                "unknown": "unknown", "excluded": "ineligible"}[level], reasons_for(level)
    return "unknown", ["work arrangement not stated"]
```

A hybrid/onsite job in a country the user enabled **with relocation** is eligible; the authorization rule (JOB_MATCHING_ENGINE §5) can still make it `likely_eligible`/`ineligible`.

## 6. User geographic preferences (PRD-GEO-006)

Users can: enable/disable countries; set priority 1–3; choose remote-only / remote-preferred / any / onsite-preferred; exclude locations (country or city); set relocation per country; set sponsorship need per country; restrict time-zone window for remote jobs. All changes trigger `match.user_reeligibility` (not a full rescore) and never require editing the resume.

## 7. Display rules

- A remote job shows its scope: "Remote · India only", "Remote · APAC", "Remote · Worldwide", or "Remote · Scope not stated".
- "Scope not stated" is never labelled worldwide (Rule G-1) and appears under the user's filter only when they include `unknown` eligibility (default: included, labelled).
- Grouping "by country" puts a remote job under every enabled country its scope covers, plus a "Remote – worldwide" group; within one view each job is listed once per group and counts reflect unique jobs.

## 8. Reference data

- Countries: ISO 3166-1 alpha-2, names, currency, region membership (seeded in migration 0017).
- Gazetteer: GeoNames `cities15000`-derived extract (CC BY 4.0, attribution in THIRD_PARTY_INTEGRATIONS) loaded into a lookup table; refreshed quarterly.
- Regions: EU (27 members), EEA, EMEA, APAC, LATAM, NA, DACH, NORDICS, GCC; membership tables are reviewed seed data.
