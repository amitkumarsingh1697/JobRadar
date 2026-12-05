# Dependency Map

Status: **Proposed**. Internal technical dependencies between phases and external dependencies with owners and latest-start dates relative to the [IMPLEMENTATION_ROADMAP](IMPLEMENTATION_ROADMAP.md).

## 1. Internal dependencies

```mermaid
flowchart TB
    subgraph V2-1
        A1[0011 identity] --> A2[0012 user_id expand] --> A3[0013 enforce + RLS] --> A4[0014 renames]
    end
    subgraph V2-2
        B1[0015 sources + task queue] --> B2[0016 job split] --> B3[0017 enrichment]
    end
    subgraph V2-3
        C1[0018 candidate intelligence]
        C2[Taxonomy seed]
        C3[Matching engine]
    end
    subgraph V2-4
        D1[0019 search]
        D2[Feed + SPA on v2]
    end
    subgraph V2-5
        E1[0020 delivery]
        E2[0021 accounts: export/delete]
        E3[Official bot webhook]
    end
    subgraph V2-6
        F1[Plans enforced]
        F2[0022 contract]
    end
    A4 --> B1
    B3 --> C1
    C2 --> C3
    C1 --> C3
    B2 --> C3
    C3 --> D2
    D1 --> D2
    D2 --> E1
    E1 --> E3
    E2 --> F1
    D2 --> F2
```

Migration numbers match the phase order in [DATABASE_MIGRATIONS](../03-data/DATABASE_MIGRATIONS.md). Rule: revisions are numbered in the order they are merged; if work is re-sequenced, numbers change but the dependency order above must hold.

## 2. External dependencies

| Id | Dependency | Needed by | Owner | Start by | Blocks if late |
|---|---|---|---|---|---|
| X-1 | Owner decisions Q1–Q5, Q9 (RISKS_AND_ASSUMPTIONS §3) | V2-0 end | Amit | Now | V2-3 (AI), V2-4 (staging hosting) |
| X-2 | SaaS hosting account, region, budget approval | V2-4 (staging) | Amit | V2-2 | Alpha |
| X-3 | Domain name and brand for SaaS (landing, email, bot page) | V2-4 | Amit | V2-2 | Alpha invites, email |
| X-4 | Official Telegram bot registered via BotFather (separate from Amit's personal bot) | V2-5 | Amit | V2-4 | Beta bot |
| X-5 | Transactional email provider with domain authentication (SPF, DKIM, DMARC) | V2-5 | Engineering + Amit | V2-4 | Verification emails in SaaS (alpha can use invite links) |
| X-6 | AI provider agreement with no-training / limited retention terms (if Q1 = hosted) | V2-3 (SaaS only) | Amit | V2-2 | AI-assisted extraction in SaaS (deterministic path still works) |
| X-7 | Counsel: terms, privacy policy, DPAs, source redistribution reviews | V2-5 (sources), V2-6 (policies) | Amit | V2-3 | R2 (G4-7), R3 |
| X-8 | Penetration test vendor | V2-6 | Amit | V2-5 | R3 |
| X-9 | Alpha/beta users and feedback channel | V2-4 | Amit | V2-3 | R1 learning |
| X-10 | Provider API stability (Greenhouse, Lever, Ashby, SmartRecruiters, Workable, HN, remote feeds) | All | — (monitored) | — | Coverage |
| X-11 | ECB reference rates availability | V2-2 | — (monitored) | — | FX freshness (fallback: last rate with date) |
| X-12 | Gmail restricted-scope verification (only if Gmail is ever offered in SaaS) | Later | Amit | — | Not on the v2 path |

## 3. Things that do not depend on SaaS decisions

Everything in V2-1 to V2-3 can be built and shipped to Amit's self-hosted instance with no external dependency and no cost. If the SaaS plans pause, the self-hosted product still gains multi-profile-ready data, better matching, the new Jobs experience and the simplified navigation.
