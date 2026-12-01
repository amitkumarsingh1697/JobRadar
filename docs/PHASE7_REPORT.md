# Phase 7 report: hardening

**Status:** built and tested. Backups are deployed on the owner's Mac with Phase 7a; the
health check and housekeeping ship with Phase 7b.

## What was built

| Area | What it does | Where |
|---|---|---|
| Encrypted backups | Nightly at 2:30 AM: `pg_dump` plus the owner's materials and profile, packed and sealed with AES-256-GCM under the data key. Files are mode 600 in a 700 folder. 7 daily, 4 weekly and 6 monthly backups are kept. | `application/backups.py`, `infrastructure/pgtools.py` |
| Restore test | Every nightly backup is restored into a throwaway database, and its schema revision and row counts are compared with the manifest. The throwaway database is then dropped. A failure is sent to Telegram. | `BackupService.verify` |
| Restore | `jobradar backup restore <file> --i-understand` replaces the database in one transaction. It restores files only under `materials/` and `profile/` (never `secrets/`, never outside the data folder). | `BackupService.restore` |
| Health check | `jobradar doctor` checks the database and migration level, the data key and its file permissions, the web server, schedules (overdue or failing), backup age and the last restore test, Telegram, Gmail, Ollama and the model, and free disk. It only reads and exits 1 on any FAIL. | `application/doctor.py` |
| Retention | Transient data is purged before every nightly backup and on demand (`jobradar purge`). The table is below. | `application/retention.py` |
| Log redaction | Google OAuth access tokens, refresh tokens, client secrets and authorization codes are now masked in every log line, in addition to Telegram tokens, bearer tokens, `*token=`/`*secret=`/`*password=` values, passwords in URLs, emails and phone numbers. Error text from background jobs is redacted even when it is JobRadar's own wording, since it can quote tool output. | `observability/logging.py`, `application/worker.py` |

### Retention

| Data | Kept for |
|---|---|
| Raw source payloads | 30 days |
| Email excerpts | 30 days (then only the classification and metadata stay) |
| Cached local model answers | until they expire (30 days) |
| Sent, failed or expired Telegram messages | 30 days (pending ones are never dropped) |
| Telegram pairing codes | 7 days |
| Schedule history | 90 days |
| Web sessions | until they expire |
| Backups | 7 daily, 4 weekly, 6 monthly |

The owner's own records are kept until the owner deletes them: jobs, applications and
their history, materials, profile, preferences, exports and the audit trail.

## Security review

Checked in this phase:

- **Secrets at rest.** The Telegram token, the Gmail client and the Gmail refresh token are sealed with the data key, each under its own associated-data label, so one cannot be swapped for another. The data key itself is never in the database, in a backup, or in Git.
- **Secrets in output.** Errors from pg_dump, Telegram, Google OAuth and Gmail are built without tokens and checked by tests. Log redaction now covers the Google token formats. Uvicorn access logs stay off.
- **Subprocesses.** pg_dump and pg_restore get a fixed argument list (no shell). Database, user and container names are validated, and the password goes only through the environment.
- **Backup files.** They are refused unless they start with JobRadar's header. A damaged or tampered file fails the GCM check before anything is restored, and a backup sealed with another key is reported as such. Backup names are validated against path tricks.
- **Gmail.** Only the `gmail.readonly` scope is accepted, and a grant with broader Gmail scopes is refused and revoked. The client only sends GET requests. Message ids are validated before any request.
- **Dependencies.** `pip-audit` reports no known vulnerabilities (also run in CI on every PR).
- **Static checks.** ruff (including the bandit `S` rules), mypy strict and the import-linter boundaries all pass.

No known critical issues remain.

## Deviations from the plan

- **The data key is used for backups instead of `age`.** The key already exists on the Mac, is backed up by the owner, and needs no extra tool. Restoring needs the same key file.
- **The CI runner's PostgreSQL client was newer than the server.** pg_dump 17 writes a setting that PostgreSQL 16 rejects on restore. JobRadar now asks the server for its version and uses the database container's own tools when the local client differs, or says exactly what to install. CI installs the version 16 client.
- **Not done in this phase:**
  - metrics and dashboards (not useful for a single user; `doctor` covers the need);
  - Tailscale and fresh-server guide verification (the owner runs JobRadar on the Mac only; the guide stays as written);
  - extra API rate limits (sign-in is already rate limited, and the API only listens on 127.0.0.1).

## Owner steps

1. Keep a private copy of `data/secrets/data_key`, for example in a password manager. Without it the backups cannot be opened.
2. Now and then, copy `data/backups/` to another disk. A backup on the same disk does not survive a disk failure.
3. Run `uv run jobradar doctor` when something looks off.

## Tests

- 11 backup tests run against real PostgreSQL and pg_dump. They cover encryption, privacy, damage, the wrong key, foreign files, names, a restore round trip, path escapes, pruning, the docker command shape, password-free errors, the nightly schedule and the client-version choice.
- 18 doctor tests: every check, both healthy and broken, plus the CLI exit codes.
- 2 retention tests: only expired data is removed, the operation is idempotent, and housekeeping runs before the backup.
- 10 new redaction tests.
