"""v1 and v2 open-job sets compared (M2.5c, KI-13 watch before Gate 2)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.compensation import CompensationService
from jobradar.application.schedules import ScheduleService
from jobradar.application.shadow import ShadowService
from jobradar.application.worker import SHADOW_TASK, Worker
from jobradar.infrastructure.db.lifecycle_writer import code_writes_lifecycle
from jobradar.infrastructure.db.models import Job, Task
from tests.integration.test_pipeline import _add_board
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns
from tests.integration.test_source_runs import Board, _collect

pytestmark = pytest.mark.integration


@pytest.fixture
def jobs(sessions: sessionmaker[Session]) -> sessionmaker[Session]:
    _add_board(sessions, "Stripe", "stripe")
    _collect(sessions, Board())  # ten open jobs
    return sessions


def test_open_sets_agree_after_collection(jobs: sessionmaker[Session], tmp_path: Path) -> None:
    report = ShadowService(jobs, tmp_path).compare()
    assert (report.jobs, report.both_open, report.disagreements) == (10, 10, 0)
    assert report.samples == {}


def test_stale_and_removed_count_as_agreement(jobs: sessionmaker[Session], tmp_path: Path) -> None:
    with jobs.begin() as s:
        code_writes_lifecycle(s)
        ids = [j.id for j in s.query(Job).order_by(Job.id).limit(2)]
        s.execute(update(Job).where(Job.id == ids[0]).values(lifecycle_status="stale"))
        s.execute(
            update(Job)
            .where(Job.id == ids[1])
            .values(lifecycle_status="removed_from_source", verification_state="closed")
        )
    report = ShadowService(jobs, tmp_path).compare()
    assert (report.both_open, report.both_closed, report.disagreements) == (9, 1, 0)


def test_disagreements_are_counted_sampled_and_recorded(
    jobs: sessionmaker[Session], tmp_path: Path
) -> None:
    with jobs.begin() as s:
        code_writes_lifecycle(s)
        (jid,) = [j.id for j in s.query(Job).limit(1)]
        s.execute(update(Job).where(Job.id == jid).values(lifecycle_status="removed_from_source"))
    svc = ShadowService(jobs, tmp_path)
    report = svc.compare(record=True)
    assert (report.open_only_in_v1, report.disagreements) == (1, 1)
    ((pair, ids),) = report.samples.items()
    assert pair.endswith("→ removed_from_source") and ids == [str(jid)]
    (line,) = (tmp_path / "shadow" / "compare.jsonl").read_text().splitlines()
    assert json.loads(line)["disagreements"] == 1
    assert svc.history()[0]["jobs"] == 10


def test_the_worker_records_one_comparison_a_day(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    worker = Worker(
        sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), ScheduleService(sessions),
        tick_s=60, shadow=ShadowService(sessions, tmp_path),
        compensation=CompensationService(sessions),
    )  # fmt: skip
    worker._stop.set()  # queue only
    try:
        assert worker._queue_shadow(datetime(2026, 12, 8, 2, 0, tzinfo=UTC)) == 0  # too early
        worker._queue_shadow(datetime(2026, 12, 8, 4, 0, tzinfo=UTC))
        worker._queue_shadow(datetime(2026, 12, 8, 9, 0, tzinfo=UTC))
        with sessions() as s:
            keys = [t.idempotency_key for t in s.query(Task).filter(Task.kind == SHADOW_TASK)]
        assert keys == ["shadow:2026-12-08"]
        assert worker._run_shadow(None, {}) == {"jobs": 0, "disagreements": 0}  # type: ignore[arg-type]
    finally:
        worker.stop()
