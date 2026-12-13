"""Company registry, tiers and Directory (JR-P1-03)

* ``company_registry``: reference data, one row per organisation known to an open
  registry (Wikidata, CC0): name, official website and its domain, country, industry,
  employees, stock listing, tier with its evidence. Global (not user-owned), refreshed by
  ``jobradar companies registry refresh`` (or imported from a file).
* ``employer`` gains ``tier`` (1–3), ``tier_evidence`` and ``registry_qid``: set when an
  employer is recognised in the registry by name and, where known, domain. Websites come
  only from the registry's official-website statement, never guessed.
* ``employer.website_verified`` accepts ``registry``.

Revision ID: 0030
Revises: 0029
Create Date: 2026-12-13 20:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "company_registry",
        sa.Column("qid", sa.String(20), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("normalized_name", sa.String(200), nullable=False),
        sa.Column("aliases", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"),
                  nullable=False),
        sa.Column("website", sa.Text(), nullable=True),
        sa.Column("domain", sa.String(253), nullable=True),
        sa.Column("country", sa.String(100), nullable=True),
        sa.Column("industry", sa.String(100), nullable=True),
        sa.Column("employees", sa.Integer(), nullable=True),
        sa.Column("listed", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("tier", sa.SmallInteger(), nullable=False),
        sa.Column("tier_evidence", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column("source", sa.String(20), server_default="wikidata", nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("tier BETWEEN 1 AND 3", name=op.f("ck_company_registry_tier")),
        sa.PrimaryKeyConstraint("qid", name=op.f("pk_company_registry")),
    )  # fmt: skip
    op.create_index("ix_company_registry_normalized_name", "company_registry",
                    ["normalized_name"])  # fmt: skip
    op.create_index("ix_company_registry_domain", "company_registry", ["domain"])
    op.create_index(
        "ix_company_registry_name_trgm", "company_registry", ["normalized_name"],
        postgresql_using="gin", postgresql_ops={"normalized_name": "gin_trgm_ops"},
    )  # fmt: skip

    op.add_column("employer", sa.Column("tier", sa.SmallInteger(), nullable=True))
    op.add_column("employer", sa.Column("tier_evidence", postgresql.JSONB(),
                                        server_default=sa.text("'{}'::jsonb"), nullable=False))  # fmt: skip
    op.add_column("employer", sa.Column("registry_qid", sa.String(20), nullable=True))
    op.create_check_constraint(
        op.f("ck_employer_tier"), "employer", "tier IS NULL OR tier BETWEEN 1 AND 3"
    )
    op.drop_constraint(op.f("ck_employer_website_verified"), "employer", type_="check")
    op.create_check_constraint(
        op.f("ck_employer_website_verified"), "employer",
        "website_verified IS NULL OR website_verified IN ('high','medium','low','registry')",
    )  # fmt: skip
    op.create_index("ix_employer_tier", "employer", ["tier"])


def downgrade() -> None:
    op.drop_index("ix_employer_tier", table_name="employer")
    op.execute(sa.text(
        "UPDATE employer SET website_verified = 'high' WHERE website_verified = 'registry'"
    ))  # fmt: skip
    op.drop_constraint(op.f("ck_employer_website_verified"), "employer", type_="check")
    op.create_check_constraint(
        op.f("ck_employer_website_verified"), "employer",
        "website_verified IS NULL OR website_verified IN ('high','medium','low')",
    )  # fmt: skip
    op.drop_constraint(op.f("ck_employer_tier"), "employer", type_="check")
    for col in ("registry_qid", "tier_evidence", "tier"):
        op.drop_column("employer", col)
    op.drop_table("company_registry")
