"""EB-002: the synthetic self-hosted instance used to rehearse v2 migrations (TC-MIG-01)."""

from __future__ import annotations

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from tests.fixtures.synthetic_instance import assert_safe_target, build

pytestmark = pytest.mark.integration


def test_builds_live_looking_synthetic_data(sessions: sessionmaker[Session], migrated: str) -> None:
    summary = build(migrated, jobs=150, seed=7, migrate=False)
    assert summary.runs == ["succeeded", "succeeded", "succeeded"]
    c = summary.counts
    assert c["job"] >= 150 and c["application"] >= 5 and c["application_event"] > c["application"]
    assert c["closed_jobs"] > 0, "postings removed from boards must close by the real rule"
    assert c["dedupe_candidate"] > 0 and c["preference_revision"] >= 2
    with sessions() as s:
        assert s.scalar(text("SELECT count(*) FROM job WHERE is_fixture")) == 0
        names = set(s.scalars(text("SELECT name FROM employer WHERE name <> 'CLOUDSUFI'")))
        urls = set(
            s.scalars(
                text(
                    "SELECT DISTINCT split_part(canonical_url, '/', 3) FROM job WHERE canonical_url LIKE 'http%'"
                )
            )
        )
    assert names and all(n.startswith("Synthetic Co ") for n in names)
    assert urls <= {"boards.greenhouse.io", "remotive.com"}


def test_refuses_a_database_that_is_not_disposable(
    sessions: sessionmaker[Session], migrated: str
) -> None:
    with pytest.raises(SystemExit, match="name must contain"):
        assert_safe_target("postgresql+psycopg://u@localhost/jobradar", sessions)
    build(migrated, jobs=50, seed=1, migrate=False)
    with pytest.raises(SystemExit, match="already holds jobs"):
        assert_safe_target(migrated, sessions)
