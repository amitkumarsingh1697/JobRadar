"""Career profile: ``candidate_profile`` and its sections (user-owned, row-level security)

Expand only (DATA_MODEL §3, RESUME_INTELLIGENCE §6–§7, CANONICAL §11; PRD-PROFILE-*;
EB-038).

* ``candidate_profile`` (one per user) holds the headline, experience totals, seniority,
  leadership and summary, with ``field_provenance`` per field and a ``version`` that grows
  on every confirmation.
* ``candidate_profile_version`` keeps a snapshot of every confirmed version (history,
  PRD-PROFILE-007). Not in DATA_MODEL; added here.
* ``candidate_skill``, ``candidate_experience``, ``candidate_education``,
  ``candidate_certification`` and ``candidate_project`` hold the sections. Each row has
  a provenance and a confidence. ``removed_by_user`` keeps a removed extracted item from
  coming back with the next resume (skills per DATA_MODEL; the other sections too).
* ``candidate_role`` holds suggested, approved and rejected role families (filled by
  role inference in M3.3b).
* The personal edition's profile skills (``preferences.profile.skills``) become
  ``user_entered`` skills of the owner in ``jobradar db upgrade``, after this migration.

Revision ID: 0018b
Revises: 0018a
Create Date: 2026-12-10 12:00:00
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018b"
down_revision: str | None = "0018a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
PROVENANCE = "'resume_extracted','ai_inferred','user_confirmed','user_entered','unknown'"
LEADERSHIP = "'none','mentor','tech_lead','people_manager','manager_of_managers'"
SENIORITY = (
    "'intern','junior','mid','senior','staff','principal','lead','manager',"
    "'senior_manager','director','executive'"
)
TABLES = (
    "candidate_profile", "candidate_profile_version", "candidate_skill",
    "candidate_experience", "candidate_education", "candidate_certification",
    "candidate_project", "candidate_role",
)  # fmt: skip


def _ts(name: str, *, nullable: bool = False) -> Any:
    if nullable:
        return sa.Column(name, sa.DateTime(timezone=True), nullable=True)
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(),
                     nullable=False)  # fmt: skip


def _user(table: str) -> list[Any]:
    return [
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f(f"fk_{table}_user_id_app_user")),
    ]  # fmt: skip


def _fact(table: str) -> list[Any]:
    """Provenance and confidence of an extracted or entered fact (CANONICAL §11)."""
    return [
        sa.Column("provenance", sa.Text(), nullable=False),
        sa.Column("confidence", sa.Numeric(3, 2), nullable=True),
        sa.Column("removed_by_user", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("source_resume_id", sa.UUID(), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.CheckConstraint(f"provenance IN ({PROVENANCE})", name=op.f(f"ck_{table}_provenance")),
        sa.CheckConstraint("confidence IS NULL OR confidence BETWEEN 0 AND 1",
                           name=op.f(f"ck_{table}_confidence")),
        sa.ForeignKeyConstraint(["source_resume_id"], ["resume.id"], ondelete="SET NULL",
                                name=op.f(f"fk_{table}_source_resume_id_resume")),
    ]  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "candidate_profile",
        *_user("candidate_profile"),
        sa.Column("version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("headline", sa.String(200), nullable=True),
        sa.Column("total_experience_months", sa.Integer(), nullable=True),
        sa.Column("relevant_experience_months", sa.Integer(), nullable=True),
        sa.Column("seniority_level", sa.Text(), nullable=True),
        sa.Column("leadership_level", sa.Text(), nullable=True),
        sa.Column("team_size_managed_max", sa.SmallInteger(), nullable=True),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("field_provenance", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("source_resume_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        _ts("confirmed_at", nullable=True),
        _ts("updated_at"),
        sa.CheckConstraint("status IN ('draft','confirmed')",
                           name=op.f("ck_candidate_profile_status")),
        sa.CheckConstraint(f"seniority_level IS NULL OR seniority_level IN ({SENIORITY})",
                           name=op.f("ck_candidate_profile_seniority_level")),
        sa.CheckConstraint(f"leadership_level IS NULL OR leadership_level IN ({LEADERSHIP})",
                           name=op.f("ck_candidate_profile_leadership_level")),
        sa.CheckConstraint("total_experience_months IS NULL OR total_experience_months "
                           "BETWEEN 0 AND 720",
                           name=op.f("ck_candidate_profile_total_experience_months")),
        sa.CheckConstraint("relevant_experience_months IS NULL OR relevant_experience_months "
                           "BETWEEN 0 AND 720",
                           name=op.f("ck_candidate_profile_relevant_experience_months")),
        sa.ForeignKeyConstraint(["source_resume_id"], ["resume.id"], ondelete="SET NULL",
                                name=op.f("fk_candidate_profile_source_resume_id_resume")),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_candidate_profile")),
    )  # fmt: skip
    op.create_table(
        "candidate_profile_version",
        *_user("candidate_profile_version"),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("note", sa.String(200), nullable=True),
        _ts("created_at"),
        sa.PrimaryKeyConstraint("user_id", "version", name=op.f("pk_candidate_profile_version")),
    )  # fmt: skip
    op.create_table(
        "candidate_skill",
        sa.Column("id", sa.UUID(), nullable=False),
        *_user("candidate_skill"),
        sa.Column("skill_id", sa.UUID(), nullable=True),
        sa.Column("raw_name", sa.String(100), nullable=False),
        sa.Column("category", sa.Text(), nullable=True),
        sa.Column("tier", sa.Text(), server_default="secondary", nullable=False),
        sa.Column("years", sa.Numeric(4, 1), nullable=True),
        sa.Column("last_used_year", sa.SmallInteger(), nullable=True),
        sa.Column("evidence", sa.Text(), nullable=True),
        *_fact("candidate_skill"),
        sa.CheckConstraint("tier IN ('primary','secondary')", name=op.f("ck_candidate_skill_tier")),
        sa.CheckConstraint("years IS NULL OR years BETWEEN 0 AND 60",
                           name=op.f("ck_candidate_skill_years")),
        sa.ForeignKeyConstraint(["skill_id"], ["skill.id"], ondelete="SET NULL",
                                name=op.f("fk_candidate_skill_skill_id_skill")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_skill")),
    )  # fmt: skip
    op.create_index("ux_candidate_skill_user_skill", "candidate_skill", ["user_id", "skill_id"],
                    unique=True, postgresql_where=sa.text("skill_id IS NOT NULL"))  # fmt: skip
    op.create_index("ux_candidate_skill_user_raw", "candidate_skill",
                    ["user_id", sa.text("lower(raw_name)")], unique=True,
                    postgresql_where=sa.text("skill_id IS NULL"))  # fmt: skip
    op.create_index("ix_candidate_skill_skill_id", "candidate_skill", ["skill_id"])
    op.create_table(
        "candidate_experience",
        sa.Column("id", sa.UUID(), nullable=False),
        *_user("candidate_experience"),
        sa.Column("employer_name", sa.String(200), nullable=True),
        sa.Column("title", sa.String(200), nullable=True),
        sa.Column("role_title_id", sa.UUID(), nullable=True),
        sa.Column("start_month", sa.Date(), nullable=True),
        sa.Column("end_month", sa.Date(), nullable=True),
        sa.Column("is_current", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("date_precision", sa.Text(), server_default="unknown", nullable=False),
        sa.Column("location", sa.String(120), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("achievements", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("skills", postgresql.ARRAY(sa.UUID()),
                  server_default=sa.text("'{}'::uuid[]"), nullable=False),
        sa.Column("team_size", sa.SmallInteger(), nullable=True),
        sa.Column("is_internship", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("position", sa.SmallInteger(), server_default="0", nullable=False),
        *_fact("candidate_experience"),
        sa.CheckConstraint("date_precision IN ('month','year','unknown')",
                           name=op.f("ck_candidate_experience_date_precision")),
        sa.CheckConstraint("end_month IS NULL OR start_month IS NULL OR end_month >= start_month",
                           name=op.f("ck_candidate_experience_dates")),
        sa.ForeignKeyConstraint(["role_title_id"], ["role_title.id"], ondelete="SET NULL",
                                name=op.f("fk_candidate_experience_role_title_id_role_title")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_experience")),
    )  # fmt: skip
    op.create_index("ix_candidate_experience_user_id_position", "candidate_experience",
                    ["user_id", "position"])  # fmt: skip
    op.create_table(
        "candidate_education",
        sa.Column("id", sa.UUID(), nullable=False),
        *_user("candidate_education"),
        sa.Column("institution", sa.String(200), nullable=True),
        sa.Column("degree", sa.String(120), nullable=True),
        sa.Column("field", sa.String(120), nullable=True),
        sa.Column("start_year", sa.SmallInteger(), nullable=True),
        sa.Column("end_year", sa.SmallInteger(), nullable=True),
        sa.Column("grade", sa.String(40), nullable=True),
        *_fact("candidate_education"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_education")),
    )
    op.create_index("ix_candidate_education_user_id", "candidate_education", ["user_id"])
    op.create_table(
        "candidate_certification",
        sa.Column("id", sa.UUID(), nullable=False),
        *_user("candidate_certification"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("issuer", sa.String(120), nullable=True),
        sa.Column("issued_on", sa.Date(), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("credential_url", sa.Text(), nullable=True),
        *_fact("candidate_certification"),
        sa.CheckConstraint("credential_url IS NULL OR credential_url LIKE 'https://%'",
                           name=op.f("ck_candidate_certification_credential_url")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_certification")),
    )  # fmt: skip
    op.create_index("ix_candidate_certification_user_id", "candidate_certification", ["user_id"])
    op.create_table(
        "candidate_project",
        sa.Column("id", sa.UUID(), nullable=False),
        *_user("candidate_project"),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("skills", postgresql.ARRAY(sa.UUID()),
                  server_default=sa.text("'{}'::uuid[]"), nullable=False),
        sa.Column("metrics", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("url", sa.Text(), nullable=True),
        *_fact("candidate_project"),
        sa.CheckConstraint("url IS NULL OR url LIKE 'https://%'",
                           name=op.f("ck_candidate_project_url")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_project")),
    )  # fmt: skip
    op.create_index("ix_candidate_project_user_id", "candidate_project", ["user_id"])
    op.create_table(
        "candidate_role",
        sa.Column("id", sa.UUID(), nullable=False),
        *_user("candidate_role"),
        sa.Column("role_family_id", sa.UUID(), nullable=False),
        sa.Column("state", sa.Text(), server_default="suggested", nullable=False),
        sa.Column("seniority_min", sa.Text(), nullable=True),
        sa.Column("seniority_max", sa.Text(), nullable=True),
        sa.Column("priority", sa.SmallInteger(), nullable=True),
        sa.Column("suggestion_score", sa.Numeric(5, 1), nullable=True),
        sa.Column("suggestion_reasons", postgresql.JSONB(astext_type=sa.Text()),
                  server_default=sa.text("'[]'::jsonb"), nullable=False),
        sa.Column("custom_titles", postgresql.ARRAY(sa.Text()),
                  server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("excluded_titles", postgresql.ARRAY(sa.Text()),
                  server_default=sa.text("'{}'::text[]"), nullable=False),
        _ts("decided_at", nullable=True),
        _ts("created_at"),
        sa.CheckConstraint("state IN ('suggested','approved','rejected')",
                           name=op.f("ck_candidate_role_state")),
        sa.CheckConstraint(f"seniority_min IS NULL OR seniority_min IN ({SENIORITY})",
                           name=op.f("ck_candidate_role_seniority_min")),
        sa.CheckConstraint(f"seniority_max IS NULL OR seniority_max IN ({SENIORITY})",
                           name=op.f("ck_candidate_role_seniority_max")),
        sa.ForeignKeyConstraint(["role_family_id"], ["role_family.id"], ondelete="CASCADE",
                                name=op.f("fk_candidate_role_role_family_id_role_family")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_candidate_role")),
        sa.UniqueConstraint("user_id", "role_family_id",
                            name=op.f("uq_candidate_role_user_id_role_family_id")),
    )  # fmt: skip
    op.create_index("ix_candidate_role_approved", "candidate_role", ["role_family_id"],
                    postgresql_where=sa.text("state = 'approved'"))  # fmt: skip
    for table in TABLES:
        op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(sa.text(
            f'CREATE POLICY user_isolation ON "{table}" USING ({SCOPE}) WITH CHECK ({SCOPE})'
        ))  # fmt: skip


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
