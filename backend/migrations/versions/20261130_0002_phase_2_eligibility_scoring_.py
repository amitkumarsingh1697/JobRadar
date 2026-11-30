"""phase 2 eligibility scoring verification tracker

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-30 19:39:16.448759
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "preference_revision",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.String(length=40), nullable=False),
        sa.Column("body", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_preference_revision")),
        sa.UniqueConstraint("revision", name=op.f("uq_preference_revision_revision")),
    )
    op.create_index(
        "ux_preference_revision_current",
        "preference_revision",
        ["is_current"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    op.create_table(
        "export",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("format", sa.String(length=10), nullable=False),
        sa.Column("rel_path", sa.Text(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["run.id"], name=op.f("fk_export_run_id_run"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_export")),
        sa.UniqueConstraint("rel_path", name=op.f("uq_export_rel_path")),
    )
    op.create_table(
        "application",
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column(
            "status_changed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("follow_up_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('new','shortlisted','applied','assessment','interview','offer','rejected','skipped','withdrawn','closed','follow_up_due','no_response')",
            name=op.f("ck_application_status"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_application_job_id_job"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("job_id", name=op.f("pk_application")),
    )
    op.create_index("ix_application_follow_up_at", "application", ["follow_up_at"], unique=False)
    op.create_index("ix_application_status", "application", ["status"], unique=False)
    op.create_table(
        "application_event",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("from_status", sa.String(length=20), nullable=True),
        sa.Column("to_status", sa.String(length=20), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("actor_kind", sa.String(length=20), nullable=False),
        sa.Column("actor_ref", sa.String(length=100), nullable=True),
        sa.Column("idempotency_key", sa.String(length=200), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_application_event_job_id_job"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_application_event")),
        sa.UniqueConstraint("idempotency_key", name=op.f("uq_application_event_idempotency_key")),
    )
    op.create_index(
        "ix_application_event_job_at", "application_event", ["job_id", "at"], unique=False
    )
    op.create_table(
        "job_score",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("prefs_revision", sa.Integer(), nullable=False),
        sa.Column("scoring_version", sa.String(length=20), nullable=False),
        sa.Column("fitness", sa.Numeric(precision=5, scale=1), nullable=True),
        sa.Column("fitness_coverage", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("low_evidence", sa.Boolean(), nullable=False),
        sa.Column("priority", sa.Numeric(precision=5, scale=1), nullable=False),
        sa.Column("confidence", sa.String(length=10), nullable=False),
        sa.Column("confidence_value", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column("components", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("gaps", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_job_score_job_id_job"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_score")),
        sa.UniqueConstraint(
            "job_id",
            "prefs_revision",
            "scoring_version",
            name=op.f("uq_job_score_job_id_prefs_revision_scoring_version"),
        ),
    )
    op.create_table(
        "verification_check",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("run_id", sa.UUID(), nullable=True),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("signal", sa.String(length=20), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("result_state", sa.String(length=30), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job.id"],
            name=op.f("fk_verification_check_job_id_job"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["run.id"],
            name=op.f("fk_verification_check_run_id_run"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_verification_check")),
    )
    op.create_index(
        "ix_verification_check_job_at",
        "verification_check",
        ["job_id", sa.literal_column("at DESC")],
        unique=False,
    )
    op.add_column("job", sa.Column("last_listed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "job",
        sa.Column("seniority", sa.String(length=10), server_default="unknown", nullable=False),
    )
    op.add_column(
        "job", sa.Column("experience_min", sa.Numeric(precision=4, scale=1), nullable=True)
    )
    op.add_column(
        "job", sa.Column("experience_max", sa.Numeric(precision=4, scale=1), nullable=True)
    )
    op.add_column("job", sa.Column("experience_evidence", sa.Text(), nullable=True))
    op.add_column(
        "job",
        sa.Column(
            "india_eligibility", sa.String(length=10), server_default="unknown", nullable=False
        ),
    )
    op.add_column("job", sa.Column("location_tier", sa.Integer(), nullable=True))
    op.add_column(
        "job",
        sa.Column(
            "eligibility", sa.String(length=12), server_default="unevaluated", nullable=False
        ),
    )
    op.add_column(
        "job",
        sa.Column(
            "eligibility_reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    op.add_column(
        "job", sa.Column("verification_checked_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("job", sa.Column("current_score_id", sa.UUID(), nullable=True))
    op.add_column("job", sa.Column("priority", sa.Numeric(precision=5, scale=1), nullable=True))
    op.create_check_constraint(
        "eligibility", "job", "eligibility IN ('unevaluated','eligible','rejected','uncertain')"
    )
    op.create_check_constraint(
        "india_eligibility",
        "job",
        "india_eligibility IN ('confirmed','likely','unknown','excluded')",
    )
    op.create_check_constraint(
        "verification_state",
        "job",
        "verification_state IN ('verified_open','likely_open','unverified',"
        "'temporarily_unavailable','restricted','closed')",
    )
    op.create_check_constraint("location_tier", "job", "location_tier BETWEEN 1 AND 7")
    op.create_index(
        "ix_job_eligibility_priority",
        "job",
        ["eligibility", sa.literal_column("priority DESC NULLS LAST")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_job_eligibility_priority", table_name="job")
    op.drop_constraint(op.f("ck_job_location_tier"), "job", type_="check")
    op.drop_constraint(op.f("ck_job_verification_state"), "job", type_="check")
    op.drop_constraint(op.f("ck_job_india_eligibility"), "job", type_="check")
    op.drop_constraint(op.f("ck_job_eligibility"), "job", type_="check")
    op.drop_column("job", "priority")
    op.drop_column("job", "current_score_id")
    op.drop_column("job", "verification_checked_at")
    op.drop_column("job", "eligibility_reasons")
    op.drop_column("job", "eligibility")
    op.drop_column("job", "location_tier")
    op.drop_column("job", "india_eligibility")
    op.drop_column("job", "experience_evidence")
    op.drop_column("job", "experience_max")
    op.drop_column("job", "experience_min")
    op.drop_column("job", "seniority")
    op.drop_column("job", "last_listed_at")
    op.drop_index("ix_verification_check_job_at", table_name="verification_check")
    op.drop_table("verification_check")
    op.drop_table("job_score")
    op.drop_index("ix_application_event_job_at", table_name="application_event")
    op.drop_table("application_event")
    op.drop_index("ix_application_status", table_name="application")
    op.drop_index("ix_application_follow_up_at", table_name="application")
    op.drop_table("application")
    op.drop_table("export")
    op.drop_index(
        "ux_preference_revision_current",
        table_name="preference_revision",
        postgresql_where=sa.text("is_current"),
    )
    op.drop_table("preference_revision")
