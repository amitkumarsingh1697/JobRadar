# AI provider comparison for SaaS resume reading (EB-032)

**Status:** report for Amit's decision (DEC-01.8, DEC-01.9). Prepared 12 Dec 2026 from the providers' own pricing and data pages (sources at the end). Prices change: recheck on the day of sign-up.

**What the AI would do.** Only one job in SaaS: read a resume the user uploaded, *after* they consent, and suggest skills and job entries the deterministic reader missed. Identifiers are removed first (name, email, phone, address, links). Nothing is sent without consent; without a provider, or when the monthly cap is reached, the deterministic reader alone is used (PRD-PRIV-006). The personal edition keeps local Ollama at $0 (DEC-01.7).

## 1. Volume and cost assumptions

| Item | Assumption |
|---|---|
| Tokens per resume read | ≈ 6,000 in (redacted resume and instructions) and ≈ 1,500 out (structured JSON) |
| Reads per user per month | 3 (upload, a re-read, a second resume) |
| Users | Alpha 10, beta 200 (DEC-04, roadmap R1/R2) |
| Reads per month | Alpha 30, beta 600 |
| Exchange rate | ₹90 per US$ (rounded up for safety) |

## 2. Candidates

| | A. Anthropic API: Claude Haiku 5.5 | B. Amazon Bedrock India: Claude Haiku 4.5 | C. OpenAI API: gpt-6-luna | D. Google Vertex AI: Gemini 3.1 Flash-Lite |
|---|---|---|---|---|
| Price per 1M tokens (in / out) | $0.10 / $0.50 | $1.00 / $5.00 + 10% regional premium | $0.10 / $0.50 (+10% with data residency) | $0.25 / $1.50 (global endpoint) |
| Cost per resume read | ≈ $0.0014 (₹0.12) | ≈ $0.015 (₹1.34) | ≈ $0.0014 (₹0.12) | ≈ $0.0038 (₹0.34) |
| Monthly, beta (600 reads) | ≈ ₹73 | ≈ ₹800 | ≈ ₹73 | ≈ ₹200 |
| Training on our data | No (commercial terms) | No; Bedrock does not share content with the model provider | No by default (since Mar 2023) | No, without prior permission |
| Default retention | Deleted within 30 days; longer only if flagged for policy violations | Configurable per account: `data_retention_mode: none` writes nothing to durable storage (self-serve) | Abuse-monitoring logs up to 30 days | Implicit cache ≤ 24 h (can be turned off); abuse logging for Google models |
| Zero retention | By agreement with Anthropic sales, subject to approval | Self-serve (`none`), if the model allows it; check `allowed_modes` at sign-up | By approval from OpenAI sales | Turn off caching; keep request logging off; no Search grounding |
| Where processed | Global by default (`inference_geo: us` costs 1.1×); no India option | **In India** (Mumbai and Hyderabad), announced 5 Oct 2026 | Global; data residency +10% (India not confirmed on the page) | Global endpoint; regional endpoints cost more (India availability to confirm) |
| Structured output | JSON schema / tool use | Same model, through Bedrock Converse | JSON schema | JSON schema |
| Lock-in | Adapter only (ADR-V2-011) | Adapter only; AWS account and IAM | Adapter only | Adapter only; Google Cloud project |
| Accuracy on the golden set | To measure (§4) | To measure (§4) | To measure (§4) | To measure (§4) |

All four meet the minimums in THIRD_PARTY_INTEGRATIONS §2 on privacy, structured output, cost and lock-in. They differ on **where the data is processed** and **how zero retention is obtained**.

## 3. Recommendation

**B. Amazon Bedrock, India in-country inference, Claude Haiku 4.5, with account-wide `data_retention_mode: none`.**

- Resumes of Indian users are processed in India, which is the simplest position under India's data protection law and for the counsel review (EB-037).
- Zero retention is a setting we control and can enforce with an AWS policy, not a sales agreement.
- The model provider never receives the content.
- About ₹800 a month at 200 beta users, well inside the ₹5,000 ceiling. It also fits AWS Mumbai hosting if that is chosen for staging (EB-045), with one bill and one place for credentials.

**Cheaper fallback:** A. Anthropic API with Claude Haiku 5.5 at about ₹73 a month. It reads resumes with a newer model but keeps data for up to 30 days and processes it outside India.

**Guards in either case** (THIRD_PARTY_INTEGRATIONS §2): a consent screen naming the provider (EB-034); one user's redacted resume per request; a per-request token cap of 12,000; a monthly spend cap of ₹1,500 in the app, after which reading falls back to deterministic only; and an AWS budget alert at ₹2,000.

## 4. Accuracy check before switching anything on

`jobradar resume eval [--provider none|ollama] [--limit N]` (M3.5a) measures skill F1 and job-entry recall on the 60 synthetic golden resumes, the deterministic reader alone versus the reader plus AI suggestions. Only synthetic resumes are read or sent.

First result (12 Dec 2026, cloud, no provider): the deterministic reader scores **skill F1 1.000 and entry recall 1.000** on the golden set. That set was written alongside the reader, so it cannot show an AI gain; it shows that the reader handles the layouts it covers. Before a provider is switched on, the check also needs a held-out set the reader was never tuned on (other templates and wording, still synthetic), added with the provider adapter in M3.5b.

**Held-out set (M3.5c prep, 13 Dec 2026):** `jobradar resume eval --set heldout` runs 40 more synthetic resumes (24 text, 8 Word, 8 PDF) in `infrastructure/resume/heldout.py`, written after the reader with other layouts (labelled fields, table lines, dates such as "03.2019", "2019/03", "Mar '19", "Since June 2022") and the way people really name skills (S3 and EC2, Python3, Postgres DB, Node, TF modules, REST endpoints). The reader must never be tuned against it. Reader alone, observed in the cloud: **skill precision 1.000, recall 0.785, F1 0.879; jobs found 0.434**. So there is room for a provider to show a gain, mostly in skill recall and in reading job entries from unfamiliar layouts. The switch-on rule below is judged on this set.

1. On the Mac with local Ollama ($0): `uv run jobradar resume eval --provider ollama --set heldout`, to judge the local model in the personal edition.
2. After sign-up, one run against the chosen provider on both sets: about 100 × 7,500 tokens, under $1.

A provider is switched on only if it improves skill F1 by at least 0.03 without lowering entry recall, on the held-out set.

## 5. What Amit has to do (Claude cannot create accounts or enter payment details)

1. Create the AWS account (or use an existing one) and turn on Bedrock in the India region; request access to Claude Haiku 4.5.
2. Set an AWS budget alert at ₹2,000 a month.
3. Create an IAM user with Bedrock invoke rights only, and put its key in the SaaS secret store (never in the repo).
4. Tell Claude when that is done: Claude sets `data_retention_mode: none`, runs the golden-set check and reports the result before anything is switched on for users.

## Sources

- [Claude API pricing](https://platform.claude.com/en/docs/about-claude/pricing)
- [Anthropic: how long organization data is stored](https://privacy.claude.com/en/articles/7996866-how-long-do-you-store-my-organizations-data)
- [Anthropic: zero data retention](https://privacy.claude.com/en/articles/8956058-zero-data-retention)
- [Amazon Bedrock data retention](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.md)
- [Claude in-country inference in India on Amazon Bedrock](https://analyticsindiamag.com/ai-news/anthropic-brings-claude-in-country-inference-to-india-through-amazon-bedrock)
- [OpenAI API pricing](https://developers.openai.com/api/docs/pricing)
- [OpenAI: your data](https://developers.openai.com/api/docs/guides/your-data)
- [Vertex AI pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing)
- [Vertex AI data governance and zero data retention](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/data-governance)
