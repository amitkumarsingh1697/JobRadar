# Privacy and Consent

Status: **Proposed — not legal advice.** This document states product rules and engineering obligations. Before public beta, qualified counsel must review the privacy policy, terms, data processing agreements and the jurisdictional points in §6 (PRD-PRIV-005, Gate 6). Retention periods are in [DATA_RETENTION](../03-data/DATA_RETENTION.md).

## 1. Principles

1. **Private by default.** Nothing a user uploads or does is visible to other users, employers or recruiters.
2. **Purpose limitation.** Resume and preference data are used only to match and deliver jobs to that user and to operate the service.
3. **Minimization.** Contact identifiers are not stored in the candidate profile; only what matching needs is extracted.
4. **No sale, no ads.** User data is never sold, rented, or used for advertising or to train third-party models.
5. **Control.** Users can see, correct, export and delete their data and withdraw consents at any time.
6. **Self-hosted stays with the owner.** In self-hosted mode no data leaves the owner's machine except requests to job sources, Telegram, Gmail (if connected) and the local LLM.

## 2. Data inventory (SaaS)

| Category | Examples | Source | Purpose | Lawful basis (to confirm with counsel) |
|---|---|---|---|---|
| Account | Email, name, password hash, timezone, residence country | User | Provide the service, security | Contract |
| Resume file and text | Original file, extracted text | User | Profile extraction | Contract; consent for external AI processing |
| Candidate profile | Experience, skills, education, certifications, projects | Extraction + user edits | Matching | Contract |
| Preferences | Countries, cities, remote, salary floor, employment types, employer exclusions | User | Matching, notifications | Contract |
| Work authorization / sponsorship (voluntary) | Per-country flags | User | Filtering only | Consent (voluntary, see §4) |
| Activity | Matches, saves, hides, applications, notes | System + user | Product function | Contract |
| Telegram link | Chat id, username | Telegram | Delivery | Contract |
| Technical | IP prefix, user agent, request ids, audit events | System | Security, abuse prevention | Legitimate interest |
| Product analytics | First-party events | System | Improve the product | Legitimate interest with opt-out |

Not collected: date of birth, gender, photos, nationality, religion, health, government ids. If present in a resume they are dropped during extraction (PRD-RESUME-007).

## 3. Consents

| Consent key | Default | Effect when absent or withdrawn |
|---|---|---|
| `terms` + `privacy` (versioned) | Required at sign-up | Cannot use the service; new versions require re-acceptance at next sign-in |
| `ai_processing` | Off until the user opts in during upload, with a plain explanation of the provider and retention | Deterministic extraction only (PRD-PRIV-001); existing AI-derived values remain but no new calls |
| `telegram_alerts` | Set by linking | Unlink stops all Telegram delivery |
| `email_alerts` | On after verification for digests the user configures | Unsubscribe link in every email; account emails still sent |
| `marketing` | Off | No marketing messages |
| `analytics` | On, with opt-out | Events not recorded for the user |

Each change is stored in `user_consent` (key, version, granted/withdrawn, time, source) and audited.

## 4. Sensitive and voluntary fields

- **Work authorization and sponsorship** per country are optional, default `unknown`, explained as "used only to filter jobs; never shared", and deletable at any time. `unknown` never excludes a job; it only changes how the match explains sponsorship.
- **Salary expectations** are user-owned, never shown to anyone else, never used to estimate salaries for others, and redacted from logs.
- **Current employer** is not asked for. Employer exclusions are stored as preferences only.
- **Resume content in LLM calls:** identifiers are scrubbed before the call; only one user's data per request (PRD-PRIV-002); provider must contractually not train on or retain inputs beyond abuse-monitoring windows (to be verified per provider, ADR-V2-011).

## 5. Data subject rights

| Right | How | SLA |
|---|---|---|
| Access / portability | Self-service export (JSON + original files), API-AUTH-17..19 | Ready ≤ 1 h; downloadable 7 days |
| Rectification | Edit profile, preferences, account | Immediate |
| Erasure | Self-service deletion with 7-day grace or immediate (DATA_RETENTION §4) | ≤ 7 days; backups age out per DATA_RETENTION R-BACKUP (35-day PITR, monthly snapshots ≤ 6 months) and a restore re-applies pending deletions |
| Restriction / objection | Withdraw `ai_processing`, `analytics`; pause alerts | Immediate |
| Withdraw consent | Account settings, Telegram `/settings` link | Immediate |
| Complaint | Contact address in the privacy policy | Acknowledge ≤ 5 business days *(hypothesis)* |

## 6. Compliance and jurisdiction notes (for counsel review)

**Legal consultation (DEC-11).** Starts during V2-3, before source collection expands and before public beta. Engaging paid counsel is Approval Required (cost). Scope agreed by the owner:

1. Job-board and ATS source terms.
2. Data collection and permitted usage.
3. Copyright and job-description handling.
4. Privacy policy and terms of service.
5. GDPR and applicable Indian data protection requirements (DPDP Act and rules).
6. Resume and personal-data processing.
7. Third-party AI provider agreements.
8. Data retention and deletion.
9. User consent and account deletion.
10. Telegram data processing.

Notes per jurisdiction and topic:

- **India (DPDP Act 2023 and rules):** the initial audience includes users in India. Points to confirm: notice and consent language, grievance officer requirement, cross-border transfer position for the chosen hosting region, breach notification duties.
- **EU/UK (GDPR / UK GDPR):** if EU/UK users are accepted, confirm lawful bases above, records of processing, DPAs with processors, international transfer mechanism, DPIA need for resume processing, 72-hour breach notification process.
- **US state privacy laws:** confirm applicability thresholds; honour deletion and opt-out requests uniformly regardless.
- **Job content:** republishing job postings is governed by provider terms and copyright, handled through SOURCE_GOVERNANCE; robots.txt is honoured but is never treated as legal authorization.
- **Telegram:** comply with Telegram Bot terms; users initiate contact; no bulk unsolicited messages.
- **Email:** CAN-SPAM / equivalent: identification, unsubscribe in every non-transactional message.
- **Age:** service is for adults (18+) seeking work; terms state it and sign-up asks for confirmation.

Until counsel review is done, the product can run for Amit (self-hosted) and for invited alpha users who accept alpha terms (R1), but not public sign-up (Gate 6).

## 7. Processors (SaaS, to be selected)

Hosting and database, object storage, email provider, LLM provider (if used), error tracking, payment provider (later). Each needs a DPA, region, retention and sub-processor list recorded before Gate 6. Telegram is a channel the user chooses, not a processor we instruct, but the privacy policy explains what is sent there (job titles, links, no resume content).

## 8. Breach response

Follows [INCIDENT_RESPONSE_AND_RECOVERY](../10-operations/INCIDENT_RESPONSE_AND_RECOVERY.md) §3 with a privacy branch: assess scope, contain, notify regulators and users within the legal deadlines that counsel confirms, record decisions.
