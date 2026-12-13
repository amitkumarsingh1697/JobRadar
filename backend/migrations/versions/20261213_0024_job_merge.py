"""Reviewed duplicate merges (M5.4c; PRD-JOB-006/007, DEDUPLICATION §5).

Additive:
- ``job.merged_into_id`` / ``job.merged_at``: a job an operator merged into another one.
  The row is kept (links and history still resolve); lists hide it.
- ``jobradar_merge_user_rows(loser, survivor)``: moves every person's saved state and
  applications from the merged job to the survivor. It runs as the tables' owner
  (SECURITY DEFINER) because an operator's connection only sees their own rows under
  row-level security. Nothing is deleted: when a person already has an application on
  the survivor, the one on the merged job stays where it is.

Revision ID: 0024
Revises: 0023
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE OR REPLACE FUNCTION jobradar_merge_user_rows(loser uuid, survivor uuid)
RETURNS integer
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    moved integer;
BEGIN
    -- Saved jobs stay saved on the survivor.
    INSERT INTO job_match (user_id, job_id, user_state, seen_at)
    SELECT user_id, survivor, 'saved', seen_at FROM job_match
    WHERE job_id = loser AND user_state = 'saved'
    ON CONFLICT (user_id, job_id) DO UPDATE SET user_state = 'saved'
    WHERE job_match.user_state IN ('new', 'seen');

    -- Applications move unless the person already tracks the survivor.
    CREATE TEMP TABLE IF NOT EXISTS jobradar_merge_movers (user_id uuid) ON COMMIT DROP;
    DELETE FROM jobradar_merge_movers;
    INSERT INTO jobradar_merge_movers
    SELECT a.user_id FROM application a
    WHERE a.job_id = loser
      AND NOT EXISTS (SELECT 1 FROM application s
                      WHERE s.user_id = a.user_id AND s.job_id = survivor);
    UPDATE application SET job_id = survivor
    WHERE job_id = loser AND user_id IN (SELECT user_id FROM jobradar_merge_movers);
    GET DIAGNOSTICS moved = ROW_COUNT;
    UPDATE application_event SET job_id = survivor
    WHERE job_id = loser AND user_id IN (SELECT user_id FROM jobradar_merge_movers);
    UPDATE material SET job_id = survivor
    WHERE job_id = loser AND user_id IN (SELECT user_id FROM jobradar_merge_movers);
    UPDATE apply_assist_run SET job_id = survivor
    WHERE job_id = loser AND user_id IN (SELECT user_id FROM jobradar_merge_movers);
    UPDATE email_message SET job_id = survivor
    WHERE job_id = loser AND user_id IN (SELECT user_id FROM jobradar_merge_movers);
    RETURN moved;
END
$$
"""


def upgrade() -> None:
    op.add_column("job", sa.Column("merged_into_id", sa.UUID(), nullable=True))
    op.add_column("job", sa.Column("merged_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(op.f("fk_job_merged_into_id_job"), "job", "job",
                          ["merged_into_id"], ["id"], ondelete="SET NULL")  # fmt: skip
    op.create_index("ix_job_merged_into_id", "job", ["merged_into_id"],
                    postgresql_where=sa.text("merged_into_id IS NOT NULL"))  # fmt: skip
    op.execute(sa.text(FUNCTION))


def downgrade() -> None:
    op.execute(sa.text("DROP FUNCTION IF EXISTS jobradar_merge_user_rows(uuid, uuid)"))
    op.drop_index("ix_job_merged_into_id", table_name="job")
    op.drop_constraint(op.f("fk_job_merged_into_id_job"), "job", type_="foreignkey")
    op.drop_column("job", "merged_at")
    op.drop_column("job", "merged_into_id")
