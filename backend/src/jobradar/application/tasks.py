"""Durable task queue on PostgreSQL (ADR-V2-004, TDD §18, EB-022; migration 0016c).

A task is a row. Workers claim the next due task of their queues with
``FOR UPDATE SKIP LOCKED``, so two workers never take the same task, and hold a
*lease* (``locked_until``) that they renew while the task runs. A task whose lease
ran out (its process died) is claimable again; that is how work survives a crash or a
restart. A failure is retried with exponential backoff while attempts remain, then the
task is ``dead``; an error that retrying cannot fix (``retryable=False``) fails at once.

``idempotency_key`` is unique among unfinished tasks: enqueueing the same key again
returns the task already waiting or running instead of a second one.
"""

from __future__ import annotations

import os
import socket
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, func, or_, select, text, true, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.infrastructure.db.models import TASK_OPEN, TASK_OPEN_PREDICATE, TASK_QUEUES, Task
from jobradar.infrastructure.db.session import transaction

LEASE = timedelta(minutes=2)
BACKOFF_BASE = timedelta(seconds=30)
BACKOFF_CAP = timedelta(hours=1)
MAX_PAYLOAD_KEYS = 20


@dataclass(frozen=True, slots=True)
class ClaimedTask:
    id: uuid.UUID
    queue: str
    kind: str
    user_id: uuid.UUID | None
    payload: dict[str, Any]
    attempts: int
    max_attempts: int


@dataclass(frozen=True, slots=True)
class TaskState:
    id: uuid.UUID
    queue: str
    kind: str
    status: str
    attempts: int
    max_attempts: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    result: dict[str, Any] | None
    last_error: str | None


def worker_identity() -> str:
    """``host:pid:random`` — who holds a lease (shown to operators, never trusted)."""
    return f"{socket.gethostname()[:60]}:{os.getpid()}:{uuid.uuid4().hex[:8]}"


def backoff(attempts: int) -> timedelta:
    """Delay before retry number ``attempts`` (1-based): 30 s, 1 min, 2 min … ≤ 1 h."""
    delay: timedelta = BACKOFF_BASE * (2 ** max(attempts - 1, 0))
    return min(delay, BACKOFF_CAP)


class TaskQueue:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        lease: timedelta = LEASE,
    ) -> None:
        self._sessions = sessions
        self._now = clock
        self._lease = lease

    # --------------------------------------------------------------- enqueue

    def enqueue(
        self,
        queue: str,
        kind: str,
        payload: dict[str, Any] | None = None,
        *,
        user_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
        priority: int = 100,
        max_attempts: int = 3,
        run_after: datetime | None = None,
    ) -> uuid.UUID:
        """Add a task; with a key already waiting or running, return that task instead."""
        with transaction(self._sessions) as session:
            return self.enqueue_in(
                session, queue, kind, payload, user_id=user_id,
                idempotency_key=idempotency_key, priority=priority,
                max_attempts=max_attempts, run_after=run_after,
            )  # fmt: skip

    def enqueue_in(
        self,
        session: Session,
        queue: str,
        kind: str,
        payload: dict[str, Any] | None = None,
        *,
        user_id: uuid.UUID | None = None,
        idempotency_key: str | None = None,
        priority: int = 100,
        max_attempts: int = 3,
        run_after: datetime | None = None,
    ) -> uuid.UUID:
        """:meth:`enqueue` inside the caller's transaction, so a hand-off commits with
        the work that triggers it (BACKGROUND_WORKFLOWS §4.3)."""
        if queue not in TASK_QUEUES:
            raise ValidationFailedError(f"unknown queue: {queue}")
        if not 1 <= max_attempts <= 20:
            raise ValidationFailedError("max_attempts must be 1–20")
        body = dict(payload or {})
        if len(body) > MAX_PAYLOAD_KEYS:  # payloads reference ids, never documents
            raise ValidationFailedError("task payload is too large")
        if idempotency_key is not None and not 0 < len(idempotency_key) <= 200:
            raise ValidationFailedError("idempotency key must be 1–200 characters")
        values = {
            "id": uuid.uuid4(),
            "queue": queue,
            "kind": kind[:60],
            "user_id": user_id,
            "payload": body,
            "idempotency_key": idempotency_key,
            "priority": priority,
            "max_attempts": max_attempts,
            "run_after": run_after or self._now(),
            "created_at": self._now(),
        }
        stmt = pg_insert(Task).values(**values)
        if idempotency_key is not None:
            stmt = stmt.on_conflict_do_nothing(
                index_elements=["idempotency_key"],
                index_where=text(TASK_OPEN_PREDICATE),
            )
        inserted = session.execute(stmt.returning(Task.id)).scalar()
        if inserted is not None:
            return inserted
        existing = session.scalar(
            select(Task.id).where(
                Task.idempotency_key == idempotency_key, Task.status.in_(TASK_OPEN)
            )
        )
        if existing is None:  # finished between the insert and the read: add anew
            return session.execute(pg_insert(Task).values(**values).returning(Task.id)).scalar_one()
        return existing

    # ----------------------------------------------------------------- claim

    def claim(
        self, queues: Sequence[str], worker: str, *, kinds: Sequence[str] | None = None
    ) -> ClaimedTask | None:
        """Take the next due task of ``queues`` (or one whose lease ran out).

        ``kinds`` narrows the claim to kinds starting with one of these prefixes, so two
        lanes can share a queue without one waiting behind the other's long work.
        """
        now = self._now()
        due = or_(
            and_(Task.status.in_(("queued", "retrying")), Task.run_after <= now),
            and_(
                Task.status == "running",
                Task.locked_until < now,
                Task.attempts < Task.max_attempts,
            ),
        )
        with transaction(self._sessions) as session:
            row = session.scalar(
                select(Task)
                .where(
                    Task.queue.in_(list(queues)),
                    due,
                    or_(*(Task.kind.startswith(k, autoescape=True) for k in kinds))
                    if kinds
                    else true(),
                )
                .order_by(Task.priority, Task.run_after, Task.created_at)
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if row is None:
                return None
            row.status = "running"
            row.attempts += 1
            row.locked_by = worker[:100]
            row.locked_until = now + self._lease
            row.started_at = now
            row.finished_at = None
            return ClaimedTask(
                row.id, row.queue, row.kind, row.user_id, dict(row.payload),
                row.attempts, row.max_attempts,
            )  # fmt: skip

    def seen(self, idempotency_key: str) -> bool:
        """True if any task, finished or not, was ever queued with this key."""
        with self._sessions() as session:
            return (
                session.scalar(
                    select(Task.id).where(Task.idempotency_key == idempotency_key).limit(1)
                )
                is not None
            )

    def heartbeat(self, ids: Sequence[uuid.UUID], worker: str) -> int:
        """Renew the leases this worker holds. Returns how many it still holds."""
        if not ids:
            return 0
        with transaction(self._sessions) as session:
            result = session.execute(
                update(Task)
                .where(Task.id.in_(list(ids)), Task.status == "running", Task.locked_by == worker)
                .values(locked_until=self._now() + self._lease)
            )
            return int(result.rowcount)  # type: ignore[attr-defined]

    # ---------------------------------------------------------------- finish

    def complete(self, task_id: uuid.UUID, worker: str, result: dict[str, Any]) -> bool:
        return self._finish(task_id, worker, status="succeeded", result=result)

    def fail(self, task_id: uuid.UUID, worker: str, error: str, *, retryable: bool) -> str:
        """Record a failed attempt. Returns the new status: retrying, failed or dead."""
        now = self._now()
        with transaction(self._sessions) as session:
            row = session.get(Task, task_id, with_for_update=True)
            if row is None or row.status != "running" or row.locked_by != worker:
                return row.status if row is not None else "missing"  # lost the lease
            row.last_error = error[:2000]
            row.locked_by = row.locked_until = None
            if retryable and row.attempts < row.max_attempts:
                row.status = "retrying"
                row.run_after = now + backoff(row.attempts)
            else:
                row.status = "dead" if retryable else "failed"
                row.finished_at = now
            return row.status

    def reap(self) -> int:
        """Tasks whose process died on their last attempt are dead, not retried forever."""
        now = self._now()
        with transaction(self._sessions) as session:
            result = session.execute(
                update(Task)
                .where(
                    Task.status == "running",
                    Task.locked_until < now,
                    Task.attempts >= Task.max_attempts,
                )
                .values(
                    status="dead",
                    finished_at=now,
                    locked_by=None,
                    locked_until=None,
                    last_error="the worker stopped before finishing (lease expired)",
                )
            )
            return int(result.rowcount)  # type: ignore[attr-defined]

    def cancel(self, task_id: uuid.UUID) -> bool:
        with transaction(self._sessions) as session:
            result = session.execute(
                update(Task)
                .where(Task.id == task_id, Task.status.in_(("queued", "retrying")))
                .values(status="cancelled", finished_at=self._now())
            )
            return bool(result.rowcount)  # type: ignore[attr-defined]

    def _finish(
        self, task_id: uuid.UUID, worker: str, *, status: str, result: dict[str, Any]
    ) -> bool:
        with transaction(self._sessions) as session:
            done = session.execute(
                update(Task)
                .where(Task.id == task_id, Task.status == "running", Task.locked_by == worker)
                .values(
                    status=status,
                    result=result,
                    last_error=None,
                    finished_at=self._now(),
                    locked_by=None,
                    locked_until=None,
                )
            )
            return bool(done.rowcount)  # type: ignore[attr-defined]

    # ------------------------------------------------------------------ read

    def get(self, task_id: uuid.UUID | str) -> TaskState:
        try:
            key = task_id if isinstance(task_id, uuid.UUID) else uuid.UUID(str(task_id))
        except ValueError as exc:
            raise NotFoundError("task not found") from exc
        with self._sessions() as session:
            row = session.get(Task, key)
            if row is None:
                raise NotFoundError("task not found")
            return TaskState(
                row.id, row.queue, row.kind, row.status, row.attempts, row.max_attempts,
                row.created_at, row.started_at, row.finished_at, row.result, row.last_error,
            )  # fmt: skip

    def counts(self) -> dict[str, int]:
        """Tasks per status (doctor, admin)."""
        with self._sessions() as session:
            rows = session.execute(select(Task.status, func.count()).group_by(Task.status))
            return {status: int(n) for status, n in rows}
