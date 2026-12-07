"""Per-user data isolation (ADR-V2-008, migration 0013): TC-ISO-01..05.

Row-level security binds neither superusers nor the tables' owner, and the suite
connects as one of those. So these tests switch to a probe role that owns nothing,
the way the SaaS app connects. Creating it needs CREATEROLE (CI's database user is a
superuser); without it they are skipped.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import create_engine, event, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.auth import AuthService, ensure_owner, owner_user_id
from jobradar.infrastructure.db import scope
from jobradar.infrastructure.db.models import USER_OWNED, AppUser, PreferenceRevision
from jobradar.infrastructure.db.scope import configure_scope, scoped_user_id, user_scope
from jobradar.infrastructure.db.session import get_engine

PROBE = "jobradar_rls_probe"


def _user(s: Session, email: str, role: str = "user") -> uuid.UUID:
    user = AppUser(email=email, status="active", role=role)
    s.add(user)
    s.flush()
    return user.id


def _prefs(s: Session, user_id: uuid.UUID, revision: int) -> None:
    s.add(
        PreferenceRevision(
            user_id=user_id, revision=revision, created_by="test", body={}, is_current=True
        )
    )


@pytest.fixture
def two_users(sessions: sessionmaker[Session]) -> tuple[uuid.UUID, uuid.UUID]:
    """Users A (the owner) and B, each with preference revision 1 marked current."""
    with sessions.begin() as s:
        a = owner_user_id(s)
        assert a is not None
        b = _user(s, "b@example.test")
        _prefs(s, a, 1)
        _prefs(s, b, 1)  # TC-ISO-04: revision numbers and "current" are per user
    return a, b


@pytest.fixture
def probe(migrated: str) -> Iterator[sessionmaker[Session]]:
    """Sessions that run as a role that owns nothing, like the SaaS app."""
    owner_engine = get_engine(migrated)
    with owner_engine.begin() as conn:
        can = conn.execute(
            text("SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user")
        ).scalar()
        if not can:
            pytest.skip("needs a database role that may create roles")
        if not conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": PROBE}):
            conn.execute(text(f"CREATE ROLE {PROBE} NOLOGIN NOBYPASSRLS"))
            conn.execute(text(f"GRANT {PROBE} TO current_user"))
        conn.execute(
            text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {PROBE}")
        )
    engine = create_engine(migrated)

    @event.listens_for(engine, "connect")
    def _as_probe(dbapi_connection: Any, record: Any) -> None:
        with dbapi_connection.cursor() as cur:
            cur.execute(f"SET ROLE {PROBE}")
        dbapi_connection.commit()

    scope.install_scope(engine)
    try:
        yield sessionmaker(bind=engine, expire_on_commit=False)
    finally:
        engine.dispose()


@pytest.fixture
def fallback() -> Iterator[None]:
    yield
    configure_scope(fallback="owner")


def _revisions(s: Session) -> list[uuid.UUID]:
    return list(s.scalars(select(PreferenceRevision.user_id)))


def test_scoped_user_sees_and_changes_only_own_rows(
    two_users: tuple[uuid.UUID, uuid.UUID], probe: sessionmaker[Session]
) -> None:  # TC-ISO-01, TC-ISO-02
    a, b = two_users
    with user_scope(b), probe.begin() as s:
        assert _revisions(s) == [b]
        changed = s.execute(
            update(PreferenceRevision)
            .where(PreferenceRevision.user_id == a)
            .values(note="x")
            .returning(PreferenceRevision.id)
        ).all()
        assert changed == []  # A's rows are not even visible to B
    with user_scope(a), probe.begin() as s:
        assert _revisions(s) == [a]
        assert s.scalar(select(func.count()).select_from(PreferenceRevision)) == 1


def test_writing_a_row_for_another_user_is_refused(
    two_users: tuple[uuid.UUID, uuid.UUID], probe: sessionmaker[Session]
) -> None:  # TC-ISO-03
    a, b = two_users
    with (
        pytest.raises(DBAPIError, match="row-level security"),
        user_scope(a),
        probe.begin() as s,
    ):
        _prefs(s, b, 2)


def test_new_rows_are_stamped_with_the_scope_user(
    two_users: tuple[uuid.UUID, uuid.UUID], probe: sessionmaker[Session]
) -> None:
    _, b = two_users
    with user_scope(b), probe.begin() as s:
        assert scoped_user_id(s) == b
        s.add(PreferenceRevision(revision=2, created_by="test", body={}, is_current=False))
    with user_scope(b), probe() as s:
        assert sorted(s.scalars(select(PreferenceRevision.revision))) == [1, 2]


def test_unscoped_work_fails_closed_with_several_users(
    two_users: tuple[uuid.UUID, uuid.UUID], probe: sessionmaker[Session], fallback: None
) -> None:  # TC-ISO-05
    a, _ = two_users
    configure_scope(fallback="sole_user")  # SaaS before M1.5
    with probe() as s:
        assert _revisions(s) == []
        assert scoped_user_id(s) is None
    configure_scope(fallback="none")
    with probe() as s:
        assert _revisions(s) == []
    configure_scope(fallback="owner")  # the self-hosted edition: the owner
    with probe() as s:
        assert _revisions(s) == [a]


def test_sole_user_fallback_scopes_to_the_only_user(
    sessions: sessionmaker[Session], probe: sessionmaker[Session], fallback: None
) -> None:
    with sessions.begin() as s:
        a = owner_user_id(s)
        assert a is not None
        _prefs(s, a, 1)
    configure_scope(fallback="sole_user")
    with probe() as s:
        assert _revisions(s) == [a]


def test_rows_without_a_user_are_refused(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as s:
        s.execute(text("DELETE FROM app_user"))
    with pytest.raises(IntegrityError, match="user_id"), sessions.begin() as s:
        _prefs(s, None, 1)  # type: ignore[arg-type]


def test_every_user_owned_table_has_a_policy(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        rows = s.execute(
            text(
                "SELECT c.relname, c.relrowsecurity, count(p.polname) FROM pg_class c "
                "LEFT JOIN pg_policy p ON p.polrelid = c.oid "
                "WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r' "
                "AND c.relrowsecurity GROUP BY c.relname, c.relrowsecurity"
            )
        ).all()
    assert {r[0] for r in rows} == USER_OWNED
    assert all(r[1] and r[2] == 1 for r in rows)


def test_ensure_owner_creates_a_placeholder_the_password_adopts(
    sessions: sessionmaker[Session],
) -> None:
    with sessions.begin() as s:
        s.execute(text("DELETE FROM app_user"))
    first = ensure_owner(sessions)
    assert first is not None and ensure_owner(sessions) == first
    AuthService(sessions).set_password(Actor.cli(), "amit", "correct horse battery")
    with sessions() as s:
        users = s.execute(select(AppUser.id, AppUser.email, AppUser.role)).all()
    assert [(u.id, u.email, u.role) for u in users] == [(first, "amit@localhost", "admin")]
