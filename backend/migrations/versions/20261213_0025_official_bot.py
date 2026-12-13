"""Official bot webhook and account linking (M5.5a; EB-050, DEC-05.2/05.3, AT-22/AT-23).

Additive:
- ``telegram_update``: one row per Telegram update the webhook accepted, so a redelivered
  update is processed once (platform table, no user data, kept 7 days).
- ``jobradar_telegram_owner(code_hash, token_id, telegram_user)``: which JobRadar account a
  link token or a linked Telegram user belongs to. The webhook has no signed-in user,
  and in SaaS row-level security shows an unscoped connection no ``telegram_link_token``
  or ``telegram_account`` row, so the function runs as the tables' owner
  (SECURITY DEFINER). It returns one account id and nothing else; every read and write
  after it runs inside that account's scope.

Revision ID: 0025
Revises: 0024
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025"
down_revision: str | None = "0024"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FUNCTION = """
CREATE OR REPLACE FUNCTION jobradar_telegram_owner(
    code_hash text, token_id uuid, telegram_user bigint)
RETURNS uuid
LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
    SELECT user_id FROM (
        SELECT t.user_id, 1 AS rank FROM telegram_link_token t
        WHERE code_hash IS NOT NULL AND t.code_sha256 = code_hash
        UNION ALL
        SELECT t.user_id, 2 FROM telegram_link_token t
        WHERE token_id IS NOT NULL AND t.id = token_id
        UNION ALL
        SELECT a.user_id, 3 FROM telegram_account a
        WHERE telegram_user IS NOT NULL AND a.telegram_user_id = telegram_user
          AND a.unlinked_at IS NULL
    ) found ORDER BY rank LIMIT 1
$fn$
"""


def upgrade() -> None:
    op.create_table(
        "telegram_update",
        sa.Column("update_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(length=40), nullable=True),
        sa.PrimaryKeyConstraint("update_id", name=op.f("pk_telegram_update")),
    )  # fmt: skip
    op.create_index("ix_telegram_update_received_at", "telegram_update", ["received_at"])
    op.execute(sa.text(FUNCTION))


def downgrade() -> None:
    op.execute(sa.text("DROP FUNCTION IF EXISTS jobradar_telegram_owner(text, uuid, bigint)"))
    op.drop_index("ix_telegram_update_received_at", table_name="telegram_update")
    op.drop_table("telegram_update")
