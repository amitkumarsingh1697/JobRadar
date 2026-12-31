"""Saved answers, the application review and what was submitted (JR-P3-01, part 1).

Additive:
- ``application_answer``: answers to common form questions, in the user's own words.
- ``application_prep``: one application being prepared per job: documents chosen, answers
  written for this job, the form's own questions, and what exactly was approved.
- ``application.applied_via`` and ``applied_reference``: how it was sent and the
  confirmation number, recorded by the user.

Revision ID: 0033
Revises: 0032
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0033"
down_revision: str | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
VIA = "applied_via IN ('form','email','company_site','job_board','referral','other')"


def _ts(name: str, *, nullable: bool = False) -> sa.Column[sa.DateTime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable,
                     server_default=None if nullable else sa.func.now())  # fmt: skip


def _owner(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                   name=op.f(f"fk_{table}_user_id_app_user"))  # fmt: skip


def upgrade() -> None:
    op.add_column("application", sa.Column("applied_via", sa.String(20), nullable=True))
    op.add_column("application", sa.Column("applied_reference", sa.String(200), nullable=True))
    op.create_check_constraint(op.f("ck_application_applied_via"), "application", VIA)
    op.create_table(
        "application_answer",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("topic", sa.String(40), nullable=True),
        sa.Column("question", sa.String(500), nullable=False),
        sa.Column("question_key", sa.String(500), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("country_code", sa.CHAR(2), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        _owner("application_answer"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_answer")),
    )
    op.create_index("ix_application_answer_user_id", "application_answer", ["user_id"])
    op.create_index("ux_application_answer_question", "application_answer",
                    ["user_id", "question_key", sa.text("coalesce(country_code, '')")],
                    unique=True)  # fmt: skip
    op.create_table(
        "application_prep",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("resume_material_id", sa.UUID(), nullable=True),
        sa.Column("cover_letter_material_id", sa.UUID(), nullable=True),
        sa.Column("no_cover_letter", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("answers", postgresql.JSONB(), nullable=False,
                  server_default=sa.text("'{}'::jsonb")),
        sa.Column("questions", postgresql.JSONB(), nullable=True),
        _ts("questions_at", nullable=True),
        sa.Column("approved_fingerprint", sa.String(32), nullable=True),
        _ts("approved_at", nullable=True),
        _ts("updated_at"),
        _owner("application_prep"),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="CASCADE",
                                name=op.f("fk_application_prep_job_id_job")),
        sa.ForeignKeyConstraint(["resume_material_id"], ["material.id"], ondelete="SET NULL",
                                name=op.f("fk_application_prep_resume_material_id_material")),
        sa.ForeignKeyConstraint(
            ["cover_letter_material_id"], ["material.id"], ondelete="SET NULL",
            name=op.f("fk_application_prep_cover_letter_material_id_material")),
        sa.PrimaryKeyConstraint("user_id", "job_id", name=op.f("pk_application_prep")),
    )  # fmt: skip
    op.create_index("ix_application_prep_job_id", "application_prep", ["job_id"])
    op.execute(sa.text('ALTER TABLE "application_answer" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text('ALTER TABLE "application_prep" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "application_answer" USING ({SCOPE}) WITH CHECK ({SCOPE})'
    ))  # fmt: skip
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "application_prep" USING ({SCOPE}) WITH CHECK ({SCOPE})'
    ))  # fmt: skip


def downgrade() -> None:
    op.drop_table("application_prep")
    op.drop_table("application_answer")
    op.drop_constraint(op.f("ck_application_applied_via"), "application", type_="check")
    op.drop_column("application", "applied_reference")
    op.drop_column("application", "applied_via")
