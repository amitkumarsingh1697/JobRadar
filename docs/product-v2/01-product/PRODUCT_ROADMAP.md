# Product Roadmap

Status: **Draft**. Outcome view of the plan for owners and users; the engineering plan with tasks, migrations and exit criteria is [IMPLEMENTATION_ROADMAP](../11-execution/IMPLEMENTATION_ROADMAP.md). Durations are estimates for one full-time engineer with AI assistance and will be revised after V2-1 *(hypothesis)*.

```mermaid
gantt
    title JobRadar v2 (estimates)
    dateFormat  YYYY-MM-DD
    axisFormat  %b
    section Foundation
    V2-0 Decisions and baseline          :v0, 2026-12-08, 1w
    V2-1 Identity and isolation (R0)     :v1, after v0, 4w
    section Engine
    V2-2 Discovery engine                :v2, after v1, 4w
    V2-3 Candidate intelligence          :v3, after v2, 5w
    V2-4 Discovery experience (R1 alpha) :v4, after v3, 4w
    section Launch
    V2-5 Automation and bot (R2 beta)    :v5, after v4, 4w
    V2-6 Public beta readiness (R3)      :v6, after v5, 5w
```

| Phase | User-visible outcome | Release |
|---|---|---|
| V2-0 Decisions and baseline | Nothing changes for Amit; owner decisions recorded 6 Dec 2026 ([OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md)) | — |
| V2-1 Identity and isolation | Amit's instance upgraded; same login, same bot, same jobs | R0 |
| V2-2 Discovery engine | Jobs show lifecycle and freshness honestly; source failures never close jobs; admin sees source health | (self-hosted) |
| V2-3 Candidate intelligence | Upload a resume, review the profile, approve role families; matches explain eligibility and gaps | (self-hosted) |
| V2-4 Discovery experience | New Jobs screen: role sections, country/salary grouping, search; simpler navigation | R1 private alpha (≤ 10 invited users) |
| V2-5 Automation and bot | Official JobRadar bot, digests, instant alerts without repeats, email, admin console, export/delete | R2 private beta (≤ 200) |
| V2-6 Public beta readiness | Landing site, free beta plan with fair-use limits, 2FA, monitoring, DR, legal review | R3 public beta |
| Later | Payments and paid plans (DEC-07, needs approval), estimated salary insights, more sources, SaaS Gmail/apply assist if demand and verification allow | R4 |

Self-hosted users receive every phase; SaaS-only pieces stay off in `self_hosted` mode.

Steps marked Approval Required in [OWNER_DECISIONS](../11-execution/OWNER_DECISIONS.md) (AI provider, hosting and paid infrastructure, domain and bot username, repository visibility, counsel, any spend above ₹5,000/month) wait for Amit's approval; Deferred items never block unrelated work.
