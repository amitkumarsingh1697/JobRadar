"""Durable task queue and shared host spacing (M2.3a, migration 0016c, EB-022; AT-29, AT-30).

* Claims never hand one task to two workers; a lease that runs out makes the task
  claimable again, and a task that keeps dying is ``dead`` after its last attempt.
* Retries back off; a non-retryable failure fails at once; idempotent enqueue.
* Owner requests survive a restart: a task queued by one worker is run by the next.
* Host spacing is booked in the database, so two callers get consecutive slots.
"""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.retention import RetentionService
from jobradar.application.schedules import ScheduleService
from jobradar.application.tasks import TaskQueue, backoff
from jobradar.application.worker import wait_for
from jobradar.infrastructure.db import host_rate
from jobradar.infrastructure.db.models import Task
from tests.integration.test_scheduler import FakeMaterials, _worker

pytestmark = pytest.mark.integration
WEB = Actor(ActorKind.WEB, "s")


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 8, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def queue(sessions: sessionmaker[Session], clock: Clock) -> TaskQueue:
    return TaskQueue(sessions, clock=clock)


def test_claim_complete_and_read(queue: TaskQueue) -> None:
    tid = queue.enqueue("user", "materials.resume_in", {"job_id": "j"})
    assert queue.get(tid).status == "queued"
    assert queue.claim(["collect"], "w1") is None  # other queue
    task = queue.claim(["user"], "w1")
    assert task is not None and (task.id, task.attempts, task.payload) == (tid, 1, {"job_id": "j"})
    assert queue.claim(["user"], "w2") is None  # leased
    assert not queue.complete(tid, "w2", {"x": 1})  # not the holder
    assert queue.complete(tid, "w1", {"ok": True})
    state = queue.get(tid)
    assert (state.status, state.result, state.finished_at is not None) == (
        "succeeded",
        {"ok": True},
        True,
    )
    with pytest.raises(NotFoundError):
        queue.get(uuid.uuid4())
    with pytest.raises(NotFoundError):
        queue.get("not-a-uuid")


def test_priority_then_due_time(queue: TaskQueue, clock: Clock) -> None:
    late = queue.enqueue("collect", "k", priority=100)
    urgent = queue.enqueue("collect", "k", priority=10)
    future = queue.enqueue("collect", "k", priority=1, run_after=clock.now + timedelta(hours=1))
    claimed = [queue.claim(["collect"], "w") for _ in range(3)]
    assert [c.id if c else None for c in claimed] == [urgent, late, None]
    clock.now += timedelta(hours=1)
    again = queue.claim(["collect"], "w")
    assert again is not None and again.id == future


def test_concurrent_claims_never_share_a_task(queue: TaskQueue) -> None:
    ids = {queue.enqueue("process", "k") for _ in range(20)}
    got: list[uuid.UUID] = []
    lock = threading.Lock()

    def take(name: str) -> None:
        while (task := queue.claim(["process"], name)) is not None:
            with lock:
                got.append(task.id)

    threads = [threading.Thread(target=take, args=(f"w{i}",)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(got) == sorted(ids)  # every task once, none twice


def test_retry_backoff_then_dead(queue: TaskQueue, clock: Clock) -> None:
    tid = queue.enqueue("collect", "k", max_attempts=3)
    for attempt in (1, 2):
        task = queue.claim(["collect"], "w")
        assert task is not None and task.attempts == attempt
        assert queue.fail(tid, "w", "boom", retryable=True) == "retrying"
        assert queue.claim(["collect"], "w") is None  # backing off
        clock.now += backoff(attempt)
    assert queue.claim(["collect"], "w") is not None
    assert queue.fail(tid, "w", "boom", retryable=True) == "dead"
    assert queue.get(tid).last_error == "boom"
    assert [backoff(n).total_seconds() for n in (1, 2, 3, 20)] == [30, 60, 120, 3600]


def test_non_retryable_failure_fails_at_once(queue: TaskQueue) -> None:
    tid = queue.enqueue("user", "k", max_attempts=5)
    assert queue.claim(["user"], "w") is not None
    assert queue.fail(tid, "w", "no approved profile", retryable=False) == "failed"


def test_expired_lease_is_reclaimed_and_reaped(queue: TaskQueue, clock: Clock) -> None:
    tid = queue.enqueue("collect", "k", max_attempts=2)
    assert queue.claim(["collect"], "dead-worker") is not None
    clock.now += timedelta(minutes=1)
    assert queue.heartbeat([tid], "dead-worker") == 1  # renewed: still held
    clock.now += timedelta(minutes=1, seconds=30)
    assert queue.claim(["collect"], "w2") is None
    clock.now += timedelta(minutes=1)  # lease ran out: the process died
    second = queue.claim(["collect"], "w2")
    assert second is not None and second.attempts == 2
    assert queue.heartbeat([tid], "dead-worker") == 0  # the old holder lost it
    assert queue.fail(tid, "dead-worker", "late", retryable=True) == "running"  # ignored
    clock.now += timedelta(minutes=5)  # w2 dies too, on the last attempt
    assert queue.claim(["collect"], "w3") is None
    assert queue.reap() == 1
    state = queue.get(tid)
    assert state.status == "dead" and "lease expired" in (state.last_error or "")


def test_idempotency_key_dedupes_unfinished_tasks(queue: TaskQueue) -> None:
    first = queue.enqueue("collect", "k", idempotency_key="source:1")
    assert queue.enqueue("collect", "k", idempotency_key="source:1") == first
    assert queue.claim(["collect"], "w") is not None
    assert queue.enqueue("collect", "k", idempotency_key="source:1") == first  # running
    queue.complete(first, "w", {})
    assert queue.enqueue("collect", "k", idempotency_key="source:1") != first  # finished


def test_cancel_and_validation(queue: TaskQueue) -> None:
    tid = queue.enqueue("notify", "k")
    assert queue.cancel(tid) and queue.get(tid).status == "cancelled"
    assert not queue.cancel(tid)
    with pytest.raises(ValidationFailedError):
        queue.enqueue("nope", "k")
    with pytest.raises(ValidationFailedError):
        queue.enqueue("user", "k", max_attempts=0)
    with pytest.raises(ValidationFailedError):
        queue.enqueue("user", "k", {str(i): i for i in range(21)})
    assert queue.counts() == {"cancelled": 1}


def test_retention_keeps_recent_and_unfinished_tasks(
    sessions: sessionmaker[Session], queue: TaskQueue
) -> None:
    now = datetime.now(UTC)
    ages = {"succeeded": 8, "failed": 31, "dead": 29, "queued": 400}
    for status, days in ages.items():
        tid = queue.enqueue("user", f"k-{status}")
        with sessions.begin() as s:
            s.execute(
                update(Task)
                .where(Task.id == tid)
                .values(status=status, finished_at=now - timedelta(days=days))
            )
    removed = RetentionService(sessions).purge()
    assert removed["background tasks"] == 2
    with sessions() as s:
        left = set(s.scalars(select(Task.status)))
    assert left == {"dead", "queued"}


# ------------------------------------------------------------------ worker


def test_owner_requests_are_durable_and_survive_a_restart(
    sessions: sessionmaker[Session],
) -> None:
    first = _worker(sessions, ScheduleService(sessions))
    first.stop(wait=True)  # a server that stops before running the request
    view = first.generate(WEB, "job-1", "resume_in")
    assert first.task(view.id).status == "queued"
    with sessions() as s:
        row = s.get(Task, uuid.UUID(view.id))
        assert row is not None and row.queue == "user" and row.payload["actor"]["kind"] == "web"
    second = _worker(sessions, ScheduleService(sessions))  # the next process
    try:
        second.start()
        done = wait_for(second, view.id, 10)
        assert done.status == "succeeded" and done.result and done.result["kind"] == "resume_in"
    finally:
        second.stop(wait=True)


def test_task_ids_keep_the_api_format_and_callbacks_run(
    sessions: sessionmaker[Session],
) -> None:
    seen: list[str] = []
    worker = _worker(sessions, ScheduleService(sessions))
    try:
        view = worker.generate(
            WEB, "job-1", "cover_letter", on_done=lambda v: seen.append(v.status)
        )
        assert len(view.id) == 32 and all(c in "0123456789abcdef" for c in view.id)
        assert wait_for(worker, view.id, 5).status == "succeeded"
        worker._generate.submit(lambda: None).result(timeout=5)
        assert seen == ["succeeded"]
    finally:
        worker.stop(wait=True)


def test_a_crashing_task_does_not_block_its_lane(sessions: sessionmaker[Session]) -> None:
    worker = _worker(
        sessions, ScheduleService(sessions), materials=FakeMaterials(fail=RuntimeError("boom"))
    )
    try:
        first = worker.generate(WEB, "j", "resume_in")
        second = worker.generate(WEB, "j", "resume_us")
        assert wait_for(worker, first.id, 5).status == "failed"
        assert wait_for(worker, second.id, 5).status == "failed"
        with sessions() as s:
            assert s.scalar(text("SELECT count(*) FROM task WHERE status = 'dead'")) == 2
    finally:
        worker.stop(wait=True)


# ------------------------------------------------------------------ host spacing


def test_host_slots_are_booked_in_the_database(sessions: sessionmaker[Session]) -> None:
    waits = [host_rate.reserve(sessions, "Boards.Example.com", 5.0) for _ in range(3)]
    assert waits[0] == 0.0
    assert 4.0 < waits[1] <= 5.0 and 9.0 < waits[2] <= 10.0  # consecutive slots
    assert host_rate.reserve(sessions, "other.example.com", 5.0) == 0.0
    with sessions() as s:
        assert set(s.scalars(text("SELECT host FROM host_rate"))) == {
            "boards.example.com",
            "other.example.com",
        }
