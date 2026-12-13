"""Your own eligibility verdict on a job (JR-P1-01)

* ``job_eligibility_override`` (user-owned, RLS): one row per person and job when the
  person has said "I can apply" (``eligible``) or "not for me" (``ineligible``), with an
  optional note. It wins over the matching verdict in lists and counts, and survives
  every re-run of the matching. Removing the row hands the job back to the matching.
  Every change is also written to ``audit_event``.

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-13 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "job_eligibility_override",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("verdict", sa.String(12), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("verdict IN ('eligible','ineligible')",
                           name=op.f("ck_job_eligibility_override_verdict")),
        sa.CheckConstraint("note IS NULL OR length(note) <= 500",
                           name=op.f("ck_job_eligibility_override_note_length")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_job_eligibility_override_user_id_app_user")),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="CASCADE",
                                name=op.f("fk_job_eligibility_override_job_id_job")),
        sa.PrimaryKeyConstraint("user_id", "job_id", name=op.f("pk_job_eligibility_override")),
    )  # fmt: skip
    op.create_index(
        "ix_job_eligibility_override_job_id", "job_eligibility_override", ["job_id"]
    )
    op.execute(sa.text('ALTER TABLE "job_eligibility_override" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        'CREATE POLICY user_isolation ON "job_eligibility_override" '
        f"USING ({SCOPE}) WITH CHECK ({SCOPE})"
    ))  # fmt: skip


def downgrade() -> None:
    op.drop_index("ix_job_eligibility_override_job_id", table_name="job_eligibility_override")
    op.drop_table("job_eligibility_override")
