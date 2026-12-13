"""Notification inbox and per-channel settings (M5.2; API-NOTIF-01..02, API-PREF-04..05).

Additive except for one key change: the outbox key becomes unique per user
(``uq_notification_user_id_dedupe_key``) instead of globally (KI-10). Existing keys
were all written for one user, so nothing collides.

- ``notification.channel`` (telegram today; email and web later) and ``read_at`` for
  the in-app inbox; status gains ``suppressed`` (turned off, or over the daily cap).
- ``notification_preference``: per channel and kind, on/off, daily cap and quiet hours.
  No row means on, no cap, no quiet hours, so the personal edition behaves as before.

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
OLD_STATUS = "status IN ('pending','sent','failed','expired')"
NEW_STATUS = "status IN ('pending','sent','failed','expired','suppressed')"


def upgrade() -> None:
    op.add_column("notification", sa.Column("channel", sa.String(12),
                                            server_default="telegram", nullable=False))  # fmt: skip
    op.add_column("notification", sa.Column("read_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        op.f("ck_notification_channel"), "notification", "channel IN ('telegram','email','web')"
    )
    op.drop_constraint(op.f("ck_notification_status"), "notification", type_="check")
    op.create_check_constraint(op.f("ck_notification_status"), "notification", NEW_STATUS)
    op.drop_constraint(op.f("uq_notification_dedupe_key"), "notification", type_="unique")
    op.create_unique_constraint(
        op.f("uq_notification_user_id_dedupe_key"), "notification", ["user_id", "dedupe_key"]
    )
    op.create_index("ix_notification_user_id_created_at", "notification",
                    ["user_id", "created_at"])  # fmt: skip

    op.create_table(
        "notification_preference",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("channel", sa.String(12), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("max_per_day", sa.SmallInteger(), nullable=True),
        sa.Column("quiet_start", sa.Time(), nullable=True),
        sa.Column("quiet_end", sa.Time(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(),
                  nullable=False),
        sa.CheckConstraint("channel IN ('telegram','email','web')",
                           name=op.f("ck_notification_preference_channel")),
        sa.CheckConstraint(
            "kind IN ('instant_alert','daily_digest','weekly_digest','application_reminder',"
            "'source_issue','account')", name=op.f("ck_notification_preference_kind")),
        sa.CheckConstraint("max_per_day IS NULL OR max_per_day BETWEEN 1 AND 200",
                           name=op.f("ck_notification_preference_cap")),
        sa.CheckConstraint("(quiet_start IS NULL) = (quiet_end IS NULL)",
                           name=op.f("ck_notification_preference_quiet_pair")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_notification_preference_user_id_app_user")),
        sa.PrimaryKeyConstraint("user_id", "channel", "kind",
                                name=op.f("pk_notification_preference")),
    )  # fmt: skip
    op.execute(sa.text('ALTER TABLE "notification_preference" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "notification_preference" USING ({SCOPE}) '
        f"WITH CHECK ({SCOPE})"
    ))  # fmt: skip


def downgrade() -> None:
    op.drop_table("notification_preference")
    op.drop_index("ix_notification_user_id_created_at", table_name="notification")
    op.drop_constraint(op.f("uq_notification_user_id_dedupe_key"), "notification", type_="unique")
    op.create_unique_constraint(op.f("uq_notification_dedupe_key"), "notification", ["dedupe_key"])
    op.execute(sa.text("UPDATE notification SET status = 'expired' WHERE status = 'suppressed'"))
    op.drop_constraint(op.f("ck_notification_status"), "notification", type_="check")
    op.create_check_constraint(op.f("ck_notification_status"), "notification", OLD_STATUS)
    op.drop_constraint(op.f("ck_notification_channel"), "notification", type_="check")
    op.drop_column("notification", "read_at")
    op.drop_column("notification", "channel")
