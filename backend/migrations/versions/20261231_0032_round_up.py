"""The regular Telegram round-up of matching jobs (JR-P2-06).

Additive:
- ``round_up_setting``: one row per person: on or off, how often, the lowest match score,
  quiet hours, reminders. No row means the defaults.
- ``notification_item.reason``: whether a message announced a job or reminded of it, so each
  job is reminded of once.

Revision ID: 0032
Revises: 0031
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.add_column("notification_item",
                  sa.Column("reason", sa.String(10), nullable=False,
                            server_default=sa.text("'new'")))  # fmt: skip
    op.create_check_constraint(op.f("ck_notification_item_reason"), "notification_item",
                               "reason IN ('new','reminder')")  # fmt: skip
    op.create_table(
        "round_up_setting",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("every_hours", sa.SmallInteger(), nullable=False, server_default=sa.text("6")),
        sa.Column("min_score", sa.SmallInteger(), nullable=False, server_default=sa.text("70")),
        sa.Column("quiet_start", sa.Time(), nullable=True, server_default=sa.text("'22:00'")),
        sa.Column("quiet_end", sa.Time(), nullable=True, server_default=sa.text("'08:00'")),
        sa.Column("reminders", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_round_up_setting_user_id_app_user")),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_round_up_setting")),
        sa.CheckConstraint("every_hours BETWEEN 1 AND 24", name=op.f("ck_round_up_setting_every")),
        sa.CheckConstraint("min_score BETWEEN 0 AND 100",
                           name=op.f("ck_round_up_setting_min_score")),
        sa.CheckConstraint("(quiet_start IS NULL) = (quiet_end IS NULL)",
                           name=op.f("ck_round_up_setting_quiet_pair")),
    )  # fmt: skip
    op.execute(sa.text('ALTER TABLE "round_up_setting" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "round_up_setting" USING ({SCOPE}) WITH CHECK ({SCOPE})'
    ))  # fmt: skip


def downgrade() -> None:
    op.drop_table("round_up_setting")
    op.drop_constraint(op.f("ck_notification_item_reason"), "notification_item", type_="check")
    op.drop_column("notification_item", "reason")
