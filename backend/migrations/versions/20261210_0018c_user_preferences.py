"""Preferences the matcher filters on, one table each (user-owned, row-level security)

Expand only (DATA_MODEL §4; PRD-PREF-001..005; EB-038/EB-039).

* ``user_location_preference``: countries and optional cities with priority 1–3, enabled
  flag, accepted work arrangements, relocation and (voluntary) authorization and
  sponsorship answers.
* ``user_search_preference`` (one per user): remote mode, excluded locations, time-zone
  window, salary floor, undisclosed-salary choice, employment types, minimum relevance
  and maximum job age.
* ``user_employer_preference``: follow or exclude an employer.
* ``preference_revision`` keeps the versioned document (weights, freshness, alerts,
  advanced) and stays what v1 scoring reads until the new matching replaces it (M3.4).
  ``jobradar db upgrade`` fills the new tables from it once, after this migration.

Revision ID: 0018c
Revises: 0018b
Create Date: 2026-12-10 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0018c"
down_revision: str | None = "0018b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
TABLES = ("user_location_preference", "user_search_preference", "user_employer_preference")
YES_NO = "'yes','no','unknown'"


def _user(table: str) -> list[sa.Column | sa.ForeignKeyConstraint]:
    return [
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f(f"fk_{table}_user_id_app_user")),
    ]  # fmt: skip


def upgrade() -> None:
    op.create_table(
        "user_location_preference",
        sa.Column("id", sa.UUID(), nullable=False),
        *_user("user_location_preference"),
        sa.Column("country_code", sa.CHAR(2), nullable=False),
        sa.Column("city", sa.String(120), nullable=True),
        sa.Column("priority", sa.SmallInteger(), server_default="1", nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("arrangements", postgresql.ARRAY(sa.Text()),
                  server_default=sa.text("'{remote,hybrid,onsite}'::text[]"), nullable=False),
        sa.Column("willing_to_relocate", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("needs_sponsorship", sa.Text(), server_default="unknown", nullable=False),
        sa.Column("work_authorized", sa.Text(), server_default="unknown", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("priority BETWEEN 1 AND 3",
                           name=op.f("ck_user_location_preference_priority")),
        sa.CheckConstraint("arrangements <@ ARRAY['remote','hybrid','onsite']::text[] "
                           "AND cardinality(arrangements) > 0",
                           name=op.f("ck_user_location_preference_arrangements")),
        sa.CheckConstraint(f"needs_sponsorship IN ({YES_NO})",
                           name=op.f("ck_user_location_preference_needs_sponsorship")),
        sa.CheckConstraint(f"work_authorized IN ({YES_NO})",
                           name=op.f("ck_user_location_preference_work_authorized")),
        sa.ForeignKeyConstraint(["country_code"], ["country.code"],
                                name=op.f("fk_user_location_preference_country_code_country")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_location_preference")),
    )  # fmt: skip
    op.create_index(
        "ux_user_location_preference_place", "user_location_preference",
        ["user_id", "country_code", sa.text("lower(coalesce(city, ''))")], unique=True,
    )  # fmt: skip
    op.create_index("ix_user_location_preference_country", "user_location_preference",
                    ["country_code"], postgresql_where=sa.text("enabled"))  # fmt: skip
    op.create_table(
        "user_search_preference",
        *_user("user_search_preference"),
        sa.Column("remote_mode", sa.Text(), server_default="any", nullable=False),
        sa.Column("excluded_locations", postgresql.ARRAY(sa.Text()),
                  server_default=sa.text("'{}'::text[]"), nullable=False),
        sa.Column("timezone_window", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("salary_floor_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("salary_floor_currency", sa.CHAR(3), nullable=True),
        sa.Column("salary_floor_period", sa.Text(), nullable=True),
        sa.Column("salary_floor_component", sa.Text(), server_default="base", nullable=False),
        sa.Column("include_undisclosed_salary", sa.Boolean(), server_default=sa.true(),
                  nullable=False),
        sa.Column("employment_types", postgresql.ARRAY(sa.Text()),
                  server_default=sa.text("'{full_time}'::text[]"), nullable=False),
        sa.Column("min_relevance", sa.SmallInteger(), server_default="50", nullable=False),
        sa.Column("freshness_max_days", sa.SmallInteger(), server_default="30", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("remote_mode IN ('remote_only','remote_preferred','any',"
                           "'onsite_preferred')", name=op.f("ck_user_search_preference_remote_mode")),
        sa.CheckConstraint("salary_floor_period IS NULL OR salary_floor_period IN "
                           "('hour','day','week','month','year')",
                           name=op.f("ck_user_search_preference_salary_floor_period")),
        sa.CheckConstraint("salary_floor_component IN ('base','total')",
                           name=op.f("ck_user_search_preference_salary_floor_component")),
        sa.CheckConstraint("(salary_floor_amount IS NULL) = (salary_floor_currency IS NULL) AND "
                           "(salary_floor_amount IS NULL) = (salary_floor_period IS NULL)",
                           name=op.f("ck_user_search_preference_salary_floor")),
        sa.CheckConstraint("salary_floor_amount IS NULL OR salary_floor_amount > 0",
                           name=op.f("ck_user_search_preference_salary_floor_amount")),
        sa.CheckConstraint("employment_types <@ ARRAY['full_time','part_time','contract',"
                           "'internship','temporary']::text[] AND cardinality(employment_types) > 0",
                           name=op.f("ck_user_search_preference_employment_types")),
        sa.CheckConstraint("min_relevance BETWEEN 0 AND 100",
                           name=op.f("ck_user_search_preference_min_relevance")),
        sa.CheckConstraint("freshness_max_days BETWEEN 1 AND 365",
                           name=op.f("ck_user_search_preference_freshness_max_days")),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_user_search_preference")),
    )  # fmt: skip
    op.create_table(
        "user_employer_preference",
        *_user("user_employer_preference"),
        sa.Column("employer_id", sa.UUID(), nullable=False),
        sa.Column("preference", sa.Text(), nullable=False),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("preference IN ('follow','exclude')",
                           name=op.f("ck_user_employer_preference_preference")),
        sa.ForeignKeyConstraint(["employer_id"], ["employer.id"], ondelete="CASCADE",
                                name=op.f("fk_user_employer_preference_employer_id_employer")),
        sa.PrimaryKeyConstraint("user_id", "employer_id", name=op.f("pk_user_employer_preference")),
    )  # fmt: skip
    for table in TABLES:
        op.execute(sa.text(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY'))
        op.execute(sa.text(
            f'CREATE POLICY user_isolation ON "{table}" USING ({SCOPE}) WITH CHECK ({SCOPE})'
        ))  # fmt: skip


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
