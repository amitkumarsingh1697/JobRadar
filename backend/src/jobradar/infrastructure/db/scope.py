"""Whose data a transaction may touch: the user scope (ADR-V2-008, TDD §15).

Every transaction on an app engine (:func:`install_scope`), ORM or Core:

* sets ``app.user_id`` for that transaction only (``set_config(..., true)``) to the
  scope's user, so the row-level security policies of migration 0013 show and accept
  only that user's rows in user-owned tables. With no user it is an empty string and
  those tables look empty: failing closed.
* stamps new ORM rows of user-owned tables that name no user with the scope's user, so
  every writer sets ``user_id``. Core inserts pass :func:`scoped_user_id` themselves.

The scope comes from :func:`user_scope` (the API sets it per request from the signed-in
session). When nothing set it, the configured *fallback* decides:

* ``owner`` (self-hosted): the owner, the first admin user. The edition has exactly one
  user, so the CLI, scheduler, worker and bot keep working unchanged.
* ``sole_user`` (SaaS until every entry point scopes itself, M1.5): the user only when
  exactly one exists. With two or more users, unscoped work sees nothing.
* ``none``: no fallback at all.

Row-level security never binds a superuser, a ``BYPASSRLS`` role or the tables' owner,
so in SaaS the app connects as a role that owns nothing (``jobradar config check``
refuses otherwise). Self-hosted installs connect as the owner or the container's
superuser: there the policies are inert and the edition behaves exactly as before.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import ColumnElement, Connection, event, false, inspect
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from jobradar.infrastructure.db.models import USER_OWNED

Fallback = Literal["owner", "sole_user", "none"]

_current: ContextVar[uuid.UUID | None] = ContextVar("jobradar_user_scope", default=None)
_FALLBACK_SQL: dict[str, str] = {
    "owner": "SELECT id::text FROM app_user WHERE role = 'admin' ORDER BY created_at LIMIT 1",
    "sole_user": "SELECT CASE WHEN count(*) = 1 THEN min(id::text) END FROM app_user "
    "WHERE status <> 'deleted'",
}


@dataclass(slots=True)
class _Config:
    fallback: Fallback = "owner"
    user_owned: frozenset[str] = field(default_factory=lambda: USER_OWNED)


_config = _Config()


def configure_scope(*, fallback: Fallback) -> None:
    """Set the fallback for unscoped work (bootstrap, once per process)."""
    _config.fallback = fallback


def scope_fallback() -> Fallback:
    return _config.fallback


@contextmanager
def user_scope(user_id: uuid.UUID | str | None) -> Iterator[None]:
    """Run the block as ``user_id``. ``None`` leaves the fallback in charge."""
    value = uuid.UUID(str(user_id)) if user_id else None
    token = _current.set(value)
    try:
        yield
    finally:
        _current.reset(token)


def set_request_scope(user_id: uuid.UUID | str | None) -> None:
    """Scope the rest of the current task (one API request) to ``user_id``.

    Unlike :func:`user_scope` nothing resets it: each request runs in its own context.
    """
    _current.set(uuid.UUID(str(user_id)) if user_id else None)


def current_user_id() -> uuid.UUID | None:
    return _current.get()


def _cursor_value(connection: Connection, sql: str, params: tuple[Any, ...] = ()) -> Any:
    cursor = connection.connection.dbapi_connection.cursor()  # type: ignore[union-attr]
    try:
        cursor.execute(sql, params)
        row = cursor.fetchone()
    finally:
        cursor.close()
    return row[0] if row else None


def _on_begin(connection: Connection) -> None:
    """Every transaction on an app engine, ORM or Core, starts with its user set.

    Runs on the raw DBAPI cursor: the SQLAlchemy transaction is still being opened.
    """
    scoped = _current.get()
    if scoped is not None:
        uid = str(scoped)
        _cursor_value(connection, "SELECT set_config('app.user_id', %s, true)", (uid,))
    elif _config.fallback != "none" and _cursor_value(
        connection, "SELECT to_regclass('public.app_user') IS NOT NULL"
    ):  # checked each time: a migration may add or drop the table under a pooled connection
        uid = _cursor_value(
            connection,
            "SELECT set_config('app.user_id', "
            f"coalesce(({_FALLBACK_SQL[_config.fallback]}), ''), true)",
        )
    else:
        uid = _cursor_value(connection, "SELECT set_config('app.user_id', '', true)")
    connection.info["user_id"] = uuid.UUID(uid) if uid else None


def scoped_user_id(session: Session) -> uuid.UUID | None:
    """The user the session's current transaction runs as (None: no user)."""
    return session.connection().info.get("user_id")


def mine(session: Session, user_column: Any) -> ColumnElement[bool]:
    """``user_column`` names the scope's user; with no user, nothing matches.

    Row-level security already filters a SaaS connection. Queries add this too where
    the edition connects as the tables' owner (RLS inert) and where a join on a
    per-user table must pick that user's row rather than any user's.
    """
    uid = scoped_user_id(session)
    return user_column == uid if uid is not None else false()


@event.listens_for(Session, "before_flush")
def _before_flush(session: Session, flush_context: Any, instances: Any) -> None:
    user_owned = _config.user_owned
    pending = [
        obj
        for obj in session.new
        if inspect(obj).mapper.local_table.name in user_owned
        and getattr(obj, "user_id", None) is None
    ]
    if not pending:
        return
    uid = scoped_user_id(session)
    if uid is None:
        return  # NOT NULL / row-level security refuse the row: failing closed
    for obj in pending:
        obj.user_id = uid


def install_scope(engine: Engine) -> None:
    """Make ``engine`` an app engine: its transactions carry the user scope."""
    if not event.contains(engine, "begin", _on_begin):
        event.listen(engine, "begin", _on_begin)
