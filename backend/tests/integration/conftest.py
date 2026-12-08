"""Integration tests run against a real PostgreSQL (never SQLite).

Set JR_TEST_DATABASE_URL, e.g. postgresql+psycopg://postgres@localhost:5432/jobradar_test.
The database is migrated from scratch once per session and truncated before each test,
so the suite refuses any database whose name does not contain "test": pointing it at a
real JobRadar database by mistake would erase it.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from jobradar.infrastructure.db.session import get_engine, session_factory

URL = os.environ.get("JR_TEST_DATABASE_URL")
BACKEND = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.integration


def _alembic() -> Config:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.attributes["database_url"] = URL
    cfg.attributes["configure_logger"] = False
    return cfg


# Reference data seeded by migrations: kept between tests, like the schema.
REFERENCE = (
    "alembic_version",
    "country",
    "geo_region",
    "geo_region_country",
    "role_category",
    "role_family",
    "role_title",
    "role_family_skill",
    "role_family_exclusion",
    "skill",
    "skill_alias",
    "skill_equivalence",
    "scoring_config",
)


def _truncate(conn: Connection) -> None:
    tables = (
        conn.execute(
            text(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname='public' AND NOT (tablename = ANY(:keep))"
            ),
            {"keep": list(REFERENCE)},
        )
        .scalars()
        .all()
    )
    if tables:
        conn.execute(text("TRUNCATE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))


@pytest.fixture(scope="session")
def migrated() -> str:
    if not URL:
        pytest.skip("JR_TEST_DATABASE_URL is not set")
    if "test" not in (make_url(URL).database or ""):
        pytest.exit(
            "JR_TEST_DATABASE_URL must name a throwaway database whose name contains 'test' "
            "(the suite drops and truncates every table).",
            returncode=2,
        )
    cfg = _alembic()
    with get_engine(URL).begin() as conn:
        _truncate(conn)  # a guarded downgrade (0016a) refuses data a previous run left
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return URL


@pytest.fixture
def sessions(migrated: str) -> Iterator[sessionmaker[Session]]:
    engine = get_engine(migrated)
    with engine.begin() as conn:
        _truncate(conn)
        conn.execute(
            text(
                "INSERT INTO employer (id, name, normalized_name, status) "
                "VALUES (gen_random_uuid(), 'CLOUDSUFI', 'cloudsufi', 'blocked')"
            )
        )
        # The self-hosted owner every user-owned row belongs to (migration 0013).
        conn.execute(
            text(
                "INSERT INTO app_user (id, email, display_name, status, role) "
                "VALUES (gen_random_uuid(), 'owner@localhost', 'Owner', 'active', 'admin')"
            )
        )
    yield session_factory(migrated)


@pytest.fixture
def alembic_config(migrated: str) -> Config:
    return _alembic()
