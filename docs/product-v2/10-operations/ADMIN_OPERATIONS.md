# Admin Operations

Status: **Proposed**. Requirements PRD-ADMIN-001..005. Screens SCR-25..SCR-28 ([INFORMATION_ARCHITECTURE](../01-product/INFORMATION_ARCHITECTURE.md) §3). Endpoints API-ADM-* and API-OPS-* ([API_SPECIFICATION](../04-api/API_SPECIFICATION.md)). In self-hosted mode the owner is the admin and the same screens are available; most operators will keep using the CLI.

## 1. Access

Roles and controls are defined in [SECURITY_ARCHITECTURE](../08-security/SECURITY_ARCHITECTURE.md#4-access-control). Admin roles are granted only from the CLI on a trusted host; the console requires TOTP and re-authentication within 15 minutes for writes. Every admin write and every read of user-related data is audited.

## 2. Routine tasks

| Cadence | Task | Where |
|---|---|---|
| Daily | Review alerts, dead tasks, failing sources | SCR-25, SCR-27, SCR-28 |
| Daily | Triage job reports (wrong link, closed, spam, wrong salary) | SCR-28 |
| Weekly | Review employer suggestions and discovery results | SCR-26 |
| Weekly | Review dedupe candidates near threshold | SCR-28 |
| Weekly | Review admin break-glass log | Audit view |
| Monthly | Restore drill (WF-BACKUP); cost per active user review | Runbook |
| Monthly | Permission reviews due in the next 30 days | SCR-27 |
| Quarterly | Taxonomy review: unmapped titles and skills, family additions | Admin taxonomy tools |
| Per release | Run gates checklist ([RELEASE_GATES](../09-quality/RELEASE_GATES.md)) | CI + checklist |

## 3. Employer and source management

1. **Employer suggestion** (from users or discovery) → admin checks identity (official domain, careers page) → merge with an existing employer or create one.
2. **Source registration** → detect ATS provider and board token (existing board lookup) → verification run (titles match the careers page) → status `proposed`.
3. **Permission review** per [SOURCE_GOVERNANCE](../06-discovery/SOURCE_GOVERNANCE.md) §2: documented API/feed, terms, redistribution rights, rate limits, attribution; robots.txt obeyed but not treated as permission. Outcome `approved` (with expiry), `restricted` (e.g., personal use only → self-hosted only), `rejected`.
4. **Activation** sets cadence; health monitoring starts.
5. **Pause / retire** on repeated failures, legal notice, or employer request (employer opt-out honoured within 2 business days).

## 4. Task operations

Retry (new idempotency suffix, audited), cancel, view payload (ids only), view error (redacted). Bulk retry limited to 500 tasks per action.

## 5. Support boundaries

Support staff can see account metadata (email, plan, status, last sign-in, Telegram linked yes/no, notification delivery state) and can resend verification, unlink Telegram on request, and trigger exports for the user. They cannot see resumes, profiles, matches or applications. Admin break-glass for a user's data requires a ticket reference and is limited to 1 hour.

## 6. CLI (self-hosted and SaaS operators)

Existing commands remain (`doctor`, `backup`, `purge`, `sources`, `discover`, `telegram`, `gmail`, `schedules`). New proposed commands: `admin grant|revoke`, `db verify-v2`, `tasks list|retry|cancel`, `sources review`, `taxonomy import`, `users export|delete` (SaaS, audited).
