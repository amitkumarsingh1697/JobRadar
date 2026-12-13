"""Saved-search alerts and digests (M5.3; PRD-NOTIF, AT-21): no job is announced twice."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.digests import DigestService
from jobradar.application.notifications import NotificationService
from jobradar.application.schedules import ScheduleService
from jobradar.application.worker import DIGEST_TASK, Worker
from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import NotificationItem, SavedSearch, Task
from tests.integration.test_api import CLI
from tests.integration.test_api import svc as svc  # noqa: PLC0414 (fixture)
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns

pytestmark = pytest.mark.integration


def _job(svc: Services, title: str, company: str) -> str:
    return str(svc.intake.from_text(
        CLI, title=title, company=company, location="Remote",
        text=f"{title}: Java and Spring Boot services.",
    ).job_id)  # fmt: skip


def _digests(svc: Services, now: datetime) -> tuple[DigestService, NotificationService]:
    sessions = svc.auth._sessions
    notes = NotificationService(sessions, svc.runs, svc.exports, svc.preferences,
                                clock=lambda: now)  # fmt: skip
    return DigestService(sessions, svc.search, notes, clock=lambda: now), notes


def test_saved_search_alerts_send_new_jobs_once(svc: Services) -> None:  # TC-NOTIF-06, AT-21
    svc.search.create_saved_search({"name": "Java", "filters": {"q": "java"},
                                    "alert_mode": "instant", "channels": ["telegram"]})  # fmt: skip
    svc.search.create_saved_search({"name": "Engineers", "filters": {"q": "engineer"},
                                    "alert_mode": "instant", "channels": ["web"]})  # fmt: skip
    svc.search.create_saved_search({"name": "Quiet", "filters": {}, "alert_mode": "none"})
    first = _job(svc, "Senior Java Engineer", "Acme")

    now = datetime.now(UTC) + timedelta(hours=2)
    digests, notes = _digests(svc, now)
    result = digests.run()
    assert (result.searches, result.messages, result.jobs) == (2, 1, 1)  # one search, one job
    items, _ = notes.inbox()
    (msg,) = items
    assert msg.title.endswith("1 new job") and msg.category == "instant_alert"
    assert (msg.body or "").startswith("• Senior Java Engineer — Acme")
    assert notes.announced([uuid.UUID(first)])

    # Nothing new: no message, and not due again within the hour.
    again, _ = _digests(svc, now + timedelta(minutes=10))
    assert again.run().searches == 0
    later, notes = _digests(svc, now + timedelta(hours=2))
    assert later.run().messages == 0

    # The clock above ran ahead of the jobs' real times; bring the marks back to now.
    sessions = svc.auth._sessions
    with sessions() as s:
        s.execute(update(SavedSearch).values(last_alert_at=datetime.now(UTC) - timedelta(hours=1)))
        s.commit()
    second = _job(svc, "Java Platform Engineer", "Globex")
    nxt, notes = _digests(svc, datetime.now(UTC) + timedelta(minutes=1))
    assert nxt.run().jobs == 1  # only the new job, in exactly one message
    items, unread = notes.inbox()
    assert unread == 2
    assert sum("Java Platform Engineer — Globex" in (i.body or "") for i in items) == 1
    with sessions() as s:
        carried = s.scalars(select(NotificationItem.job_id)).all()
        assert sorted(map(str, carried)) == sorted([first, second])
        assert all(r.last_alert_at for r in s.scalars(
            select(SavedSearch).where(SavedSearch.alert_mode != "none")))  # fmt: skip
    # Telegram messages wait for the bot; web-only ones are already delivered.
    assert all(n.payload.get("search_id") for n in notes.pending())


def test_the_worker_queues_digests_once_an_hour(sessions: sessionmaker[Session]) -> None:
    worker = Worker(
        sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), ScheduleService(sessions),
        tick_s=60, digests=lambda: {"searches": 0, "messages": 0, "jobs": 0},
    )  # fmt: skip
    worker._stop.set()  # queue only
    try:
        worker._queue_digests(datetime(2026, 12, 13, 9, 5, tzinfo=UTC))
        worker._queue_digests(datetime(2026, 12, 13, 9, 55, tzinfo=UTC))
        worker._queue_digests(datetime(2026, 12, 13, 10, 0, tzinfo=UTC))
        with sessions() as s:
            keys = sorted(t.idempotency_key for t in s.query(Task).filter(Task.kind == DIGEST_TASK))
        assert keys == ["digests:2026-12-13T09", "digests:2026-12-13T10"]
        assert worker._run_digests(None, {})["jobs"] == 0  # type: ignore[arg-type]
    finally:
        worker.stop()
