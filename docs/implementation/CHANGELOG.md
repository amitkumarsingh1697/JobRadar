# Changelog

Changes per milestone of the v2 implementation. Earlier history: the v1 phase reports in [docs/](../) and merged PRs #1–#35.

## M0 — Repository readiness (6 Dec 2026)

### Added
- `JR_MODE` (`self_hosted` default, `saas`) and `JR_ENV` (`development`, `test`, `staging`, `production` default) settings.
- `jobradar config check` and start-up validation: `jobradar api` refuses to start on configuration errors; `saas` mode is refused until accounts and isolation exist (V2-1); SaaS production rules are checked now. Self-hosted problems are warnings only.
- `jobradar doctor` shows a "Config" line.
- `/readyz` also checks that the database schema is at the code's migration head (503 `dependency_unavailable` otherwise) and lists its checks.
- Synthetic personal-install builder for migration rehearsals (EB-002), `tests/fixtures/synthetic_instance.py`.
- CI: the whole backend suite also runs with `JR_MODE=saas`; docs validation; migration round trip; configuration check; `npm audit`; secret scanning.
- `backend/.env.example`, the developer guide and the implementation tracking documents in `docs/implementation/`.

### Changed
- The integration suite refuses a test database whose name does not contain `test` (it empties every table).
- JSON logs carry `mode` and `env`.

### Unchanged
- No database migration, no `/api/v1` change, no change to the self-hosted defaults or behaviour.
