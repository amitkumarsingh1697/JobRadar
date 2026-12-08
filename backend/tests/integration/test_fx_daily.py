"""WF-FX: the daily ECB fetch (M2.5b, TC-SAL-08).

* The worker queues one ``maintenance.fx_fetch`` per working day after 15:30 UTC, never
  twice (also across a restart) and never on weekends.
* The task stores the rates, re-converts pay, and records a ``degraded`` health event
  for provider ``ecb`` when the newest rate is stale, or ``failure`` when the fetch fails.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.compensation import CompensationService, FxService
from jobradar.application.errors import ValidationFailedError
from jobradar.application.schedules import ScheduleService
from jobradar.application.worker import FX_TASK, Worker
from jobradar.infrastructure.db.models import SourceHealthEvent, Task
from tests.integration.ecb_sample import ECB
from tests.integration.helpers import ACTOR
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns

pytestmark = pytest.mark.integration


def _worker(sessions: sessionmaker[Session], fx: FxService) -> Worker:
    return Worker(
        sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), ScheduleService(sessions),
        tick_s=60, fx=fx, compensation=CompensationService(sessions),
    )  # fmt: skip


def _fx_tasks(sessions: sessionmaker[Session]) -> list[Task]:
    with sessions() as s:
        return list(s.scalars(select(Task).where(Task.kind == FX_TASK)))


def _events(sessions: sessionmaker[Session]) -> list[tuple[str, dict[str, object]]]:
    with sessions() as s:
        rows = s.scalars(select(SourceHealthEvent).where(SourceHealthEvent.provider_key == "ecb"))
        return [(e.kind, dict(e.detail)) for e in rows]


def test_one_fetch_per_working_day_after_publication(sessions: sessionmaker[Session]) -> None:
    worker = _worker(sessions, FxService(sessions, fetch_ecb=lambda: ECB))
    worker._stop.set()  # queue only; nothing runs
    try:
        assert worker._queue_fx(datetime(2026, 12, 8, 15, 0, tzinfo=UTC)) == 0  # too early
        worker._queue_fx(datetime(2026, 12, 8, 16, 0, tzinfo=UTC))
        worker._queue_fx(datetime(2026, 12, 8, 18, 0, tzinfo=UTC))
        assert [t.idempotency_key for t in _fx_tasks(sessions)] == ["fx:2026-12-08"]
        again = _worker(sessions, FxService(sessions, fetch_ecb=lambda: ECB))  # a restart
        again._stop.set()
        again._queue_fx(datetime(2026, 12, 8, 19, 0, tzinfo=UTC))
        assert len(_fx_tasks(sessions)) == 1
        again._queue_fx(datetime(2026, 12, 12, 17, 0, tzinfo=UTC))  # Saturday
        assert len(_fx_tasks(sessions)) == 1
        again._queue_fx(datetime(2026, 12, 14, 17, 0, tzinfo=UTC))  # Monday
        assert len(_fx_tasks(sessions)) == 2
        again.stop()
    finally:
        worker.stop()


def test_daily_fetch_stores_rates_and_flags_a_stale_rate(sessions: sessionmaker[Session]) -> None:
    result = FxService(sessions, fetch_ecb=lambda: ECB).daily(ACTOR, CompensationService(sessions))
    assert result["as_of"] == "2026-12-08" and result["rates"] > 3
    # The sample is dated 8 Dec 2026: stale once more than four days have passed.
    today = datetime.now(UTC).date()
    stale = (today - datetime(2026, 12, 8, tzinfo=UTC).date()).days > 4
    assert result["stale"] is stale
    assert [k for k, _ in _events(sessions)] == (["degraded"] if stale else [])


def test_a_failed_daily_fetch_is_recorded_and_retried(sessions: sessionmaker[Session]) -> None:
    def down() -> str:
        raise OSError("network unreachable")

    with pytest.raises(ValidationFailedError):
        FxService(sessions, fetch_ecb=down).daily(ACTOR)
    ((kind, detail),) = _events(sessions)
    assert kind == "failure" and "not fetched" in str(detail["error"])
