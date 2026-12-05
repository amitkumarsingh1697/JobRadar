# Third-Party Integrations

> Every row is a dependency the SaaS would add or keep. Prices and terms change; verify at decision time. Self-hosted mode keeps `$0` by using only local or free components (marked).

| # | Integration | Purpose | Mode | Data shared | Status | Key risks |
|---|---|---|---|---|---|---|
| 1 | Telegram Bot API | Bot interface and alerts | both | Telegram user/chat id, message content (job cards) | Implemented (polling); webhook planned | Rate limits; users blocking bot; bot token leak |
| 2 | Job source providers (Greenhouse, Lever, Ashby, Workable, aggregators, HN) | Job data | both | None (read-only public endpoints) | Implemented | Terms changes; API changes |
| 3 | Transactional email (e.g. Amazon SES, Postmark, Resend — choose by price, deliverability and data region) | Verification, reset, digests | saas (self-hosted optional SMTP) | Email address, message content | Planned | Deliverability; DPA needed |
| 4 | LLM provider (ADR-V2-011) | Resume extraction assist; optional job requirement extraction | self: local Ollama ($0); saas: hosted API or self-hosted GPU | Redacted resume text (saas) | Ollama implemented; hosted planned | Privacy, cost, availability; DPA + zero retention required |
| 5 | Licensed job data feeds (optional) | Coverage for employers without permitted APIs | saas | None | Evaluation only | Cost; licence restrictions on display |
| 6 | ECB euro reference rates | FX snapshots | both (free) | None | Planned | Publication only on working days; limited currency list |
| 7 | GeoNames gazetteer (CC BY 4.0) | Location normalization | both (free) | None | Planned | Attribution required |
| 8 | Wikidata (CC0) | Employer facts | both (free) | None | Implemented | Data quality; rate limits |
| 9 | Google OAuth / Gmail API (read-only) | Email status sync | self only (ADR-V2-018) | Gmail messages (local only) | Implemented | `gmail.readonly` is a restricted scope: a public app needs Google verification and a recurring third-party security assessment |
| 10 | Google sign-in (OIDC) | Optional login | saas (V2-6) | Email, Google `sub` | Planned | — |
| 11 | Payment provider (Stripe default candidate) | Subscriptions | saas (paid tiers) | Billing identity | Later | PCI scope kept at provider (hosted checkout) |
| 12 | Object storage (S3-compatible) | Resume files, exports | saas | Encrypted files | Planned | Misconfigured ACLs (mitigated: private bucket, no public access block off, SSE + app-level encryption) |
| 13 | Malware scanning (ClamAV, self-run) | Upload scanning | saas (self optional) | Files stay in our infrastructure | Planned | Signature freshness |
| 14 | Error tracking (self-hosted Sentry or GlitchTip) | Exceptions | saas | Stack traces with PII scrubbing | Planned | PII leakage → scrubbing rules |
| 15 | Metrics/logs (Prometheus + Grafana, or a managed equivalent) | Observability | saas | Operational metrics only | Planned | — |
| 16 | Playwright/Chromium | Apply assist on the user's machine | self only | Local | Implemented | Not usable in SaaS |

## 1. Email

Requirements: SPF, DKIM, DMARC (p=quarantine after warm-up), bounce/complaint webhooks → suppress channel, EU or India data region option, DPA signed before beta. Message templates versioned in the repo.

## 2. LLM provider requirements (SaaS)

DPA; no training on our data; zero or ≤ 30-day retention with abuse-monitoring exemption documented; regional processing if offered; per-request token caps; outage fallback to deterministic extraction (product still works without the LLM).

## 3. Licensed data (decision later)

Only if coverage analysis after 60 days of beta shows important employers missing and no permitted direct source exists. Display rights must allow showing titles and links to end users.
