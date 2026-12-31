"""Job feeds the owner added (JR-P2-08).

Additive: ``own_feed`` lists public RSS or Atom job feeds. Like ``employer_source`` it says
where jobs come from and belongs to the installation, not to one user; only the personal
edition offers it.

Revision ID: 0036
Revises: 0035
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "own_feed",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("url_hash", sa.String(64), nullable=False),
        sa.Column("style", sa.String(30), nullable=True),
        sa.Column("company_name", sa.String(200), nullable=True),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_job_count", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_own_feed")),
        sa.UniqueConstraint("url_hash", name=op.f("uq_own_feed_url_hash")),
    )  # fmt: skip


def downgrade() -> None:
    op.drop_table("own_feed")
