"""Several Gmail accounts, and application emails saved as drafts (JR-P2-07, JR-P3-01 part 2).

- ``gmail_account`` holds more than one row; each address appears once.
- ``email_message.account_id``: the mailbox a message came from. Gmail ids are unique per
  mailbox, so the same id in two mailboxes is two messages.
- ``application_prep``: the application email written for a job, and the Gmail draft it
  was saved as.

The way back keeps only the first account, because the old table can hold only one.

Revision ID: 0034
Revises: 0033
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0034"
down_revision: str | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_gmail_account_single_account"), "gmail_account", type_="check")
    op.create_unique_constraint(op.f("uq_gmail_account_email"), "gmail_account", ["email"])
    op.add_column("email_message", sa.Column("account_id", sa.Integer(), nullable=True))
    op.execute(sa.text(
        "UPDATE email_message SET account_id = 1 "
        "WHERE EXISTS (SELECT 1 FROM gmail_account WHERE id = 1)"
    ))  # fmt: skip
    op.create_foreign_key(op.f("fk_email_message_account_id_gmail_account"), "email_message",
                          "gmail_account", ["account_id"], ["id"], ondelete="SET NULL")  # fmt: skip
    op.drop_constraint(op.f("uq_email_message_provider_id"), "email_message", type_="unique")
    op.create_unique_constraint("uq_email_message_account_message", "email_message",
                                ["account_id", "provider_id"])  # fmt: skip
    op.add_column("application_prep", sa.Column("email", postgresql.JSONB(), nullable=False,
                                                server_default=sa.text("'{}'::jsonb")))  # fmt: skip
    op.add_column("application_prep", sa.Column("draft", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("application_prep", "draft")
    op.drop_column("application_prep", "email")
    op.execute(sa.text("DELETE FROM email_message WHERE account_id <> 1"))
    op.drop_constraint("uq_email_message_account_message", "email_message", type_="unique")
    op.create_unique_constraint(op.f("uq_email_message_provider_id"), "email_message",
                                ["provider_id"])  # fmt: skip
    op.drop_constraint(op.f("fk_email_message_account_id_gmail_account"), "email_message",
                       type_="foreignkey")  # fmt: skip
    op.drop_column("email_message", "account_id")
    op.drop_constraint(op.f("uq_gmail_account_email"), "gmail_account", type_="unique")
    op.execute(sa.text("DELETE FROM gmail_account WHERE id <> 1"))
    op.create_check_constraint(op.f("ck_gmail_account_single_account"), "gmail_account", "id = 1")
