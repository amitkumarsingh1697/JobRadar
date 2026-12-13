"""Profile details and expected salary (JR-P1-05, JR-P1-06).

Additive only:

* ``candidate_profile`` gains phone, city, country, current CTC (amount, currency,
  annual or monthly), notice period (days, negotiable) and a default cover letter. The
  table already has row-level security, so the new columns are the owner's alone.
* ``user_search_preference`` gains a preferred salary, a flexibility below the floor (a
  percentage, 0-50) and whether the salary is negotiable. The existing floor is kept.
* ``job_match.salary_status`` may also be ``meets_target`` and ``near_floor``.

Revision ID: 0027
Revises: 0026
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_STATUSES = "'meets_floor','below_floor','not_disclosed','not_comparable'"
NEW_STATUSES = (
    "'meets_target','meets_floor','near_floor','below_floor','not_disclosed','not_comparable'"
)


def upgrade() -> None:
    ts = sa.DateTime(timezone=True)
    for name, kind in (
        ("phone", sa.String(40)),
        ("city", sa.String(120)),
        ("country_code", sa.CHAR(2)),
        ("current_ctc_amount", sa.Numeric(14, 2)),
        ("current_ctc_currency", sa.CHAR(3)),
        ("current_ctc_period", sa.Text()),
        ("notice_period_days", sa.SmallInteger()),
        ("notice_negotiable", sa.Boolean()),
        ("cover_letter_text", sa.Text()),
        ("cover_letter_updated_at", ts),
        ("details_imported_at", ts),
    ):
        op.add_column("candidate_profile", sa.Column(name, kind, nullable=True))
    op.create_check_constraint(
        op.f("ck_candidate_profile_ctc_period"),
        "candidate_profile",
        "current_ctc_period IS NULL OR current_ctc_period IN ('year','month')",
    )
    op.create_check_constraint(
        op.f("ck_candidate_profile_notice_period"),
        "candidate_profile",
        "notice_period_days IS NULL OR notice_period_days BETWEEN 0 AND 365",
    )
    op.create_check_constraint(
        op.f("ck_candidate_profile_cover_letter_length"),
        "candidate_profile",
        "cover_letter_text IS NULL OR length(cover_letter_text) <= 20000",
    )

    op.add_column(
        "user_search_preference",
        sa.Column("salary_target_amount", sa.Numeric(14, 2), nullable=True),
    )
    op.add_column(
        "user_search_preference", sa.Column("salary_flex_pct", sa.SmallInteger(), nullable=True)
    )
    op.add_column(
        "user_search_preference", sa.Column("salary_negotiable", sa.Boolean(), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_user_search_preference_salary_flex_pct"),
        "user_search_preference",
        "salary_flex_pct IS NULL OR salary_flex_pct BETWEEN 0 AND 50",
    )

    op.drop_constraint(op.f("ck_job_match_salary_status"), "job_match", type_="check")
    op.create_check_constraint(
        op.f("ck_job_match_salary_status"), "job_match", f"salary_status IN ({NEW_STATUSES})"
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE job_match SET salary_status = CASE salary_status "
            "WHEN 'meets_target' THEN 'meets_floor' WHEN 'near_floor' THEN 'below_floor' "
            "ELSE salary_status END"
        )
    )
    op.drop_constraint(op.f("ck_job_match_salary_status"), "job_match", type_="check")
    op.create_check_constraint(
        op.f("ck_job_match_salary_status"), "job_match", f"salary_status IN ({OLD_STATUSES})"
    )
    op.drop_constraint(
        op.f("ck_user_search_preference_salary_flex_pct"), "user_search_preference", type_="check"
    )
    for name in ("salary_negotiable", "salary_flex_pct", "salary_target_amount"):
        op.drop_column("user_search_preference", name)
    for name in ("cover_letter_length", "notice_period", "ctc_period"):
        op.drop_constraint(op.f(f"ck_candidate_profile_{name}"), "candidate_profile", type_="check")
    for name in (
        "details_imported_at",
        "cover_letter_updated_at",
        "cover_letter_text",
        "notice_negotiable",
        "notice_period_days",
        "current_ctc_period",
        "current_ctc_currency",
        "current_ctc_amount",
        "country_code",
        "city",
        "phone",
    ):
        op.drop_column("candidate_profile", name)
