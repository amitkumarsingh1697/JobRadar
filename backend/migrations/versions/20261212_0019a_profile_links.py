"""Profile links: portfolio, GitHub, LinkedIn and similar (M4.6b; PRD-PROFILE-001).

Additive: one JSONB column on candidate_profile, default empty. Nothing is copied or
changed; the downgrade drops only the new column.

Revision ID: 0019a
Revises: 0019
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0019a"
down_revision: str | None = "0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "candidate_profile",
        sa.Column(
            "links",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.create_check_constraint(
        op.f("ck_candidate_profile_links_array"),
        "candidate_profile",
        "jsonb_typeof(links) = 'array' AND jsonb_array_length(links) <= 10",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_candidate_profile_links_array"), "candidate_profile", type_="check")
    op.drop_column("candidate_profile", "links")
