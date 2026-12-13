"""Official bot delivery (M5.5b; EB-050, NOTIFICATION_SYSTEM §4).

Additive: ``jobradar_telegram_outbox(due_at)`` lists the accounts that have a linked
Telegram chat and Telegram messages waiting. The sender has no signed-in user, and in
SaaS row-level security hides other people's rows, so the function runs as the tables'
owner (SECURITY DEFINER). It returns account ids and chat ids only; the messages are then
read and marked inside each account's own scope.

Revision ID: 0026
Revises: 0025
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE OR REPLACE FUNCTION jobradar_telegram_outbox(due_at timestamptz)
RETURNS TABLE (user_id uuid, chat_id bigint)
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT a.user_id, a.chat_id
    FROM telegram_account a
    WHERE a.unlinked_at IS NULL
      AND a.delivery = 'ok'
      AND EXISTS (SELECT 1 FROM notification n
                  WHERE n.user_id = a.user_id AND n.channel = 'telegram'
                    AND n.status = 'pending'
                    AND (n.not_before IS NULL OR n.not_before <= due_at))
    ORDER BY a.user_id
$fn$
"""


def upgrade() -> None:
    op.execute(sa.text(FUNCTION))


def downgrade() -> None:
    op.execute(sa.text("DROP FUNCTION IF EXISTS jobradar_telegram_outbox(timestamptz)"))
