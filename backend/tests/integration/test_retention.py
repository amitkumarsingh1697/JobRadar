"""Retention purges only expired transient data, and never the owner's records."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.retention import RetentionService
from jobradar.application.schedules import ScheduleService
from jobradar.infrastructure.db.models import (
    AuditEvent,
    EmailMessage,
    LlmCache,
    Notification,
    ScheduleEvent,
    TelegramPairing,
    WebSession,
)
from jobradar.infrastructure.db.scope import scoped_user_id

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
DAY = timedelta(days=1)


def seed(sessions: sessionmaker[Session]) -> None:
    sched = ScheduleService(sessions).create(Actor.cli(), "Hourly", "pipeline", "0 * * * *")
    with sessions.begin() as s:
        for age, status in ((40, "sent"), (40, "failed"), (40, "pending"), (5, "sent")):
            s.add(Notification(kind="text", dedupe_key=uuid.uuid4().hex, status=status,
                               created_at=NOW - age * DAY))  # fmt: skip
        for age in (10, 1):
            s.add(TelegramPairing(code_sha256=uuid.uuid4().hex * 2, created_at=NOW - age * DAY,
                                  expires_at=NOW - age * DAY + timedelta(minutes=10)))  # fmt: skip
        for age in (100, 10):
            s.add(ScheduleEvent(schedule_id=uuid.UUID(sched.id), kind="fired", at=NOW - age * DAY))
        for days in (-1, 1):
            s.add(LlmCache(key=uuid.uuid4().hex, task="t", model="m", prompt_version="1",
                           output={}, expires_at=NOW + days * DAY))  # fmt: skip
            s.add(WebSession(token_sha256=uuid.uuid4().hex * 2, expires_at=NOW + days * DAY,
                             user_id=scoped_user_id(s)))  # fmt: skip
        for age in (45, 3):
            s.add(EmailMessage(provider_id=uuid.uuid4().hex, thread_id="t", kind="rejection",
                               confidence="high", received_at=NOW - age * DAY,
                               excerpt="Thanks for applying"))  # fmt: skip
        s.add(AuditEvent(actor_kind="cli", action="job.status", at=NOW - 900 * DAY))


def count(sessions: sessionmaker[Session], model: type, *where: object) -> int:
    with sessions() as s:
        return int(s.scalar(select(func.count()).select_from(model).where(*where)) or 0)  # type: ignore[arg-type]


def test_purge_removes_only_what_expired(sessions: sessionmaker[Session]) -> None:
    seed(sessions)
    removed = RetentionService(sessions, clock=lambda: NOW).purge()
    assert removed["notifications"] == 2  # old sent + old failed; pending is never dropped
    assert removed["pairing codes"] == 1 and removed["schedule events"] == 1
    assert removed["LLM cache"] == 1 and removed["web sessions"] == 1
    assert removed["email excerpts"] == 1
    assert count(sessions, Notification) == 2
    assert count(sessions, Notification, Notification.status == "pending") == 1
    assert count(sessions, EmailMessage) == 2  # metadata stays, only the text goes
    assert count(sessions, EmailMessage, EmailMessage.excerpt.is_(None)) == 1
    assert count(sessions, AuditEvent) >= 1  # the audit trail is kept
    again = RetentionService(sessions, clock=lambda: NOW).purge()
    assert sum(again.values()) == 0  # idempotent


def test_nightly_backup_runs_housekeeping_first(sessions: sessionmaker[Session]) -> None:
    from jobradar.application.worker import Worker

    calls: list[str] = []

    class Retention:
        def purge(self) -> dict[str, int]:
            calls.append("purge")
            return {"x": 3}

    class Backups:
        def create(self, actor: Actor) -> object:
            calls.append("create")
            raise RuntimeError("disk full")

    schedules = ScheduleService(sessions)
    worker = Worker(sessions, None, None, None, schedules, backups=Backups(),  # type: ignore[arg-type]
                    retention=Retention())  # type: ignore[arg-type]  # fmt: skip
    sched = schedules.create(Actor.cli(), "Backup", "backup", "30 2 * * *")
    from jobradar.application.schedules import DueSchedule

    worker._backup(DueSchedule(sched.id, "Backup", "backup", {}, timedelta(0)), None)
    assert calls == ["purge", "create"]
    assert schedules.events(sched.id)[0].kind == "failed"
