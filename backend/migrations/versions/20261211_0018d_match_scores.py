"""Per-user match history and the scoring configuration (M3.4b)

Expand only (DATA_MODEL §9; PRD-MATCH-005, PRD-MATCH-010; EB-036).

* ``job_match_score`` (user-owned, row-level security): one row per user, job and the
  versions it was computed with (scoring, profile, preferences): eligibility and its
  rules, relevance, coverage, components, preference fit, rank, band, confidence,
  salary status and the explanation as template keys with facts. A row is written only
  when something changed (JOB_MATCHING_ENGINE §4). The v1 ``job_score`` table stays as
  it is: v1 scoring keeps writing it until the switch-over (M3.4d) and it goes with v1.
* ``scoring_config`` (global): the weights and thresholds of each scoring version;
  exactly one is active. Seeded with ``m2.0``.

Revision ID: 0018d
Revises: 0018c
Create Date: 2026-12-11 09:00:00
"""

import json
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018d"
down_revision: str | None = "0018c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
ELIGIBILITY = "'eligible','likely_eligible','unknown','ineligible'"
WEIGHTS = {
    "core_skills": 0.30, "role_alignment": 0.20, "seniority_experience": 0.15,
    "technical_depth": 0.10, "domain": 0.10, "leadership": 0.10, "education_certs": 0.05,
}  # fmt: skip
THRESHOLDS = {
    "low_evidence_coverage": 0.6, "relevance_share": 0.75,
    "bands": {"strong": 80, "good": 65, "partial": 50},
    "importance": {"required": 1.0, "preferred": 0.4, "mentioned": 0.15},
    "preference": {"location": 0.40, "arrangement": 0.25, "salary": 0.25, "employer": 0.10},
}  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "job_match_score",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("scoring_version", sa.String(20), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("prefs_revision", sa.Integer(), nullable=False),
        sa.Column("eligibility", sa.String(20), nullable=False),
        sa.Column("rules", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column("relevance", sa.Numeric(5, 1), nullable=True),
        sa.Column("coverage", sa.Numeric(4, 3), nullable=False),
        sa.Column("components", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column("preference_fit", sa.Numeric(5, 1), nullable=False),
        sa.Column("rank_score", sa.Numeric(5, 1), nullable=False),
        sa.Column("band", sa.String(10), nullable=False),
        sa.Column("confidence", sa.String(10), nullable=False),
        sa.Column("low_evidence", sa.Boolean(), nullable=False),
        sa.Column("salary_status", sa.String(20), nullable=True),
        sa.Column("role_families", postgresql.ARRAY(sa.Text()),
                  server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("explanation", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"),
                  nullable=False),
        sa.Column("gaps", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"),
                  nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_match_score")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_job_match_score_user_id_app_user")),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="CASCADE",
                                name=op.f("fk_job_match_score_job_id_job")),
        sa.UniqueConstraint("user_id", "job_id", "scoring_version", "profile_version",
                            "prefs_revision", name="uq_job_match_score_versions"),
        sa.CheckConstraint(f"eligibility IN ({ELIGIBILITY})",
                           name=op.f("ck_job_match_score_eligibility")),
        sa.CheckConstraint("band IN ('strong','good','partial','weak')",
                           name=op.f("ck_job_match_score_band")),
        sa.CheckConstraint("confidence IN ('high','medium','low')",
                           name=op.f("ck_job_match_score_confidence")),
    )  # fmt: skip
    op.create_index("ix_job_match_score_user_job", "job_match_score",
                    ["user_id", "job_id", sa.text("computed_at DESC")])  # fmt: skip
    op.execute(sa.text('ALTER TABLE "job_match_score" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "job_match_score" USING ({SCOPE}) WITH CHECK ({SCOPE})'
    ))  # fmt: skip

    op.create_table(
        "scoring_config",
        sa.Column("version", sa.String(20), nullable=False),
        sa.Column("weights", postgresql.JSONB(), nullable=False),
        sa.Column("thresholds", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.PrimaryKeyConstraint("version", name=op.f("pk_scoring_config")),
        sa.CheckConstraint("status IN ('draft','active','retired')",
                           name=op.f("ck_scoring_config_status")),
    )  # fmt: skip
    op.create_index("ux_scoring_config_active", "scoring_config", ["status"], unique=True,
                    postgresql_where=sa.text("status = 'active'"))  # fmt: skip
    op.execute(
        sa.text(
            "INSERT INTO scoring_config (version, weights, thresholds, status, notes, created_by) "
            "VALUES ('m2.0', CAST(:w AS jsonb), CAST(:t AS jsonb), 'active', "
            "'JOB_MATCHING_ENGINE §2 hypotheses; not yet calibrated on a golden set', "
            "'migration')"
        ).bindparams(w=json.dumps(WEIGHTS), t=json.dumps(THRESHOLDS))
    )


def downgrade() -> None:
    op.drop_table("scoring_config")
    op.drop_table("job_match_score")
