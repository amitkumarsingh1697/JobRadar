"""Role taxonomy and skills: families, titles, skills, job_skill, job_role_mapping

Expand only (DATA_MODEL §5 and §8 `job_skill`, `job_role_mapping`; ROLE_TAXONOMY;
PRD-ROLE-*; EB-035).

* Reference tables ``role_category``, ``role_family``, ``role_title``,
  ``role_family_skill``, ``role_family_exclusion``, ``skill``, ``skill_alias`` and
  ``skill_equivalence`` are seeded from ``jobradar/domain/taxonomy_v1.yaml``. Ids are
  uuid5 of the slugs, so code and rows agree without a lookup.
* ``job_skill`` and ``job_role_mapping`` hold what the classifier found for each job;
  ``job.taxonomy_version`` is the taxonomy version that last classified the job (0 = not
  yet). Rows for existing jobs are written by ``jobradar db upgrade`` after the migration.

Revision ID: 0017c
Revises: 0017b
Create Date: 2026-12-09 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jobradar.domain.taxonomy import seed_rows

revision: str = "0017c"
down_revision: str | None = "0017b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    tables: dict[str, sa.Table] = {}
    tables["role_category"] = op.create_table(
        "role_category",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("slug", sa.String(length=60), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("position", sa.SmallInteger(), server_default="0", nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_category")),
        sa.UniqueConstraint("slug", name=op.f("uq_role_category_slug")),
    )
    tables["skill"] = op.create_table(
        "skill",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.Text(), server_default="active", nullable=False),
        sa.CheckConstraint("status IN ('active','deprecated')", name=op.f("ck_skill_status")),
        sa.ForeignKeyConstraint(["parent_id"], ["skill.id"], name=op.f("fk_skill_parent_id_skill")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_skill")),
        sa.UniqueConstraint("slug", name=op.f("uq_skill_slug")),
    )
    tables["role_family"] = op.create_table(
        "role_family",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("category_id", sa.UUID(), nullable=False),
        sa.Column("parent_id", sa.UUID(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("leadership_expected", sa.Text(), server_default="none", nullable=False),
        sa.Column("status", sa.Text(), server_default="active", nullable=False),
        sa.Column("taxonomy_version", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "leadership_expected IN ('none','optional','required')",
            name=op.f("ck_role_family_leadership_expected"),
        ),
        sa.CheckConstraint("status IN ('active','deprecated')", name=op.f("ck_role_family_status")),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["role_category.id"],
            name=op.f("fk_role_family_category_id_role_category"),
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["role_family.id"], name=op.f("fk_role_family_parent_id_role_family")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_family")),
        sa.UniqueConstraint("slug", name=op.f("uq_role_family_slug")),
    )
    tables["skill_alias"] = op.create_table(
        "skill_alias",
        sa.Column("alias_normalized", sa.String(length=100), nullable=False),
        sa.Column("skill_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skill.id"],
            name=op.f("fk_skill_alias_skill_id_skill"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("alias_normalized", name=op.f("pk_skill_alias")),
    )
    tables["skill_equivalence"] = op.create_table(
        "skill_equivalence",
        sa.Column("skill_a", sa.UUID(), nullable=False),
        sa.Column("skill_b", sa.UUID(), nullable=False),
        sa.Column("strength", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.CheckConstraint("skill_a < skill_b", name=op.f("ck_skill_equivalence_ordered")),
        sa.ForeignKeyConstraint(
            ["skill_a"],
            ["skill.id"],
            name=op.f("fk_skill_equivalence_skill_a_skill"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_b"],
            ["skill.id"],
            name=op.f("fk_skill_equivalence_skill_b_skill"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("skill_a", "skill_b", name=op.f("pk_skill_equivalence")),
    )
    op.create_table(
        "job_skill",
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("skill_id", sa.UUID(), nullable=False),
        sa.Column("importance", sa.Text(), nullable=False),
        sa.Column("evidence", sa.String(length=300), nullable=True),
        sa.Column("extractor_version", sa.SmallInteger(), nullable=False),
        sa.CheckConstraint(
            "importance IN ('required','preferred','mentioned')",
            name=op.f("ck_job_skill_importance"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_job_skill_job_id_job"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"], ["skill.id"], name=op.f("fk_job_skill_skill_id_skill"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("job_id", "skill_id", name=op.f("pk_job_skill")),
    )
    op.create_index("ix_job_skill_skill_id", "job_skill", ["skill_id"], unique=False)
    tables["role_family_exclusion"] = op.create_table(
        "role_family_exclusion",
        sa.Column("role_family_id", sa.UUID(), nullable=False),
        sa.Column("pattern", sa.String(length=160), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('title_phrase','skill')", name=op.f("ck_role_family_exclusion_kind")
        ),
        sa.ForeignKeyConstraint(
            ["role_family_id"],
            ["role_family.id"],
            name=op.f("fk_role_family_exclusion_role_family_id_role_family"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("role_family_id", "pattern", name=op.f("pk_role_family_exclusion")),
    )
    tables["role_family_skill"] = op.create_table(
        "role_family_skill",
        sa.Column("role_family_id", sa.UUID(), nullable=False),
        sa.Column("skill_id", sa.UUID(), nullable=False),
        sa.Column("importance", sa.Text(), nullable=False),
        sa.Column("weight", sa.Numeric(precision=3, scale=2), server_default="1", nullable=False),
        sa.CheckConstraint(
            "importance IN ('required','common','optional')",
            name=op.f("ck_role_family_skill_importance"),
        ),
        sa.ForeignKeyConstraint(
            ["role_family_id"],
            ["role_family.id"],
            name=op.f("fk_role_family_skill_role_family_id_role_family"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["skill_id"],
            ["skill.id"],
            name=op.f("fk_role_family_skill_skill_id_skill"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("role_family_id", "skill_id", name=op.f("pk_role_family_skill")),
    )
    tables["role_title"] = op.create_table(
        "role_title",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("role_family_id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("normalized", sa.String(length=160), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("seniority_level", sa.Text(), nullable=True),
        sa.Column("language", sa.CHAR(length=2), server_default="en", nullable=False),
        sa.CheckConstraint(
            "kind IN ('canonical','synonym','excluded')", name=op.f("ck_role_title_kind")
        ),
        sa.ForeignKeyConstraint(
            ["role_family_id"],
            ["role_family.id"],
            name=op.f("fk_role_title_role_family_id_role_family"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_role_title")),
        sa.UniqueConstraint(
            "normalized", "role_family_id", name=op.f("uq_role_title_normalized_role_family_id")
        ),
    )
    op.create_table(
        "job_role_mapping",
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("role_family_id", sa.UUID(), nullable=False),
        sa.Column("role_title_id", sa.UUID(), nullable=True),
        sa.Column("confidence", sa.Numeric(precision=3, scale=2), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("classifier_version", sa.SmallInteger(), nullable=False),
        sa.CheckConstraint(
            "method IN ('title_exact','title_synonym','skills','llm_assist','admin')",
            name=op.f("ck_job_role_mapping_method"),
        ),
        sa.ForeignKeyConstraint(
            ["job_id"], ["job.id"], name=op.f("fk_job_role_mapping_job_id_job"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["role_family_id"],
            ["role_family.id"],
            name=op.f("fk_job_role_mapping_role_family_id_role_family"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["role_title_id"],
            ["role_title.id"],
            name=op.f("fk_job_role_mapping_role_title_id_role_title"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("job_id", "role_family_id", name=op.f("pk_job_role_mapping")),
    )
    op.create_index(
        "ix_job_role_mapping_family_job",
        "job_role_mapping",
        ["role_family_id", "job_id"],
        unique=False,
    )
    op.add_column(
        "job", sa.Column("taxonomy_version", sa.Integer(), server_default="0", nullable=False)
    )
    for name, rows in seed_rows().items():
        if rows:
            op.bulk_insert(tables[name], rows)


def downgrade() -> None:
    op.drop_column("job", "taxonomy_version")
    op.drop_index("ix_job_role_mapping_family_job", table_name="job_role_mapping")
    op.drop_table("job_role_mapping")
    op.drop_table("role_title")
    op.drop_table("role_family_skill")
    op.drop_table("role_family_exclusion")
    op.drop_index("ix_job_skill_skill_id", table_name="job_skill")
    op.drop_table("job_skill")
    op.drop_table("skill_equivalence")
    op.drop_table("skill_alias")
    op.drop_table("role_family")
    op.drop_table("skill")
    op.drop_table("role_category")
