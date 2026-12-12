"""Search: full-text and trigram search over jobs, saved searches (M4.1; ADR-V2-005)

* ``pg_trgm`` (a trusted extension: the database owner can create it).
* ``job.search_tsv``: a stored generated column, title weighted A and the first 20,000
  characters of the description weighted B, English stemming; GIN index. Trigram GIN on
  ``job.normalized_title`` for typo-tolerant title search.
* ``saved_search`` (user-owned, RLS): name, ``JobFilterV1`` filters, grouping, alert mode,
  channels. Alerts are delivered from 0020; here they are stored only.
* A guard: the upgrade fails if any table with a ``user_id`` column lacks row-level
  security, apart from the account and system tables that services always filter.

The indexes are built inside the migration transaction, not ``CONCURRENTLY``: with about
ten thousand jobs the build takes seconds (DATABASE_MIGRATIONS §2 deviation, noted in
IMPLEMENTATION_STATUS).

Revision ID: 0019
Revises: 0018e
Create Date: 2026-12-12 21:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019"
down_revision: str | None = "0018e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
TSV = (
    "setweight(to_tsvector('english'::regconfig, coalesce(title, '')), 'A') || "
    "setweight(to_tsvector('english'::regconfig, left(coalesce(description_text, ''), 20000)), "
    "'B')"
)
# Tables with a user_id that services always filter explicitly (account and system).
RLS_EXEMPT = (
    "api_idempotency", "audit_event", "email_token", "employer_decision", "llm_call", "task",
    "user_consent", "user_identity", "user_session",
)  # fmt: skip


def upgrade() -> None:
    op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    op.add_column(
        "job",
        sa.Column("search_tsv", postgresql.TSVECTOR(), sa.Computed(TSV, persisted=True)),
    )
    op.create_index("ix_job_search_tsv", "job", ["search_tsv"], postgresql_using="gin")
    op.create_index(
        "ix_job_normalized_title_trgm",
        "job",
        ["normalized_title"],
        postgresql_using="gin",
        postgresql_ops={"normalized_title": "gin_trgm_ops"},
    )

    op.create_table(
        "saved_search",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("filters", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column("grouping", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"),
                  nullable=False),
        sa.Column("alert_mode", sa.Text(), server_default="none", nullable=False),
        sa.Column("min_band", sa.Text(), nullable=True),
        sa.Column("channels", postgresql.ARRAY(sa.Text()), server_default=sa.text("'{}'::text[]"),
                  nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("alert_mode IN ('none','instant','daily','weekly')",
                           name=op.f("ck_saved_search_alert_mode")),
        sa.CheckConstraint("min_band IS NULL OR min_band IN ('strong','good','partial','weak')",
                           name=op.f("ck_saved_search_min_band")),
        sa.CheckConstraint("channels <@ ARRAY['web','telegram','email']::text[]",
                           name=op.f("ck_saved_search_channels")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_saved_search_user_id_app_user")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_saved_search")),
        sa.UniqueConstraint("user_id", "name", name=op.f("uq_saved_search_user_id_name")),
    )  # fmt: skip
    op.create_index(
        "ux_saved_search_default",
        "saved_search",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.execute(sa.text('ALTER TABLE "saved_search" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "saved_search" USING ({SCOPE}) WITH CHECK ({SCOPE})'
    ))  # fmt: skip

    exempt = ", ".join(f"'{t}'" for t in RLS_EXEMPT)
    op.execute(sa.text(GUARD.replace("{exempt}", exempt)))


GUARD = """
DO $guard$
DECLARE missing text;
BEGIN
    SELECT string_agg(c.relname, ', ' ORDER BY c.relname) INTO missing
    FROM pg_class c
    JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'user_id' AND NOT a.attisdropped
    WHERE c.relkind = 'r' AND c.relnamespace = 'public'::regnamespace
      AND NOT c.relrowsecurity AND c.relname NOT IN ({exempt});
    IF missing IS NOT NULL THEN
        RAISE EXCEPTION 'user tables without row-level security: %', missing;
    END IF;
END
$guard$"""


def downgrade() -> None:
    op.drop_index("ux_saved_search_default", table_name="saved_search")
    op.drop_table("saved_search")
    op.drop_index("ix_job_normalized_title_trgm", table_name="job")
    op.drop_index("ix_job_search_tsv", table_name="job")
    op.drop_column("job", "search_tsv")
    # pg_trgm stays: other objects may use it, and it holds no data.
