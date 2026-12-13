"""Saved-search alerts and digests (M5.3; PRD-NOTIF, AT-21).

Additive:
- ``notification_item``: which jobs a message carried, so no job is announced twice
  to the same person (DATA_MODEL §10).
- ``saved_search.last_alert_at``: the high-water mark for its next alert or digest.

Revision ID: 0022
Revises: 0021
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"


def upgrade() -> None:
    op.add_column("saved_search",
                  sa.Column("last_alert_at", sa.DateTime(timezone=True), nullable=True))  # fmt: skip
    op.create_table(
        "notification_item",
        sa.Column("notification_id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.ForeignKeyConstraint(["notification_id"], ["notification.id"], ondelete="CASCADE",
                                name=op.f("fk_notification_item_notification_id_notification")),
        sa.ForeignKeyConstraint(["job_id"], ["job.id"], ondelete="CASCADE",
                                name=op.f("fk_notification_item_job_id_job")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_notification_item_user_id_app_user")),
        sa.PrimaryKeyConstraint("notification_id", "job_id", name=op.f("pk_notification_item")),
    )  # fmt: skip
    op.create_index("ix_notification_item_user_id_job_id", "notification_item",
                    ["user_id", "job_id"])  # fmt: skip
    op.execute(sa.text('ALTER TABLE "notification_item" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "notification_item" USING ({SCOPE}) WITH CHECK ({SCOPE})'
    ))  # fmt: skip


def downgrade() -> None:
    op.drop_index("ix_notification_item_user_id_job_id", table_name="notification_item")
    op.drop_table("notification_item")
    op.drop_column("saved_search", "last_alert_at")
