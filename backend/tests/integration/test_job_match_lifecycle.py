"""Job lifecycle and per-user job_match (M2.2b, migration 0016b, EB-023; TC-LIFE-01..02).

* The backfill gives every job a lifecycle from v1 verification and the owner a match
  for every job, mapped per DATABASE_MIGRATIONS §5; v1 ``skipped`` becomes dismissed.
* While v1 code writes verification, the database keeps lifecycle in step, records
  each change in ``job_event`` and counts reopenings; a v2 writer's lifecycle wins.
* Evaluation dual-writes the scope's user's match and keeps that user's own state.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.upgrade_checks import UpgradeChecks
from jobradar.bootstrap import Services
from jobradar.domain.matching import SCORING_VERSION as MATCHING_VERSION
from jobradar.domain.preferences import SCORING_VERSION as V1_VERSION
from jobradar.infrastructure.db.models import AppUser, Job, JobEvent, JobMatch
from jobradar.infrastructure.db.scope import user_scope
from tests.integration.test_api import _job
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def v1_matches(api_svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """These tests cover the v1 mirror into ``job_match`` (``JR_MATCH_SOURCE=v1``, the
    way back from M3.4d); the new matching's own writes are in test_matching."""
    monkeypatch.setattr(api_svc.evaluation, "_mirror", True)
    monkeypatch.setattr(api_svc.evaluation, "_match", None)


def _events(sessions: sessionmaker[Session], job: str) -> list[tuple[str, str | None, str | None]]:
    with sessions() as s:
        rows = s.execute(
            select(JobEvent.kind, JobEvent.from_status, JobEvent.to_status)
            .where(JobEvent.job_id == job)
            .order_by(JobEvent.id)
        )
        return [tuple(r) for r in rows]  # type: ignore[misc]


def _set_verification(sessions: sessionmaker[Session], job: str, state: str) -> Job:
    with sessions.begin() as s:
        s.execute(update(Job).where(Job.id == job).values(verification_state=state))
    with sessions() as s:
        found = s.get(Job, job)
        assert found is not None
        s.expunge(found)
        return found


# ------------------------------------------------------------------ lifecycle


def test_lifecycle_follows_v1_verification_and_records_events(
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:
    job = _job(api_svc)
    with sessions() as s:
        created = s.get(Job, job)
        assert created is not None
        assert created.lifecycle_status == "open_unverified"  # manual intake: unverified
    assert _events(sessions, job) == [("created", None, "open_unverified")]

    assert _set_verification(sessions, job, "verified_open").lifecycle_status == "open_verified"
    closed = _set_verification(sessions, job, "closed")
    assert (closed.lifecycle_status, closed.reopened_count) == ("closed", 0)
    reopened = _set_verification(sessions, job, "verified_open")
    assert (reopened.lifecycle_status, reopened.reopened_count) == ("open_verified", 1)
    assert _set_verification(sessions, job, "temporarily_unavailable").lifecycle_status == "stale"
    assert _events(sessions, job)[1:] == [
        ("lifecycle_changed", "open_unverified", "open_verified"),
        ("lifecycle_changed", "open_verified", "closed"),
        ("reopened", "closed", "open_verified"),
        ("lifecycle_changed", "open_verified", "stale"),
    ]


def test_other_updates_record_nothing_and_a_v2_writer_wins(
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:
    job = _job(api_svc)
    with sessions.begin() as s:
        s.execute(update(Job).where(Job.id == job).values(title="Renamed"))
    assert len(_events(sessions, job)) == 1  # only "created"
    with sessions.begin() as s:  # both columns set: the explicit lifecycle stands
        s.execute(
            update(Job)
            .where(Job.id == job)
            .values(verification_state="closed", lifecycle_status="removed_from_source")
        )
    with sessions() as s:
        assert s.scalar(select(Job.lifecycle_status).where(Job.id == job)) == (
            "removed_from_source"
        )


# ------------------------------------------------------------------ dual-write


@pytest.fixture
def two_users(sessions: sessionmaker[Session]) -> tuple[str, str]:
    with sessions.begin() as s:
        users = [AppUser(email=e, status="active", role="user") for e in ("a@x.test", "b@x.test")]
        s.add_all(users)
        s.flush()
        return str(users[0].id), str(users[1].id)


def _match(sessions: sessionmaker[Session], user: str, job: str) -> JobMatch | None:
    with sessions() as s:
        found = s.get(JobMatch, (user, job))
        if found is not None:
            s.expunge(found)
        return found


def test_evaluation_writes_each_users_own_match(
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
    two_users: tuple[str, str],
) -> None:
    with sessions() as s:
        owner = s.scalar(text("SELECT id FROM app_user WHERE role = 'admin'"))
    with user_scope(owner):  # SaaS has no fallback user once there are three
        job = _job(api_svc)  # intake evaluates as the scope's user
    with sessions() as s:
        stored = s.get(Job, job)
        assert stored is not None
    mine = _match(sessions, str(owner), job)
    assert mine is not None
    expected = {"eligible": "eligible", "rejected": "ineligible"}.get(stored.eligibility, "unknown")
    assert mine.eligibility == expected
    assert mine.rank_score == stored.priority
    assert mine.user_state == "new"
    a, b = two_users
    assert _match(sessions, a, job) is None
    with user_scope(a):
        api_svc.evaluation.evaluate_ids([stored.id])
    assert _match(sessions, a, job) is not None
    assert _match(sessions, b, job) is None


def test_skipping_dismisses_and_reevaluation_keeps_the_users_state(
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:
    job = _job(api_svc)
    with sessions() as s:
        owner = str(s.scalar(text("SELECT id FROM app_user WHERE role = 'admin'")))
    first = _match(sessions, owner, job)
    assert first is not None
    api_svc.tracker.set_status(Actor.cli(), job, "skipped")
    dismissed = _match(sessions, owner, job)
    assert dismissed is not None
    assert (dismissed.user_state, dismissed.dismissed_at is not None) == ("dismissed", True)
    api_svc.evaluation.evaluate_ids([dismissed.job_id])
    again = _match(sessions, owner, job)
    assert again is not None
    assert again.user_state == "dismissed"
    assert again.first_matched_at == first.first_matched_at
    api_svc.tracker.set_status(Actor.cli(), job, "shortlisted")
    restored = _match(sessions, owner, job)
    assert restored is not None
    assert (restored.user_state, restored.dismissed_at) == ("seen", None)


# ------------------------------------------------------------------ the migration


@pytest.fixture
def at_0016a(alembic_config: Config) -> Iterator[Config]:
    command.downgrade(alembic_config, "0016a")
    yield alembic_config
    command.upgrade(alembic_config, "head")


def test_backfill_maps_every_job_for_the_owner(
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
    at_0016a: Config,
) -> None:  # TC-MIG (DATABASE_MIGRATIONS §5)
    # Jobs written by v1 code before the upgrade (the schema is at 0016a now).
    ids = []
    for i, (verification, eligibility, india) in enumerate(
        [
            ("verified_open", "eligible", "confirmed"),
            ("temporarily_unavailable", "uncertain", "likely"),
            ("closed", "rejected", "excluded"),
            ("unverified", "unevaluated", "unknown"),
        ]
    ):
        with sessions.begin() as s:
            employer = s.scalar(text("SELECT id FROM employer LIMIT 1"))
            ids.append(
                s.scalar(
                    text(
                        "INSERT INTO job (id, company_id, title, normalized_title, "
                        "canonical_url, canonical_url_hash, remote_type, allowed_regions, "
                        "eligibility_evidence, locations, posted_at_kind, salary, tags, "
                        "description_text, description_sha256, sources, verification_state, "
                        "review_state, is_fixture, eligibility, india_eligibility, priority) "
                        "VALUES (gen_random_uuid(), :e, 'T', 't', :u, :h, 'unknown', '{}', "
                        "'{}', '{}', 'unknown', '{}', '{}', '', 'x', '{}', :v, 'unreviewed', "
                        "false, :el, :ind, 42.5) RETURNING id"
                    ),
                    {
                        "e": employer,
                        "u": f"https://x.test/{i}",
                        "h": f"h{i}",
                        "v": verification,
                        "el": eligibility,
                        "ind": india,
                    },
                )
            )
        if i == 3:
            with sessions.begin() as s:
                s.execute(
                    text(
                        "INSERT INTO application (job_id, user_id, status) VALUES "
                        "(:j, (SELECT id FROM app_user WHERE role = 'admin'), 'skipped')"
                    ),
                    {"j": ids[-1]},
                )
    command.upgrade(at_0016a, "head")
    with sessions() as s:
        rows = s.execute(
            text(
                "SELECT j.lifecycle_status, m.eligibility, m.geo_eligibility, m.rank_score, "
                "m.band, m.user_state FROM job j JOIN job_match m ON m.job_id = j.id "
                "WHERE j.id = ANY(:ids) ORDER BY j.canonical_url"
            ),
            {"ids": ids},
        ).all()
        assert [tuple(r) for r in rows] == [
            ("open_verified", "eligible", "eligible", 42.5, "weak", "new"),
            ("stale", "unknown", "likely_eligible", 42.5, "weak", "new"),
            ("closed", "ineligible", "ineligible", 42.5, "weak", "new"),
            ("open_unverified", "unknown", "unknown", 42.5, "weak", "dismissed"),
        ]
        assert s.scalar(text("SELECT count(*) FROM job_event")) == 0  # nothing back-dated
    checks = {
        c.name: c
        for c in UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None).run()
    }
    assert checks["Job and match"].result == "pass"
    assert checks["Lifecycle"].result == "pass"
    with sessions.begin() as s:  # the new matching's own verdicts are not v1 drift (M3.4d)
        s.execute(
            text("UPDATE job_match SET eligibility = 'eligible', scoring_version = :v"),
            {"v": MATCHING_VERSION},
        )
    checks = {
        c.name: c
        for c in UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None).run()
    }
    assert checks["Job and match"].result == "pass"
    with sessions.begin() as s:
        s.execute(text("UPDATE job_match SET scoring_version = :v"), {"v": V1_VERSION})
    with sessions.begin() as s:  # drift and a newly closed job are caught
        s.execute(text("UPDATE job_match SET eligibility = 'eligible'"))
        s.execute(text("UPDATE job SET lifecycle_status = 'closed' WHERE id = :j"), {"j": ids[0]})
    checks = {
        c.name: c
        for c in UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None).run()
    }
    assert checks["Job and match"].result == "fail"
    assert checks["Lifecycle"].result == "fail"
    command.downgrade(at_0016a, "0016a")  # and back
    with sessions() as s:
        assert s.scalar(text("SELECT to_regclass('public.job_match')")) is None
