# Employer Registry, Company Discovery and Career Portal Discovery

> Merges the brief's `EMPLOYER_REGISTRY.md`, `COMPANY_DISCOVERY.md` and `CAREER_PORTAL_DISCOVERY.md` into one document because they describe one workflow. Builds on the implemented Phase 2B workflow ([`docs/COMPANY_DISCOVERY.md`](../../COMPANY_DISCOVERY.md), `application/discovery.py`). Requirements: PRD-EMP-*, PRD-SOURCE-001…004. Source permission rules: [SOURCE_GOVERNANCE](SOURCE_GOVERNANCE.md).

## 1. What changes from v1

| v1 (implemented, single owner) | v2 (global registry) |
|---|---|
| Discovery suggests companies to **the owner**, who approves/rejects; `company.status` holds the owner's decision | Discovery proposes **registry candidates**; an admin review (with automation) moves them to `active`; users only follow/exclude (`user_employer_preference`) |
| Relevance scored against the owner's preferences | Registry quality is global (category, size, presence, source health); per-user employer relevance is optional and computed in `employer_relevance` |
| India evidence ladder | Per-country presence (`employer_country_presence`) |
| Signals from aggregator listings and the owner's CSV imports | Same, plus curated seed lists, user suggestions, and public company registries |

## 2. Employer record (summary of DATA_MODEL §7)

Identity: canonical `name`, `normalized_name` (unique), aliases, official `domain` (registrable domain via tldextract, verified), Wikidata QID when matched. Classification: `category`, `sub_industry`, `size_band` with provenance, `hq_country_code`, `operating_countries`. Hiring: `careers_url`, sources (`employer_source` rows with provider, board token, permission and health). Quality: `quality_signals` (e.g. appears in a named ranking, with source and year), `discovery_confidence`. Lifecycle: `registry_status` (`candidate → under_review → active | rejected`; `inactive` when no source has produced jobs for 180 days; `merged`). Provenance: every fact in `employer_fact` with source, URL, quote, confidence and dates (existing).

## 3. Discovery sources

| Source | Use | Notes / constraints |
|---|---|---|
| Hiring signals from approved aggregators (existing) | Company names, apply URLs revealing ATS boards | Already implemented as `discovery_signal`; aggregator terms reviewed per provider |
| Curated seed lists | Initial registry for the categories in the brief (big tech, AI, banks, quant, semiconductor, enterprise SaaS, cloud, telecom, healthtech, e-commerce, consulting, scale-ups) across priority-1/2 markets | Maintained as reviewed YAML in the repo (`registry/seeds/*.yaml`): name, domain, category, HQ, source of inclusion. Built from public information, not by copying a copyrighted ranking wholesale |
| Public rankings and directories | Quality signals and candidates (e.g. stock index constituents, published "best employer" lists) | Use only facts (membership, year); store the citation; respect each publisher's terms; never republish the list |
| Public company registries / open data | Identity and domain verification | Wikidata (CC0, already integrated); national registries where an official API exists (e.g. UK Companies House API) — each needs its own terms review |
| Startup / scale-up directories | Candidates | Many have restrictive terms; use only those with an API or licence permitting this use; otherwise manual curation |
| Official company websites | Careers page, ATS embed detection, identity | Fetched via SafeFetcher, robots.txt obeyed, 1 homepage + 1 careers page per check (existing limit) |
| ATS public directories | Board token confirmation | Only documented public endpoints (e.g. a board listing endpoint returning 200 for a token) |
| User suggestions | Long tail | `employer_suggestion` → review |

## 4. Controlled workflow

```mermaid
flowchart TD
    S1[Signal / seed / suggestion] --> C[Create or update employer candidate<br/>registry_status=candidate]
    C --> I[Identity validation<br/>name normalization, alias + domain match, merge check]
    I -->|conflict| M[employer_merge_candidate → admin]
    I --> D[Official domain discovery<br/>apply-URL host, website title/JSON-LD, Wikidata official website]
    D --> P[Career portal discovery<br/>careers link on homepage, common paths, ATS embeds]
    P --> A[ATS identification<br/>URL patterns + embed scripts + board probe]
    A --> V[Data acquisition method<br/>documented API? official feed? none]
    V --> R[Permission assessment<br/>provider review + employer terms check]
    R -->|collectable| ACT[employer_source approved → first collection → active]
    R -->|not collectable| MAN[manual_only: user links / manual verification]
    ACT --> MON[Monitor health<br/>source_run, health events]
    MON -->|board 404 / zero jobs 3× / ATS change suspected| RD[Rediscovery<br/>re-run P → A]
    RD --> R
```

Step details:

1. **Candidate.** Normalize name (`domain/companies.py::name_key`, legal suffixes stripped). Existing alias/domain match → update; else create `candidate`.
2. **Identity.** Accept as same employer when any deterministic key matches: verified domain, Wikidata QID, ATS board already linked. Fuzzy name ≥ 92 without a shared key → merge candidate for review, never auto-merge (existing rule).
3. **Official domain.** Evidence ranking: apply URL on the employer's own domain > website title/`Organization` JSON-LD name matching (existing `website_matches_company`) > Wikidata P856 matching an already-known domain. Store confidence.
4. **Career portal.** From the homepage: links whose text/URL contains careers/jobs/join-us (multi-language list: karriere, carrières, empleo, vacatures, 採用); from `/careers`, `/jobs` paths only if robots.txt allows. Record `careers_url`.
5. **ATS identification.** URL host patterns (`boards.greenhouse.io`, `job-boards.greenhouse.io`, `jobs.lever.co`, `jobs.ashbyhq.com`, `apply.workable.com`, `*.myworkdayjobs.com`, `jobs.smartrecruiters.com`, `*.recruitee.com`, `*.teamtailor.com`, `*.personio.de`), embed scripts (existing `_embed_board`), then a single probe of the provider's documented public endpoint for the token (existing probe stage). Unsupported providers are recorded (`ats_status=detected_unsupported`) — they feed the adapter roadmap.
6. **Acquisition method.** Choose the best permitted mechanism: documented public API > official feed > licensed feed > none.
7. **Permission.** SOURCE_GOVERNANCE §3. No collection before it passes.
8. **Activation.** `employer_source.status=approved`, scheduled with the provider's default interval; first successful complete run → `active`; employer `registry_status=active` once at least one source is active or an admin approves a manual-only employer.
9. **Monitoring.** Health events; SLO in OBSERVABILITY §3.
10. **Rediscovery.** Triggers: board returns 404 twice; three consecutive successful runs with 0 jobs where the employer had ≥ 5 before (J-2); careers page now embeds a different ATS; admin request; quarterly sweep of employers with no active source. A detected ATS change creates the new source (`proposed`) and moves the old to `retired` only after the new one is `active`; jobs from the old source are **not** closed by the switch — they follow normal absence rules and dedupe by requisition id/URL links the records.

## 5. Fallbacks when automated access is not permitted

| Situation | Fallback |
|---|---|
| Custom portal with restrictive terms or anti-bot protection | `manual_only`: users can paste a job URL (existing intake by URL, permitted per-user fetch of a single page on explicit user action and only if robots.txt allows), shown as `open_unverified`; admins can contact the employer for a feed |
| Workday tenants | Not collected at launch: Workday offers no documented public job-listing API for this use (status to re-verify at adapter design time). Employers can provide a feed; otherwise manual_only |
| Login-gated portals | Never automated |
| Licensed aggregator available | Evaluate licence cost vs coverage (THIRD_PARTY_INTEGRATIONS §3) |

## 6. Registry quality metrics

Active employers by category and market; % with verified domain (target ≥ 95 %); % with an active source (reported); median source freshness; duplicates found per 1,000 employers (target < 2 after review); suggestion review time (target ≤ 5 working days, beta).

## 7. Launch seed size (assumption)

Start with ≈ 1,500 employers in priority-1 markets across the brief's categories that use a supported ATS (Greenhouse, Lever, Ashby, Workable, SmartRecruiters if approved), growing toward ≈ 5,000 sources in year one. Large employers on unsupported/custom portals (several in the brief's example list) are expected to be `manual_only` at launch; the product must say so on their employer page ("Jobs from this employer are added when users share them") rather than implying coverage.
