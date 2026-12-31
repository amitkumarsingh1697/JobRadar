"""Search profiles and "Worth a look" (JR-P2-01, JR-P2-03).

Additive. A saved search becomes a search profile:
- ``paused``: no alerts until resumed.
- ``role_focus``: role family slugs the search is limited to (empty: any role).
- ``weights``: how much each part of the match score counts in this search (empty: as usual).
- ``min_score``: the lowest score that alerts.
- ``last_run_at``: when the person last ran it by hand.

``user_search_preference`` gets the limits of "Worth a look": how far below the minimum
salary (0 turns it off) and the lowest match score.

Revision ID: 0031
Revises: 0030
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
import sqlalchemy.dialects.postgresql
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("saved_search", sa.Column("paused", sa.Boolean(), nullable=False,
                                            server_default=sa.text("false")))  # fmt: skip
    op.add_column("saved_search", sa.Column("role_focus", sa.ARRAY(sa.Text()), nullable=False,
                                            server_default=sa.text("'{}'::text[]")))  # fmt: skip
    op.add_column("saved_search", sa.Column("weights", sa.dialects.postgresql.JSONB(),
                                            nullable=False,
                                            server_default=sa.text("'{}'::jsonb")))  # fmt: skip
    op.add_column("saved_search", sa.Column("min_score", sa.SmallInteger(), nullable=True))
    op.add_column("saved_search",
                  sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True))  # fmt: skip
    op.create_check_constraint(op.f("ck_saved_search_min_score"), "saved_search",
                               "min_score IS NULL OR min_score BETWEEN 0 AND 100")  # fmt: skip
    op.add_column("user_search_preference",
                  sa.Column("worth_look_pct", sa.SmallInteger(), nullable=False,
                            server_default=sa.text("30")))  # fmt: skip
    op.add_column("user_search_preference",
                  sa.Column("worth_look_min_score", sa.SmallInteger(), nullable=False,
                            server_default=sa.text("80")))  # fmt: skip
    op.create_check_constraint(op.f("ck_user_search_preference_worth_look"),
                               "user_search_preference",
                               "worth_look_pct BETWEEN 0 AND 50 "
                               "AND worth_look_min_score BETWEEN 0 AND 100")  # fmt: skip


def downgrade() -> None:
    op.drop_constraint(op.f("ck_user_search_preference_worth_look"), "user_search_preference",
                       type_="check")  # fmt: skip
    op.drop_column("user_search_preference", "worth_look_min_score")
    op.drop_column("user_search_preference", "worth_look_pct")
    op.drop_constraint(op.f("ck_saved_search_min_score"), "saved_search", type_="check")
    for name in ("last_run_at", "min_score", "weights", "role_focus", "paused"):
        op.drop_column("saved_search", name)
