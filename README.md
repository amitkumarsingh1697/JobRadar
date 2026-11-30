# JobRadar
Your AI-Powered Career Command Center - Discover smarter | Prioritize better | Move faster

JobRadar is a self-hosted, single-user job discovery and application tracker. It runs on
your own machine at no cost, uses only permitted sources (public ATS APIs, documented
remote-job feeds, your own alert emails and manual input), and never applies on your behalf.

> **Status:** Phase 1 (discovery foundation). The CLI can fetch, normalize, deduplicate
> and store jobs from 7 sources. The scheduler, API, Telegram bot and web UI arrive in
> later phases (see `docs/PLAN.md`).

## Quick start (Phase 1, development)

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), PostgreSQL 16.

```bash
cd backend
uv sync
export JR_DATABASE_URL=postgresql+psycopg://jobradar:<password>@localhost:5432/jobradar
uv run jobradar db upgrade            # migrations + source registry
uv run jobradar sources list

# Try it offline with the labelled synthetic fixtures (stored as FIXTURE, never shown as live)
uv run jobradar run --fixtures tests/fixtures/sources

# Live: add a company board, verify it, then run
uv run jobradar companies add "Stripe" --ats greenhouse --board stripe
uv run jobradar companies verify
uv run jobradar run
uv run jobradar jobs list
```

Live probe of every source (writes a timestamped report to `probe-reports/`):

```bash
uv run jobradar probe --board greenhouse:stripe --board ashby:<company> --board lever:<company>
```

## Development

```bash
cd backend
uv run ruff check src tests migrations && uv run ruff format --check src tests migrations
uv run mypy                 # strict
uv run lint-imports         # module boundaries (ARCHITECTURE.md §2)
JR_TEST_DATABASE_URL=postgresql+psycopg://...@localhost:5432/jobradar_test uv run pytest
```

Integration tests need a real PostgreSQL (`JR_TEST_DATABASE_URL`); they are skipped otherwise.

## Privacy

This repository is public. Never commit secrets, `.env` files, your resume, profile data,
compensation details or probe reports with live data. `.gitignore` blocks the common paths.

## Documentation

Start with `docs/PHASE0_REPORT.md` (design) and `docs/PHASE1_REPORT.md` (what Phase 1 built
and what is verified).
