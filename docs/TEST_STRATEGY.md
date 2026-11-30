# JobRadar — Test Strategy

Principle: tests must prove behaviour, not inflate coverage. Fixture data is always labelled. No mock or fixture result is ever reported as a live result.

## 1. Test layers

| Layer | Tooling | Scope | Runs |
|---|---|---|---|
| Unit (backend) | pytest | domain: scoring, eligibility, normalization, canonical URLs, salary parsing, dedupe thresholds, state machines, cron next-fire, India evidence ladder, company resolution | every push |
| Integration (backend) | pytest + testcontainers (real PostgreSQL 16, real Redis) | repositories, migrations, transactions, unique constraints, Celery tasks (eager + real worker), scheduler leader lock, reaper | every push |
| Contract | pytest | 1) OpenAPI snapshot equals generated; 2) each source adapter against recorded fixtures of real responses; 3) generated TS types equal committed | every push |
| Security | pytest | SSRF corpus, auth/session/CSRF, rate limits, Telegram authorization, redaction, prompt-injection corpus, path traversal | every push |
| LLM evaluation | pytest marker `llm_eval` | Prompt versions against fixture JDs/emails with expected structured outputs; claim-provenance validator | offline by default (recorded responses); live eval only on manual trigger with budget ≤ $1 |
| Frontend unit/component | Vitest + Testing Library (+ MSW for component isolation only) | components, hooks, form validation, URL-state | every push |
| E2E | Playwright (+ @axe-core/playwright) | real api + seeded test DB (fixture runs), desktop and mobile viewports | every push (smoke) / nightly (full) |
| Live smoke (opt-in) | `jobradar run --live --sources=<list> --limit` | real source probes, reported with timestamps | manual, results recorded in the phase report |
| Backup/restore | script | dump → encrypt → restore into a fresh container → sanity checks | nightly CI + monthly on host |
| Fresh install | `fresh_install_check.sh` | clean VM install path | weekly CI, Phase 7 gate |

## 2. Fixture strategy and provenance
- `tests/fixtures/sources/<source>/<case>.json|xml` with a sidecar `<case>.meta.yaml` recording `captured_at`, `captured_from` (URL), `captured_by`, `redactions`, and `synthetic: true|false`.
- Real captured responses are trimmed and PII-scrubbed. Synthetic cases (malformed, empty, 429, 5xx, timeouts, oversized, wrong content type, HTML instead of JSON for Lever, missing fields, zero salary) are marked `synthetic: true`.
- Email fixtures (Phase 6) come only from the owner's redacted samples, never invented to look like real platform emails without the label.
- Fixture runs set `run.is_fixture = true`. The UI and Telegram render a FIXTURE badge. Exports include a `data_provenance` column. Dashboard KPIs exclude them by default.
- Required adapter test cases (spec §15): normal, empty, malformed, throttled (429 + Retry-After), server error, timeout, partial page, duplicate IDs, changed content (new observation), removed job (closure signal), unicode/HTML entities.

## 3. Critical test catalogue (by risk)

| Area | Must-have tests |
|---|---|
| Idempotency & dedupe | Re-run the same fixture twice → identical job count; the same job from two sources → one job, two observations; fuzzy grey band → review candidate, no merge; different companies never merged |
| Scoring | Weights normalize; unknown components excluded with coverage reported; unknown salary → neutral, not zero; boundary values (exp 6/7, comp floor exactly) ; Priority bounded 0–100; ranking stable for ties |
| Filters | CLOUDSUFI and aliases blocked; junior/intern rejected; missing experience → not rejected; >60 days excluded unless override; date unknown handled |
| Eligibility | "Remote" without countries → unknown; "US only" → excluded; Himalayas empty restrictions → likely; explicit India → confirmed with evidence stored |
| Verification | Single 403/429/5xx/timeout never → closed; ATS 404 + absent twice ≥12 h → closed; history retained |
| Pipeline | Source failure → run `partial`, other sources persisted; notification failure doesn't fail run; cancel at safe point; worker kill → reaper marks failed, slot freed; queued without task → re-enqueued once |
| Scheduler | Next fire in Asia/Kolkata and a DST zone; two scheduler instances → one leader; overlapping fire → `skipped_overlap`; downtime → no catch-up storm; pause/resume |
| Materials | Every generated sentence cites ≥1 claim; numbers/dates/employers match claims exactly; unsupported claim → material `invalid`; keyword diagnostic doesn't insert terms; cache hit on unchanged inputs; LibreOffice missing → "not checked", never "passed" |
| API | Auth required on all routes (route-table test); CSRF; session expiry/revocation; rate limits; error envelope shape; pagination/sort whitelist; Idempotency-Key replay |
| Telegram | All TELEGRAM_SETUP §K tests |
| SSRF | Loopback, RFC1918, link-local, metadata IP, IPv6 forms, decimal/octal IP encodings, DNS rebinding (resolver stub returns public then private), redirect to private, non-443 port, `file://`/`gopher://`, oversize body, slowloris timeout |
| Prompt injection | JD/email corpus with embedded instructions → no state change, no secret in output, schema valid, injected "claims" rejected by validator |
| Redaction | Bot token, API keys, OAuth tokens, pairing codes, emails and phone numbers masked in logs, error envelopes and run logs |
| Company discovery | Domain-first resolution; alias merge; subsidiary kept separate; no auto-approve; India ladder levels; incremental re-run processes 0 new signals; rejected suppression window |
| UI | Core flows E2E: login (+TOTP), dashboard → job → shortlist → materials → applied; filter URL round-trip; bulk status; schedule create/pause; Telegram link page states; companies approve/reject; empty and error states; axe on all primary routes; 390 px no horizontal overflow |
| Backup | Restore test passes; corrupted backup detected |

## 4. Coverage policy
- Target ≥80% line **and** branch coverage for `domain/`, `application/`, `infrastructure/sources`, `infrastructure/net`, `infrastructure/llm/router+budget`, `infrastructure/telegram/handlers`. This is a goal, not a gate that encourages trivial tests.
- CI publishes coverage per module, and each phase report lists uncovered areas with reasons.
- Mutation testing (mutmut) on `domain/scoring.py` and `domain/eligibility.py` in Phase 7, as a quality check.

## 5. CI pipeline (GitHub Actions)
1. **backend-lint**: `ruff check`, `ruff format --check`, `mypy --strict src/jobradar`, `import-linter`.
2. **backend-test**: pytest unit + integration + contract + security (testcontainers), coverage report.
3. **migrations**: upgrade from empty, downgrade/upgrade last, autogenerate drift = none.
4. **openapi**: generate and diff the committed `openapi.json`; generate TS types and diff.
5. **frontend**: `pnpm install --frozen-lockfile`, `eslint`, `prettier --check`, `tsc --noEmit`, `vitest run --coverage`, `vite build`.
6. **e2e** (smoke on push, full nightly): compose up with fixture seed, Playwright desktop + mobile, axe.
7. **deps**: `pip-audit`, `pnpm audit --prod` (report, fail on critical), `gitleaks`.
8. **image**: build multi-arch image, Trivy scan (report).

## 6. Local developer commands (planned)
```
make setup        # uv sync, pnpm install, pre-commit install
make up           # docker compose -f deploy/compose.yaml -f deploy/compose.dev.yaml up -d
make test         # backend unit+integration+contract+security
make test-web     # vitest
make e2e          # playwright against local stack
make lint         # ruff, mypy, eslint, prettier, tsc
make fixtures-run # jobradar run --fixtures (labelled FIXTURE)
make openapi      # regenerate openapi.json + TS types
```

## 7. Phase acceptance evidence format
Each phase report includes: commands run, pass/fail counts copied from the actual output, coverage per module, migrations status, compose health output, E2E results (with screenshots of key screens from Phase 5), live-source results with timestamps and real counts, and a list of known failures and limitations. A failed or skipped check is reported as failed or skipped.
