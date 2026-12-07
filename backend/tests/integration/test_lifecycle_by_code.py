"""Collection writes job lifecycle itself (M2.3c, migration 0016e, EB-023).

* Absence from two complete fetches 12 h apart is ``removed_from_source`` (not
  ``closed``), with evidence and an event pointing at the source run.
* A removed job listed again reopens (``reopened`` event, count, evidence cleared).
* Open jobs of a board with no complete fetch for 2 × refresh become ``stale``; a
  board with no source run yet is left alone; listing again reopens them as open.
* Writers outside collection keep the trigger's derivation from verification.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.infrastructure.db.models import (
    CompanyBoard,
    Job,
    JobEvent,
    SourceRun,
    VerificationCheck,
)
from tests.integration.test_pipeline import _add_board
from tests.integration.test_source_runs import Board, _collect

pytestmark = pytest.mark.integration
URL = "https://boards.greenhouse.io/stripe/jobs/{}"


@pytest.fixture
def board(sessions: sessionmaker[Session]) -> Board:
    _add_board(sessions, "Stripe", "stripe")
    return Board()


def _job(s: Session, n: int) -> Job:
    job = s.scalar(select(Job).where(Job.canonical_url == URL.format(n)))
    assert job is not None
    return job


def _age(sessions: sessionmaker[Session], hours: int) -> None:
    """Pretend everything so far happened ``hours`` earlier."""
    shift = timedelta(hours=hours)
    with sessions.begin() as s:
        s.execute(
            update(VerificationCheck)
            .where(VerificationCheck.signal == "absent")
            .values(at=VerificationCheck.at - shift)
        )
        s.execute(update(Job).values(last_listed_at=Job.last_listed_at - shift))
        s.execute(update(SourceRun).values(started_at=SourceRun.started_at - shift))
        s.execute(
            update(CompanyBoard).values(
                last_complete_success_at=CompanyBoard.last_complete_success_at - shift
            )
        )


def test_absence_removes_from_source_with_evidence_then_reopens(
    sessions: sessionmaker[Session], board: Board
) -> None:  # TC-LIFE-02, TC-LIFE-03
    board.ids = range(1, 8)
    _collect(sessions, board)
    with sessions() as s:
        assert _job(s, 7).lifecycle_status == "open_verified"
    board.ids = range(1, 7)  # job 7 missing (7 → 6 is a plausible drop)
    _collect(sessions, board)
    with sessions() as s:
        assert _job(s, 7).lifecycle_status == "open_verified"  # one absence proves nothing
    _age(sessions, 13)
    _collect(sessions, board)
    with sessions() as s:
        job = _job(s, 7)
        assert job.verification_state == "closed"
        assert job.lifecycle_status == "removed_from_source"
        evidence = job.closure_evidence or {}
        last_run = s.scalars(select(SourceRun).order_by(SourceRun.started_at.desc())).first()
        assert last_run is not None and evidence["source_run_id"] == str(last_run.id)
        assert evidence["kind"] == "absent_from_source" and "absent from" in evidence["detail"]
        event = s.scalars(
            select(JobEvent).where(JobEvent.job_id == job.id).order_by(JobEvent.id.desc())
        ).first()
        assert event is not None and event.to_status == "removed_from_source"
        assert event.source_run_id == last_run.id
    board.ids = range(1, 8)
    _collect(sessions, board)
    with sessions() as s:
        job = _job(s, 7)
        assert (job.lifecycle_status, job.reopened_count, job.closure_evidence) == (
            "open_verified",
            1,
            None,
        )
        kinds = list(
            s.scalars(select(JobEvent.kind).where(JobEvent.job_id == job.id).order_by(JobEvent.id))
        )
        assert kinds[-1] == "reopened"


def test_failed_collection_makes_jobs_stale_and_listing_reopens_them(
    sessions: sessionmaker[Session], board: Board
) -> None:  # TC-LIFE-02 (stale)
    _collect(sessions, board)
    _age(sessions, 13)  # last complete fetch 13 h ago; refresh is 6 h, so the window is 12 h
    board.status = 503
    _collect(sessions, board)
    with sessions() as s:
        statuses = set(s.scalars(select(Job.lifecycle_status)))
        assert statuses == {"stale"}
        assert set(s.scalars(select(Job.verification_state))) == {"verified_open"}  # v1 kept
    board.status = 200
    _collect(sessions, board)
    with sessions() as s:
        assert set(s.scalars(select(Job.lifecycle_status))) == {"open_verified"}


def test_a_recent_complete_fetch_keeps_jobs_open(
    sessions: sessionmaker[Session], board: Board
) -> None:
    _collect(sessions, board)
    _age(sessions, 6)
    board.status = 503
    _collect(sessions, board)
    with sessions() as s:
        assert set(s.scalars(select(Job.lifecycle_status))) == {"open_verified"}
        b = s.scalars(select(CompanyBoard)).one()
        assert b.next_due_at is not None and b.next_due_at > datetime.now(UTC)


def test_a_board_without_source_runs_is_never_made_stale(
    sessions: sessionmaker[Session], board: Board
) -> None:  # pre-0016d boards on an upgraded install
    _collect(sessions, board)
    with sessions.begin() as s:
        s.execute(update(CompanyBoard).values(last_complete_success_at=None, last_good_run_id=None))
        s.execute(SourceRun.__table__.delete())
        s.execute(update(Job).values(last_listed_at=Job.last_listed_at - timedelta(days=3)))
    board.status = 503  # the failing run's own source run is the first evidence
    _collect(sessions, board)
    with sessions() as s:
        assert set(s.scalars(select(Job.lifecycle_status))) == {"open_verified"}


def test_other_writers_keep_the_trigger_derivation(
    sessions: sessionmaker[Session], board: Board
) -> None:
    _collect(sessions, board)
    with sessions.begin() as s:
        _job(s, 1).verification_state = "restricted"
    with sessions() as s:
        assert _job(s, 1).lifecycle_status == "restricted"
