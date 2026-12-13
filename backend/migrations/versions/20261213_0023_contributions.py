"""Employer suggestions and job reports (M5.4b; PRD-EMP-002, PRD-JOB-009, PRD-ADMIN-004).

Additive. Both tables are user-contributed global data (DATA_MODEL §15): a person sees
their own rows, an operator reviews all of them, so they are scoped in code rather than
by row-level security. ``user_id`` is cleared when the account is erased.

- ``employer_suggestion``: an employer or careers URL a person asks us to add.
- ``job_report``: a person reports wrong or outdated information on a job.

Revision ID: 0023
Revises: 0022
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023"
down_revision: str | None = "0022"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")


def upgrade() -> None:
    op.create_table(
        "employer_suggestion",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("employer_name", sa.String(200), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("employer_id", sa.UUID(), nullable=True),
        sa.Column("review_note", sa.String(500), nullable=True),
        sa.Column("reviewed_by", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.CheckConstraint("status IN ('pending','accepted','duplicate','rejected')",
                           name=op.f("ck_employer_suggestion_status")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="SET NULL",
                                name=op.f("fk_employer_suggestion_user_id_app_user")),
        sa.ForeignKeyConstraint(["employer_id"], ["employer.id"], ondelete="SET NULL",
                                name=op.f("fk_employer_suggestion_employer_id_employer")),
        sa.ForeignKeyConstraint(["reviewed_by"], ["app_user.id"], ondelete="SET NULL",
                                name=op.f("fk_employer_suggestion_reviewed_by_app_user")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_employer_suggestion")),
    )  # fmt: skip
    op.create_index("ix_employer_suggestion_status_created_at", "employer_suggestion",
                    ["status", "created_at"])  # fmt: skip
    op.create_index("ix_employer_suggestion_user_id_created_at", "employer_suggestion",
                    ["user_id", "created_at"])  # fmt: skip
    op.create_table(
        "job_report",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("note", sa.String(1000), nullable=True),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("resolution_note", sa.String(500), nullable=True),
        sa.Column("resolved_by", sa.UUID(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.CheckConstraint(
            "kind IN ('closed','wrong_location','wrong_salary','wrong_employer','duplicate',"
            "'spam','other')", name=op.f("ck_job_report_kind")),
        sa.CheckConstraint("status IN ('open','confirmed','rejected')",
                           name=op.f("ck_job_report_status")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="SET NULL",
                                name=op.f("fk_job_report_user_id_app_user")),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="CASCADE",
                                name=op.f("fk_job_report_job_id_job")),
        sa.ForeignKeyConstraint(["resolved_by"], ["app_user.id"], ondelete="SET NULL",
                                name=op.f("fk_job_report_resolved_by_app_user")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_report")),
    )  # fmt: skip
    op.create_index("ix_job_report_status_created_at", "job_report", ["status", "created_at"])
    op.create_index("ix_job_report_user_id_created_at", "job_report", ["user_id", "created_at"])
    op.create_index("ux_job_report_open", "job_report", ["user_id", "job_id", "kind"],
                    unique=True, postgresql_where=sa.text("status = 'open'"))  # fmt: skip


def downgrade() -> None:
    op.drop_table("job_report")
    op.drop_table("employer_suggestion")
