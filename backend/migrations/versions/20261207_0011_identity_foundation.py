"""v2 identity foundation: app_user, user_identity, email_token, user_consent, api_idempotency

Expand only (DATABASE_MIGRATIONS §2). Nothing existing is changed except new nullable
columns on ``web_session``. ``owner_account`` is kept untouched, so code from before this
revision still signs in exactly as before and a downgrade loses nothing.

The self-hosted owner, if one exists, becomes the first ``app_user`` (role ``admin``)
with a ``password`` identity holding the *same* scrypt hash, and every existing web
session is attached to that user.

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-07 10:00:00
"""

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _now() -> sa.TextClause:
    return sa.text("now()")


def upgrade() -> None:
    # citext is a trusted extension (PostgreSQL 13+): the database owner may create it.
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    op.create_table(
        "app_user",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("email", postgresql.CITEXT(), nullable=False),
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("display_name", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=30), server_default="active", nullable=False),
        sa.Column("role", sa.String(length=20), server_default="user", nullable=False),
        sa.Column("locale", sa.String(length=10), server_default="en", nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default="UTC", nullable=False),
        sa.Column("country_code", sa.CHAR(length=2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('active','pending_verification','suspended','deletion_requested',"
            "'deleted')",
            name=op.f("ck_app_user_status"),
        ),
        sa.CheckConstraint("role IN ('user','support','admin')", name=op.f("ck_app_user_role")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_app_user")),
    )
    op.create_index("ux_app_user_email", "app_user", ["email"], unique=True)
    op.create_index("ix_app_user_status", "app_user", ["status"])

    op.create_table(
        "user_identity",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=True),
        sa.Column("totp_secret_ciphertext", sa.LargeBinary(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "provider IN ('password','google')", name=op.f("ck_user_identity_provider")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_user_identity_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_identity")),
        sa.UniqueConstraint(
            "provider", "subject", name=op.f("uq_user_identity_provider_subject")
        ),
    )
    op.create_index(op.f("ix_user_identity_user_id"), "user_identity", ["user_id"])

    op.create_table(
        "email_token",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("purpose", sa.String(length=20), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "purpose IN ('verify_email','reset_password','change_email')",
            name=op.f("ck_email_token_purpose"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_email_token_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_email_token")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_email_token_token_hash")),
    )
    op.create_index(op.f("ix_email_token_user_id"), "email_token", ["user_id"])

    op.create_table(
        "user_consent",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("version", sa.String(length=20), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.Column("ip_prefix", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=200), nullable=True),
        sa.CheckConstraint(
            "kind IN ('terms','privacy','ai_processing','telegram_alerts','email_alerts',"
            "'marketing')",
            name=op.f("ck_user_consent_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_user_consent_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_consent")),
    )
    op.create_index("ix_user_consent_latest", "user_consent", ["user_id", "kind", "at"])

    op.create_table(
        "api_idempotency",
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("key", sa.UUID(), nullable=False),
        sa.Column("method", sa.String(length=8), nullable=False),
        sa.Column("path", sa.String(length=200), nullable=False),
        sa.Column("body_sha256", sa.String(length=64), nullable=False),
        sa.Column("status_code", sa.SmallInteger(), nullable=False),
        sa.Column("response", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=_now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["app_user.id"],
            name=op.f("fk_api_idempotency_user_id_app_user"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "key", name=op.f("pk_api_idempotency")),
    )
    op.create_index(op.f("ix_api_idempotency_created_at"), "api_idempotency", ["created_at"])

    op.add_column("web_session", sa.Column("user_id", sa.UUID(), nullable=True))
    op.add_column("web_session", sa.Column("ip_prefix", sa.String(length=64), nullable=True))
    op.create_foreign_key(
        op.f("fk_web_session_user_id_app_user"),
        "web_session",
        "app_user",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        op.f("ix_web_session_user_id_expires_at"), "web_session", ["user_id", "expires_at"]
    )

    # ------------------------------------------------------------------ backfill
    conn = op.get_bind()
    owner = conn.execute(
        sa.text("SELECT username, password_hash FROM owner_account WHERE id = 1")
    ).first()
    if owner is None:
        return  # a fresh install: the first `auth set-password` creates the user
    # The owner's schedules already say which timezone they live in.
    tz = conn.scalar(
        sa.text("SELECT timezone FROM schedule ORDER BY created_at, name LIMIT 1")
    ) or "UTC"
    uid = uuid.uuid4()
    email = f"{owner.username}@localhost"
    conn.execute(
        sa.text(
            "INSERT INTO app_user (id, email, display_name, status, role, timezone,"
            " email_verified_at) VALUES (:id, :email, :name, 'active', 'admin', :tz, now())"
        ),
        {"id": uid, "email": email, "name": owner.username[:120], "tz": tz},
    )
    conn.execute(
        sa.text(
            "INSERT INTO user_identity (id, user_id, provider, subject, password_hash)"
            " VALUES (:id, :uid, 'password', :subject, :hash)"
        ),
        {"id": uuid.uuid4(), "uid": uid, "subject": email, "hash": owner.password_hash},
    )
    conn.execute(sa.text("UPDATE web_session SET user_id = :uid"), {"uid": uid})


def downgrade() -> None:
    # owner_account was never modified, so the old sign-in works after a downgrade.
    op.drop_index(op.f("ix_web_session_user_id_expires_at"), table_name="web_session")
    op.drop_constraint(
        op.f("fk_web_session_user_id_app_user"), "web_session", type_="foreignkey"
    )
    op.drop_column("web_session", "ip_prefix")
    op.drop_column("web_session", "user_id")
    op.drop_index(op.f("ix_api_idempotency_created_at"), table_name="api_idempotency")
    op.drop_table("api_idempotency")
    op.drop_index("ix_user_consent_latest", table_name="user_consent")
    op.drop_table("user_consent")
    op.drop_index(op.f("ix_email_token_user_id"), table_name="email_token")
    op.drop_table("email_token")
    op.drop_index(op.f("ix_user_identity_user_id"), table_name="user_identity")
    op.drop_table("user_identity")
    op.drop_index("ix_app_user_status", table_name="app_user")
    op.drop_index("ux_app_user_email", table_name="app_user")
    op.drop_table("app_user")
    # The citext extension is left installed: other objects may use it, and it is harmless.
