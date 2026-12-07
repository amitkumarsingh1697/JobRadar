# Development Guide

How to set up JobRadar for development from scratch, and the conventions every change follows. The owner's everyday install and operations are in the [README](../../README.md) and [docs/DEPLOYMENT.md](../DEPLOYMENT.md).

## 1. Set up from scratch

Requirements: Python 3.12 via [uv](https://docs.astral.sh/uv/), PostgreSQL 16 (Docker or local), Node 22.12+ only for UI work.

```bash
git clone https://github.com/amitkumarsingh1697/jobradar.git && cd jobradar/backend
uv python install 3.12 && uv sync --locked
cp .env.example .env                  # then set JR_DATABASE_URL; keep JR_ENV=development

# PostgreSQL in Docker (one-off)
docker run -d --name jobradar-dev-pg -e POSTGRES_USER=jobradar -e POSTGRES_PASSWORD=change-me \
  -e POSTGRES_DB=jobradar -p 5432:5432 postgres:16
docker exec jobradar-dev-pg createdb -U jobradar jobradar_test   # for the test suite

uv run jobradar config check          # validates the configuration
uv run jobradar db upgrade            # migrations + source registry
uv run jobradar auth set-password     # web sign-in
uv run jobradar api --no-telegram     # http://127.0.0.1:8765, /healthz, /readyz
```

An existing database is only upgraded past migration 0011 when a backup from the last 24 hours has been verified (`backup create`, then `backup verify`). For a throwaway development database, `uv run jobradar db upgrade --i-have-a-backup` skips the check. A new, empty database never needs it.

UI work: `cd frontend && npm ci && npm run dev` (Vite on 5173, API proxied to 8765). `npm run build` writes the committed build into the backend; CI fails if it is stale.

## 2. Checks (what CI runs)

```bash
cd backend
uv run ruff check src tests migrations && uv run ruff format --check src tests migrations
uv run mypy && uv run lint-imports
JR_TEST_DATABASE_URL=postgresql+psycopg://jobradar:change-me@localhost:5432/jobradar_test uv run pytest
JR_MODE=saas JR_TEST_DATABASE_URL=... uv run pytest     # the SaaS leg
python3 ../tools/validate_docs.py                          # docs consistency
```

CI ([ci.yml](../../.github/workflows/ci.yml)) runs on every pull request and push to `main`:

| Job | Steps |
|---|---|
| `backend (self_hosted)` | ruff, format, mypy strict, import contracts, pytest + coverage on PostgreSQL 16, migration round trip (`downgrade base` → `upgrade head` → `alembic check`), `jobradar config check`, pip-audit |
| `backend (saas)` | The whole pytest suite with `JR_MODE=saas` (RELEASE_GATES G1-1) |
| `frontend` | tsc, eslint, `npm audit --omit=dev --audit-level=high`, vitest, build, committed-build freshness |
| `docs` | `tools/validate_docs.py` |
| `secrets` | gitleaks over the commits being pushed |

Never skip, disable or weaken a test to get green.

## 3. Conventions

### Configuration

- All settings live in `config/settings.py` (`JR_*` environment variables or `backend/.env`). Secrets are `SecretStr`, never defaulted, never logged.
- `JR_MODE` (`self_hosted` default, `saas`) selects the edition ([EDITIONS](../product-v2/02-architecture/EDITIONS.md)); `JR_ENV` (`development`, `test`, `staging`, `production` default) labels the environment.
- Start-up rules live in `config/validation.py`. Self-hosted problems are **warnings only**, so a working personal install never stops starting. SaaS problems are **errors**. Add a rule there (with a test in `tests/unit/test_config_validation.py`) instead of checking settings ad hoc in services. Messages name the setting, never its value.
- Personal-edition-only settings are listed in `PERSONAL_ONLY`; setting one explicitly in SaaS mode is an error.

### Logging

- `structlog` via `observability/logging.py`. Event names are dotted (`api.unhandled`, `run.finished`); context goes in key-value fields, not in the message.
- The redaction processor masks tokens, passwords in URLs, API keys, emails and phone numbers in every log line, structlog or stdlib. Still: never log resume text, profile claims, email bodies or credentials.
- `JR_LOG_JSON=true` for deployed environments; JSON logs carry `mode` and `env`. Every API response carries `X-Request-ID`; log it with errors.

### Errors

- Domain code raises typed errors; application services raise `AppError` subclasses (`application/errors.py`) with a stable `code`.
- The API maps codes to HTTP statuses in one place (`_STATUS_FOR` in `interfaces/api/app.py`) and answers with the envelope `{"error": {"code", "message", "request_id", "details?"}}`. Unhandled exceptions become `500 internal_error` with no internals. New codes come from [API_ERROR_CATALOG](../product-v2/04-api/API_ERROR_CATALOG.md).
- Never swallow an exception silently: either handle it with a recorded outcome (a failed check, a rejected record, an incomplete run) or let it propagate.

### Database

- One engine per URL (`infrastructure/db/session.py`, `pool_pre_ping`); use `transaction(sessions)` or `sessions.begin()` for writes; keep transactions short and never hold one across a network call.
- Schema changes only through Alembic revisions in `backend/migrations/versions/`, expand/contract only, each reversible ([DATABASE_MIGRATIONS](../product-v2/03-data/DATABASE_MIGRATIONS.md)). CI proves the round trip and that models match migrations.
- A destructive migration or anything that could lose user data needs Amit's explicit approval first.

### Health

- `/healthz`: the process answers (liveness). `/readyz`: the database answers **and** its schema is at the code's migration head; otherwise `503 dependency_unavailable`. `jobradar doctor`: the full self-hosted report, including a "Config" line.

### Tests

- Unit tests (`tests/unit`) are pure and fast. Integration tests (`tests/integration`) run against real PostgreSQL; the suite drops and recreates the schema, so it refuses a `JR_TEST_DATABASE_URL` whose database name lacks `test`.
- `-m live` tests make real network calls and never run in CI.
- Cover positive, negative and edge cases; for anything user-owned (from M1 on), add a cross-user access test.

## 4. Synthetic instance for migration rehearsals

`tests/fixtures/synthetic_instance.py` (EB-002) builds a realistic personal-install database with invented companies (`Synthetic Co 0001` on `*.example`-style data) by driving the real services against generated Greenhouse boards and a Remotive feed served in memory: three discovery runs (postings disappear and close by the real two-absence rule), near-duplicates, preference history, a schedule, manual jobs and applications with events. Rows are not labelled as fixtures, so it only writes to an empty database whose name contains `test`, `fixture` or `synthetic`.

```bash
createdb jobradar_fixture
uv run python -m tests.fixtures.synthetic_instance \
  --database-url postgresql+psycopg://jobradar:change-me@localhost:5432/jobradar_fixture --jobs 20000
pg_dump -Fc jobradar_fixture > synthetic-20k.dump     # for TC-MIG-01 rehearsals; not committed
```

A 20,000-job build takes about 23 minutes because the first run persists and scores every job one by one (timings in [TEST_EXECUTION_REPORT](TEST_EXECUTION_REPORT.md)). CI builds 150 jobs.
