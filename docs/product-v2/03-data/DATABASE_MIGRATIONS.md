# Database Migrations — from head `0010` to the v2 schema

> Framework: **Alembic 1.20** (already in the repo: `backend/alembic.ini`, `backend/migrations/`, revisions `0001`…`0010`, short numeric revision ids, `alembic check` in CI). No new framework is introduced. All examples follow the file layout of `20261202_0010_phase_8_apply_assist.py`.
> Status: **0011 and 0012 implemented** (M1.3, see §9 for how the code differs from the plan below); 0013 onward **proposed**.

## 1. Principles

1. **Expand → migrate → contract.** New columns/tables are added nullable or with defaults (expand), data is backfilled in the same or a following revision, code switches over, and old columns are dropped only in a later release (contract, `0022`).
2. **Existing self-hosted data is never deleted or rewritten lossily.** Amit's database is the only production database today. Every revision is tested against a copy of a realistic self-hosted database (fixture dump built from the integration-test fixtures plus a synthetic 20k-job dataset) — see TEST_PLAN `TC-MIG-*`.
3. **Each revision is reversible** (`downgrade()` restores the previous shape and data) except `0022` (contract), whose downgrade re-creates the columns and repopulates them from `job_match`.
4. **One transaction per revision** for metadata changes; large backfills run in batches of 5,000 rows inside the revision with progress logging (self-hosted volumes are < 100k rows, so this completes in seconds); SaaS has no pre-existing data.
5. **Indexes on large existing tables** are created `CONCURRENTLY` in their own revision with `op.get_context().autocommit_block()`.
6. **Backup first.** `jobradar db upgrade` refuses to run a v2 migration unless a verified backup newer than 24 h exists (`jobradar backup create` + verify), or `--i-have-a-backup` is passed. This reuses Phase 7 backups.

## 2. Migration order

| Rev | Name | Kind | Contents | Depends on code change? |
|---|---|---|---|---|
| 0011 | `identity_foundation` | expand | `app_user`, `user_identity`, `email_token`, `user_consent`; backfill one `app_user` from `owner_account` (+ identity with the same scrypt hash); `web_session.user_id` nullable + backfill; `api_idempotency` | No (old code ignores new tables) |
| 0012 | `user_scope_expand` | expand | Add nullable `user_id` to every table listed as U in DATA_MODEL §14 that already exists; backfill with the owner's id | No |
| 0013 | `user_scope_enforce` | enforce | `NOT NULL`, FKs `ON DELETE CASCADE`, replace global uniques with per-user uniques (`preference_revision`, `profile_revision`, `telegram_link`), drop singleton CHECK on `gmail_account` (unique `user_id` instead); indexes on `user_id`; DB roles `jobradar_app` (NOBYPASSRLS) and `jobradar_platform`; **RLS enabled with the owner policy on every U table that exists** | **Yes**: services must write `user_id` |
| 0014 | `target_vocabulary` | rename | Table renames of ADR-V2-019 + constraint/index renames to the naming convention | **Yes**: ORM classes renamed in the same release |
| 0015 | `source_governance` | expand | `employer_source` new columns, `source_provider` new columns, `source_permission_review`, `source_run`, `source_health_event`, `task` (durable queue), `host_rate`; backfill statuses (§4) | Yes |
| 0016 | `job_split` | expand | `job_match`, `job_match_score` (from `job_score`), `job.lifecycle_status` + `job_event`; `application` reshape (`id`, `stage`, `outcome`) | Yes |
| 0017 | `job_enrichment` | expand | `job_location`, `job_remote_eligibility`, `job_compensation`, `fx_rate`, `job_skill`, `job_role_mapping`, `skill*`, `role_*`, `country`, `geo_region*`; seed reference data; backfill locations and compensation from `job.locations` / `job.salary` | Yes. Shipped as 0017a (compensation, FX), 0017b (geography, locations) and 0017c (taxonomy, skills, `job_skill`, `job_role_mapping`) |
| 0018 | `candidate_intelligence` | expand | `resume`, `resume_extraction`, `candidate_*`, `user_location_preference`, `user_search_preference`, `user_employer_preference`; backfill from current preferences (§5) | Yes |
| 0019 | `search` | expand | `saved_search`, `pg_trgm` extension, generated `job.search_tsv` + GIN (concurrently); a guard that fails the upgrade if any U table lacks RLS | Yes |
| 0020 | `delivery` | expand | `search_schedule`, `notification_preference`, `notification` new columns, `notification_item`, `telegram_update`, `job_report`, `employer_suggestion` | Yes |
| 0021 | `saas_accounts` | expand | `cost_entry`, `plan` (seeded, incl. `beta`), `subscription`, `usage_record`, `usage_counter`, `data_export_request`, `account_deletion_request`; self-hosted user gets plan `self_hosted` | Yes |
| 0022 | `contract_job_user_columns` | contract | Drop `job.eligibility`, `eligibility_reasons`, `india_eligibility`, `location_tier`, `priority`, `current_score_id`, `review_state`, `verification_state`; drop `owner_account` | Only after one release with no readers |

Ordering rules: every revision after 0013 that creates a user-owned table enables RLS and its policy in the same revision; 0013 must follow a release where all writers set `user_id`; 0014 must ship with the renamed ORM; 0022 ships at least one release after 0016 and after `grep` + a CI test prove no code reads the dropped columns (`TC-MIG-07`).

## 3. Example: 0011 identity foundation

```python
"""v2 identity foundation: app_user, user_identity, email_token, user_consent

Revision ID: 0011
Revises: 0010
Create Date: 2027-01-10 10:00:00
"""

from collections.abc import Sequence
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.create_table(
        "app_user",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("display_name", sa.String(120), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column("role", sa.Text(), nullable=False, server_default="user"),
        sa.Column("locale", sa.String(10), nullable=False, server_default="en"),
        sa.Column("timezone", sa.String(64), nullable=False, server_default="UTC"),
        sa.Column("country_code", sa.CHAR(2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('active','pending_verification','suspended','deletion_requested','deleted')",
            name=op.f("ck_app_user_status"),
        ),
        sa.CheckConstraint("role IN ('user','support','admin')", name=op.f("ck_app_user_role")),
    )
    op.create_index("ux_app_user_email", "app_user", ["email"], unique=True)
    op.create_table(
        "user_identity",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("app_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("totp_secret_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("provider", "subject"),
        sa.CheckConstraint("provider IN ('password','google')", name=op.f("ck_user_identity_provider")),
    )
    # ... email_token and user_consent omitted for brevity (DATA_MODEL §2) ...

    # Backfill: the self-hosted owner becomes the first app_user. Same password hash, so
    # Amit signs in exactly as before. Timezone keeps the existing schedule default.
    conn = op.get_bind()
    owner = conn.execute(sa.text("SELECT username, password_hash FROM owner_account WHERE id = 1")).first()
    if owner is not None:
        uid = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO app_user (id, email, display_name, status, role, timezone, email_verified_at)"
                " VALUES (:id, :email, :name, 'active', 'admin', 'Asia/Kolkata', now())"
            ),
            {"id": uid, "email": f"{owner.username}@localhost", "name": owner.username},
        )
        conn.execute(
            sa.text(
                "INSERT INTO user_identity (id, user_id, provider, subject, password_hash)"
                " VALUES (:id, :uid, 'password', :subject, :hash)"
            ),
            {"id": uuid.uuid4(), "uid": uid, "subject": f"{owner.username}@localhost", "hash": owner.password_hash},
        )
    op.add_column("web_session", sa.Column("user_id", sa.UUID(), nullable=True))
    op.execute("UPDATE web_session SET user_id = (SELECT id FROM app_user ORDER BY created_at LIMIT 1)")


def downgrade() -> None:
    op.drop_column("web_session", "user_id")
    op.drop_table("user_identity")
    op.drop_index("ux_app_user_email", table_name="app_user")
    op.drop_table("app_user")
    # owner_account was never modified, so the old sign-in still works after downgrade.
```

Self-hosted sign-in after 0011: the web login keeps accepting the **username** (the login form maps a bare username to `<username>@localhost` in `self_hosted` mode), so nothing changes for Amit.

## 4. Example: 0015 source governance backfill (no invented permissions)

```python
def upgrade() -> None:
    # ... add columns: status, permission_status, refresh_minutes, next_due_at, health, ...
    # Provider-level permission comes ONLY from the recorded feasibility review
    # (docs/SOURCE_FEASIBILITY.md, stored as source.feasibility + terms_checked_at).
    op.execute("""
        UPDATE source_provider
           SET permission_status = CASE
                 WHEN feasibility IN ('go','go_verify') AND terms_checked_at IS NOT NULL
                   THEN 'documented_public_api'
                 ELSE 'unknown' END
    """)
    op.execute("""
        INSERT INTO source_permission_review
               (id, scope, provider_key, decision, evidence_urls, notes, reviewer_id, reviewed_at, expires_at)
        SELECT gen_random_uuid(), 'provider', key, permission_status, '{}',
               'Migrated from SOURCE_FEASIBILITY.md review (v1). Re-review required within 90 days.',
               NULL, coalesce(terms_checked_at, now()), coalesce(terms_checked_at, now()) + interval '90 days'
          FROM source_provider WHERE permission_status <> 'unknown'
    """)
    # Employer boards: verified + enabled boards that the owner approved stay collectable,
    # so the self-hosted instance keeps collecting exactly what it collects today.
    op.execute("""
        UPDATE employer_source es
           SET status = CASE es.verification_status
                          WHEN 'verified' THEN 'active'
                          WHEN 'unverified' THEN 'proposed'
                          WHEN 'failed' THEN 'degraded'
                          ELSE 'rejected' END,
               permission_status = 'unknown',          -- employer-level: not assessed yet
               refresh_minutes = 360
    """)
```

> **As built (M2.1):** existing providers are flagged `needs_legal_review` rather than `documented_public_api` (EB-021: nothing is SaaS-approved without counsel), `failed` boards become `paused`, and `task` and `host_rate` arrive with 0016c (M2.3a), `source_run` and `source_health_event` with 0016d (M2.3b, plus `run_id` and `previous_count`); 0015b was renumbered because 0016a/b merged first. See [IMPLEMENTATION_STATUS §10](../../implementation/IMPLEMENTATION_STATUS.md#10-m21--source-governance-migration-0015) and [§13](../../implementation/IMPLEMENTATION_STATUS.md#13-m23a--durable-task-queue-migration-0016c).

Effective permission = provider permission when the employer-level value is `unknown` **and** the deployment is `self_hosted` (personal use, same as today); in `saas` an employer-level review is required before collection (SOURCE_GOVERNANCE §3). This rule lives in code (`SourcePolicy.collectable()`), not in data, so no permission is fabricated in the database.

> **As built (M2.2a):** 0016 is split. 0016a keys `application` per user (`id`, unique `(user_id, job_id)`) and makes `application_event.idempotency_key` unique per user; 0016b brings lifecycle (`job_event`, trigger-derived from v1 verification until M2.3) and `job_match` (backfilled for the owner, dual-written); `job_score` keeps its name, and application stage/outcome waits for M4. See [IMPLEMENTATION_STATUS §11–§12](../../implementation/IMPLEMENTATION_STATUS.md#11-m22a--applications-per-user-migration-0016a).

## 5. Example: 0016 job split backfill

```sql
-- job_match for the single self-hosted user, from the columns that move off job
INSERT INTO job_match (user_id, job_id, eligibility, eligibility_reasons, geo_eligibility,
                       relevance, coverage, preference_fit, rank_score, band, confidence,
                       role_family_ids, scoring_version, profile_version, prefs_revision,
                       computed_at, first_matched_at, user_state)
SELECT :owner, j.id,
       CASE j.eligibility WHEN 'eligible' THEN 'eligible' WHEN 'rejected' THEN 'ineligible'
                          WHEN 'uncertain' THEN 'unknown' ELSE 'unknown' END,
       j.eligibility_reasons,
       CASE j.india_eligibility WHEN 'confirmed' THEN 'eligible' WHEN 'likely' THEN 'likely_eligible'
                                WHEN 'excluded' THEN 'ineligible' ELSE 'unknown' END,
       s.fitness, coalesce(s.fitness_coverage, 0), coalesce(s.priority, 0), coalesce(j.priority, 0),
       CASE WHEN s.fitness >= 80 THEN 'strong' WHEN s.fitness >= 65 THEN 'good'
            WHEN s.fitness >= 50 THEN 'partial' ELSE 'weak' END,
       coalesce(s.confidence, 'low'), '{}', coalesce(s.scoring_version, 'v1'), 0,
       coalesce(s.prefs_revision, 0), coalesce(s.computed_at, now()), j.first_seen_at,
       CASE j.review_state WHEN 'dismissed' THEN 'dismissed' WHEN 'seen' THEN 'seen' ELSE 'new' END
  FROM job j LEFT JOIN job_score s ON s.id = j.current_score_id;

-- lifecycle from verification_state (CANONICAL_DEFINITIONS §3)
UPDATE job SET lifecycle_status = CASE verification_state
    WHEN 'verified_open' THEN 'open_verified'
    WHEN 'likely_open' THEN 'open_unverified'
    WHEN 'unverified' THEN 'open_unverified'
    WHEN 'temporarily_unavailable' THEN 'stale'
    WHEN 'restricted' THEN 'restricted'
    WHEN 'closed' THEN 'closed' END,
  lifecycle_changed_at = coalesce(verification_checked_at, last_seen_at);
```

Validation inside the revision (raises and rolls back on mismatch):

```python
counts = conn.execute(sa.text("""
    SELECT (SELECT count(*) FROM job) AS jobs,
           (SELECT count(*) FROM job_match) AS matches,
           (SELECT count(*) FROM job WHERE lifecycle_status IS NULL) AS missing_status
""")).one()
if counts.jobs != counts.matches or counts.missing_status:
    raise RuntimeError(f"0016 backfill mismatch: {counts}")
```

Application reshape uses the mapping in CANONICAL_DEFINITIONS §9; every old status is preserved verbatim in `application_event.note = 'migrated from status=<old>'` so the mapping is auditable and reversible.

## 6. Data validation checklist (run by `jobradar db verify-v2`)

| Check | Rule |
|---|---|
| Row conservation | For every pre-existing table: row count before = after (renames, column adds) |
| Ownership | No U table row with `user_id IS NULL` after 0013 |
| Job ↔ match | Self-hosted: `count(job_match) = count(job)` after 0016 |
| Applications | Every old `application.status` appears in a migration event note; no application lost |
| Lifecycle | No `job.lifecycle_status` null; no job moved to `closed` that was not `closed` before |
| Sources | Every source enabled before 0015 is collectable after it in `self_hosted` |
| Telegram | The linked chat before 0013 is still the linked chat after 0014 |
| Sign-in | Owner password hash identical before/after |

## 7. Rollback strategy

- **Per revision:** `alembic downgrade -1` restores shape and data for 0011–0021 (each `downgrade()` is tested by `TC-MIG-03`).
- **Release rollback:** application code for release N supports schema N and N−1 for expand revisions (new columns nullable / ignored), so code can roll back without a schema rollback.
- **Contract (0022):** only applied after a full release cycle; downgrade re-creates and repopulates columns from `job_match` for the owner user.
- **Disaster path:** restore the pre-upgrade backup (`jobradar backup restore`), which is mandatory before upgrade (§1.6).

## 8. Index creation strategy

- New tables: indexes created with the table.
- Existing large tables (`job`, `job_source_record`, `verification_check`): separate revisions with `CREATE INDEX CONCURRENTLY` in an autocommit block; failed concurrent builds leave `INVALID` indexes, which the next revision drops and recreates (`DROP INDEX CONCURRENTLY IF EXISTS`).
- RLS policies are added after indexes on `user_id` exist (policy predicates must be indexable).

## 9. Zero-downtime considerations (SaaS)

SaaS starts on the v2 schema, so there is no legacy SaaS data. After launch, all migrations follow expand/contract with backwards-compatible code, `lock_timeout = '5s'` and `statement_timeout` set per migration, and no table rewrites on tables > 1M rows (use `ADD COLUMN … NULL` and backfill in batches outside the migration via a `maintenance` task).

## 9. As implemented (M1.3)

| Revision | Difference from the plan | Why |
|---|---|---|
| 0011 | The owner's `app_user.timezone` comes from the owner's first schedule (fallback `UTC`), not a fixed `Asia/Kolkata` | DEC-04: nothing hard-coded for one country; the schedules already record the owner's zone |
| 0011 | `web_session` also gains `ip_prefix`, its FK to `app_user` (`ON DELETE CASCADE`) and index `(user_id, expires_at)` now; `user_id` stays nullable until 0013 | The FK is safe on an expand step (every value is backfilled or NULL) and saves a step in 0013 |
| 0011 | `owner_account` stays the sign-in source of truth; the code mirrors every password change, hash upgrade and rename into `app_user` / `user_identity` in the same transaction | A release rollback to code that only knows `owner_account` loses nothing (§7). Sign-in reads `user_identity` from M1.5 |
| 0011 | Status, role, provider, purpose and kind columns are `varchar(n)` + `CHECK` | Matches the existing column convention and `alembic check` |
| 0012 | `telegram_link` gets no `user_id` here | Its `user_id` already holds the Telegram user id (bigint); it is renamed to `telegram_user_id` with the table rename in 0014, which adds the owner column |
| 0012 | `company_decision.user_id` is set for decisions by a person (`web`, `cli`, `telegram`); system decisions stay NULL. `audit_event` gains `user_id`, `actor_user_id` (backfilled for person actors), `ip_prefix`, `request_id`. `llm_call.user_id` stays NULL for history | DATA_MODEL §7, §13: registry decisions and global work have no owner; past model calls cannot be told apart reliably |
| both | `jobradar db upgrade` refuses to take an existing database past 0011 without a backup taken and verified within 24 h, unless `--i-have-a-backup` (§1.6, TC-MIG-06). A new, empty database is not affected | |

0013 repeats the 0012 backfill before it sets `NOT NULL`, so rows written by code between the two releases are covered.

### As implemented (M1.4a)

| Revision | Difference from the plan | Why |
|---|---|---|
| 0013 | RLS is enabled but **not forced**, and the migration creates no `jobradar_app` role | Forced RLS also binds the tables' owner, which broke `pg_dump` backups and would silently filter later data migrations. Owners, superusers and `BYPASSRLS` roles bypass RLS; the SaaS app connects as a role that owns nothing, which `jobradar doctor` ("Data isolation") checks |
| 0013 | Policy `user_isolation`: `user_id = nullif(current_setting('app.user_id', true), '')::uuid` for `USING` and `WITH CHECK` on the 15 user-owned tables; identity tables (`app_user`, `user_identity`, `web_session`, `email_token`) have none | No setting means no rows (fail closed). Sign-in must find a user before any scope exists |
| 0013 | Per-user uniques: `(user_id, revision)` on preference and profile revisions, one current preference and one approved profile per user, `(user_id, company_id, scoring_version, prefs_revision)` on company scores. Other global uniques (`notification.dedupe_key`, `email_message.provider_id`, `application_event.idempotency_key`, `material.cache_key`, `application` keyed by `job_id`) stay for now | Those tables are rebuilt per user in 0016 or belong to self-hosted-only features (KNOWN_ISSUES KI-10) |
| 0013 | If personal data exists but no user does, a placeholder owner `owner@localhost` is created; setting the web password adopts it. The self-hosted bootstrap does the same on an empty install | Every user-owned row needs an owner before `NOT NULL` |
| 0013 | Downgrade restores 0012's shape; it fails if two users own rows that a global unique would collide on | Downgrading past here is only meaningful with one user |

### As implemented (M1.4b)

| Revision | Difference from the plan | Why |
|---|---|---|
| 0014 | Only table, constraint, index and sequence names change; ORM class names and columns such as `company_id` keep the old words | Renaming identifiers across the code base is a large mechanical change with no user value; they follow as M2/M3 rewrite each module |
| 0014 | `telegram_account.user_id` becomes `telegram_user_id`; a new `user_id` names the owner, with RLS; partial uniques allow one active link per user and per Telegram account | The Telegram id was stored as `user_id` before users existed (0012 note) |
| `db verify-v2` | Row conservation compares with the newest backup taken at an older schema (the one `db upgrade` insisted on) and allows growth, since the server keeps collecting after the restart. Checks for 0015/0016 report "not yet applicable" | |

### As implemented (M1.5a)

| Revision | Difference from the plan | Why |
|---|---|---|
| 0014a | Not in the plan: `auth_failure` (id, key, at) with indexes on `(key, at)` and `at`; rows older than an hour are deleted on each write | Failed sign-ins must be counted across processes in SaaS (AUTH review F-4). A platform table: keys are an IP prefix and an account hash, no `user_id`, no RLS |

`app.user_id` is set by `infrastructure/db/scope.py` at the start of every transaction on an app engine (ORM and Core). Alembic uses its own engine, so migrations run unscoped as the owner and are not filtered.
