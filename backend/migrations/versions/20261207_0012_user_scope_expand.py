"""v2 user scope, expand: nullable user_id on every existing user-owned table

Expand only (DATABASE_MIGRATIONS §2). Adds a nullable ``user_id`` to the existing tables
that DATA_MODEL §14 classes as user-owned (U), backfilled with the self-hosted owner's
``app_user.id``. Foreign keys, ``NOT NULL``, per-user uniques, indexes and row-level
security follow in 0013, after a release in which every writer sets ``user_id``; 0013
repeats this backfill first, so rows written in between are covered.

Also extends ``audit_event`` (DATA_MODEL §13) with the subject user, the acting user,
the client's IP prefix and the request id, and gives ``company_decision`` and
``llm_call`` a nullable ``user_id`` (null = registry or global work).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-07 10:30:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Existing tables that are user-owned (DATA_MODEL §14), under their current names
# (the renames of ADR-V2-019 come in 0014). ``telegram_link`` is not here: its ``user_id``
# already holds the Telegram user id, so its owner column comes with its rename to
# ``telegram_account`` in 0014 (the old column becomes ``telegram_user_id``).
USER_OWNED = (
    "preference_revision",
    "profile_revision",
    "claim",
    "material",
    "material_claim_ref",
    "artifact",
    "export",
    "company_score",
    "application",
    "application_event",
    "notification",
    "telegram_pairing",
    "gmail_account",
    "email_message",
    "apply_assist_run",
)
# Nullable by design: the row may belong to no user.
OPTIONAL_USER = ("company_decision", "llm_call")
# Actors that are a person (the owner) rather than the system.
PERSON_ACTORS = ("web", "cli", "telegram", "owner")


def upgrade() -> None:
    for table in (*USER_OWNED, *OPTIONAL_USER):
        op.add_column(table, sa.Column("user_id", sa.UUID(), nullable=True))
    op.add_column("audit_event", sa.Column("user_id", sa.UUID(), nullable=True))
    op.add_column("audit_event", sa.Column("actor_user_id", sa.UUID(), nullable=True))
    op.add_column("audit_event", sa.Column("ip_prefix", sa.String(length=64), nullable=True))
    op.add_column("audit_event", sa.Column("request_id", sa.String(length=32), nullable=True))

    conn = op.get_bind()
    owner = conn.scalar(
        sa.text("SELECT id FROM app_user WHERE role = 'admin' ORDER BY created_at LIMIT 1")
    )
    if owner is None:
        return  # no owner yet (fresh install): nothing to attach
    for name in USER_OWNED:
        conn.execute(sa.table(name, sa.column("user_id")).update().values(user_id=owner))
    # Follow/exclude decisions the owner made are the owner's; system decisions stay global.
    decision = sa.table("company_decision", sa.column("user_id"), sa.column("actor_kind"))
    conn.execute(
        decision.update().where(decision.c.actor_kind.in_(PERSON_ACTORS)).values(user_id=owner)
    )
    audit = sa.table("audit_event", sa.column("actor_user_id"), sa.column("actor_kind"))
    conn.execute(
        audit.update().where(audit.c.actor_kind.in_(PERSON_ACTORS)).values(actor_user_id=owner)
    )
    # llm_call keeps NULL: past calls cannot be told apart reliably (global vs. personal).


def downgrade() -> None:
    for column in ("request_id", "ip_prefix", "actor_user_id", "user_id"):
        op.drop_column("audit_event", column)
    for table in (*OPTIONAL_USER, *USER_OWNED):
        op.drop_column(table, "user_id")
