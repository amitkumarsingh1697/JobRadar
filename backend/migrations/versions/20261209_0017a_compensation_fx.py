"""Compensation per job and FX rates

Expand only (DATA_MODEL `job_compensation`, `fx_rate`; CANONICAL §6; PRD-SALARY-009/010;
EB-024).

* ``fx_rate``: units of a currency per 1 USD, by date and source (``ecb``, ``peg``,
  ``admin``, ``owner``). Kept forever: it is the audit trail of every conversion.
* ``job_compensation``: what a posting says about pay, in its original currency, with
  the period never guessed, the currency never taken from the location, and the USD
  equivalent (with the rate used) only when a rate exists. A job whose posting says
  nothing gets one ``not_disclosed`` row, so "processed" is visible.

Rows are filled by ``jobradar db upgrade`` after the migration (the same parser the
pipeline uses), not inside it, so the parser has one home. Planned as part of 0017;
location, skills and roles follow in later 0017 steps.

Revision ID: 0017a
Revises: 0016e
Create Date: 2026-12-09 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017a"
down_revision: str | None = "0016e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _in(values: Sequence[str]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


COMPONENTS = _in(
    ("base", "total_cash", "total_comp", "equity", "hourly", "contract_rate", "commission")
)
DISCLOSURES = _in(("employer_disclosed", "third_party_estimated", "inferred", "not_disclosed"))
PERIODS = _in(("year", "month", "week", "day", "hour", "unknown"))
KINDS = _in(("range", "fixed", "min_only", "max_only", "negotiable", "unspecified"))
CONFIDENCE = _in(("high", "medium", "low"))
FX_SOURCES = _in(("ecb", "peg", "admin", "owner"))


def upgrade() -> None:
    op.create_table(
        "fx_rate",
        sa.Column("base", sa.CHAR(3), server_default="USD", nullable=False),
        sa.Column("quote", sa.CHAR(3), nullable=False),
        sa.Column("rate", sa.Numeric(18, 8), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("source", sa.String(10), nullable=False),
        sa.Column(
            "fetched_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("rate > 0", name=op.f("ck_fx_rate_rate")),
        sa.CheckConstraint(f"source IN {FX_SOURCES}", name=op.f("ck_fx_rate_source")),
        sa.PrimaryKeyConstraint("base", "quote", "as_of", "source", name=op.f("pk_fx_rate")),
    )
    op.create_index("ix_fx_rate_quote_as_of", "fx_rate", ["quote", sa.text("as_of DESC")])

    op.create_table(
        "job_compensation",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("component", sa.String(16), nullable=False),
        sa.Column("disclosure_type", sa.String(24), nullable=False),
        sa.Column("amount_min", sa.Numeric(14, 2), nullable=True),
        sa.Column("amount_max", sa.Numeric(14, 2), nullable=True),
        sa.Column("currency", sa.CHAR(3), nullable=True),
        sa.Column("currency_basis", sa.String(8), nullable=True),
        sa.Column("period", sa.String(8), server_default="unknown", nullable=False),
        sa.Column("amount_kind", sa.String(12), nullable=False),
        sa.Column("annual_min", sa.Numeric(14, 2), nullable=True),
        sa.Column("annual_max", sa.Numeric(14, 2), nullable=True),
        sa.Column("usd_annual_min", sa.Numeric(14, 2), nullable=True),
        sa.Column("usd_annual_max", sa.Numeric(14, 2), nullable=True),
        sa.Column("fx_quote", sa.CHAR(3), nullable=True),
        sa.Column("fx_rate", sa.Numeric(18, 8), nullable=True),
        sa.Column("fx_as_of", sa.Date(), nullable=True),
        sa.Column("fx_source", sa.String(10), nullable=True),
        sa.Column("fx_converted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("country_code", sa.CHAR(2), nullable=True),
        sa.Column("confidence", sa.String(8), nullable=False),
        sa.Column("source_text", sa.String(300), nullable=True),
        sa.Column("source_record_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"component IN {COMPONENTS}", name=op.f("ck_job_compensation_component")
        ),
        sa.CheckConstraint(
            f"disclosure_type IN {DISCLOSURES}", name=op.f("ck_job_compensation_disclosure_type")
        ),
        sa.CheckConstraint(f"period IN {PERIODS}", name=op.f("ck_job_compensation_period")),
        sa.CheckConstraint(f"amount_kind IN {KINDS}", name=op.f("ck_job_compensation_amount_kind")),
        sa.CheckConstraint(
            f"confidence IN {CONFIDENCE}", name=op.f("ck_job_compensation_confidence")
        ),
        sa.CheckConstraint(
            "currency_basis IS NULL OR currency_basis IN ('code','symbol')",
            name=op.f("ck_job_compensation_currency_basis"),
        ),
        sa.CheckConstraint(
            "(currency IS NULL) = (currency_basis IS NULL)",
            name=op.f("ck_job_compensation_currency_has_basis"),
        ),
        sa.CheckConstraint(
            "period <> 'unknown' OR (annual_min IS NULL AND annual_max IS NULL)",
            name=op.f("ck_job_compensation_no_annual_without_period"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_job_compensation_job_id_job"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["source_record_id"],
            ["job_source_record.id"],
            name=op.f("fk_job_compensation_source_record_id_job_source_record"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_compensation")),
    )
    op.create_index("ix_job_compensation_job_id", "job_compensation", ["job_id"])
    op.create_index(
        "ix_job_compensation_usd_annual_max",
        "job_compensation",
        ["usd_annual_max"],
        postgresql_where=sa.text("usd_annual_max IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_job_compensation_usd_annual_max", table_name="job_compensation")
    op.drop_index("ix_job_compensation_job_id", table_name="job_compensation")
    op.drop_table("job_compensation")
    op.drop_index("ix_fx_rate_quote_as_of", table_name="fx_rate")
    op.drop_table("fx_rate")
