"""Employer sources, their runs and health for operators (API-ADM-06/08/10, API-OPS-03..05).

Reads are plain views over ``employer_source``, ``source_run`` and
``source_health_event``. Writes are audited:

* an operator pauses, resumes or retires a source, or changes its refresh interval;
* "refresh now" queues one ``collect.employer_source`` task at a higher priority. It is
  refused (409) while the source is being collected and (429) within
  ``REFRESH_COOLDOWN`` of the last manual refresh, so it cannot hammer a provider.

Permission decisions stay with ``jobradar sources review`` (M2.1) until the review API
lands with counsel's process (SOURCE_GOVERNANCE §2).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from jobradar.application.ingestion import COLLECT
from jobradar.application.tasks import TaskQueue
from jobradar.domain.source_policy import COLLECTABLE_STATUSES
from jobradar.infrastructure.db.models import (
    TASK_OPEN,
    Company,
    CompanyBoard,
    SourceHealthEvent,
    SourceRun,
    Task,
)
from jobradar.infrastructure.db.session import transaction

REFRESH_COOLDOWN = timedelta(minutes=10)
MIN_REFRESH_MINUTES, MAX_REFRESH_MINUTES = 30, 7 * 24 * 60
# Operator status changes (SOURCE_GOVERNANCE §3). Verification moves the others.
SETTABLE = {"paused", "retired"}
RESUMABLE = {"paused"}
RUN_STATUSES = frozenset(
    {"queued", "running", "succeeded", "partial", "failed", "suspect_empty", "cancelled"}
)
HEALTH = frozenset({"unknown", "ok", "degraded", "failing", "recovered"})


class RefreshCooldownError(AppError):
    code = "rate_limited"


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class SourceRow:
    id: str
    employer: str
    employer_id: str
    provider: str
    board_token: str
    status: str
    permission_status: str
    health: str
    refresh_minutes: int
    next_due_at: datetime | None
    last_attempt_at: datetime | None
    last_complete_success_at: datetime | None
    consecutive_failures: int
    last_job_count: int | None
    fresh: str  # fresh | stale | never (no complete fetch in 2 × refresh)


@dataclass(frozen=True, slots=True)
class SourceRunRow:
    id: str
    employer_source_id: str
    employer: str
    provider: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    pages_fetched: int
    fetched: int
    valid: int
    rejected: int
    new_jobs: int
    updated_jobs: int
    unchanged_jobs: int
    absent_jobs: int
    previous_count: int | None
    http_status_last: int | None
    error_kind: str | None
    error_detail: str | None
    duration_ms: int | None
    run_id: str | None
    trigger: str  # pipeline | task


def freshness(board: CompanyBoard, now: datetime) -> str:
    if board.last_complete_success_at is None:
        return "never"
    window = timedelta(minutes=2 * board.refresh_minutes)
    return "fresh" if now - board.last_complete_success_at < window else "stale"


class SourceAdminService:
    def __init__(self, sessions: sessionmaker[Session], queue: TaskQueue | None = None) -> None:
        self._sessions = sessions
        self._queue = queue or TaskQueue(sessions)

    # ----------------------------------------------------------------- reads

    def list_sources(
        self,
        *,
        status: str | None = None,
        health: str | None = None,
        provider: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[SourceRow], int]:
        if health is not None and health not in HEALTH:
            raise ValidationFailedError(f"unknown health: {health}")
        query = select(CompanyBoard, Company.name).join(
            Company, Company.id == CompanyBoard.company_id
        )
        if status is not None:
            query = query.where(CompanyBoard.status == status)
        if health is not None:
            query = query.where(CompanyBoard.health == health)
        if provider is not None:
            query = query.where(CompanyBoard.ats == provider)
        now = _now()
        with self._sessions() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = session.execute(
                query.order_by(Company.name, CompanyBoard.ats).limit(limit).offset(offset)
            ).all()
            return [_source_row(b, name, now) for b, name in rows], total

    def get_source(self, source_id: str) -> dict[str, Any]:
        sid = _id(source_id)
        with self._sessions() as session:
            row = session.execute(
                select(CompanyBoard, Company.name)
                .join(Company, Company.id == CompanyBoard.company_id)
                .where(CompanyBoard.id == sid)
            ).first()
            if row is None:
                raise NotFoundError("employer source not found")
            board, name = row
            events = session.scalars(
                select(SourceHealthEvent)
                .where(SourceHealthEvent.employer_source_id == sid)
                .order_by(SourceHealthEvent.id.desc())
                .limit(20)
            ).all()
            return {
                "source": _source_row(board, name, _now()),
                "health_events": [
                    {"kind": e.kind, "at": e.at, "detail": e.detail,
                     "source_run_id": str(e.source_run_id) if e.source_run_id else None}
                    for e in events
                ],
            }  # fmt: skip

    def list_runs(
        self,
        *,
        status: str | None = None,
        provider: str | None = None,
        source_id: str | None = None,
        limit: int = 50,
    ) -> list[SourceRunRow]:
        if status is not None and status not in RUN_STATUSES:
            raise ValidationFailedError(f"unknown run status: {status}")
        query = (
            select(SourceRun, CompanyBoard.ats, Company.name)
            .join(CompanyBoard, CompanyBoard.id == SourceRun.employer_source_id)
            .join(Company, Company.id == CompanyBoard.company_id)
        )
        if status is not None:
            query = query.where(SourceRun.status == status)
        if provider is not None:
            query = query.where(CompanyBoard.ats == provider)
        if source_id is not None:
            query = query.where(SourceRun.employer_source_id == _id(source_id))
        with self._sessions() as session:
            rows = session.execute(query.order_by(SourceRun.started_at.desc()).limit(limit)).all()
            return [_run_row(r, ats, name) for r, ats, name in rows]

    def get_run(self, run_id: str) -> SourceRunRow:
        rid = _id(run_id)
        with self._sessions() as session:
            row = session.execute(
                select(SourceRun, CompanyBoard.ats, Company.name)
                .join(CompanyBoard, CompanyBoard.id == SourceRun.employer_source_id)
                .join(Company, Company.id == CompanyBoard.company_id)
                .where(SourceRun.id == rid)
            ).first()
            if row is None:
                raise NotFoundError("source run not found")
            return _run_row(*row)

    def health(self) -> dict[str, Any]:
        """Per provider: sources by health and freshness, failures, last complete fetch."""
        now = _now()
        providers: dict[str, dict[str, Any]] = {}
        with self._sessions() as session:
            boards = session.scalars(
                select(CompanyBoard).where(CompanyBoard.status.in_(COLLECTABLE_STATUSES))
            ).all()
            for b in boards:
                p = providers.setdefault(
                    b.ats,
                    {"provider": b.ats, "sources": 0, "health": {}, "fresh": 0, "stale": 0,
                     "never": 0, "failing": [], "last_complete_success_at": None},
                )  # fmt: skip
                p["sources"] += 1
                p["health"][b.health] = p["health"].get(b.health, 0) + 1
                p[freshness(b, now)] += 1
                if b.health == "failing":
                    p["failing"].append(str(b.id))
                last = b.last_complete_success_at
                if last is not None and (
                    p["last_complete_success_at"] is None or last > p["last_complete_success_at"]
                ):
                    p["last_complete_success_at"] = last
            day = now - timedelta(days=1)
            runs = dict(
                session.execute(
                    select(SourceRun.status, func.count())
                    .where(SourceRun.started_at > day)
                    .group_by(SourceRun.status)
                ).all()
            )
        return {
            "providers": sorted(providers.values(), key=lambda p: p["provider"]),
            "runs_last_24h": runs,
            "generated_at": now,
        }

    # ---------------------------------------------------------------- writes

    def update(
        self,
        actor: Actor,
        source_id: str,
        *,
        refresh_minutes: int | None = None,
        status: str | None = None,
    ) -> SourceRow:
        """Change the refresh interval, or pause / resume / retire a source."""
        sid = _id(source_id)
        if refresh_minutes is not None and not (
            MIN_REFRESH_MINUTES <= refresh_minutes <= MAX_REFRESH_MINUTES
        ):
            raise ValidationFailedError(
                f"refresh_minutes must be {MIN_REFRESH_MINUTES}–{MAX_REFRESH_MINUTES}"
            )
        with transaction(self._sessions) as session:
            board = session.get(CompanyBoard, sid, with_for_update=True)
            if board is None:
                raise NotFoundError("employer source not found")
            before = {"status": board.status, "refresh_minutes": board.refresh_minutes}
            if status is not None and status != board.status:
                board.status = _next_status(board, status)
            if refresh_minutes is not None and refresh_minutes != board.refresh_minutes:
                board.refresh_minutes = refresh_minutes
                if board.last_attempt_at is not None:
                    board.next_due_at = board.last_attempt_at + timedelta(minutes=refresh_minutes)
            after = {"status": board.status, "refresh_minutes": board.refresh_minutes}
            if after != before:
                audit.record(session, actor, "source.updated", "employer_source", str(sid),
                             before=before, after=after)  # fmt: skip
            name = session.scalar(select(Company.name).where(Company.id == board.company_id))
            return _source_row(board, name or "", _now())

    def refresh(self, actor: Actor, source_id: str) -> str:
        """Queue an immediate collection of one source. Returns the task id."""
        sid = _id(source_id)
        now = _now()
        with transaction(self._sessions) as session:
            board = session.get(CompanyBoard, sid, with_for_update=True)
            if board is None:
                raise NotFoundError("employer source not found")
            if board.status not in COLLECTABLE_STATUSES:
                raise ConflictError(f"source is {board.status}; only an active source refreshes")
            busy = session.scalar(
                select(func.count())
                .select_from(SourceRun)
                .where(
                    SourceRun.employer_source_id == sid,
                    SourceRun.status.in_(("queued", "running")),
                )
            )
            waiting = session.scalar(
                select(func.count())
                .select_from(Task)
                .where(
                    Task.kind == COLLECT,
                    Task.status.in_(TASK_OPEN),
                    Task.payload["employer_source_id"].astext == str(sid),
                )
            )
            if busy or waiting:
                raise ConflictError("this source is already being collected")
            last_manual = session.scalar(
                select(func.max(Task.created_at)).where(
                    Task.kind == COLLECT,
                    Task.payload["employer_source_id"].astext == str(sid),
                    Task.priority < 100,
                )
            )
            if last_manual is not None and now - last_manual < REFRESH_COOLDOWN:
                wait = int((REFRESH_COOLDOWN - (now - last_manual)).total_seconds() // 60) + 1
                raise RefreshCooldownError(f"refreshed recently; try again in {wait} min")
            task_id = self._queue.enqueue_in(
                session, "collect", COLLECT, {"employer_source_id": str(sid)},
                idempotency_key=f"collect:{sid}:manual:{now:%Y%m%dT%H%M}",
                priority=10, max_attempts=1,
            )  # fmt: skip
            audit.record(session, actor, "source.refresh_requested", "employer_source",
                         str(sid), task_id=task_id.hex)  # fmt: skip
        return task_id.hex


def _next_status(board: CompanyBoard, target: str) -> str:
    if target in SETTABLE:
        return target
    if target == "active" and board.status in RESUMABLE:
        # Resume to what verification allows; an unverified board goes back to review.
        return "active" if board.verification_status == "verified" else "proposed"
    raise ValidationFailedError(
        f"cannot change status from {board.status} to {target} (use paused, retired or active)"
    )


def _id(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationFailedError("invalid id") from exc


def _source_row(b: CompanyBoard, name: str, now: datetime) -> SourceRow:
    return SourceRow(
        str(b.id), name, str(b.company_id), b.ats, b.board_token, b.status,
        b.permission_status, b.health, b.refresh_minutes, b.next_due_at, b.last_attempt_at,
        b.last_complete_success_at, b.consecutive_failures, b.last_job_count,
        freshness(b, now),
    )  # fmt: skip


def _run_row(r: SourceRun, ats: str, name: str) -> SourceRunRow:
    return SourceRunRow(
        str(r.id), str(r.employer_source_id), name, ats, r.status, r.started_at,
        r.finished_at, r.pages_fetched, r.fetched, r.valid, r.rejected, r.new_jobs,
        r.updated_jobs, r.unchanged_jobs, r.absent_jobs, r.previous_count, r.http_status_last,
        r.error_kind, r.error_detail, r.duration_ms, str(r.run_id) if r.run_id else None,
        "pipeline" if r.run_id else "task",
    )  # fmt: skip
