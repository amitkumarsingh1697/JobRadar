"""Collection writes job lifecycle itself; the triggers step aside for it

Replaces the two 0016b trigger functions (no table or data change):

* ``job_lifecycle_sync`` no longer derives ``lifecycle_status`` from v1
  ``verification_state`` inside a transaction that set
  ``jobradar.lifecycle_writer = 'code'`` (``SET LOCAL`` / ``set_config(..., true)``).
  The collection pipeline sets it and moves lifecycle through
  ``domain/lifecycle.transition`` (J-1, J-2, stale window, reopen). Every other v1
  writer (manual intake, Telegram, Gmail) keeps the derivation until it moves too.
  Reopen counting and ``lifecycle_changed_at`` stay in the trigger for every writer.
* ``job_lifecycle_event`` stores the transaction's ``jobradar.source_run_id`` (when
  set) on the event, so a removal points at the complete fetch that proved it.

Revision ID: 0016e
Revises: 0016d
Create Date: 2026-12-08 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016e"
down_revision: str | None = "0016d"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENDED = "('removed_from_source','closed','expired')"
FROM_VERIFICATION = """CASE NEW.verification_state
    WHEN 'verified_open' THEN 'open_verified'
    WHEN 'likely_open' THEN 'open_unverified'
    WHEN 'unverified' THEN 'open_unverified'
    WHEN 'temporarily_unavailable' THEN 'stale'
    WHEN 'restricted' THEN 'restricted'
    WHEN 'closed' THEN 'closed' END"""


def _sync(code_owned: bool) -> str:
    guard = (
        "\n       AND coalesce(current_setting('jobradar.lifecycle_writer', true), '') <> 'code'"
        if code_owned
        else ""
    )
    return f"""
CREATE OR REPLACE FUNCTION job_lifecycle_sync() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.lifecycle_status IS NULL THEN
            NEW.lifecycle_status := {FROM_VERIFICATION};
        END IF;
        NEW.lifecycle_changed_at := coalesce(NEW.lifecycle_changed_at, now());
        RETURN NEW;
    END IF;
    IF NEW.verification_state IS DISTINCT FROM OLD.verification_state
       AND NEW.lifecycle_status IS NOT DISTINCT FROM OLD.lifecycle_status{guard} THEN
        NEW.lifecycle_status := {FROM_VERIFICATION};
    END IF;
    IF NEW.lifecycle_status IS DISTINCT FROM OLD.lifecycle_status THEN
        NEW.lifecycle_changed_at := now();
        IF OLD.lifecycle_status IN {ENDED}
           AND NEW.lifecycle_status IN ('open_verified', 'open_unverified') THEN
            NEW.reopened_count := OLD.reopened_count + 1;
        END IF;
    END IF;
    RETURN NEW;
END $$
"""


def _event(with_run: bool) -> str:
    run = (
        "nullif(current_setting('jobradar.source_run_id', true), '')::uuid" if with_run else "NULL"
    )
    return f"""
CREATE OR REPLACE FUNCTION job_lifecycle_event() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO job_event (job_id, kind, to_status, source_run_id, detail)
        VALUES (NEW.id, 'created', NEW.lifecycle_status, {run},
                jsonb_build_object('verification_state', NEW.verification_state));
    ELSIF NEW.lifecycle_status IS DISTINCT FROM OLD.lifecycle_status THEN
        INSERT INTO job_event (job_id, kind, from_status, to_status, source_run_id, detail)
        VALUES (NEW.id,
                CASE WHEN OLD.lifecycle_status IN {ENDED}
                      AND NEW.lifecycle_status IN ('open_verified', 'open_unverified')
                     THEN 'reopened' ELSE 'lifecycle_changed' END,
                OLD.lifecycle_status, NEW.lifecycle_status, {run},
                jsonb_build_object('verification_state', NEW.verification_state));
    END IF;
    RETURN NULL;
END $$
"""  # noqa: S608 (constant SQL)


def upgrade() -> None:
    op.execute(sa.text(_sync(code_owned=True)))
    op.execute(sa.text(_event(with_run=True)))


def downgrade() -> None:
    op.execute(sa.text(_sync(code_owned=False)))
    op.execute(sa.text(_event(with_run=False)))
