"""Source governance: permission status, operational status, permission reviews

Expand only (DATABASE_MIGRATIONS §4, SOURCE_GOVERNANCE, CANONICAL §4, EB-020, EB-021).

* ``source_provider`` gains ``permission_status`` and terms fields. Every provider that
  exists today is flagged ``needs_legal_review`` (DEC-11.3): the v1 feasibility review
  covered personal use only, so nothing is approved for SaaS without counsel. Manual
  intake is ``manual_only``. The personal edition keeps collecting as before
  (``SourcePolicy``).
* ``employer_source`` gains ``status``, ``permission_status``, ``refresh_minutes`` and
  ``next_due_at``. ``status`` is derived from v1 verification: verified → active,
  unverified → proposed, failed → paused (not "degraded", so no board that was not
  collected before starts being collected), unsupported → rejected.
* ``source_permission_review`` records each decision; one row per provider records the
  flag with the v1 feasibility verdict as its note. No permission is invented.

Revision ID: 0015
Revises: 0014a
Create Date: 2026-12-08 09:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | None = "0014a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUSES = (
    "proposed",
    "under_review",
    "approved",
    "active",
    "degraded",
    "paused",
    "rejected",
    "retired",
)
PERMISSIONS = (
    "unknown",
    "documented_public_api",
    "official_feed",
    "licensed",
    "permitted_by_employer",
    "manual_only",
    "needs_legal_review",
    "prohibited",
)


def _in(values: Sequence[str]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


def upgrade() -> None:
    # ---- providers
    op.add_column(
        "source_provider",
        sa.Column(
            "permission_status", sa.Text(), server_default="needs_legal_review", nullable=False
        ),
    )
    op.add_column("source_provider", sa.Column("terms_url", sa.Text(), nullable=True))
    op.add_column(
        "source_provider",
        sa.Column("terms_reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("source_provider", sa.Column("terms_snapshot_sha256", sa.CHAR(64), nullable=True))
    op.add_column(
        "source_provider", sa.Column("default_refresh_minutes", sa.Integer(), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_source_provider_permission_status"),
        "source_provider",
        f"permission_status IN {_in(PERMISSIONS)}",
    )
    op.execute(
        "UPDATE source_provider SET permission_status = 'manual_only' WHERE feasibility = 'manual'"
    )

    # ---- employer sources
    op.add_column(
        "employer_source",
        sa.Column("status", sa.Text(), server_default="proposed", nullable=False),
    )
    op.add_column(
        "employer_source",
        sa.Column("permission_status", sa.Text(), server_default="unknown", nullable=False),
    )
    op.add_column(
        "employer_source",
        sa.Column("refresh_minutes", sa.Integer(), server_default="360", nullable=False),
    )
    op.add_column(
        "employer_source", sa.Column("next_due_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute(
        """
        UPDATE employer_source SET status = CASE verification_status
            WHEN 'verified' THEN 'active'
            WHEN 'unverified' THEN 'proposed'
            WHEN 'failed' THEN 'paused'
            ELSE 'rejected' END
        """
    )
    # Until the collection rewrite (M2.3) owns ``status``, v1 code keeps writing
    # ``verification_status`` (ORM, Core and raw SQL alike); this trigger keeps the
    # derived status in step unless someone set a status v1 never produces.
    op.execute(
        """
        CREATE FUNCTION employer_source_status_from_verification() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.status IN ('proposed', 'active', 'paused', 'rejected') THEN
                NEW.status := CASE NEW.verification_status
                    WHEN 'verified' THEN 'active'
                    WHEN 'unverified' THEN 'proposed'
                    WHEN 'failed' THEN 'paused'
                    ELSE 'rejected' END;
            END IF;
            RETURN NEW;
        END $$
        """
    )
    op.execute(
        """
        CREATE TRIGGER employer_source_status_sync
        BEFORE INSERT OR UPDATE OF verification_status ON employer_source
        FOR EACH ROW EXECUTE FUNCTION employer_source_status_from_verification()
        """
    )
    op.create_check_constraint(
        op.f("ck_employer_source_status"), "employer_source", f"status IN {_in(STATUSES)}"
    )
    op.create_check_constraint(
        op.f("ck_employer_source_permission_status"),
        "employer_source",
        f"permission_status IN {_in(PERMISSIONS)}",
    )
    op.create_check_constraint(
        op.f("ck_employer_source_refresh_minutes"), "employer_source", "refresh_minutes >= 15"
    )
    op.create_index(
        "ix_employer_source_due",
        "employer_source",
        ["next_due_at"],
        postgresql_where=sa.text("status IN ('approved','active','degraded')"),
    )

    # ---- reviews
    op.create_table(
        "source_permission_review",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("scope", sa.Text(), nullable=False),
        sa.Column("provider_key", sa.String(length=40), nullable=False),
        sa.Column("employer_source_id", sa.UUID(), nullable=True),
        sa.Column("decision", sa.Text(), nullable=False),
        sa.Column(
            "evidence_urls", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column("terms_snapshot_sha256", sa.CHAR(64), nullable=True),
        sa.Column("notes", sa.Text(), server_default="", nullable=False),
        sa.Column("reviewer_id", sa.UUID(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "scope IN ('provider','employer_source')",
            name=op.f("ck_source_permission_review_scope"),
        ),
        sa.CheckConstraint(
            f"decision IN {_in(PERMISSIONS)}", name=op.f("ck_source_permission_review_decision")
        ),
        sa.CheckConstraint(
            "(scope = 'provider') = (employer_source_id IS NULL)",
            name=op.f("ck_source_permission_review_scope_target"),
        ),
        sa.ForeignKeyConstraint(
            ["provider_key"],
            ["source_provider.key"],
            name=op.f("fk_source_permission_review_provider_key_source_provider"),
        ),
        sa.ForeignKeyConstraint(
            ["employer_source_id"],
            ["employer_source.id"],
            name=op.f("fk_source_permission_review_employer_source_id_employer_source"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["reviewer_id"],
            ["app_user.id"],
            name=op.f("fk_source_permission_review_reviewer_id_app_user"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_source_permission_review")),
    )
    op.create_index(
        "ix_source_permission_review_expires_at", "source_permission_review", ["expires_at"]
    )
    op.create_index(
        "ix_source_permission_review_provider",
        "source_permission_review",
        ["provider_key", "reviewed_at"],
    )
    op.execute(
        """
        INSERT INTO source_permission_review
               (id, scope, provider_key, decision, notes, reviewed_at, expires_at)
        SELECT gen_random_uuid(), 'provider', key, permission_status,
               'Migrated from the v1 feasibility review (' || feasibility || ', personal use, '
               || 'docs/SOURCE_FEASIBILITY.md). SaaS use needs counsel (DEC-11.3).',
               now(), now() + interval '12 months'
          FROM source_provider
        """
    )


def downgrade() -> None:
    op.drop_table("source_permission_review")
    op.drop_index("ix_employer_source_due", table_name="employer_source")
    op.execute("DROP TRIGGER employer_source_status_sync ON employer_source")
    op.execute("DROP FUNCTION employer_source_status_from_verification()")
    for name in ("refresh_minutes", "permission_status", "status"):
        op.drop_constraint(op.f(f"ck_employer_source_{name}"), "employer_source", type_="check")
    for column in ("next_due_at", "refresh_minutes", "permission_status", "status"):
        op.drop_column("employer_source", column)
    op.drop_constraint(
        op.f("ck_source_provider_permission_status"), "source_provider", type_="check"
    )
    for column in (
        "default_refresh_minutes",
        "terms_snapshot_sha256",
        "terms_reviewed_at",
        "terms_url",
        "permission_status",
    ):
        op.drop_column("source_provider", column)
