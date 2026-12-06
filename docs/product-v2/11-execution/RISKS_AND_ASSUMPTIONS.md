# Risks, Assumptions and Owner Questions

Status: **Draft for owner review.** The v1 register ([docs/RISK_REGISTER.md](../../RISK_REGISTER.md)) stays valid for self-hosted operation; this document covers the v2 / SaaS evolution. Risk ids use `RK-` to avoid clashing with release ids (R0–R4) and retention classes (`R-*`).

## 1. Risk register

Likelihood (L) and impact (I): H/M/L.

| Id | Risk | L | I | Mitigation | Owner | Trigger to act |
|---|---|---|---|---|---|---|
| RK-01 | Provider terms prohibit redistributing job data to many users (a public board API allowed for personal use may not allow a commercial aggregator) | M | H | Permission review per provider before R2 (G4-7); `restricted` sources stay self-hosted only; link-out with facts only (PRD-COMP-002) | Amit + counsel | Any review outcome `restricted`/`rejected` for a major provider |
| RK-02 | Coverage gap: large employers use custom portals without public APIs | H | M | Show coverage honestly; employer suggestions; prioritize providers with documented APIs; never bypass controls | Product | Alpha users report missing employers > 30 % of the time |
| RK-03 | Cross-tenant data leak | L | H | `UserScope` + RLS + generated isolation suite + pen test | Engineering | Any isolation test failure = stop-ship |
| RK-04 | Resume extraction quality too low for diverse formats | M | H | Golden set early (V2-3), editable profile, flagged fields, optional AI assist | Engineering | Gate 2 metrics missed |
| RK-05 | AI cost per user higher than planned | M | M | Provider chosen only after a documented cost comparison (DEC-01); one extraction per upload, cache, per-user caps, deterministic fallback; AI tracked as its own cost category (OBSERVABILITY §8) | Amit | AI spend projected to push the month above ₹5,000 |
| RK-06 | Self-hosted upgrade breaks Amit's daily use | M | H | Backups before upgrade, `db verify-v2`, reversible migrations, 48 h watch (G1-3) | Engineering | Any doctor failure after upgrade |
| RK-07 | Single-maintainer capacity; timeline slips | H | M | Phases ship independently; SaaS can pause without harming self-hosted value (DEPENDENCY_MAP §3) | Amit | A phase overruns its estimate by 50 % |
| RK-08 | Telegram bot limits or policy changes | L | M | Global and per-chat limiters; email channel as fallback; web always available | Engineering | Sustained 429s |
| RK-09 | Matching appears as "AI judgement" and users over-trust it | M | M | Wording rules (AT-35), explanations, bands not percentages | Product | User feedback misreading bands |
| RK-10 | Legal/privacy non-compliance in a target country | M | H | Counsel engaged from V2-3 (DEC-11) with the scope in PRIVACY_AND_CONSENT §6; alpha limited to invited users | Amit | Counsel findings |
| RK-11 | Repository exposes personal data, security design or business-sensitive plans | M | M | Make the repo private before SaaS code lands, after Amit approves (DEC-09, ADR-V2-021); secret/PII scanning in CI either way; private profile data never committed | Amit | Before the first SaaS-only code is merged |
| RK-12 | Abuse: fake accounts, scraping through our API, report spam | M | M | Verification, rate limits, quotas, review queues | Engineering | Abuse signals in admin metrics |
| RK-13 | PostgreSQL as queue and search hits limits | L | M | Measured revisit triggers (SCALABILITY_AND_RELIABILITY §5) | Engineering | Triggers met |
| RK-14 | Email deliverability (verification/digests in spam) | M | M | Domain authentication, low complaint rates, Telegram-first | Engineering | Bounce/complaint alerts |
| RK-15 | Gmail restricted-scope verification blocks SaaS Gmail sync | H | L | Gmail stays self-hosted only (ADR-V2-018) | — | Only if SaaS Gmail is requested |
| RK-16 | Monthly spend passes the ₹5,000 ceiling (DEC-06) | M | M | Stage A lean layout (DEPLOYMENT_ARCHITECTURE §4); free tiers first; cost ledger by category with alerts at 50 %, 80 % and 100 % (OBSERVABILITY §8); no paid item without an estimate and approval | Amit | Month-to-date spend plus estimate reaches 80 % of the ceiling |
| RK-17 | A private repository uses up the free GitHub Actions minutes or loses features the project relies on | M | L | Lean CI (path filters, caching), measure minutes before switching; implications in OWNER_DECISIONS §4 | Engineering | Monthly CI minutes above 80 % of the free allowance |
| RK-18 | No AI provider meets the privacy, retention and cost bar within budget | M | M | Deterministic extraction stays the default and AI assist stays optional (ADR-V2-011); SaaS can launch without AI | Amit | Comparison finds no acceptable provider |
| RK-19 | Legal review takes longer than planned and blocks sources or launch | M | H | Start in V2-3 (DEC-11); sources marked `needs_legal_review` stay off in SaaS while self-hosted continues | Amit + counsel | Review not finished 4 weeks before R2 |
| RK-20 | SaaS work accidentally breaks a personal-edition feature (Gmail, apply assist) | L | H | Capability registry and CI runs for both editions (EDITIONS.md); G1 regression checks | Engineering | Any personal-edition test failure |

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
| AS-10 | One region (India or EU, chosen in V2-4 per DEC-03) is enough for beta latency and compliance | Add a second region or residency option if counsel or customers require it |
| AS-11 | In-house identity, after its security review, is acceptable for consumer users (no enterprise SSO) (DEC-02) | Add an external IdP behind the `IdentityProvider` port (ADR-V2-009) |
| AS-12 | The free beta plan's fair-use limits in PRD §25 are reasonable starting points (DEC-07) | Adjust with usage data; paid plans stay Deferred |
| AS-13 | Stage A (DEPLOYMENT_ARCHITECTURE §4) serves alpha and early beta within ₹5,000/month | Ask Amit to approve Stage B or a smaller beta |

## 3. Owner questions (resolved 6 Dec 2026)

Amit answered Q1–Q12 on 6 Dec 2026. The full decisions, their parts and their classes (Confirmed, Deferred, Approval Required) are in [OWNER_DECISIONS.md](OWNER_DECISIONS.md). This table keeps the original question ids so older references still resolve.

| Id | Question | Decision | Class | Still needs |
|---|---|---|---|---|
| Q1 | Which AI provider should SaaS use for resume extraction? | DEC-01: a paid provider with no-training and retention guarantees, behind an abstraction, with explicit consent and data minimization; Ollama stays for self-hosted | Confirmed (approach); Approval Required (provider) | Documented comparison plus Amit's approval before any integration (V2-3) |
| Q2 | Build identity in-house or use a hosted identity provider? | DEC-02: extend the in-house auth after a security review; keep an `IdentityProvider` port for a later external IdP | Confirmed | Security review before V2-1 auth work (EB-010) |
| Q3 | Which hosting provider and region? | DEC-03: decide in V2-4 from an India vs EU comparison | Deferred; Approval Required (paid infrastructure) | Comparison in DEPLOYMENT_ARCHITECTURE §6 and approval |
| Q4 | Who is the first audience? | DEC-04: Indian tech professionals seeking India, global remote and international roles; nothing hard-coded to India | Confirmed | — |
| Q5 | Product name, domain and bot username? | DEC-05: JobRadar (configurable), one central official bot, single-use deep-link linking | Confirmed (name, model); Approval Required (domain, bot username) | Availability checks, then approval (V2-5) |
| Q6 | Monthly budget ceiling? | DEC-06: at most ₹5,000/month for dev, test and early beta; costs tracked by category | Confirmed; Approval Required (any paid spend, any overrun) | Cost estimate per paid item |
| Q7 | Pricing? | DEC-07: free during alpha and beta; entitlements ready for later; no payment gateway | Confirmed; Deferred (paid plans) | — |
| Q8 | Visual direction? | DEC-08: premium, dark-first, restrained motion, subtle depth, clarity first; no heavy 3D | Confirmed | — |
| Q9 | Repository visibility? | DEC-09: make it private before SaaS code lands; secrets management regardless | Approval Required (visibility change) | Implications in OWNER_DECISIONS §4, then approval |
| Q10 | What is confusing in today's UI? | DEC-10: inspect first, then a 15-minute walkthrough; does not block other work | Confirmed | Walkthrough using [UI_REVIEW_PREP.md](../01-product/UI_REVIEW_PREP.md) |
| Q11 | When to engage counsel? | DEC-11: start in V2-3; public listings are not automatically free to collect or redistribute | Deferred (to V2-3); Approval Required (engagement cost) | Counsel engagement |
| Q12 | Gmail sync, apply assist, materials in SaaS? | DEC-12: self-hosted only; boundary documented in [EDITIONS.md](../02-architecture/EDITIONS.md) | Confirmed | — |

## 4. Decisions already made (for reference)

- Self-hosted single-user mode stays supported, free and unchanged in daily use (owner note, 5 Dec 2026).
- No automatic application submission (spec rule 8; owner always presses Submit in self-hosted apply assist).
- Owner creates bots himself; JobRadar never creates bots (1 Dec 2026). SaaS needs one official bot, also created by the owner.
- Zero-cost local stack for the owner's own use (1 Dec 2026).
- Amit's 12 product decisions (6 Dec 2026): see [OWNER_DECISIONS.md](OWNER_DECISIONS.md).
