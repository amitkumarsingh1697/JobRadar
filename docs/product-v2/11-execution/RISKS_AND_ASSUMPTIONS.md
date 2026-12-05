# Risks, Assumptions and Open Questions

Status: **Draft for owner review.** The v1 register ([docs/RISK_REGISTER.md](../../RISK_REGISTER.md)) stays valid for self-hosted operation; this document covers the v2 / SaaS evolution. Risk ids use `RK-` to avoid clashing with release ids (R0–R4) and retention classes (`R-*`).

## 1. Risk register

Likelihood (L) and impact (I): H/M/L.

| Id | Risk | L | I | Mitigation | Owner | Trigger to act |
|---|---|---|---|---|---|---|
| RK-01 | Provider terms prohibit redistributing job data to many users (a public board API allowed for personal use may not allow a commercial aggregator) | M | H | Permission review per provider before R2 (G4-7); `restricted` sources stay self-hosted only; link-out with facts only (PRD-COMP-002) | Amit + counsel | Any review outcome `restricted`/`rejected` for a major provider |
| RK-02 | Coverage gap: large employers use custom portals without public APIs | H | M | Show coverage honestly; employer suggestions; prioritize providers with documented APIs; never bypass controls | Product | Alpha users report missing employers > 30 % of the time |
| RK-03 | Cross-tenant data leak | L | H | `UserScope` + RLS + generated isolation suite + pen test | Engineering | Any isolation test failure = stop-ship |
| RK-04 | Resume extraction quality too low for diverse formats | M | H | Golden set early (V2-3), editable profile, flagged fields, optional AI assist | Engineering | Gate 2 metrics missed |
| RK-05 | AI cost per user higher than planned | M | M | One extraction per upload, cache, plan limits, deterministic fallback | Amit | Cost per WAU above the budget the owner sets |
| RK-06 | Self-hosted upgrade breaks Amit's daily use | M | H | Backups before upgrade, `db verify-v2`, reversible migrations, 48 h watch (G1-3) | Engineering | Any doctor failure after upgrade |
| RK-07 | Single-maintainer capacity; timeline slips | H | M | Phases ship independently; SaaS can pause without harming self-hosted value (DEPENDENCY_MAP §3) | Amit | A phase overruns its estimate by 50 % |
| RK-08 | Telegram bot limits or policy changes | L | M | Global and per-chat limiters; email channel as fallback; web always available | Engineering | Sustained 429s |
| RK-09 | Matching appears as "AI judgement" and users over-trust it | M | M | Wording rules (AT-35), explanations, bands not percentages | Product | User feedback misreading bands |
| RK-10 | Legal/privacy non-compliance in a target country | M | H | Counsel review before Gate 6; alpha limited to invited users | Amit | Counsel findings |
| RK-11 | Public repository exposes personal data or business-sensitive plans | M | M | Secret/PII scanning in CI; private profile data never committed; decide repo visibility before SaaS (Q9) | Amit | Before staging SaaS |
| RK-12 | Abuse: fake accounts, scraping through our API, report spam | M | M | Verification, rate limits, quotas, review queues | Engineering | Abuse signals in admin metrics |
| RK-13 | PostgreSQL as queue and search hits limits | L | M | Measured revisit triggers (SCALABILITY_AND_RELIABILITY §5) | Engineering | Triggers met |
| RK-14 | Email deliverability (verification/digests in spam) | M | M | Domain authentication, low complaint rates, Telegram-first | Engineering | Bounce/complaint alerts |
| RK-15 | Gmail restricted-scope verification blocks SaaS Gmail sync | H | L | Gmail stays self-hosted only (ADR-V2-018) | — | Only if SaaS Gmail is requested |

## 2. Assumptions (each with "if wrong")

| Id | Assumption | If wrong |
|---|---|---|
| AS-01 | Workload model in SCALABILITY_AND_RELIABILITY §2 (10k users, 300k open jobs, 20k changes/day) is the right sizing horizon for v2 | Bigger: revisit triggers fire earlier (read replica, search engine). Smaller: launch sizes can shrink |
| AS-02 | Users accept a web-first onboarding (resume review is easier on a large screen) | Add a Telegram-guided onboarding path; profile review via mobile web |
| AS-03 | Telegram is a primary daily channel for the initial audience | Email digests become the default; Telegram optional |
| AS-04 | English-language postings dominate at launch | Add language detection and per-language taxonomy aliases before expanding |
| AS-05 | ATS public job-board APIs remain available and permitted | Coverage drops; RK-01/RK-02 mitigations become primary |
| AS-06 | ECB reference rates (plus documented pegs) are sufficient for display FX | Add a second rate source for currencies ECB lacks |
| AS-07 | Beta users accept that some employers are "manual only" (not monitored) | Prioritize more providers; employer request flow becomes a headline feature |
| AS-08 | Deterministic matching with a curated taxonomy reaches the Gate 2 targets | Add embeddings-based similarity as a relevance feature (still explainable), not as the decider |
| AS-09 | Amit keeps using self-hosted mode for himself even after SaaS exists | Then he could use SaaS for himself; self-hosted remains for open-source users |
| AS-10 | One region is enough for beta latency and compliance | Add a second region or residency option if counsel or customers require it |
| AS-11 | In-house identity is acceptable for consumer users (no enterprise SSO) | Switch to a hosted IdP (ADR-V2-009 "what would change it") |
| AS-12 | Plan limits in PRD §25 are reasonable starting points | Adjust with usage data before payments launch |

## 3. Open questions for the owner

Each has a recommendation; work proceeds on the recommendation until Amit decides otherwise. Questions that block a phase are marked.

| Id | Question | Recommendation | What changes if different | Blocks |
|---|---|---|---|---|
| Q1 | Which AI provider (if any) should SaaS use for resume extraction? | A commercial API under no-training, limited-retention terms, behind user consent; deterministic fallback always available (ADR-V2-011). Self-hosted stays on local Ollama at $0 | Self-hosting a model on a rented GPU costs more per month at beta volume; "no AI in SaaS" lowers extraction quality for unusual layouts | V2-3 (SaaS only) |
| Q2 | Build identity in-house or use a hosted identity provider? | In-house (ADR-V2-009): reuses tested session code, no recurring cost | Hosted IdP adds a monthly cost and vendor lock-in but gives SSO/compliance features sooner | V2-1 (SaaS endpoints) |
| Q3 | Which hosting provider and region for SaaS? | One managed-container + managed-PostgreSQL provider in a region close to the first users (India or EU), chosen at V2-4 with current prices (ADR-V2-017) | Region affects latency, legal transfer analysis and cost | V2-4 (staging) |
| Q4 | Who is the first audience: India-based engineers (founder network) or global from day one? | India-based engineers targeting India + global remote, because the matching (INR/USD, remote scope "India OK") is strongest there | Global-first needs more countries' salary/geo data and providers earlier | V2-4 (alpha invites) |
| Q5 | Product name, domain and official bot username for SaaS? | Keep "JobRadar" as the working name; check trademark and domain availability before buying | Rebranding later costs landing/email/bot changes | V2-4 |
| Q6 | Monthly budget ceiling for staging and beta infrastructure? | Set a ceiling before V2-4; launch sizing in DEPLOYMENT_ARCHITECTURE §4 is the starting point | A low ceiling means a smaller beta or fewer sources | V2-4 |
| Q7 | Pricing: when to charge, and are the PRD §25 limits right? | Free during alpha/beta; collect usage for 8 weeks; decide prices before R4 | Earlier charging needs payments in V2-6 | R4 |
| Q8 | Visual direction: keep the "3D-motion, multilayer" style from Dec 2026, or the calmer style in INFORMATION_ARCHITECTURE §6? | Layered technical look with motion limited to state changes (clarity first; respects reduced motion) | More motion increases build time and can hurt clarity on low-end phones | V2-4 |
| Q9 | Should the repository stay public once SaaS code (admin, billing, anti-abuse) lands? | Decide before V2-4: either keep it public under an explicit open-source licence (self-hosted community) or make it private and publish a self-hosted edition separately | A public repo exposes anti-abuse logic and business plans; a private repo ends free community use unless an edition is published | V2-4 |
| Q10 | What exactly is confusing in today's UI? | Review the hypotheses in INFORMATION_ARCHITECTURE §2 together (15 minutes) before V2-4 UI work starts | Different pain points re-order V2-4 tasks | V2-4 |
| Q11 | Engage counsel for terms, privacy and source permissions — when and who? | Start during V2-3 so reviews finish before R2 | Late review delays R2/R3 | R2 |
| Q12 | Should SaaS ever offer Gmail sync, apply assist or tailored materials? | Not in v2; revisit after public beta based on demand (Gmail needs Google's restricted-scope verification) | Large extra compliance and support scope | — |

## 4. Decisions already made (for reference)

- Self-hosted single-user mode stays supported, free and unchanged in daily use (owner note, 5 Dec 2026).
- No automatic application submission (spec rule 8; owner always presses Submit in self-hosted apply assist).
- Owner creates bots himself; JobRadar never creates bots (1 Dec 2026). SaaS needs one official bot, also created by the owner.
- Zero-cost local stack for the owner's own use (1 Dec 2026).
