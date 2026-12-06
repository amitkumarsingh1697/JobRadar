# Source Governance and Compliance

> Also serves as the brief's `08-security/SOURCE_COMPLIANCE.md` (merged to keep one policy). Vocabulary: CANONICAL_DEFINITIONS §4. Decision: ADR-V2-012. Requirements: PRD-SOURCE-*, PRD-COMP-*.
>
> **This is an engineering policy, not legal advice.** Before public beta, counsel must review the policy, each provider review, and the terms of service/privacy policy (Gate 6).

## 1. Principles

1. Prefer, in order: official APIs documented for public job-board use → official employer feeds → licensed feeds → explicit employer permission. Anything else is `manual_only`.
2. **robots.txt is a technical courtesy, not permission.** We obey it for every HTML fetch; obeying it does not establish a right to collect or republish.
3. Never bypass authentication, CAPTCHAs, rate limits, IP blocks, or anti-bot measures; never rotate IPs or spoof browsers to avoid detection.
4. Publicly accessible ≠ freely reusable. Terms, copyright/database rights, contracts and privacy law apply independently.
5. Republish the minimum: title, employer, location, compensation facts, dates, a short extract (≤ 300 characters) and the official link. Full descriptions are shown only when the provider's terms allow display; otherwise the UI links out.
6. Attribution as each provider requires (`source_provider.attribution_text`, existing field).

**Owner decision (DEC-11, 6 Dec 2026).** Publicly accessible job listings are not assumed free to collect, store or redistribute. Sources follow documented APIs, applicable terms, contractual restrictions and rate limits. Any source whose terms are unclear, or restrict commercial aggregation or redistribution, is set to `needs_legal_review` and is not collected for SaaS users until counsel has reviewed it and the owner has approved it. Restrictions are never bypassed. Legal consultation starts in V2-3, before source collection expands.

## 2. Assessment checklist (per provider, and per employer source where relevant)

| # | Question | Evidence recorded |
|---|---|---|
| 1 | Is the endpoint documented by the provider for public/third-party job listing use? | Documentation URL, snapshot hash, date |
| 2 | Do the provider's terms (developer/API terms, website terms) permit automated access and **display by a third party**? Any commercial-use restriction? | Terms URL + snapshot hash + relevant clause quotes |
| 3 | Does the employer's own careers site/terms restrict reuse of its postings? | URL + quote (employer scope) |
| 4 | Rate limits / usage caps stated? | Values → `rate_policy` |
| 5 | Attribution or link-back requirements? | Text → `attribution_text` |
| 6 | Data retention or caching limits? | Values → retention config |
| 7 | robots.txt for any HTML paths we fetch | Summary + date |
| 8 | Personal data in payloads (recruiter names, emails)? | Fields to drop at parse |
| 9 | Jurisdiction-specific concerns (EU database right, US CFAA/contract, India IT Act) flagged for counsel? | Note |
| 10 | Decision and expiry | `source_permission_review.decision`, `expires_at` (12 months) |

## 3. Approval workflow

```mermaid
stateDiagram-v2
    [*] --> proposed
    proposed --> under_review: admin starts review
    under_review --> approved: provider permission collectable AND employer check passed
    under_review --> rejected: prohibited / not a job source / wrong employer
    under_review --> proposed: needs more information
    approved --> active: first succeeded run
    active --> degraded: failures
    degraded --> active: recovered
    active --> paused: admin / 10 failures / blocked / permission expired
    degraded --> paused
    paused --> under_review: re-review
    active --> retired: ATS change / employer gone
    rejected --> under_review: new evidence
```

- **Provider-level** review (once per provider) is required for any source of that provider to be collectable.
- **Employer-level** check (lightweight, can be batch-assisted): employer careers page does not prohibit reuse; the board belongs to the employer (domain or careers-page link evidence).
- Self-hosted mode: personal use on the owner's machine relies on the provider-level review only (current behaviour); this difference is documented and visible in `jobradar doctor`.
- Permission reviews expire after 12 months; 30 days before expiry a `permission_expiring` health event is raised; on expiry the source is paused.
- Emergency stop: `source_provider.enabled=false` stops all collection for a provider within one scheduler tick (≤ 1 minute); an employer can request removal (support process, OPERATIONS) and is honoured within 2 working days.

## 4. User-submitted links

- A user may paste a job URL (existing intake). The fetch happens once, on the user's action, only for http(s) public hosts allowed by SafeFetcher and robots.txt, and only extracts structured data (JSON-LD JobPosting or the page title). The job is `open_unverified`, visible only to that user until the employer's source confirms it or an admin verifies it.
- No crawling from user links (single page only).

## 5. Data retention for source data

Raw payloads 30 days (existing), job descriptions cleared 1 year after closure (DATA_RETENTION R-JOB), source records 1 year after closure. Providers with stricter caching terms get a per-provider override.

## 6. Current status of providers (from v1 records; not legal clearance)

The v1 [`SOURCE_FEASIBILITY.md`](../../SOURCE_FEASIBILITY.md) recorded a feasibility review for the implemented adapters for **personal, self-hosted use**. Migration 0015 carries these forward as provider reviews with a 90-day re-review requirement. None of them has been reviewed for **public SaaS redistribution**; that review is a Gate 4 exit criterion.
