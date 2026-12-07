"""Applications per user (M2.2a, migration 0016a, KI-10, EB-022).

* Two users can track the same job, each with their own status, history and
  idempotency keys, even on a connection where row-level security is inert (the
  personal edition connects as the tables' owner): queries name the user themselves.
* The migration keeps every application and its history; the downgrade refuses once
  two users track one job.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.exports import ELIGIBILITY_VALUES, ExportFilters
from jobradar.application.upgrade_checks import UpgradeChecks
from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import Application, AppUser
from jobradar.infrastructure.db.scope import user_scope
from tests.integration.test_api import _job
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration


@pytest.fixture
def two_users(sessions: sessionmaker[Session]) -> tuple[str, str]:
    with sessions.begin() as s:
        users = [AppUser(email=e, status="active", role="user") for e in ("a@x.test", "b@x.test")]
        s.add_all(users)
        s.flush()
        return str(users[0].id), str(users[1].id)


def test_two_users_track_the_same_job_independently(
    api_svc: Services,  # noqa: F811
    two_users: tuple[str, str],
) -> None:
    job = _job(api_svc)
    a, b = two_users
    tracker = api_svc.tracker
    with user_scope(a):
        tracker.set_status(Actor.cli(), job, "applied", idempotency_key="k1")
    with user_scope(b):
        change = tracker.set_status(Actor.cli(), job, "shortlisted", idempotency_key="k1")
        assert change.changed and not change.duplicate_request
        again = tracker.set_status(Actor.cli(), job, "interview", idempotency_key="k1")
        assert again.duplicate_request  # b's own key, seen before
        mine = tracker.list()
        assert [(v.job_id, v.status) for v in mine] == [(job, "shortlisted")]
        assert [h.to_status for h in mine[0].history] == ["shortlisted"]
        assert api_svc.runs.get_job(job).application_status == "shortlisted"
        rows = api_svc.exports.rows(ExportFilters(eligibility=tuple(ELIGIBILITY_VALUES)))
        assert {r["status"] for r in rows if r["job_id"] == job} == {"shortlisted"}
    with user_scope(a):
        view = tracker.get(job)
        assert view.status == "applied"
        assert view.applied_at is not None
        assert [h.to_status for h in view.history] == ["applied"]
        assert api_svc.runs.get_job(job).application_status == "applied"
        listed = api_svc.runs.list_jobs(limit=50)
        assert [j.application_status for j in listed if j.id == job] == ["applied"]


def test_a_user_without_an_application_sees_the_job_untracked(
    api_svc: Services,  # noqa: F811
    two_users: tuple[str, str],
) -> None:
    job = _job(api_svc)
    a, b = two_users
    with user_scope(a):
        api_svc.tracker.set_status(Actor.cli(), job, "applied")
    with user_scope(b):
        assert api_svc.tracker.list() == []
        assert api_svc.tracker.get(job).status == "new"
        assert api_svc.runs.get_job(job).application_status is None


# ------------------------------------------------------------------ the migration


@pytest.fixture
def at_head_after(alembic_config: Config) -> Iterator[Config]:
    yield alembic_config
    command.upgrade(alembic_config, "head")


def test_migration_keeps_every_application_and_round_trips(
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
    at_head_after: Config,
) -> None:
    job = _job(api_svc)
    api_svc.tracker.set_status(Actor.cli(), job, "applied", note="sent")
    with sessions() as s:
        before = s.execute(select(Application.id, Application.status)).all()
    command.downgrade(at_head_after, "0015")
    with sessions() as s:
        pk = s.scalar(
            text(
                "SELECT string_agg(a.attname, ',') FROM pg_index i JOIN pg_attribute a "
                "ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
                "WHERE i.indrelid = 'application'::regclass AND i.indisprimary"
            )
        )
        assert pk == "job_id"
        assert s.scalar(text("SELECT count(*) FROM application_event")) == 1
    command.upgrade(at_head_after, "head")
    with sessions() as s:
        after = s.execute(select(Application.status)).all()
        assert [r.status for r in after] == [r.status for r in before]
        assert s.scalar(text("SELECT count(*) FROM application WHERE id IS NULL")) == 0
    assert [h.to_status for h in api_svc.tracker.get(job).history] == ["applied"]
    checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None).run()
    apps = next(c for c in checks if c.name == "Applications")
    assert (apps.result, apps.detail) == ("pass", "1 kept, one per user and job")


def test_downgrade_refuses_when_two_users_track_one_job(
    api_svc: Services,  # noqa: F811
    two_users: tuple[str, str],
    at_head_after: Config,
) -> None:
    job = _job(api_svc)
    for user in two_users:
        with user_scope(user):
            api_svc.tracker.set_status(Actor.cli(), job, "applied")
    with pytest.raises(RuntimeError, match="0016a downgrade refused: 1 job"):
        command.downgrade(at_head_after, "0015")
