# JobRadar — Technology Stack and Verified Versions

Status: approved 1 Dec 2026. Backend lockfile created and installed in Phase 1 (Python 3.12.13, 56 packages, `uv.lock`); added in Phase 1: typer 0.29.3 (CLI), import-linter 2.17 (boundaries), pip-audit 2.10.1 (CI). Snapshot date: 2026-11-30.

## How versions were verified

| Evidence type | Meaning |
|---|---|
| **V-REG** | Verified: latest version, `requires_python`/`engines`, and `peerDependencies` read live from pypi.org JSON API / registry.npmjs.org on 2026-11-30. |
| **V-DOC** | Verified: read on the vendor's official documentation page on 2026-11-30. |
| **ASSUMED** | Not verified in Phase 0. Must be verified when the lockfile is first created (Phase 1 for backend, Phase 5 for frontend). |

Registry checks prove that a version exists and declares compatibility. They do **not** prove the libraries work together at runtime. That proof happens only when Phase 1/5 installs the lockfile and the CI suite passes. No install was executed in Phase 0 (no repository exists yet).

Pinning policy: exact pins in `uv.lock` (backend) and `pnpm-lock.yaml` (frontend). Versions below are the *starting pins*; Phase 1/5 may pick the newest patch at install time and must record it in this file.

## Runtime platform

| Component | Selected | Latest seen | Evidence | Notes |
|---|---|---|---|---|
| Python | **3.12** (image `python:3.12-slim`, 3.12.16 seen on Docker Hub) | 3.15.2 | V-REG (Docker Hub tags) | Spec-locked. All selected libraries declare support (several now require ≥3.11, e.g. FastAPI 0.165, SQLAlchemy 2.1, uvicorn 0.55). 3.12 is in security-fix-only mode (upstream EOL Oct 2028, ASSUMED from the CPython release calendar). Upgrade to 3.13 is low-risk and can be an ADR later. |
| Node.js (build only) | **24 LTS** (24.22.x seen) | 26.x current | V-REG (Docker Hub tags) | Needed only to build the SPA. React Router 8 requires Node ≥22.22; Vitest 5 requires ^22.12 or ≥24; ESLint 10 requires ≥20.19. Node 24 satisfies all. |
| PostgreSQL | **16** (`postgres:16`, 16.16 seen) | 19.0 | V-REG (Docker Hub tags) | Spec-locked. 16 is supported upstream until Nov 2028 (ASSUMED from the PG versioning policy). Upgrading to 17/18 is a recorded open option (DECISIONS ADR-004). `pg_trgm` is a contrib extension shipped in the official image (ASSUMED; verified at Phase 1 migration). |
| Redis | **Redis 8.x** (`redis:8.2` line) — *or* Valkey 9 | redis 8.12, valkey 9.2.1 | V-REG (Docker Hub tags) | Used only as Celery broker/result backend, never as a source of truth. Redis 8 is distributed under a tri-licence including AGPLv3 (ASSUMED; from Redis's 2025 licence announcement, not re-read today). For private self-hosting this has no practical effect. Valkey (BSD) is a drop-in alternative; see ADR-005. |
| Docker Compose | Compose v2 spec | — | ASSUMED | Verified when Phase 4 writes `compose.yaml`. |

## Backend (Python)

| Package | Pin (start) | requires_python | Evidence | Purpose / notes |
|---|---|---|---|---|
| fastapi | 0.165.0 | ≥3.11 | V-REG | API, OpenAPI generation |
| pydantic | 2.14.4 | ≥3.10 | V-REG | Schemas, validation |
| pydantic-settings | 2.16.3 | ≥3.11 | V-REG | Typed config from env/secret files |
| uvicorn | 0.55.0 | ≥3.11 | V-REG | ASGI server |
| sqlalchemy | 2.1.9 | ≥3.11 | V-REG | ORM (2.x style, typed `Mapped[]`) |
| alembic | 1.20.1 | ≥3.10 | V-REG | Migrations |
| psycopg (v3, binary) | 3.3.9 | ≥3.10 | V-REG | Single PG driver for sync + async. asyncpg not used, to avoid two drivers. |
| celery | 5.7.0 | ≥3.10, classifiers 3.10–3.14 | V-REG | Workers |
| redis (py) | 8.2.0 | ≥3.11 | V-REG | Broker client |
| croniter | 7.0.0 | ≥3.9 | V-REG | Cron parsing for the in-house PG scheduler (ADR-003) |
| python-telegram-bot | 22.8 | ≥3.10, classifiers to 3.15 | V-REG | Bot, long polling. **Note:** PTB 22.8 pins `httpx<0.29,>=0.27`; latest httpx is 0.29.0. The whole project must therefore pin **httpx 0.28.x**. Recorded in RISK_REGISTER R-21. |
| httpx | 0.28.x | ≥3.10 | V-REG (constraint) | Source adapters, SSRF-safe fetcher |
| docxtpl | 0.20.2 | ≥3.7 | V-REG | DOCX templating (last release 2025-11; maintained but slow cadence) |
| python-docx | 1.2.0 | ≥3.9 | V-REG | docxtpl dependency |
| openpyxl | 3.1.5 | ≥3.8 | V-REG | XLSX export. Last release 2024-06; stable but slow-moving. Acceptable. |
| feedparser | 6.0.14 | ≥3.10 | V-REG | RSS (We Work Remotely) |
| rapidfuzz | 3.14.6 | ≥3.11 | V-REG | Fuzzy dedupe |
| selectolax | 1.0.2 | <3.16,≥3.9 | V-REG + installed | Fast safe HTML→text. **Phase 1 finding:** 1.0 removed the Modest backend (`selectolax.parser` raises ImportError); use `selectolax.lexbor.LexborHTMLParser`. |
| trafilatura | 2.4.0 | ≥3.10 | V-REG | Main-content extraction for manual URL intake (optional; may be dropped if selectolax suffices) |
| defusedxml | 0.7.1 | — | V-REG | Safe XML parsing for RSS/sitemaps |
| tldextract | 5.4.0 | ≥3.10 | V-REG | Registrable-domain extraction for company discovery; bundled PSL snapshot, live fetch disabled |
| argon2-cffi | 25.1.0 | ≥3.8 | V-REG | Password hashing (argon2id) |
| pyotp | 2.12.2 | ≥3.10 | V-REG | Optional TOTP |
| cryptography | 50.0.2 | ≥3.9 | V-REG | Fernet/AES-GCM for encrypting OAuth tokens at rest |
| structlog | 26.1.0 | ≥3.10 | V-REG | JSON logs + redaction processor |
| prometheus-client | 0.26.0 | ≥3.9 | V-REG | `/metrics` |
| tenacity | 9.2.1 | ≥3.10 | V-REG | Bounded retries with jitter |
| anthropic | 2.14.0 | ≥3.10 | V-REG | Claude provider adapter |
| openai | 3.60.0 | ≥3.10 | V-REG | OpenAI + any OpenAI-compatible endpoint (incl. local Ollama) |
| google-genai | 3.6.1 | ≥3.11 | V-REG | Optional Gemini adapter |
| google-api-python-client | 2.202.0 | ≥3.10 | V-REG | Gmail (Phase 6 only) |
| google-auth-oauthlib | 1.5.0 | ≥3.10 | V-REG | Gmail OAuth (Phase 6 only) |

**Rejected backend libraries** (see DECISIONS.md): `litellm` (very large dependency surface for 3 providers; we need only a thin adapter), `asyncpg` (second driver), `sqlalchemy-celery-beat` (single-maintainer, classifier "3 - Alpha", documented lag in picking up schedule changes), `celery-redbeat` (Redis-backed, contradicts PG-authoritative scheduling), `APScheduler` 3.x (separate job store, competes with Celery), `slowapi` (unmaintained cadence; rate limiting implemented in a small PG/Redis-backed module instead).

### Backend dev tooling

| Tool | Pin (start) | Evidence | Notes |
|---|---|---|---|
| uv | latest at Phase 1 | ASSUMED | Lockfile + venv management |
| ruff | 0.17.6 | V-REG | Lint + format |
| mypy | 2.4.1 | V-REG | **Selected type checker** (strict on `jobradar/` package). pyright 1.1.414 considered; mypy chosen because SQLAlchemy 2 and Pydantic both document first-class mypy support (ASSUMED, from prior knowledge). |
| pytest | 9.2.0 | V-REG | |
| pytest-asyncio | 1.5.0 | V-REG | |
| pytest-cov | 7.1.0 | V-REG | |
| testcontainers | 4.15.0 | V-REG | Real PostgreSQL in integration tests (not SQLite) |
| pip-audit | latest | ASSUMED | Dependency CVE audit in CI |

## Frontend (TypeScript)

| Package | Pin (start) | Peer / engine constraint read | Evidence | Notes |
|---|---|---|---|---|
| react / react-dom | 19.3.1 | react-dom peers react ^19.3.1 | V-REG | Spec: React 19 |
| typescript | **5.9.3** (or 6.0.3) | — | V-REG | **Not 7.0.** `typescript-eslint` 8.74.0 peers `typescript >=4.8.4 <6.1.0`, so TS 7.0.2 (latest) is incompatible with the linting stack. Start on 5.9.3; 6.0.x is allowed by the peer range and may be adopted after a CI check. RISK R-20. |
| vite | 8.4.0 | Node ^20.19 or ≥22.12 | V-REG | |
| @vitejs/plugin-react | 6.3.0 | peers vite ^8 | V-REG | |
| tailwindcss + @tailwindcss/vite | 4.3.5 | plugin peers vite ^5–^8 | V-REG | Tailwind v4 CSS-first config (`@theme` tokens) |
| shadcn (CLI) | 4.23.1 | Node ≥20.18.1 | V-REG | Copies components into repo; not a runtime dependency |
| radix-ui | 1.8.1 | peers react ≤^19 | V-REG | Primitives under shadcn/ui |
| lucide-react | 1.84.0 | peers react ^16.5–^19 | V-REG | Icons |
| react-router | 8.5.3 | peers react ≥19.2.7; Node ≥22.22 | V-REG | **Library ("declarative/data") mode, SPA only**, no SSR framework mode. |
| @tanstack/react-query | 5.108.4 | peers react ^18 or ^19 | V-REG | Server state |
| @tanstack/react-table | **8.21.3** (not 9.x) | v9.3.1 peers react ≥18 | V-REG | v9 became `latest` on 2026-08-04 (major API revision). shadcn/ui data-table recipe targets v8 (ASSUMED, from shadcn docs knowledge). Start on 8.21.3; evaluate v9 in Phase 5. ADR-011. |
| react-hook-form | 7.92.0 | peers react ≤^19 | V-REG | |
| zod | 4.6.7 | — | V-REG | Shared form + API response validation |
| @hookform/resolvers | 7.0.10 | peers zod ^3.25 or ^4, RHF ^7.55 | V-REG | Compatible with the zod 4 + RHF 7.92 pins |
| recharts | 3.11.3 | peers react ≤^19 | V-REG | |
| sonner | 2.0.8 | peers react ^18/^19 | V-REG | Toasts |
| @fontsource-variable/geist | 5.3.0 | — | V-REG | Self-hosted Geist (no external font CDN at runtime) |
| openapi-typescript | 7.13.0 | — | V-REG | Generates TS types from FastAPI OpenAPI |
| date-fns + @date-fns/tz | 4.4.0 | — | V-REG (date-fns) | IST/timezone display |
| tailwind-merge, class-variance-authority | 3.7.1, 0.7.1 | — | V-REG | shadcn conventions |

### Frontend dev tooling

| Tool | Pin (start) | Constraint | Evidence |
|---|---|---|---|
| eslint | 10.16.0 | Node ^20.19, ^22.13, ≥24 | V-REG |
| typescript-eslint | 8.74.0 | eslint ^8.57/^9/^10, TS <6.1 | V-REG |
| eslint-plugin-react-hooks | 7.1.1 | eslint ≤^10 | V-REG |
| prettier | 3.10.1 | — | V-REG |
| vitest | 5.1.2 | vite ^6.4/^7/^8 | V-REG |
| @testing-library/react | 16.3.3 | react ^18/^19 | V-REG |
| @testing-library/jest-dom | 8.0.0 | — | V-REG |
| jsdom | 31.0.1 | — | V-REG |
| msw | 3.0.8 | TS ≥5.9 | V-REG — used only for component tests, never presented as live data |
| @playwright/test | 1.65.1 | Node ≥20 | V-REG |
| pnpm | 10.x | — | ASSUMED |

## Compatibility matrix (constraints that actually bind)

| Constraint | Source | Consequence |
|---|---|---|
| python-telegram-bot 22.8 → `httpx<0.29` | PyPI `requires_dist` | Pin httpx 0.28.x project-wide; re-check on PTB upgrade. |
| typescript-eslint 8.74 → `typescript <6.1.0` | npm peerDependencies | Pin TS 5.9.3 (or 6.0.x); do not take TS 7. |
| react-router 8 → Node ≥22.22, React ≥19.2.7 | npm engines/peers | Build image uses Node 24; React 19.3.1. |
| Vitest 5 → Vite ^6.4–^8 | npm peers | Vite 8.4 OK. |
| @tailwindcss/vite 4.3.5 → Vite ^5–^8 | npm peers | OK. |
| @hookform/resolvers 7 → zod ^4 OK, RHF ≥7.55 | npm peers | OK. |
| FastAPI 0.165 / SQLAlchemy 2.1 / uvicorn 0.55 → Python ≥3.11 | PyPI | Python 3.12 OK. |
| google-genai 3.6 → Python ≥3.11 | PyPI | OK. |

## LLM providers (verified 2026-11-30; prices change — the app must never hard-code them)

| Provider | Example models / list price per 1M tokens (input / output) | Evidence | India availability |
|---|---|---|---|
| Anthropic | Claude Haiku 5.5 $0.10 / $0.50 (≤100K prompt); Claude Sonnet 5.5 $2 / $10; Claude Opus 5.5 $4 / $20 | Anthropic model table (cached 2026-11-03 in Anthropic's own SDK guidance) | ASSUMED: India is on Anthropic's supported-countries list; owner should confirm at signup. |
| OpenAI | gpt-5-nano $0.05 / $0.40; gpt-5-mini $0.25 / $2.00; gpt-5.4-mini $0.75 / $4.50; batch ≈ 50% | V-DOC developers.openai.com pricing page | ASSUMED available in India. |
| Google Gemini | gemini-3.1-flash-lite $0.25 / $1.50; gemini-3.5-flash $1.50 / $9.00; gemini-3.1-pro-preview $2 / $12; free tier exists but free-tier content **is used to improve Google products** | V-DOC ai.google.dev pricing page | ASSUMED available in India. |
| Local (Ollama, OpenAI-compatible) | $0 marginal; quality/speed depend on owner hardware | ASSUMED | n/a |

Privacy consequence: the free Gemini tier must not be used for resume/profile/email content (it is documented as used for product improvement). The adapter refuses to send `sensitivity=personal` payloads to any provider configured as `data_use=training_allowed`.
