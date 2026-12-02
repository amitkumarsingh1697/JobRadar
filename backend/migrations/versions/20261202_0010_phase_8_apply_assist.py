"""phase 8 apply assist: reviewed materials and apply-assist runs

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-02 18:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("material", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "apply_assist_run",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("resume_material_id", sa.UUID(), nullable=True),
        sa.Column("cover_letter_material_id", sa.UUID(), nullable=True),
        sa.Column("ats", sa.String(length=20), nullable=False),
        sa.Column("form_url", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("actor_kind", sa.String(length=20), nullable=False),
        sa.Column("filled", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("left_for_you", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("final_url", sa.Text(), nullable=True),
        sa.Column("screenshot_path", sa.String(length=300), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued','running','ready','needs_you','closed','failed')",
            name=op.f("ck_apply_assist_run_status"),
        ),
        sa.CheckConstraint(
            "ats IN ('greenhouse','lever','ashby')", name=op.f("ck_apply_assist_run_ats")
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_apply_assist_run_job_id_job"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["resume_material_id"],
            ["material.id"],
            name=op.f("fk_apply_assist_run_resume_material_id_material"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["cover_letter_material_id"],
            ["material.id"],
            name=op.f("fk_apply_assist_run_cover_letter_material_id_material"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_apply_assist_run")),
    )
    op.create_index("ix_apply_assist_run_job_id", "apply_assist_run", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_apply_assist_run_job_id", table_name="apply_assist_run")
    op.drop_table("apply_assist_run")
    op.drop_column("material", "reviewed_at")
