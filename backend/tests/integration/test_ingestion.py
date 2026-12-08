"""Collection per employer source as tasks (M2.3d, WF-COLLECT / WF-PROCESS, EB-022).

* The scheduler queues one ``collect.employer_source`` per due source, once per slot,
  and moves ``next_due_at`` forward at once.
* A collect task stores the raw pages and hands them to ``process.source_run`` in the
  same transaction; a failed fetch settles the source run there.
* A process task settles the run (J-1/J-2), persists jobs with per-board
  new/updated/unchanged counts and records absence only for a complete fetch.
* Lanes that share a queue claim only their own kinds.
"""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import ingestion as ingestion_module
from jobradar.application.errors import ValidationFailedError
from jobradar.application.ingestion import COLLECT, PROCESS, IngestionService
from jobradar.application.schedules import ScheduleService
from jobradar.application.tasks import TaskQueue
from jobradar.application.worker import Worker
from jobradar.infrastructure.db.models import CompanyBoard, Job, RawPayloadRow, SourceRun, Task
from jobradar.infrastructure.sources.registry import all_adapters
from tests.integration.helpers import fake_fetcher_factory, services
from tests.integration.test_pipeline import _add_board
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials
from tests.integration.test_source_runs import Board, _collect

pytestmark = pytest.mark.integration


@pytest.fixture
def board(sessions: sessionmaker[Session]) -> Board:
    _add_board(sessions, "Stripe", "stripe")
    return Board()


def _ingestion(sessions: sessionmaker[Session], fake: Board) -> IngestionService:
    _, _, runs, _ = services(sessions, fake)  # also syncs the source registry
    return IngestionService(sessions, runs, all_adapters(), fake_fetcher_factory(fake))


def _source_id(sessions: sessionmaker[Session]) -> str:
    with sessions() as s:
        return str(
            s.scalars(select(CompanyBoard.id).where(CompanyBoard.board_token == "stripe")).one()
        )


def _tasks(sessions: sessionmaker[Session], kind: str) -> list[Task]:
    with sessions() as s:
        return list(s.scalars(select(Task).where(Task.kind == kind).order_by(Task.created_at)))


def _cycle(sessions: sessionmaker[Session], ing: IngestionService) -> dict[str, Any]:
    """Collect the board once and process what it fetched; returns the process result."""
    collected = ing.collect(_source_id(sessions))
    assert "pages" in collected, collected
    process = _tasks(sessions, PROCESS)[-1]
    return ing.process(dict(process.payload))


def _runs(sessions: sessionmaker[Session]) -> list[SourceRun]:
    with sessions() as s:
        return list(s.scalars(select(SourceRun).order_by(SourceRun.started_at)))


def test_due_sources_are_queued_once_per_slot(
    sessions: sessionmaker[Session], board: Board
) -> None:  # TC-SRC-08 (refresh intervals, one worker)
    ing = _ingestion(sessions, board)
    now = datetime.now(UTC)
    assert ing.enqueue_due(now) == 1
    assert ing.enqueue_due(now) == 0  # next_due_at moved forward at once
    (task,) = _tasks(sessions, COLLECT)
    assert task.queue == "collect" and task.payload == {"employer_source_id": _source_id(sessions)}
    with sessions() as s:
        due = s.scalars(select(CompanyBoard.next_due_at)).one()
    assert due is not None and due > now + timedelta(minutes=300)
    # Due again later: a new slot, a new task.
    assert ing.enqueue_due(now + timedelta(hours=7)) == 1
    assert len(_tasks(sessions, COLLECT)) == 2


def test_unverified_or_disabled_sources_are_not_queued(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Acme", "acme", verified=False)
    ing = _ingestion(sessions, Board())
    assert ing.enqueue_due() == 0
    assert _tasks(sessions, COLLECT) == []


def test_collect_hands_pages_to_process_in_one_transaction(
    sessions: sessionmaker[Session], board: Board
) -> None:  # BACKGROUND_WORKFLOWS §4.3
    ing = _ingestion(sessions, board)
    result = ing.collect(_source_id(sessions))
    (run,) = _runs(sessions)
    (process,) = _tasks(sessions, PROCESS)
    assert result == {"source_run_id": str(run.id), "pages": 1}
    assert run.status == "running" and run.run_id is None and run.task_id == process.id
    assert (run.pages_fetched, run.requests, run.http_status_last) == (1, 1, 200)
    assert process.queue == "process" and process.idempotency_key == f"process:{run.id}"
    assert process.payload["source_run_id"] == str(run.id)
    with sessions() as s:
        stored = s.scalars(select(RawPayloadRow.sha256)).all()
    assert list(stored) == process.payload["payloads"]
    # One active collection per source: a second collect is skipped.
    assert ing.collect(_source_id(sessions)) == {"skipped": "already being collected"}


def test_process_settles_and_counts_new_updated_unchanged(
    sessions: sessionmaker[Session], board: Board
) -> None:  # EB-022 per-board counts
    ing = _ingestion(sessions, board)
    first = _cycle(sessions, ing)
    assert (first["status"], first["new"], first["updated"], first["unchanged"]) == (
        "succeeded", 10, 0, 0,
    )  # fmt: skip
    second = _cycle(sessions, ing)  # the same page again (an unchanged raw payload)
    assert (second["new"], second["unchanged"]) == (0, 10)
    run1, run2 = _runs(sessions)
    assert (run1.status, run1.fetched, run1.new_jobs) == ("succeeded", 10, 10)
    assert (run2.status, run2.unchanged_jobs, run2.previous_count) == ("succeeded", 10, 10)
    with sessions() as s:
        assert len(s.scalars(select(Job)).all()) == 10
        b = s.scalars(select(CompanyBoard)).one()
        assert b.health == "ok" and b.last_good_run_id == run2.id
        assert b.next_due_at is not None


def test_absence_only_from_a_complete_plausible_fetch(
    sessions: sessionmaker[Session], board: Board
) -> None:  # J-1, J-2
    ing = _ingestion(sessions, board)
    _cycle(sessions, ing)
    board.ids = range(1, 2)  # collapse: suspect, no absence
    suspect = _cycle(sessions, ing)
    assert (suspect["status"], suspect["absent"]) == ("suspect_empty", 0)
    board.ids = range(1, 8)  # 10 → 7: plausible
    plausible = _cycle(sessions, ing)
    assert (plausible["status"], plausible["absent"]) == ("succeeded", 3)
    assert _runs(sessions)[-1].absent_jobs == 3


def test_a_failed_fetch_settles_without_processing(
    sessions: sessionmaker[Session], board: Board
) -> None:
    ing = _ingestion(sessions, board)
    board.status = 503
    result = ing.collect(_source_id(sessions))
    (run,) = _runs(sessions)
    assert result["status"] == run.status and run.status != "running"
    assert run.finished_at is not None and run.error_kind
    assert _tasks(sessions, PROCESS) == []
    with sessions() as s:
        assert s.scalars(select(CompanyBoard.health)).one() == "degraded"


def test_a_processing_crash_closes_the_source_run(
    sessions: sessionmaker[Session], board: Board, monkeypatch: pytest.MonkeyPatch
) -> None:
    ing = _ingestion(sessions, board)
    ing.collect(_source_id(sessions))

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("database went away")

    monkeypatch.setattr(ingestion_module, "_persist_job", boom)
    with pytest.raises(ValidationFailedError, match="processing failed"):
        ing.process(dict(_tasks(sessions, PROCESS)[0].payload))
    (run,) = _runs(sessions)
    assert (run.status, run.error_kind) == ("failed", "internal")
    # The source can be collected again.
    monkeypatch.undo()
    assert "pages" in ing.collect(_source_id(sessions))


def test_orphaned_source_runs_are_closed(sessions: sessionmaker[Session], board: Board) -> None:
    ing = _ingestion(sessions, board)
    ing.collect(_source_id(sessions))
    with sessions() as s, s.begin():  # the process task died and its row was cleaned up
        s.execute(update(Task).values(status="dead"))
        s.execute(update(SourceRun).values(started_at=datetime.now(UTC) - timedelta(hours=2)))
    ing.enqueue_due()
    (run,) = _runs(sessions)
    assert (run.status, run.error_kind) == ("failed", "internal")


def test_pipeline_runs_also_record_per_board_counts(
    sessions: sessionmaker[Session], board: Board
) -> None:  # self-hosted path, EB-022
    _collect(sessions, board)
    _collect(sessions, board)
    first, second = _runs(sessions)
    assert (first.new_jobs, first.updated_jobs, first.unchanged_jobs) == (10, 0, 0)
    assert (second.new_jobs, second.unchanged_jobs) == (0, 10)


def test_lanes_sharing_a_queue_claim_only_their_kinds(sessions: sessionmaker[Session]) -> None:
    queue = TaskQueue(sessions)
    collect = queue.enqueue("collect", COLLECT, {"employer_source_id": str(uuid.uuid4())})
    discovery = queue.enqueue("collect", "company_discovery", {})
    got = queue.claim(["collect"], "w", kinds=["company_discovery"])
    assert got is not None and got.id == discovery
    assert queue.claim(["collect"], "w", kinds=["company_discovery"]) is None
    other = queue.claim(["collect"], "w", kinds=["collect."])
    assert other is not None and other.id == collect
    # "_" is literal in a prefix, not a LIKE wildcard.
    queue.enqueue("collect", "companyXdiscovery", {})
    assert queue.claim(["collect"], "w", kinds=["company_discovery"]) is None


def test_the_worker_collects_and_processes_due_sources(
    sessions: sessionmaker[Session], board: Board
) -> None:  # SaaS wiring: tick → collect lane → process lane
    ing = _ingestion(sessions, board)
    _, _, runs, _ = services(sessions, board)
    worker = Worker(
        sessions, runs, FakeDiscovery(), FakeMaterials(), ScheduleService(sessions),
        tick_s=60, ingestion=ing, collect_due=True,
    )  # fmt: skip
    try:
        assert worker.tick() >= 1
        deadline = datetime.now(UTC) + timedelta(seconds=30)
        while datetime.now(UTC) < deadline:
            done = [t.status for t in _tasks(sessions, PROCESS)]
            if done and done[0] in ("succeeded", "failed", "dead"):
                break
            worker._dispatch_all()
            time.sleep(0.1)
        (collect,) = _tasks(sessions, COLLECT)
        (process,) = _tasks(sessions, PROCESS)
        assert (collect.status, process.status) == ("succeeded", "succeeded")
        assert process.result is not None and process.result["new"] == 10
        (run,) = _runs(sessions)
        assert (run.status, run.new_jobs) == ("succeeded", 10)
    finally:
        worker.stop(wait=True)
