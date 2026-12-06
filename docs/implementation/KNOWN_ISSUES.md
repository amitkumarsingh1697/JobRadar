# Known Issues

Open issues found during implementation. Severity: Critical, High, Medium, Low. Nothing Critical or High is open.

| Id | Found | Severity | Issue | Impact | Plan |
|---|---|---|---|---|---|
| KI-1 | M0 | Medium | Bulk processing is slow: the first discovery run of the synthetic 20k-job database took 8.6 minutes, mostly per-job dedupe/persist (4.9 min) and verification (2.4 min) (TEST_EXECUTION_REPORT) | Fine for one person's daily delta; too slow for SaaS initial loads and migration rehearsals at scale | Batch persist and scoring with the job/job_match split and the task queue (M2, EB-022/EB-023); measure with TC-PERF |
| KI-2 | Baseline | Low | One 803 kB JavaScript bundle (warning limit raised to 900 kB) | Slower first load on phones | Code splitting in the M4 shell rebuild (EB-041) |
| KI-3 | Baseline | Low | CLI module line coverage 59 %, launchd helper 39 % | Rarely used commands could regress unnoticed | Add tests when those commands change |
| KI-4 | Baseline | Low | Starlette deprecation warning for `TestClient` over `httpx` | None today; a future Starlette release may remove it | Move to the replacement when FastAPI does |
| KI-5 | M0 | Low | The secret-scanning job's first result is only known once CI runs on GitHub (it could not be run in the development container) | If it flags an existing test fixture, the PR shows a red `secrets` job | Allow-list only proven fake fixtures in `.gitleaks.toml`, never real values |
