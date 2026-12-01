"""phase 7 backups: nightly backup schedule

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-01 15:00:00
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_schedule_kind"), "schedule", type_="check")
    op.create_check_constraint(
        op.f("ck_schedule_kind"),
        "schedule",
        "kind IN ('pipeline','company_discovery','gmail_sync','backup')",
    )
    # Nightly encrypted backup with a restore test (the owner can change or pause it).
    schedule = sa.table(
        "schedule",
        sa.column("id", sa.UUID()),
        sa.column("name", sa.String()),
        sa.column("kind", sa.String()),
        sa.column("cron", sa.String()),
        sa.column("timezone", sa.String()),
        sa.column("params", postgresql.JSONB()),
        sa.column("enabled", sa.Boolean()),
    )
    op.bulk_insert(
        schedule,
        [
            {
                "id": uuid.uuid4(),
                "name": "Nightly backup",
                "kind": "backup",
                "cron": "30 2 * * *",
                "timezone": "Asia/Kolkata",
                "params": {"verify": True},
                "enabled": True,
            }
        ],
    )


def downgrade() -> None:
    op.execute("DELETE FROM schedule WHERE kind = 'backup'")
    op.drop_constraint(op.f("ck_schedule_kind"), "schedule", type_="check")
    op.create_check_constraint(
        op.f("ck_schedule_kind"),
        "schedule",
        "kind IN ('pipeline','company_discovery','gmail_sync')",
    )
