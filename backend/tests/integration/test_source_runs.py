"""Per-board source runs, J-1/J-2 and board health (M2.3b, migration 0016d, EB-023).

* Every catalog board a run collects gets a ``source_run`` with its outcome and counts.
* J-2: a count that collapses is ``suspect_empty`` and is not absence evidence, so the
  jobs missing from it stay open.
* Failures degrade the board, repeated ones make it failing, a success recovers it,
  each with one health event.
* A board another run is collecting is skipped (``ux_source_run_active``).
* Retention keeps each board's last good run.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.retention import RetentionService
from jobradar.infrastructure.db.models import (
    CompanyBoard,
    Job,
    Run,
    SourceHealthEvent,
    SourceRun,
)
from tests.integration.helpers import ACTOR, services
from tests.integration.test_pipeline import _add_board

pytestmark = pytest.mark.integration


def _jobs(ids: range) -> str:
    return json.dumps(
        {
            "jobs": [
                {
                    "id": i,
                    "title": f"Backend Engineer {i}",
                    "updated_at": "2026-11-29T00:00:00Z",
                    "location": {"name": "Remote"},
                    "absolute_url": f"https://boards.greenhouse.io/stripe/jobs/{i}",
                    "content": "&lt;p&gt;x&lt;/p&gt;",
                }
                for i in ids
            ]
        }
    )


class Board:
    """A fake Greenhouse board whose answer the test changes between runs."""

    def __init__(self) -> None:
        self.status = 200
        self.ids = range(1, 11)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.headers["host"] != "boards-api.greenhouse.io":
            return httpx.Response(503)
        if self.status != 200:
            return httpx.Response(self.status)
        return httpx.Response(
            200, text=_jobs(self.ids), headers={"content-type": "application/json"}
        )


@pytest.fixture
def board(sessions: sessionmaker[Session]) -> Board:
    _add_board(sessions, "Stripe", "stripe")
    return Board()


def _collect(sessions: sessionmaker[Session], fake: Board) -> None:
    _, _, runs, _ = services(sessions, fake)
    runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))


def _runs(s: Session) -> list[SourceRun]:
    return list(s.scalars(select(SourceRun).order_by(SourceRun.started_at)))


def _board(s: Session) -> CompanyBoard:
    return s.scalars(select(CompanyBoard).where(CompanyBoard.board_token == "stripe")).one()


def _events(s: Session) -> list[str]:
    return list(s.scalars(select(SourceHealthEvent.kind).order_by(SourceHealthEvent.id)))


def test_a_complete_fetch_records_a_succeeded_source_run(
    sessions: sessionmaker[Session], board: Board
) -> None:  # TC-SRC-09 (success path)
    _collect(sessions, board)
    with sessions() as s:
        (run,) = _runs(s)
        b = _board(s)
        assert run.employer_source_id == b.id and run.run_id is not None
        assert (run.status, run.fetched, run.valid, run.rejected) == ("succeeded", 10, 10, 0)
        assert (run.pages_fetched, run.requests, run.http_status_last) == (1, 1, 200)
        assert run.finished_at is not None and run.adapter_version
        assert b.health == "ok" and b.consecutive_failures == 0
        assert b.last_complete_success_at is not None and b.last_good_run_id == run.id
        assert b.last_job_count == 10 and b.parser_version == run.adapter_version
        assert _events(s) == []


def test_a_collapsed_board_is_suspect_and_closes_nothing(
    sessions: sessionmaker[Session], board: Board
) -> None:  # J-2, TC-SRC-09
    _collect(sessions, board)
    board.ids = range(1, 2)  # 10 → 1: more than an 80 % drop
    _collect(sessions, board)
    with sessions() as s:
        first, second = _runs(s)
        assert (second.status, second.error_kind) == ("suspect_empty", "empty_suspect")
        assert (second.previous_count, second.fetched, second.absent_jobs) == (10, 1, 0)
        assert _events(s) == ["suspect_empty"]
        b = _board(s)
        assert b.health == "degraded" and b.last_good_run_id == first.id
        assert b.last_job_count == 10  # the baseline is not lowered by a suspect run
        states = set(s.scalars(select(Job.verification_state)))
        assert "closed" not in states


def test_a_plausible_drop_is_absence_evidence(
    sessions: sessionmaker[Session], board: Board
) -> None:  # J-1
    _collect(sessions, board)
    board.ids = range(1, 8)  # 10 → 7
    _collect(sessions, board)
    with sessions() as s:
        second = _runs(s)[-1]
        assert (second.status, second.absent_jobs) == ("succeeded", 3)


def test_failures_degrade_then_fail_then_recover(
    sessions: sessionmaker[Session], board: Board
) -> None:  # TC-SRC-09
    _collect(sessions, board)
    board.status = 404
    for _ in range(3):
        _collect(sessions, board)
    with sessions() as s:
        failed = _runs(s)[-1]
        assert (failed.status, failed.error_kind, failed.http_status_last) == (
            "failed",
            "http_404_board",
            404,
        )
        b = _board(s)
        assert (b.health, b.consecutive_failures) == ("failing", 3)
    board.status = 429
    _collect(sessions, board)
    with sessions() as s:
        assert _runs(s)[-1].status == "rate_limited"
    board.status = 200
    _collect(sessions, board)
    with sessions() as s:
        b = _board(s)
        assert (b.health, b.consecutive_failures) == ("ok", 0)
        assert _events(s) == ["failure", "failure", "recovered"]


class TwoBoards(Board):
    """Stripe answers as the test says; Acme keeps working unless told otherwise."""

    acme = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if "/acme/" in request.url.path:
            ok = {"content-type": "application/json"}
            text = _jobs(range(101, 104)).replace("stripe", "acme")
            return httpx.Response(self.acme, text=text, headers=ok)
        return super().__call__(request)


def _age_runs(sessions: sessionmaker[Session], hours: int) -> None:
    with sessions() as s, s.begin():
        s.execute(
            update(SourceRun).values(started_at=SourceRun.started_at - timedelta(hours=hours))
        )
        s.execute(update(CompanyBoard).values(last_success_at=CompanyBoard.last_success_at - timedelta(hours=hours)))  # fmt: skip


def test_a_board_that_no_longer_exists_is_set_aside(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Stripe", "stripe")
    _add_board(sessions, "Acme", "acme")
    fake = TwoBoards()
    _collect(sessions, fake)
    fake.status = 404
    for _ in range(3):  # three misses, but within minutes: a hiccup
        _collect(sessions, fake)
    with sessions() as s:
        assert _board(s).status == "active"
    _age_runs(sessions, 25)
    _collect(sessions, fake)
    with sessions() as s:
        b = _board(s)
        assert (b.status, b.verification_status, b.last_probe_http) == ("paused", "failed", 404)
        assert "no longer exists" in (b.last_error or "")
        assert _events(s)[-1] == "paused"
    _collect(sessions, fake)  # it is not asked again, and the search is whole
    with sessions() as s:
        assert len([r for r in _runs(s) if r.employer_source_id == _board(s).id]) == 5
        assert s.scalar(select(Run.status).order_by(Run.created_at.desc()).limit(1)) == "succeeded"


def test_boards_are_kept_while_their_whole_system_is_down(
    sessions: sessionmaker[Session],
) -> None:
    _add_board(sessions, "Stripe", "stripe")
    _add_board(sessions, "Acme", "acme")
    fake = TwoBoards()
    _collect(sessions, fake)
    fake.status = fake.acme = 404
    for _ in range(3):
        _collect(sessions, fake)
    _age_runs(sessions, 25)
    _collect(sessions, fake)
    with sessions() as s:
        assert _board(s).status == "active"


def test_a_board_already_being_collected_is_skipped(
    sessions: sessionmaker[Session], board: Board
) -> None:  # ux_source_run_active
    with sessions.begin() as s:
        s.add(SourceRun(employer_source_id=_board(s).id, status="running"))
    _, _, runs, _ = services(sessions, board)
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
    (source,) = view.sources
    assert source.status == "skipped" and "already being collected" in (source.skip_reason or "")
    with sessions() as s:
        assert len(_runs(s)) == 1


def test_an_aborted_run_closes_its_source_runs(
    sessions: sessionmaker[Session], board: Board, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, runs, _ = services(sessions, board)

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(runs, "_stage_raw_store", boom)
    with pytest.raises(RuntimeError):
        runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
    with sessions() as s:
        (run,) = _runs(s)
        assert (run.status, run.error_detail) == ("failed", "run aborted")


def test_retention_keeps_the_last_good_run(sessions: sessionmaker[Session], board: Board) -> None:
    _collect(sessions, board)
    board.status = 503
    _collect(sessions, board)
    old = datetime.now(UTC) - timedelta(days=200)
    with sessions.begin() as s:
        s.execute(update(SourceRun).values(started_at=old))
        s.execute(update(SourceHealthEvent).values(at=old - timedelta(days=200)))
    removed = RetentionService(sessions).purge()
    assert removed["source runs"] == 1 and removed["source health events"] == 1
    with sessions() as s:
        (kept,) = _runs(s)
        assert kept.id == _board(s).last_good_run_id
