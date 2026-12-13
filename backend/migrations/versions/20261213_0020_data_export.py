"""Personal data export requests (M5.1; API-AUTH-17..19, PRD-PRIV).

Additive: one user-owned table with row-level security. An export is built on request,
downloaded once within 7 days, then its file is removed. Account deletion uses the
existing ``app_user.status = 'deletion_requested'`` and ``deleted_at`` (0011).

Numbering follows the work order: 0020 here is the export table; the delivery tables
planned as 0020 come later under the next free number.

Revision ID: 0020
Revises: 0019a
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020"
down_revision: str | None = "0019a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.create_table(
        "data_export",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.String(12), server_default="ready", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("downloaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("tables", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(300), nullable=True),
        sa.CheckConstraint("status IN ('ready','downloaded','expired','failed')",
                           name=op.f("ck_data_export_status")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_data_export_user_id_app_user")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_data_export")),
    )  # fmt: skip
    op.create_index("ix_data_export_user_id_created_at", "data_export", ["user_id", "created_at"])
    op.execute(sa.text('ALTER TABLE "data_export" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "data_export" USING ({SCOPE}) WITH CHECK ({SCOPE})'
    ))  # fmt: skip


def downgrade() -> None:
    op.drop_index("ix_data_export_user_id_created_at", table_name="data_export")
    op.drop_table("data_export")
