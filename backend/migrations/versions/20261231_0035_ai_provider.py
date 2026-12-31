"""The outside AI providers a person set up (JR-P2-05).

Additive: ``ai_provider`` holds, per person and provider, the encrypted key, the model, the
monthly token limit, when they agreed to what is sent, and which one is switched on (none:
the local model). A usage index on ``llm_call`` serves the monthly count.

Revision ID: 0035
Revises: 0034
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"


def _ts(name: str) -> sa.Column[sa.DateTime]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=True)


def upgrade() -> None:
    op.create_table(
        "ai_provider",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(20), nullable=False),
        sa.Column("base_url", sa.String(300), nullable=True),
        sa.Column("model", sa.String(100), nullable=True),
        sa.Column("key_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("key_nonce", sa.LargeBinary(), nullable=True),
        sa.Column("key_id", sa.String(16), nullable=True),
        sa.Column("monthly_token_limit", sa.Integer(), nullable=False,
                  server_default=sa.text("200000")),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        _ts("consented_at"),
        _ts("tested_at"),
        sa.Column("last_error", sa.String(300), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.func.now()),
        sa.CheckConstraint("provider IN ('claude','openai','gemini','kimi','custom')",
                           name=op.f("ck_ai_provider_provider")),
        sa.CheckConstraint("monthly_token_limit BETWEEN 1000 AND 100000000",
                           name=op.f("ck_ai_provider_monthly_token_limit")),
        sa.CheckConstraint("NOT active OR (consented_at IS NOT NULL AND model IS NOT NULL)",
                           name=op.f("ck_ai_provider_active_needs_consent")),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE",
                                name=op.f("fk_ai_provider_user_id_app_user")),
        sa.PrimaryKeyConstraint("user_id", "provider", name=op.f("pk_ai_provider")),
    )  # fmt: skip
    op.create_index("ux_ai_provider_active", "ai_provider", ["user_id"], unique=True,
                    postgresql_where=sa.text("active"))  # fmt: skip
    op.create_index("ix_llm_call_provider_at", "llm_call", ["provider", "at"])
    op.execute(sa.text('ALTER TABLE "ai_provider" ENABLE ROW LEVEL SECURITY'))
    op.execute(sa.text(
        f'CREATE POLICY user_isolation ON "ai_provider" USING ({SCOPE}) WITH CHECK ({SCOPE})'
    ))  # fmt: skip


def downgrade() -> None:
    op.drop_index("ix_llm_call_provider_at", table_name="llm_call")
    op.drop_table("ai_provider")
