"""v2 target vocabulary: table renames (ADR-V2-019) and the Telegram account owner

1. Renames tables to the target vocabulary. PostgreSQL renames are metadata only: no
   row is rewritten, and foreign keys, row-level security policies and grants follow
   the table.
2. Renames every primary key, unique, check, foreign key and index named after a
   renamed table so names keep matching the naming convention (``pk_<table>``,
   ``fk_<table>_<column>_<referred table>`` ...), and the tables' own sequences.
3. ``telegram_account`` (was ``telegram_link``): its ``user_id`` held the Telegram user
   id, so it becomes ``telegram_user_id``; a new ``user_id`` names the owning
   ``app_user`` (backfilled with the owner; required, foreign key, index, row-level
   security like every user-owned table). One active link per user, and one active
   link per Telegram account.

Column names such as ``company_id`` are unchanged here; they move with the module
rewrites that reshape those tables (DATABASE_MIGRATIONS §9, M1.4b).

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-07 17:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RENAMES = {
    "company": "employer",
    "company_alias": "employer_alias",
    "company_domain": "employer_domain",
    "company_fact": "employer_fact",
    "company_snapshot": "employer_snapshot",
    "company_score": "employer_score",
    "company_decision": "employer_decision",
    "company_merge_candidate": "employer_merge_candidate",
    "company_board": "employer_source",
    "source": "source_provider",
    "source_observation": "job_source_record",
    "source_job_identity": "job_source_identity",
    "telegram_link": "telegram_account",
    "telegram_pairing": "telegram_link_token",
    "web_session": "user_session",
}
POLICY = "user_isolation"
SCOPE = "user_id = nullif(current_setting('app.user_id', true), '')::uuid"
MAX_NAME = 63


def _renamed(name: str, table: str, old: str, new: str, referred: dict[str, str]) -> str:
    """``name`` (a constraint or index of ``table``, formerly ``old``) under ``new``."""
    for kind in ("pk", "uq", "ck", "fk", "ix", "ux"):
        if name == f"{kind}_{old}" or name.startswith(f"{kind}_{old}_"):
            name = f"{kind}_{new}{name[len(kind) + 1 + len(old) :]}"
            break
    for was, now in referred.items():  # fk_<table>_<column>_<referred table>
        if name.startswith("fk_") and name.endswith(f"_{was}"):
            name = name[: -len(was)] + now
            break
    return name


def _check_length(name: str) -> None:
    if len(name) > MAX_NAME:  # PostgreSQL would silently truncate it
        raise RuntimeError(f"name too long after the rename: {name}")


def _rename_names(conn: sa.Connection, mapping: dict[str, str]) -> None:
    """Rename constraints and indexes after the tables in ``mapping`` (old → new)."""
    tables = {new: old for old, new in mapping.items()}
    constraints = conn.execute(
        sa.text(
            "SELECT c.conname, t.relname, c.contype, r.relname "
            "FROM pg_constraint c JOIN pg_class t ON t.oid = c.conrelid "
            "LEFT JOIN pg_class r ON r.oid = c.confrelid "
            "WHERE t.relnamespace = 'public'::regnamespace"
        )
    ).all()
    for name, table, contype, referred_table in constraints:
        old = tables.get(table, table)
        referred = (
            {tables[referred_table]: referred_table}
            if contype == "f" and referred_table in tables
            else {}
        )
        target = _renamed(name, table, old, table, referred)
        if target != name:
            _check_length(target)
            op.execute(sa.text(f'ALTER TABLE "{table}" RENAME CONSTRAINT "{name}" TO "{target}"'))
    indexes = conn.execute(
        sa.text(
            "SELECT i.relname, t.relname FROM pg_index x "
            "JOIN pg_class i ON i.oid = x.indexrelid JOIN pg_class t ON t.oid = x.indrelid "
            "WHERE t.relnamespace = 'public'::regnamespace "
            "AND NOT EXISTS (SELECT 1 FROM pg_constraint c WHERE c.conindid = x.indexrelid)"
        )
    ).all()
    for name, table in indexes:
        if table not in tables:
            continue
        target = _renamed(name, table, tables[table], table, {})
        if target != name:
            _check_length(target)
            op.execute(sa.text(f'ALTER INDEX "{name}" RENAME TO "{target}"'))
    for old, new in mapping.items():
        seq = conn.scalar(sa.text("SELECT to_regclass(:s)"), {"s": f"public.{old}_id_seq"})
        if seq is not None:
            op.execute(sa.text(f'ALTER SEQUENCE "{old}_id_seq" RENAME TO "{new}_id_seq"'))


def upgrade() -> None:
    conn = op.get_bind()
    for old, new in RENAMES.items():
        op.rename_table(old, new)
    _rename_names(conn, RENAMES)

    # telegram_account: the Telegram id gets its own name; user_id now names the owner.
    op.alter_column("telegram_account", "user_id", new_column_name="telegram_user_id")
    op.add_column("telegram_account", sa.Column("user_id", sa.UUID(), nullable=True))
    owner = conn.scalar(
        sa.text("SELECT id FROM app_user WHERE role = 'admin' ORDER BY created_at LIMIT 1")
    )
    if owner is not None:
        account = sa.table("telegram_account", sa.column("user_id"))
        conn.execute(account.update().values(user_id=owner))
    op.alter_column("telegram_account", "user_id", existing_type=sa.UUID(), nullable=False)
    op.create_foreign_key(
        op.f("fk_telegram_account_user_id_app_user"),
        "telegram_account",
        "app_user",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(op.f("ix_telegram_account_user_id"), "telegram_account", ["user_id"])
    op.drop_index("ux_telegram_account_active", table_name="telegram_account")
    op.create_index(
        "ux_telegram_account_active",
        "telegram_account",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("unlinked_at IS NULL"),
    )
    op.create_index(
        "ux_telegram_account_telegram_user_active",
        "telegram_account",
        ["telegram_user_id"],
        unique=True,
        postgresql_where=sa.text("unlinked_at IS NULL"),
    )
    op.execute(sa.text('ALTER TABLE "telegram_account" ENABLE ROW LEVEL SECURITY'))
    op.execute(
        sa.text(
            f'CREATE POLICY {POLICY} ON "telegram_account" USING ({SCOPE}) WITH CHECK ({SCOPE})'
        )
    )


def downgrade() -> None:
    op.execute(sa.text(f'DROP POLICY IF EXISTS {POLICY} ON "telegram_account"'))
    op.execute(sa.text('ALTER TABLE "telegram_account" DISABLE ROW LEVEL SECURITY'))
    op.drop_index("ux_telegram_account_telegram_user_active", table_name="telegram_account")
    op.drop_index("ux_telegram_account_active", table_name="telegram_account")
    op.create_index(
        "ux_telegram_account_active",
        "telegram_account",
        [sa.text("(1)")],
        unique=True,
        postgresql_where=sa.text("unlinked_at IS NULL"),
    )
    op.drop_index(op.f("ix_telegram_account_user_id"), table_name="telegram_account")
    op.drop_constraint(
        op.f("fk_telegram_account_user_id_app_user"), "telegram_account", type_="foreignkey"
    )
    op.drop_column("telegram_account", "user_id")
    op.alter_column("telegram_account", "telegram_user_id", new_column_name="user_id")

    back = {new: old for old, new in RENAMES.items()}
    for new, old in back.items():
        op.rename_table(new, old)
    _rename_names(op.get_bind(), back)
