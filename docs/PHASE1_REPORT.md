# JobRadar — Phase 1 Report: Discovery Foundation

Date: 1 Dec 2026 (IST). Branch `phase-1/discovery-foundation`.

## Exit criteria (PLAN.md §5)

| Criterion | Status | Evidence |
|---|---|---|
| Fixture tests green | **Done** | 159 tests pass locally (unit + integration on PostgreSQL 16). CI runs the same suite on every PR. |
| Idempotency proven | **Done** | `test_rerun_is_idempotent`: a second identical run adds 0 jobs, 0 observations, 0 raw payloads, 0 signals and 0 review candidates. |
| Live probe table with real counts and timestamps | **Done 1 Dec 2026 on the owner's Mac** | All 7 targets passed. See "Live probe" below. |

## What was built
- **Project:** Python 3.12 package with a `uv.lock` (56 packages resolved), ruff, mypy strict, import-linter contracts for the module boundaries in ARCHITECTURE.md §2, and a GitHub Actions CI workflow that also runs `pip-audit` and `alembic check`.
- **Database:** first Alembic migration with 15 tables: source, company, company_board, run, run_stage, run_source, raw_payload, job, source_job_identity, source_observation, dedupe_candidate, run_job, discovery_signal and audit_event. It also adds partial unique indexes so only one pipeline run can be active at a time (one per schedule too) and seeds CLOUDSUFI as blocked. The migration is tested going down and back up.
- **`safe_fetch`:** the only network path. It allows only http/https on ports 80 and 443 and refuses URLs that carry credentials. Every resolved IP must be public (no loopback, private, link-local, CGNAT/Tailscale, metadata, IPv4-mapped or reserved addresses). The connection is pinned to the validated IP, with SNI and Host set to the real name. Each redirect is re-validated, with at most 5. Responses have byte caps and content-type allowlists. Retries use full jitter and honour Retry-After up to 120 s, and requests to each host are spaced out.
- **Adapters:**
  - GO: Greenhouse, Ashby, Himalayas, Remote OK, Remotive (at most 4 fetches per 24 h, enforced from the database) and We Work Remotely (XML is checked by defusedxml first).
  - GO-VERIFY: Lever. It is disabled until a live probe passes, and the service refuses to enable it before then.
- **Pipeline:** create_run → fetch (up to 4 sources at a time; one failing company board does not hide the others) → raw_store (gzip, 30-day TTL, purged on each run) → normalize → dedupe → persist → complete. The other stages are recorded as `skipped (Phase N)`.
- **How every source is recorded:** each source gets a `run_source` row with its status (attempted, succeeded, empty, failed or skipped), the counts, duration, requests, rate-limit flag, error kind, skip reason and rejection reasons. A run ends `partial` when any source fails or is degraded, and `failed` only when every attempted source failed. A source is marked `failing` after 2 consecutive failed runs.
- **Dedupe:**
  - Exact matches on source identity and canonical URL merge automatically. An aggregator's apply link is used as the key only when it is a specific job URL on a known ATS.
  - Fuzzy similarity (same company, title score ≥ 90, a location penalty) only queues a pending review candidate. It never merges by itself.
- **Companies:** owner-added companies are `approved`. Companies first seen on job boards are stored as `suggested`, never approved automatically. Boards are used only after `verified` by a live probe.
- **Company discovery capture:** each job writes a `discovery_signal` with the ATS and board detected from its URLs (Workday and SmartRecruiters are recognised but marked not fetchable).
- **CLI:**
  - Database and sources: `db upgrade`, `sources list|enable|disable`
  - Companies: `companies add|list|verify` (add accepts a supported careers URL)
  - Runs and jobs: `run [--source] [--fixtures]`, `runs list|show|cancel`, `jobs list`
  - Probing: `probe --board ats:token`, which writes a timestamped Markdown report
- **Logging:** structlog plus stdlib redaction of bot tokens (also inside URLs), bearer tokens, keys in query strings, URL passwords, API keys, emails and phone numbers. httpx is held at WARNING.

## Findings during the build (verified by installing and running)
- **selectolax 1.0 removed its old `selectolax.parser` (Modest) backend**: importing it raises ImportError. JobRadar uses `selectolax.lexbor.LexborHTMLParser`. TECH_STACK.md is updated.
- **A redaction bug was caught by tests:** the first bot-token pattern missed tokens directly after `/bot` in Telegram URLs, which is the exact httpx leak in RISK_REGISTER R-10. Fixed and covered by a test.
- `import-linter` needs `include_external_packages = true` to forbid `httpx` in adapters. The contract is now enforced: adapters cannot import `httpx`, `socket` or `urllib`.

## Test inventory (159)
- **SSRF and fetch (45):** cases covering the IP classes, URL rejections, pinning, DNS to a private address, redirect to metadata, redirect loops, declared and streamed size limits, content types, 5xx retry, 429 Retry-After with cap, no retry on 404, timeouts, no secrets in errors, and per-host spacing.
- **Adapters (24):** all 7 parse the fixtures, including the edge cases: missing fields, salary 0 meaning undisclosed, HTML-escaped content, script removal, Remote OK's legal element, a Lever non-list response, empty lists, malformed JSON, and XML bombs and XXE.
- **Domain (37):** URL canonicalisation, ATS detection (including a look-alike host), text normalisation, fuzzy similarity and content hashing.
- **Redaction (10).**
- **Integration on PostgreSQL (39):**
  - End-to-end fixture run, cross-source merge, review candidates, idempotent rerun, and a changed posting producing a new observation
  - Suggested-not-approved companies, discovery signals, and the single-active-run guard
  - Live-mode runs with mocked HTTP: partial, degraded, all-failed and failing health
  - Skipping of unverified and blocked boards, the Remotive daily cap, disabled sources, retention, auditing and hidden fixtures
  - Catalog validation, including SQL metacharacters stored as plain data and path-traversal tokens
  - The Lever gate and board verification by probe, and the migration round-trip
- **CLI smoke tests:** 4.

## Fixtures
Every file under `backend/tests/fixtures/sources/` is **synthetic** and is labelled as such in its README. Runs that use them are stored with `is_fixture = true`, printed as `FIXTURE RUN`, and hidden from `jobs list` unless `--include-fixtures` is given.

## Not done in Phase 1, on purpose
- Eligibility, scoring and verification (Phase 2).
- Celery, the scheduler, the API and Telegram (Phase 4). Runs execute in-process from the CLI for now.
- Docker Compose (Phase 4).


## Live probe (owner's Mac, 1 Dec 2026, 04:30–04:31 UTC)

Real requests from the owner's MacBook (macOS 27.2.1, Apple M5 Pro). Counts are what each API returned at that time.

| Target | Result | ms | Payloads | Jobs | Rejected |
|---|---|---|---|---|---|
| himalayas | PASS | 10175 | 5 | 100 | 0 |
| remoteok | PASS | 5843 | 1 | 100 | 0 |
| wwr | PASS | 17741 | 4 | 490 | 0 |
| remotive | PASS | 2257 | 1 | 15 | 0 |
| greenhouse:stripe | PASS | 4138 | 1 | 769 | 0 |
| ashby:openai | PASS | 2211 | 1 | 865 | 0 |
| lever:palantir | PASS | 7956 | 1 | 299 | 0 |

Field coverage worth knowing: Greenhouse (Stripe) gives no structured remote/region data (remote type known for 15 %, eligibility evidence 0 %), so those jobs depend on location text and descriptions. Salary is absent from WWR, Remotive, Greenhouse and Lever; Ashby (78 %), Himalayas (65 %) and RemoteOK (35 %) carry it.

Lever passed its probe and was enabled. First live run (four boards): 705 jobs normalized, 0 rejected, 0 source failures, 20.4 s. All 159 tests passed on the Mac.
