"""v2 user scope, enforce: required user_id, per-user uniques, row-level security

Enforce step for 0012 (DATABASE_MIGRATIONS §2, ADR-V2-008):

1. Repeats 0012's backfill, so rows written by an older release in between get the
   owner. If personal data exists but no user does (an install whose web password was
   never set), a placeholder owner is created first: sign-in adopts it later.
2. ``user_id`` becomes ``NOT NULL`` with a foreign key to ``app_user`` (``ON DELETE
   CASCADE``) and an index on every user-owned table and on ``web_session``.
   ``company_decision`` and ``llm_call`` keep it nullable (``ON DELETE SET NULL``).
3. Uniques that were global become per user: preference and profile revision numbers,
   the current preference revision, the approved profile, company scores.
4. Row-level security on every user-owned table: a row is visible and writable only
   when its ``user_id`` equals the transaction's ``app.user_id``. Identity tables
   (``app_user``, ``user_identity``, ``web_session``, ``email_token``) are not covered:
   sign-in must find a user before any scope exists.

RLS is enabled, not forced. Superusers, ``BYPASSRLS`` roles and the tables' owner (the
role that runs migrations and ``pg_dump``) are not bound by it, so migrations and full
backups keep working. The SaaS app therefore connects as a separate role that owns
nothing (``jobradar config check`` refuses otherwise). A self-hosted install that
connects as the owner or a superuser behaves exactly as before.

Downgrade restores 0012's shape. It fails while two users own rows that a global unique
would collide on: downgrading past here is only safe with one user.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-07 15:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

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
OPTIONAL_USER = ("company_decision", "llm_call")
POLICY = "user_isolation"
SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
PLACEHOLDER_EMAIL = "owner@localhost"


def _owner(conn: sa.Connection) -> object | None:
    owner = conn.scalar(
        sa.text("SELECT id FROM app_user WHERE role = 'admin' ORDER BY created_at LIMIT 1")
    )
    if owner is not None:
        return owner
    needs_owner = any(
        conn.scalar(sa.select(sa.literal(1)).select_from(sa.table(name)).limit(1))
        for name in (*USER_OWNED, "web_session")
    )
    if not needs_owner:
        return None  # an empty install: the self-hosted bootstrap creates the owner
    user = sa.table(
        "app_user",
        sa.column("id"),
        sa.column("email"),
        sa.column("display_name"),
        sa.column("status"),
        sa.column("role"),
    )
    return conn.scalar(
        user.insert()
        .values(
            id=sa.func.gen_random_uuid(),
            email=PLACEHOLDER_EMAIL,
            display_name="Owner",
            status="active",
            role="admin",
        )
        .returning(user.c.id)
    )


def upgrade() -> None:
    conn = op.get_bind()
    owner = _owner(conn)
    if owner is not None:
        for name in (*USER_OWNED, "web_session"):
            table = sa.table(name, sa.column("user_id"))
            conn.execute(table.update().where(table.c.user_id.is_(None)).values(user_id=owner))

    for name in USER_OWNED:
        op.alter_column(name, "user_id", existing_type=sa.UUID(), nullable=False)
        op.create_foreign_key(
            op.f(f"fk_{name}_user_id_app_user"),
            name,
            "app_user",
            ["user_id"],
            ["id"],
            ondelete="CASCADE",
        )
        op.create_index(op.f(f"ix_{name}_user_id"), name, ["user_id"])
    for name in OPTIONAL_USER:
        op.create_foreign_key(
            op.f(f"fk_{name}_user_id_app_user"),
            name,
            "app_user",
            ["user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        op.create_index(op.f(f"ix_{name}_user_id"), name, ["user_id"])
    op.alter_column("web_session", "user_id", existing_type=sa.UUID(), nullable=False)

    # Global uniques become per-user.
    for name in ("preference_revision", "profile_revision"):
        op.drop_constraint(op.f(f"uq_{name}_revision"), name, type_="unique")
        op.create_unique_constraint(
            op.f(f"uq_{name}_user_id_revision"), name, ["user_id", "revision"]
        )
    op.drop_index("ux_preference_revision_current", table_name="preference_revision")
    op.create_index(
        "ux_preference_revision_current",
        "preference_revision",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    op.drop_index("ux_profile_revision_single_approved", table_name="profile_revision")
    op.create_index(
        "ux_profile_revision_single_approved",
        "profile_revision",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'approved'"),
    )
    op.drop_constraint(
        op.f("uq_company_score_company_id_scoring_version_prefs_revision"),
        "company_score",
        type_="unique",
    )
    op.create_unique_constraint(
        op.f("uq_company_score_user_scope"),
        "company_score",
        ["user_id", "company_id", "scoring_version", "prefs_revision"],
    )

    for name in USER_OWNED:
        op.execute(sa.text(f'ALTER TABLE "{name}" ENABLE ROW LEVEL SECURITY'))
        op.execute(
            sa.text(f'CREATE POLICY {POLICY} ON "{name}" USING ({SCOPE}) WITH CHECK ({SCOPE})')
        )


def downgrade() -> None:
    for name in USER_OWNED:
        op.execute(sa.text(f'DROP POLICY IF EXISTS {POLICY} ON "{name}"'))
        op.execute(sa.text(f'ALTER TABLE "{name}" DISABLE ROW LEVEL SECURITY'))

    op.drop_constraint(op.f("uq_company_score_user_scope"), "company_score", type_="unique")
    op.create_unique_constraint(
        op.f("uq_company_score_company_id_scoring_version_prefs_revision"),
        "company_score",
        ["company_id", "scoring_version", "prefs_revision"],
    )
    op.drop_index("ux_profile_revision_single_approved", table_name="profile_revision")
    op.create_index(
        "ux_profile_revision_single_approved",
        "profile_revision",
        [sa.text("(1)")],
        unique=True,
        postgresql_where=sa.text("status = 'approved'"),
    )
    op.drop_index("ux_preference_revision_current", table_name="preference_revision")
    op.create_index(
        "ux_preference_revision_current",
        "preference_revision",
        ["is_current"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )
    for name in ("preference_revision", "profile_revision"):
        op.drop_constraint(op.f(f"uq_{name}_user_id_revision"), name, type_="unique")
        op.create_unique_constraint(op.f(f"uq_{name}_revision"), name, ["revision"])

    op.alter_column("web_session", "user_id", existing_type=sa.UUID(), nullable=True)
    for name in (*OPTIONAL_USER, *USER_OWNED):
        op.drop_index(op.f(f"ix_{name}_user_id"), table_name=name)
        op.drop_constraint(op.f(f"fk_{name}_user_id_app_user"), name, type_="foreignkey")
    for name in USER_OWNED:
        op.alter_column(name, "user_id", existing_type=sa.UUID(), nullable=True)
    # A placeholder owner 0013 created stays: 0011's downgrade removes app_user itself.
