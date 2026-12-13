"""Email routing: automatic updates you can undo, actions, your corrections (JR-P1-02)

``email_message`` gains:

* ``review_state`` value ``auto``: the tracker status was set automatically (one job,
  high confidence, moving forward). ``auto_status`` and ``previous_status`` let you undo it.
* ``needs_action`` / ``action_done_at``: the email asks you to do something (reply, book a
  slot, take a test, send details) until you mark it done.
* ``kind_source``: ``rules`` or ``you`` (you corrected the category; re-labelling keeps it).

Gmail stays read-only: nothing here changes the mailbox.

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-13 19:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

T = "email_message"


def upgrade() -> None:
    op.add_column(T, sa.Column("needs_action", sa.Boolean(), server_default=sa.false(),
                               nullable=False))  # fmt: skip
    op.add_column(T, sa.Column("action_done_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(T, sa.Column("auto_status", sa.String(20), nullable=True))
    op.add_column(T, sa.Column("previous_status", sa.String(20), nullable=True))
    op.add_column(T, sa.Column("kind_source", sa.String(10), server_default="rules",
                               nullable=False))  # fmt: skip
    op.drop_constraint(op.f("ck_email_message_review_state"), T, type_="check")
    op.create_check_constraint(
        op.f("ck_email_message_review_state"), T,
        "review_state IN ('none','pending','accepted','dismissed','auto')",
    )  # fmt: skip
    op.create_check_constraint(
        op.f("ck_email_message_kind_source"), T, "kind_source IN ('rules','you')"
    )
    op.create_index("ix_email_message_needs_action", T, ["needs_action"])


def downgrade() -> None:
    op.drop_index("ix_email_message_needs_action", table_name=T)
    op.drop_constraint(op.f("ck_email_message_kind_source"), T, type_="check")
    op.execute(
        sa.text("UPDATE email_message SET review_state = 'accepted' WHERE review_state = 'auto'")
    )
    op.execute(
        sa.text(
            "UPDATE email_message SET kind = 'other'"
            " WHERE kind IN ('info_request','position_closed','promotional')"
        )
    )
    op.drop_constraint(op.f("ck_email_message_review_state"), T, type_="check")
    op.create_check_constraint(
        op.f("ck_email_message_review_state"), T,
        "review_state IN ('none','pending','accepted','dismissed')",
    )  # fmt: skip
    for col in ("kind_source", "previous_status", "auto_status", "action_done_at",
                "needs_action"):  # fmt: skip
        op.drop_column(T, col)
