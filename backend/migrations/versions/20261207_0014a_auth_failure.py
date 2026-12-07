"""Failed sign-ins in the database, shared by every process (AUTH review F-4)

Adds ``auth_failure``: one row per failed sign-in, keyed by the client's IP prefix and a
hash of the account name, removed after an hour. A platform table (no user, no RLS).
Used only in SaaS mode; the self-hosted edition keeps its in-memory limiter.

Revision ID: 0014a
Revises: 0014
Create Date: 2026-12-07 19:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014a"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "auth_failure",
        sa.Column("id", sa.BigInteger(), sa.Identity(), nullable=False),
        sa.Column("key", sa.String(length=120), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_auth_failure")),
    )
    op.create_index("ix_auth_failure_key_at", "auth_failure", ["key", "at"])
    op.create_index("ix_auth_failure_at", "auth_failure", ["at"])


def downgrade() -> None:
    op.drop_table("auth_failure")
