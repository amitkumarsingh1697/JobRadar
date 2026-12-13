"""Operator screens (M5.4; SCR-25 and SCR-28, API-OPS-06..09 and 15).

Platform health at a glance, background tasks that failed (retry or cancel), the audit
log, and, in SaaS, accounts (suspend or reinstate). Nothing here shows a person's
profile, resume or job data: accounts are listed by email, status and dates only, and
task payloads are never returned.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.infrastructure.db.models import AppUser, AuditEvent, Task, WebSession
from jobradar.infrastructure.db.session import transaction
from jobradar.observability.logging import redact

TASK_STATUSES = ("queued", "retrying", "running", "succeeded", "failed", "dead", "cancelled")
RETRYABLE = ("failed", "dead", "cancelled")
USER_STATUSES = ("active", "pending_verification", "suspended", "deletion_requested", "deleted")
MAINTENANCE = ("maintenance.digests", "maintenance.account_upkeep", "maintenance.fx_fetch",
               "maintenance.shadow_compare")  # fmt: skip


@dataclass(frozen=True, slots=True)
class TaskRow:
    id: str
    queue: str
    kind: str
    status: str
    attempts: int
    max_attempts: int
    last_error: str | None
    created_at: datetime
    finished_at: datetime | None


@dataclass(frozen=True, slots=True)
class UserRow:
    id: str
    email: str
    status: str
    role: str
    created_at: datetime
    last_seen_at: datetime | None


@dataclass(frozen=True, slots=True)
class AuditRow:
    id: int
    at: datetime
    actor_kind: str
    actor_ref: str | None
    action: str
    target_type: str | None
    target_id: str | None
    details: dict[str, Any]


def _task(t: Task) -> TaskRow:
    error = redact(t.last_error)[:300] if t.last_error else None
    return TaskRow(str(t.id), t.queue, t.kind, t.status, t.attempts, t.max_attempts, error,
                   t.created_at, t.finished_at)  # fmt: skip


def _audit(e: AuditEvent) -> AuditRow:
    return AuditRow(e.id, e.at, e.actor_kind, e.actor_ref, e.action, e.target_type,
                    e.target_id, dict(e.details or {}))  # fmt: skip


def _uuid(raw: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        raise NotFoundError(f"No such {what}.") from None


class AdminOpsService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._now = clock

    # ---------------------------------------------------------------- overview

    def overview(self) -> dict[str, Any]:
        """SCR-25: is the platform healthy?"""
        now = self._now()
        day = now - timedelta(days=1)
        with self._sessions() as session:
            users = dict(session.execute(
                select(AppUser.status, func.count()).group_by(AppUser.status)
            ).all())  # fmt: skip
            open_tasks = dict(session.execute(
                select(Task.status, func.count())
                .where(Task.status.in_(("queued", "retrying", "running")))
                .group_by(Task.status)
            ).all())  # fmt: skip
            recent = dict(session.execute(
                select(Task.status, func.count())
                .where(Task.finished_at >= day)
                .group_by(Task.status)
            ).all())  # fmt: skip
            dead = session.scalar(
                select(func.count()).select_from(Task).where(Task.status.in_(("dead", "failed")))
            )
            oldest = session.scalar(
                select(func.min(Task.run_after)).where(Task.status.in_(("queued", "retrying")))
            )
            last = {
                kind: (status, at)
                for kind, status, at in session.execute(
                    select(Task.kind, Task.status, Task.finished_at)
                    .distinct(Task.kind)
                    .where(Task.kind.in_(MAINTENANCE), Task.finished_at.is_not(None))
                    .order_by(Task.kind, Task.finished_at.desc())
                )
            }
        lag = max(0.0, (now - oldest).total_seconds()) if oldest else 0.0
        return {
            "users": {s: int(users.get(s, 0)) for s in USER_STATUSES},
            "tasks": {
                "open": {s: int(open_tasks.get(s, 0)) for s in ("queued", "retrying", "running")},
                "last_24h": {s: int(recent.get(s, 0)) for s in ("succeeded", "failed", "dead",
                                                                 "cancelled")},
                "needs_attention": int(dead or 0),
                "queue_lag_seconds": round(lag),
            },
            "maintenance": [
                {"kind": k, "status": last[k][0] if k in last else None,
                 "finished_at": last[k][1] if k in last else None}
                for k in MAINTENANCE
            ],
        }  # fmt: skip

    # ------------------------------------------------------------------- tasks

    def tasks(
        self, *, status: str | None = None, kind: str | None = None, limit: int = 50
    ) -> list[TaskRow]:
        """API-OPS-06: newest first; ``status`` defaults to the ones that need a person."""
        if status is not None and status not in TASK_STATUSES:
            raise ValidationFailedError(f"status: one of {', '.join(TASK_STATUSES)}")
        q = select(Task)
        q = (
            q.where(Task.status == status)
            if status
            else q.where(Task.status.in_(("dead", "failed")))
        )
        if kind:
            q = q.where(Task.kind == kind[:60])
        with self._sessions() as session:
            rows = session.scalars(q.order_by(Task.created_at.desc()).limit(min(limit, 200)))
            return [_task(t) for t in rows]

    def retry(self, actor: Actor, task_id: str) -> TaskRow:
        """API-OPS-07: put a failed, dead or cancelled task back in the queue."""
        tid = _uuid(task_id, "task")
        with transaction(self._sessions) as session:
            t = session.get(Task, tid, with_for_update=True)
            if t is None:
                raise NotFoundError("No such task.")
            if t.status not in RETRYABLE:
                raise ConflictError(f"A {t.status} task can't be retried.")
            before = t.status
            t.status, t.attempts, t.run_after = "queued", 0, self._now()
            t.locked_by = t.locked_until = t.finished_at = None
            audit.record(session, actor, "admin.task_retried", "task", str(tid),
                         kind=t.kind, was=before)  # fmt: skip
            session.flush()
            return _task(t)

    def cancel(self, actor: Actor, task_id: str) -> TaskRow:
        """API-OPS-08: only a task that has not started can be cancelled."""
        tid = _uuid(task_id, "task")
        with transaction(self._sessions) as session:
            t = session.get(Task, tid, with_for_update=True)
            if t is None:
                raise NotFoundError("No such task.")
            if t.status not in ("queued", "retrying"):
                raise ConflictError(f"A {t.status} task can't be cancelled.")
            t.status, t.finished_at = "cancelled", self._now()
            audit.record(session, actor, "admin.task_cancelled", "task", str(tid), kind=t.kind)
            session.flush()
            return _task(t)

    # ------------------------------------------------------------------- audit

    def audit_events(
        self,
        actor: Actor,
        *,
        action: str | None = None,
        target_id: str | None = None,
        limit: int = 100,
    ) -> list[AuditRow]:
        """API-OPS-09: newest first. Reading the log is itself logged."""
        q = select(AuditEvent)
        if action:
            q = q.where(AuditEvent.action.startswith(action[:80], autoescape=True))
        if target_id:
            q = q.where(AuditEvent.target_id == target_id[:100])
        with transaction(self._sessions) as session:
            events = session.scalars(q.order_by(AuditEvent.id.desc()).limit(min(limit, 500)))
            rows = [_audit(e) for e in events]
            audit.record(session, actor, "admin.audit_viewed", None, None,
                         filter_action=action, filter_target=target_id)  # fmt: skip
        return rows

    # ------------------------------------------------------------------- users

    def users(self, *, status: str | None = None, email: str | None = None,
              limit: int = 100) -> list[UserRow]:  # fmt: skip
        """Accounts by email and status only (no profile data)."""
        if status is not None and status not in USER_STATUSES:
            raise ValidationFailedError(f"status: one of {', '.join(USER_STATUSES)}")
        seen = (
            select(WebSession.user_id, func.max(WebSession.last_seen_at).label("seen"))
            .group_by(WebSession.user_id)
            .subquery()
        )
        q = select(AppUser, seen.c.seen).outerjoin(seen, seen.c.user_id == AppUser.id)
        if status:
            q = q.where(AppUser.status == status)
        if email:
            q = q.where(func.lower(AppUser.email).contains(email.lower()[:120], autoescape=True))
        with self._sessions() as session:
            return [
                UserRow(str(u.id), u.email, u.status, u.role, u.created_at, last)
                for u, last in session.execute(
                    q.order_by(AppUser.created_at.desc()).limit(min(limit, 500))
                )
            ]

    def set_suspended(self, actor: Actor, user_id: str, suspended: bool) -> UserRow:
        """API-OPS-15: suspend (every session ends) or reinstate an account."""
        uid = _uuid(user_id, "account")
        now = self._now()
        with transaction(self._sessions) as session:
            u = session.get(AppUser, uid, with_for_update=True)
            if u is None or u.status == "deleted":
                raise NotFoundError("No such account.")
            if suspended:
                if u.role == "admin":
                    raise ConflictError("An administrator can't be suspended here.")
                if u.status in ("suspended", "deletion_requested"):
                    raise ConflictError(f"This account is {u.status.replace('_', ' ')}.")
                u.status = "suspended"
                session.execute(
                    update(WebSession)
                    .where(WebSession.user_id == uid, WebSession.revoked_at.is_(None))
                    .values(revoked_at=now)
                )
            else:
                if u.status != "suspended":
                    raise ConflictError("This account is not suspended.")
                u.status = "active" if u.email_verified_at else "pending_verification"
            audit.record(session, actor,
                         "admin.user_suspended" if suspended else "admin.user_reinstated",
                         "user", str(uid))  # fmt: skip
            session.flush()
            return UserRow(str(u.id), u.email, u.status, u.role, u.created_at, None)
