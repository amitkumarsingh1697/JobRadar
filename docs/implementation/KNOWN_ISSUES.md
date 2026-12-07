# Known Issues

Open issues found during implementation. Severity: Critical, High, Medium, Low. Nothing Critical or High is open. Closed: KI-5 (secret scan unverified) closed when gitleaks passed in CI on PR #36.

| Id | Found | Severity | Issue | Impact | Plan |
|---|---|---|---|---|---|
| KI-1 | M0 | Medium | Bulk processing is slow: the first discovery run of the synthetic 20k-job database took 8.6 minutes, mostly per-job dedupe/persist (4.9 min) and verification (2.4 min) (TEST_EXECUTION_REPORT) | Fine for one person's daily delta; too slow for SaaS initial loads and migration rehearsals at scale | Batch persist and scoring with the job/job_match split and the task queue (M2, EB-022/EB-023); measure with TC-PERF |
| KI-2 | Baseline | Low | One 803 kB JavaScript bundle (warning limit raised to 900 kB) | Slower first load on phones | Code splitting in the M4 shell rebuild (EB-041) |
| KI-3 | Baseline | Low | CLI module line coverage 59 %, launchd helper 39 % | Rarely used commands could regress unnoticed | Add tests when those commands change |
| KI-4 | Baseline | Low | Starlette deprecation warning for `TestClient` over `httpx` | None today; a future Starlette release may remove it | Move to the replacement when FastAPI does |
| KI-7 | M1.3 | Low | Sign-in still reads `owner_account`; `app_user` / `user_identity` are a mirror written in the same transaction | Two copies of the owner's hash until M1.5 | Intended (rollback safety, DATABASE_MIGRATIONS §9); M1.5 switches reads to `user_identity`, 0022 drops `owner_account` |
| KI-8 | M1.3 | Low | Rows written between 0012 and 0013 have `user_id` NULL | None in self-hosted (one user) | 0013 repeats the backfill before `NOT NULL`; since M1.4a every writer sets `user_id`. **Closed in M1.4a** |
| KI-9 | M1.4a | Medium (SaaS only) | System jobs (retention purge, notification outbox, Gmail sync, scheduler) run unscoped; in SaaS with two or more users they see no user-owned rows | None in self-hosted (owner fallback). In SaaS they would skip work, never touch another user's data | M2 task queue runs each job per user with an explicit scope (EB-022) |
| KI-10 | M1.4a | Low (SaaS only) | Some uniques are still global: `notification.dedupe_key`, `email_message.provider_id`, `application_event.idempotency_key`, `material.cache_key`; `application` is keyed by `job_id` | Two users could collide on the same key; Gmail and materials are self-hosted only | 0016 rebuilds `application` per user (M2.2); the outbox key gains the user in M5. Measured in the Gate 1 cross-tenant suite: a second user tracking the same job gets a 500, with no data crossing users (strict xfail until fixed) |
| KI-11 | M1.5b | Medium (SaaS only) | No email provider: verification, reset and security mails only reach `<data>/mail_outbox` | SaaS cannot be deployed for real users | Amit approves a provider (cost, DEC-06); `config check` refuses SaaS staging/production until then |
| KI-12 | M1.5b | Low | Self-hosted password change stays on the CLI; sign-in still reads `owner_account` (KI-7) | None for the owner | Switch reads to `user_identity` before 0022 drops `owner_account` |
| KI-6 | M1.1 | Low | The backend suite takes about 5 minutes instead of 4: every test sign-in now runs the stronger password hash | Slower CI | Acceptable; if it grows, give tests a cheaper hash through a test-only setting, never in production code paths |
