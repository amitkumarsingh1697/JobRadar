"""Countries, regions, job locations and remote scope

Expand only (DATA_MODEL `country`, `geo_region`, `job_location`,
`job_remote_eligibility`, `job` columns; CANONICAL §7; PRD-GEO-001..003, 005; EB-024).

* ``country`` (ISO 3166-1, all 249), ``geo_region`` and ``geo_region_country`` are
  seeded from ``jobradar.domain.geo_data`` (reference data, append-only).
* ``job_location`` keeps every place a posting names, with a country only when the text
  names one; ``job_remote_eligibility`` keeps the evidence for a remote job's scope.
* ``job`` gains ``work_arrangement``, ``remote_scope`` (null unless remote),
  ``visa_sponsorship``, ``relocation`` and ``processing_version`` (the normalizer
  version that last processed the row; 0 = not yet).

Rows for existing jobs are written by ``jobradar db upgrade`` after the migration (the
same parser the pipeline uses), as for 0017a.

Revision ID: 0017b
Revises: 0017a
Create Date: 2026-12-09 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from jobradar.domain.geo_data import COUNTRIES, CURRENCIES, REGIONS

revision: str = "0017b"
down_revision: str | None = "0017a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    country = op.create_table(
        "country",
        sa.Column("code", sa.CHAR(2), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column(
            "region_codes",
            postgresql.ARRAY(sa.Text()),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
        sa.Column("default_priority", sa.SmallInteger(), nullable=True),
        sa.Column("currency", sa.CHAR(3), nullable=True),
        sa.Column("is_supported", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.CheckConstraint(
            "default_priority IS NULL OR default_priority IN (1, 2)",
            name=op.f("ck_country_default_priority"),
        ),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_country")),
    )
    region = op.create_table(
        "geo_region",
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_geo_region")),
    )
    member = op.create_table(
        "geo_region_country",
        sa.Column("region_code", sa.String(20), nullable=False),
        sa.Column("country_code", sa.CHAR(2), nullable=False),
        sa.ForeignKeyConstraint(
            ["region_code"],
            ["geo_region.code"],
            name=op.f("fk_geo_region_country_region_code_geo_region"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["country_code"],
            ["country.code"],
            name=op.f("fk_geo_region_country_country_code_country"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("region_code", "country_code", name=op.f("pk_geo_region_country")),
    )
    regions_of: dict[str, list[str]] = {}
    for code, (_, members) in REGIONS.items():
        for c in members:
            regions_of.setdefault(c, []).append(code)
    op.bulk_insert(
        country,
        [
            {
                "code": code,
                "name": name,
                "region_codes": sorted(regions_of.get(code, [])),
                "currency": CURRENCIES.get(code),
            }
            for code, name in sorted(COUNTRIES.items())
        ],
    )
    op.bulk_insert(region, [{"code": c, "name": n} for c, (n, _) in sorted(REGIONS.items())])
    op.bulk_insert(
        member,
        [
            {"region_code": r, "country_code": c}
            for r, (_, members) in sorted(REGIONS.items())
            for c in sorted(members)
        ],
    )

    op.create_table(
        "job_location",
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("raw", sa.String(300), nullable=False),
        sa.Column("country_code", sa.CHAR(2), nullable=True),
        sa.Column("region", sa.String(120), nullable=True),
        sa.Column("city", sa.String(120), nullable=True),
        sa.Column("geo_region_code", sa.String(20), nullable=True),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("confidence", sa.Numeric(3, 2), server_default="0", nullable=False),
        sa.CheckConstraint(
            "kind IN ('office','remote_eligibility','hiring_region')",
            name=op.f("ck_job_location_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_job_location_job_id_job"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["country_code"], ["country.code"], name=op.f("fk_job_location_country_code_country")
        ),
        sa.ForeignKeyConstraint(
            ["geo_region_code"],
            ["geo_region.code"],
            name=op.f("fk_job_location_geo_region_code_geo_region"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_job_location")),
    )
    op.create_index("ix_job_location_country_job", "job_location", ["country_code", "job_id"])
    op.create_index("ix_job_location_job_id", "job_location", ["job_id"])

    op.create_table(
        "job_remote_eligibility",
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("value", sa.String(40), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Numeric(3, 2), server_default="0", nullable=False),
        sa.CheckConstraint(
            "kind IN ('country','region','timezone_band','worldwide')",
            name=op.f("ck_job_remote_eligibility_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["job.id"],
            name=op.f("fk_job_remote_eligibility_job_id_job"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("job_id", "kind", "value", name=op.f("pk_job_remote_eligibility")),
    )

    with op.batch_alter_table("job") as t:
        t.add_column(
            sa.Column("work_arrangement", sa.Text(), server_default="unknown", nullable=False)
        )
        t.add_column(sa.Column("remote_scope", sa.Text(), nullable=True))
        t.add_column(
            sa.Column("visa_sponsorship", sa.Text(), server_default="unknown", nullable=False)
        )
        t.add_column(sa.Column("relocation", sa.Text(), server_default="unknown", nullable=False))
        t.add_column(
            sa.Column("processing_version", sa.Integer(), server_default="0", nullable=False)
        )
        t.create_check_constraint(
            "work_arrangement", "work_arrangement IN ('remote','hybrid','onsite','unknown')"
        )
        t.create_check_constraint(
            "remote_scope",
            "remote_scope IS NULL OR remote_scope IN "
            "('worldwide','countries','region','timezone_band','unknown')",
        )
        t.create_check_constraint(
            "visa_sponsorship", "visa_sponsorship IN ('offered','not_offered','unknown')"
        )
        t.create_check_constraint("relocation", "relocation IN ('offered','not_offered','unknown')")
        t.create_check_constraint(
            "remote_scope_only_remote",
            "(work_arrangement = 'remote') = (remote_scope IS NOT NULL)",
        )


def downgrade() -> None:
    with op.batch_alter_table("job") as t:
        for name in (
            "remote_scope_only_remote",
            "relocation",
            "visa_sponsorship",
            "remote_scope",
            "work_arrangement",
        ):
            t.drop_constraint(op.f(f"ck_job_{name}"), type_="check")
        for column in (
            "processing_version",
            "relocation",
            "visa_sponsorship",
            "remote_scope",
            "work_arrangement",
        ):
            t.drop_column(column)
    op.drop_table("job_remote_eligibility")
    op.drop_index("ix_job_location_job_id", table_name="job_location")
    op.drop_index("ix_job_location_country_job", table_name="job_location")
    op.drop_table("job_location")
    op.drop_table("geo_region_country")
    op.drop_table("geo_region")
    op.drop_table("country")
