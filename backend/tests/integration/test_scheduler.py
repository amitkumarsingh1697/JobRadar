"""Schedules, the scheduler loop, the background worker and crash recovery."""

from __future__ import annotations

import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.errors import NotFoundError, RunAlreadyActiveError, ValidationFailedError
from jobradar.application.runs import RunService
from jobradar.application.schedules import (
    MAX_SCHEDULES,
    PRESETS,
    ScheduleService,
    resolve_cron,
)
from jobradar.application.worker import Worker, wait_for
from jobradar.infrastructure.db.models import AuditEvent, Run, RunStage, Schedule, ScheduleEvent

pytestmark = pytest.mark.integration
CLI = Actor.cli()
WEB = Actor(ActorKind.WEB, "s1")


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


# ----------------------------------------------------------------- cron rules


@pytest.mark.parametrize("preset", sorted(PRESETS))
def test_every_preset_is_valid(preset: str) -> None:
    assert resolve_cron(preset) == PRESETS[preset]
    assert resolve_cron(preset.upper()) == PRESETS[preset]


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "every day",
        "61 * * * *",
        "0 25 * * *",
        "* * * *",
        "0 9 * * * *",
        "@reboot",
        "0 9 * * mon;rm",
        "x" * 101,
    ],
)
def test_invalid_cron_is_rejected(bad: str) -> None:
    with pytest.raises(ValidationFailedError):
        resolve_cron(bad)


@pytest.mark.parametrize("too_often", ["* * * * *", "*/5 * * * *", "0,15 * * * *", "*/29 * * * *"])
def test_schedules_cannot_run_more_than_every_30_minutes(too_often: str) -> None:
    with pytest.raises(ValidationFailedError, match="30 minutes"):
        resolve_cron(too_often)


def test_cron_is_normalised_and_30_minutes_is_allowed() -> None:
    assert resolve_cron("  0   9  *  *  1-5 ") == "0 9 * * 1-5"
    assert resolve_cron("*/30 * * * *") == "*/30 * * * *"


def test_preview_uses_the_schedule_timezone(sessions: sessionmaker[Session]) -> None:
    svc = ScheduleService(sessions, Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC)))
    fires = svc.preview("daily_9am", "Asia/Kolkata")
    assert len(fires) == 5
    assert fires[0] == datetime(2026, 12, 1, 3, 30, tzinfo=UTC)  # 09:00 IST
    assert fires[1] - fires[0] == timedelta(days=1)


def test_preview_is_dst_safe(sessions: sessionmaker[Session]) -> None:
    # New York moves from EDT (UTC-4) to EST (UTC-5) on 1 Nov 2026.
    svc = ScheduleService(sessions, Clock(datetime(2026, 10, 30, 0, 0, tzinfo=UTC)))
    fires = svc.preview("0 9 * * *", "America/New_York")
    assert fires[0] == datetime(2026, 10, 30, 13, 0, tzinfo=UTC)
    assert datetime(2026, 11, 2, 14, 0, tzinfo=UTC) in fires  # still 09:00 local


@pytest.mark.parametrize("tz", ["", "Mars/Olympus", "../etc/passwd", "/etc/localtime", "x" * 65])
def test_bad_timezone_is_rejected(sessions: sessionmaker[Session], tz: str) -> None:
    with pytest.raises(ValidationFailedError, match="IANA"):
        ScheduleService(sessions).preview("daily_9am", tz)


# ------------------------------------------------------------------ CRUD


def test_create_update_pause_resume_delete(sessions: sessionmaker[Session]) -> None:
    clock = Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    svc = ScheduleService(sessions, clock)
    s = svc.create(WEB, "Morning search", "pipeline", "daily_9am")
    assert s.enabled and s.cron == "0 9 * * *" and s.timezone == "Asia/Kolkata"
    assert s.next_run_at == datetime(2026, 12, 1, 3, 30, tzinfo=UTC)

    s = svc.update(WEB, s.id, cron="0 18 * * *", name="Evening search")
    assert s.name == "Evening search"
    assert s.next_run_at == datetime(2026, 12, 1, 12, 30, tzinfo=UTC)

    s = svc.set_enabled(WEB, s.id, False)
    assert not s.enabled and s.next_run_at is None
    assert svc.set_enabled(WEB, s.id, False).enabled is False  # idempotent, no second event
    s = svc.set_enabled(WEB, s.id, True)
    assert s.enabled and s.next_run_at is not None
    assert [e.kind for e in svc.events(s.id)] == ["resumed", "paused"]

    svc.delete(WEB, s.id)
    with pytest.raises(NotFoundError):
        svc.get(s.id)
    with sessions() as db:
        actions = set(db.scalars(select(AuditEvent.action)))
    assert {
        "schedule.created",
        "schedule.updated",
        "schedule.paused",
        "schedule.resumed",
        "schedule.deleted",
    } <= actions


def test_disabled_schedule_has_no_next_run(sessions: sessionmaker[Session]) -> None:
    s = ScheduleService(sessions).create(CLI, "Later", "pipeline", "hourly", enabled=False)
    assert s.next_run_at is None


@pytest.mark.parametrize("actor", [Actor(ActorKind.SCHEDULER), Actor(ActorKind.SYSTEM)])
def test_only_the_owner_changes_schedules(sessions: sessionmaker[Session], actor: Actor) -> None:
    svc = ScheduleService(sessions)
    with pytest.raises(ValidationFailedError, match="owner"):
        svc.create(actor, "x", "pipeline", "hourly")
    s = svc.create(CLI, "x", "pipeline", "hourly")
    for call in (
        lambda: svc.update(actor, s.id, name="y"),
        lambda: svc.set_enabled(actor, s.id, False),
        lambda: svc.delete(actor, s.id),
    ):
        with pytest.raises(ValidationFailedError, match="owner"):
            call()


@pytest.mark.parametrize(
    ("name", "kind", "params"),
    [
        ("<script>", "pipeline", None),
        ("", "pipeline", None),
        ("ok", "everything", None),
        ("ok", "pipeline", {"max_probes": 5}),
        ("ok", "pipeline", {"sources": "greenhouse"}),
        ("ok", "pipeline", {"sources": ["Robert'); DROP TABLE run;--"]}),
        ("ok", "company_discovery", {"max_probes": 5000}),
        ("ok", "company_discovery", {"max_probes": True}),
        ("ok", "company_discovery", {"sources": ["greenhouse"]}),
    ],
)
def test_invalid_schedule_fields(
    sessions: sessionmaker[Session], name: str, kind: str, params: dict[str, Any] | None
) -> None:
    with pytest.raises(ValidationFailedError):
        ScheduleService(sessions).create(CLI, name, kind, "hourly", params=params)


def test_valid_params_are_kept(sessions: sessionmaker[Session]) -> None:
    svc = ScheduleService(sessions)
    a = svc.create(CLI, "GH only", "pipeline", "hourly", params={"sources": ["greenhouse"]})
    b = svc.create(
        CLI, "Small", "company_discovery", "weekly_sunday_7am", params={"max_probes": 50}
    )
    assert a.params == {"sources": ["greenhouse"]}
    assert b.params == {"max_probes": 50}


def test_schedule_count_is_capped(sessions: sessionmaker[Session]) -> None:
    svc = ScheduleService(sessions)
    for i in range(MAX_SCHEDULES):
        svc.create(CLI, f"s{i}", "pipeline", "hourly", enabled=False)
    with pytest.raises(ValidationFailedError, match="at most"):
        svc.create(CLI, "one more", "pipeline", "hourly")


@pytest.mark.parametrize("bad_id", ["nope", "", str(uuid.uuid4())])
def test_unknown_schedule_is_not_found(sessions: sessionmaker[Session], bad_id: str) -> None:
    svc = ScheduleService(sessions)
    with pytest.raises(NotFoundError):
        svc.get(bad_id)
    with pytest.raises(NotFoundError):
        svc.delete(CLI, bad_id)


# ------------------------------------------------------------------ claiming


def test_claim_due_fires_once_and_moves_forward(sessions: sessionmaker[Session]) -> None:
    clock = Clock(datetime(2026, 12, 1, 3, 0, tzinfo=UTC))
    svc = ScheduleService(sessions, clock)
    s = svc.create(CLI, "Morning", "pipeline", "daily_9am")  # next: 03:30 UTC
    assert svc.claim_due() == []
    clock.at = datetime(2026, 12, 1, 3, 31, tzinfo=UTC)
    due = svc.claim_due()
    assert [d.id for d in due] == [s.id]
    assert due[0].late_by == timedelta(minutes=1)
    assert svc.claim_due() == []  # the slot moved to tomorrow
    assert svc.get(s.id).next_run_at == datetime(2026, 12, 2, 3, 30, tzinfo=UTC)


def test_missed_slots_collapse_into_one_catch_up(sessions: sessionmaker[Session]) -> None:
    clock = Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    svc = ScheduleService(sessions, clock)
    s = svc.create(CLI, "Hourly", "pipeline", "hourly")
    clock.at += timedelta(days=3)  # the Mac slept for three days
    due = svc.claim_due()
    assert len(due) == 1 and due[0].late_by > timedelta(days=2)
    assert svc.claim_due() == []
    nxt = svc.get(s.id).next_run_at
    assert nxt is not None and clock.at < nxt <= clock.at + timedelta(hours=1)


def test_paused_schedules_never_fire(sessions: sessionmaker[Session]) -> None:
    clock = Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    svc = ScheduleService(sessions, clock)
    s = svc.create(CLI, "Hourly", "pipeline", "hourly")
    svc.set_enabled(CLI, s.id, False)
    clock.at += timedelta(days=1)
    assert svc.claim_due() == []


def test_unscheduled_defaults_get_a_slot(sessions: sessionmaker[Session]) -> None:
    with sessions() as db, db.begin():
        db.add(Schedule(name="Job search", kind="pipeline", cron="0 */6 * * *", params={}))
    svc = ScheduleService(sessions, Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC)))
    assert svc.claim_due() == []
    (s,) = svc.all()
    assert s.next_run_at == datetime(2026, 12, 1, 0, 30, tzinfo=UTC)  # 06:00 IST


def test_record_ignores_a_deleted_schedule(sessions: sessionmaker[Session]) -> None:
    svc = ScheduleService(sessions)
    svc.record(str(uuid.uuid4()), "fired")  # no error, nothing written
    with pytest.raises(ValidationFailedError):
        svc.record(str(uuid.uuid4()), "exploded")


# ------------------------------------------------------------------ worker


class FakeRuns:
    def __init__(self) -> None:
        self.started: list[tuple[str, str | None]] = []
        self.executed: list[str] = []
        self.busy = False
        self.queued: list[str] = []

    def start_run(
        self, actor: Actor, trigger: str, *, sources: Any = None, schedule_id: str | None = None
    ) -> str:
        if self.busy:
            raise RunAlreadyActiveError("another job search run is already active")
        rid = str(uuid.uuid4())
        self.started.append((trigger, schedule_id))
        return rid

    def execute(self, run_id: str) -> None:
        self.executed.append(run_id)

    def next_queued(self) -> str | None:
        return self.queued.pop(0) if self.queued else None

    def recover_stale(self, *_args: object, **_kw: object) -> int:
        return 0

    def last_signs(self) -> dict[str, datetime]:
        return {}

    def get_job(self, job_id: str) -> None:
        if job_id == "missing":
            raise NotFoundError("job not found")


class FakeDiscovery:
    def __init__(self, fail: Exception | None = None) -> None:
        self.calls: list[Any] = []
        self.fail = fail

    def run(self, actor: Actor, **kw: Any) -> Any:
        self.calls.append((actor.kind, kw))
        if self.fail:
            raise self.fail

        class View:
            id = str(uuid.uuid4())
            status = "succeeded"

        return View()


class FakeMaterials:
    def __init__(self, fail: Exception | None = None) -> None:
        self.fail = fail

    def approved_profile(self) -> None:
        return None

    def generate(self, actor: Actor, job_id: str, kind: str, *, force: bool = False) -> Any:
        if self.fail:
            raise self.fail

        class View:
            id = "m1"
            status = "valid"
            cached = False

        return View()


def _worker(
    sessions: sessionmaker[Session],
    schedules: ScheduleService,
    runs: Any = None,
    discovery: Any = None,
    materials: Any = None,
) -> Worker:
    return Worker(
        sessions,
        runs or FakeRuns(),
        discovery or FakeDiscovery(),
        materials or FakeMaterials(),
        schedules,
        tick_s=0.05,
    )


def _drain(worker: Worker) -> None:
    for pool in (worker._pipeline, worker._company, worker._generate):
        pool.submit(lambda: None).result(timeout=10)


def _events(sessions: sessionmaker[Session]) -> list[str]:
    with sessions() as db:
        return list(db.scalars(select(ScheduleEvent.kind).order_by(ScheduleEvent.at)))


def test_tick_fires_due_pipeline_schedule(sessions: sessionmaker[Session]) -> None:
    clock = Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    schedules = ScheduleService(sessions, clock)
    s = schedules.create(CLI, "Hourly", "pipeline", "hourly")
    runs = FakeRuns()
    worker = _worker(sessions, schedules, runs)
    try:
        assert worker.tick() == 0
        clock.at += timedelta(hours=1)
        assert worker.tick() == 1
        _drain(worker)
        assert runs.started == [("schedule", s.id)]
        assert len(runs.executed) == 1
        assert _events(sessions) == ["fired"]
        assert schedules.get(s.id).last_run_id == runs.executed[0]
        assert worker.tick() == 0  # not due again until the next hour
    finally:
        worker.stop(wait=True)


def test_overlap_is_recorded_not_queued(sessions: sessionmaker[Session]) -> None:
    clock = Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    schedules = ScheduleService(sessions, clock)
    schedules.create(CLI, "Hourly", "pipeline", "hourly")
    runs = FakeRuns()
    runs.busy = True
    worker = _worker(sessions, schedules, runs)
    try:
        clock.at += timedelta(hours=1)
        assert worker.tick() == 0
        assert _events(sessions) == ["skipped_overlap"]
        assert runs.executed == []
    finally:
        worker.stop(wait=True)


def test_discovery_schedule_runs_on_its_own_lane(sessions: sessionmaker[Session]) -> None:
    clock = Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    schedules = ScheduleService(sessions, clock)
    s = schedules.create(
        CLI, "Weekly", "company_discovery", "weekly_sunday_7am", params={"max_probes": 10}
    )
    discovery = FakeDiscovery()
    worker = _worker(sessions, schedules, discovery=discovery)
    try:
        clock.at += timedelta(days=8)
        assert worker.tick() == 1
        _drain(worker)
        assert discovery.calls == [(ActorKind.SCHEDULER, {"max_probes": 10, "schedule_id": s.id})]
        assert _events(sessions) == ["fired"]
    finally:
        worker.stop(wait=True)


@pytest.mark.parametrize(
    ("error", "event"),
    [
        (RunAlreadyActiveError("a company discovery run is already active"), "skipped_overlap"),
        (RuntimeError("boom with token=abc123secret"), "failed"),
    ],
)
def test_discovery_failures_are_recorded(
    sessions: sessionmaker[Session], error: Exception, event: str
) -> None:
    clock = Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    schedules = ScheduleService(sessions, clock)
    schedules.create(CLI, "Weekly", "company_discovery", "weekly_sunday_7am")
    worker = _worker(sessions, schedules, discovery=FakeDiscovery(fail=error))
    try:
        clock.at += timedelta(days=8)
        worker.tick()
        _drain(worker)
        assert _events(sessions) == [event]
        with sessions() as db:
            detail = db.scalar(select(ScheduleEvent.detail))
        assert detail and "abc123secret" not in detail
    finally:
        worker.stop(wait=True)


def test_queued_runs_are_picked_up_once(sessions: sessionmaker[Session]) -> None:
    schedules = ScheduleService(sessions)
    runs = FakeRuns()
    runs.queued = ["r1"]
    worker = _worker(sessions, schedules, runs)
    try:
        assert worker.tick() == 1
        _drain(worker)
        assert runs.executed == ["r1"]
    finally:
        worker.stop(wait=True)


def test_only_one_scheduler_is_active(sessions: sessionmaker[Session]) -> None:
    clock = Clock(datetime(2026, 12, 1, 0, 0, tzinfo=UTC))
    schedules = ScheduleService(sessions, clock)
    schedules.create(CLI, "Hourly", "pipeline", "hourly")
    first_runs, second_runs = FakeRuns(), FakeRuns()
    first = _worker(sessions, schedules, first_runs)
    second = _worker(sessions, schedules, second_runs)
    try:
        first.tick()
        assert first.is_leader
        clock.at += timedelta(hours=1)
        assert second.tick() == 0 and not second.is_leader
        assert first.tick() == 1
        first.stop(wait=True)  # releases the lock
        clock.at += timedelta(hours=1)
        assert second.tick() == 1 and second.is_leader
        _drain(second)
        assert len(first_runs.started) == 1 and len(second_runs.started) == 1
    finally:
        first.stop(wait=True)
        second.stop(wait=True)


def test_loop_runs_in_the_background_and_stops(sessions: sessionmaker[Session]) -> None:
    schedules = ScheduleService(sessions)
    runs = FakeRuns()
    runs.queued = ["a", "b"]
    worker = _worker(sessions, schedules, runs)
    worker.start()
    try:
        deadline = time.monotonic() + 5
        while len(runs.executed) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert runs.executed == ["a", "b"]
    finally:
        worker.stop(wait=True)
    assert not worker.is_leader


def test_generation_tasks(sessions: sessionmaker[Session]) -> None:
    worker = _worker(sessions, ScheduleService(sessions))
    try:
        task = worker.generate(WEB, "job-1", "resume_in")
        assert task.status == "queued" and task.kind == "materials.resume_in"
        done = wait_for(worker, task.id, 5)
        assert done.status == "succeeded"
        assert done.result == {
            "material_id": "m1",
            "status": "valid",
            "cached": False,
            "job_id": "job-1",
            "kind": "resume_in",
        }
        with pytest.raises(NotFoundError):
            worker.generate(WEB, "missing", "resume_in")
        with pytest.raises(NotFoundError):
            worker.task("0" * 32)
    finally:
        worker.stop(wait=True)


def test_failed_task_hides_internal_details(sessions: sessionmaker[Session]) -> None:
    worker = _worker(
        sessions,
        ScheduleService(sessions),
        materials=FakeMaterials(fail=RuntimeError("password=hunter2 leaked")),
    )
    try:
        done = wait_for(worker, worker.generate(WEB, "j", "cover_letter").id, 5)
        assert done.status == "failed"
        assert done.error and "hunter2" not in done.error
        validation = FakeMaterials(fail=ValidationFailedError("no approved profile"))
        worker2 = _worker(sessions, ScheduleService(sessions), materials=validation)
        done2 = wait_for(worker2, worker2.generate(WEB, "j", "resume_us").id, 5)
        assert done2.error == "no approved profile"
        worker2.stop(wait=True)
    finally:
        worker.stop(wait=True)


def test_discover_now_task(sessions: sessionmaker[Session]) -> None:
    discovery = FakeDiscovery()
    worker = _worker(sessions, ScheduleService(sessions), discovery=discovery)
    try:
        done = wait_for(worker, worker.discover_now(WEB).id, 5)
        assert done.status == "succeeded" and done.result and done.result["status"] == "succeeded"
        assert discovery.calls == [(ActorKind.WEB, {})]
    finally:
        worker.stop(wait=True)


# ------------------------------------------------------------- real run rows


def _runs(sessions: sessionmaker[Session]) -> RunService:
    return RunService(sessions, {}, lambda: None)  # type: ignore[arg-type,return-value]


def test_stale_runs_are_recovered_after_a_crash(sessions: sessionmaker[Session]) -> None:
    runs = _runs(sessions)
    rid = runs.start_run(CLI, "cli")
    with sessions() as db, db.begin():
        db.execute(
            update(Run)
            .where(Run.id == uuid.UUID(rid))
            .values(status="running", heartbeat_at=datetime.now(UTC) - timedelta(hours=1))
        )
    with pytest.raises(RunAlreadyActiveError):
        runs.start_run(CLI, "cli")
    assert runs.recover_stale() == 1
    view = runs.get_run(rid)
    assert view.status == "failed" and "interrupted" in (view.error_summary or "")
    assert all(status != "running" for _, status, _ in view.stages)
    assert runs.recover_stale() == 0
    runs.start_run(CLI, "cli")  # the slot is free again


def test_fresh_running_run_is_not_recovered(sessions: sessionmaker[Session]) -> None:
    runs = _runs(sessions)
    rid = runs.start_run(CLI, "cli")
    with sessions() as db, db.begin():
        db.execute(
            update(Run)
            .where(Run.id == uuid.UUID(rid))
            .values(status="running", heartbeat_at=datetime.now(UTC))
        )
    assert runs.recover_stale() == 0


def test_running_server_frees_a_dead_discovery_run(sessions: sessionmaker[Session]) -> None:
    """A company search whose process died (CLI killed, Mac asleep) stops blocking the next
    one without a server restart; a live one keeps beating and is left alone."""
    runs = _runs(sessions)
    dead = uuid.uuid4()
    old = datetime.now(UTC) - timedelta(hours=14)
    with sessions() as db, db.begin():
        db.add(Run(id=dead, kind="company_discovery", trigger="schedule", actor_kind="scheduler",
                   params={}, status="running", started_at=old, heartbeat_at=old))  # fmt: skip
    live = runs.start_run(CLI, "cli")
    with sessions() as db, db.begin():
        db.execute(update(Run).where(Run.id == uuid.UUID(live))
                   .values(status="running", heartbeat_at=datetime.now(UTC)))  # fmt: skip
    worker = Worker(sessions, runs, FakeDiscovery(), FakeMaterials(), ScheduleService(sessions))  # type: ignore[arg-type]
    worker._recover_dead_runs(worker._last_recovery + 1)  # too soon: nothing happens
    with sessions() as db:
        assert db.get(Run, dead).status == "running"  # type: ignore[union-attr]
    worker._recover_dead_runs(worker._last_recovery + 301)  # first seen: the wait starts
    with sessions() as db:
        assert db.get(Run, dead).status == "running"  # type: ignore[union-attr]
        db.execute(update(Run).where(Run.id == uuid.UUID(live))
                   .values(heartbeat_at=datetime.now(UTC)))  # fmt: skip
        db.commit()
    worker._recover_dead_runs(worker._last_recovery + 1801)
    with sessions() as db:
        run = db.get(Run, dead)
        assert run is not None and run.status == "failed"
        assert "no progress for 30 minutes" in (run.error_summary or "")
        assert db.get(Run, uuid.UUID(live)).status == "running"  # type: ignore[union-attr]


def test_a_search_that_slept_with_the_mac_goes_on(sessions: sessionmaker[Session]) -> None:
    """31 Dec 2026: right after a wake the search's last heartbeat was over 30 minutes old
    by the clock, and it was failed although it was still working."""
    runs = _runs(sessions)
    rid = uuid.uuid4()
    before = datetime.now(UTC) - timedelta(minutes=50)  # asleep since; the counter stood still
    with sessions() as db, db.begin():
        db.add(Run(id=rid, kind="company_discovery", trigger="schedule", actor_kind="scheduler",
                   params={}, status="running", started_at=before, heartbeat_at=before))  # fmt: skip
    worker = Worker(sessions, runs, FakeDiscovery(), FakeMaterials(), ScheduleService(sessions))  # type: ignore[arg-type]

    def check(seconds: int) -> str:
        worker._recover_dead_runs(worker._last_recovery + seconds)
        with sessions() as db:
            return db.get(Run, rid).status  # type: ignore[union-attr]

    assert check(301) == "running"  # first check after the wake
    with sessions() as db, db.begin():  # it goes on and beats, then sleeps again
        db.execute(update(Run).where(Run.id == rid)
                   .values(heartbeat_at=datetime.now(UTC) - timedelta(minutes=40)))  # fmt: skip
    assert check(1500) == "running"  # a new sign of life restarts the wait
    assert check(1500) == "running"  # 25 waking minutes without one
    assert check(301) == "failed"  # over 30: it really stopped


def test_every_long_step_of_a_job_search_beats(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.integration.helpers import services
    from tests.integration.test_pipeline import _add_board
    from tests.integration.test_source_runs import Board

    _add_board(sessions, "Stripe", "stripe")
    _, _, runs, _ = services(sessions, Board())
    beats: dict[str, int] = {}

    def beating(rid: uuid.UUID, every_s: float = 60.0) -> Any:
        def beat() -> None:
            with sessions() as db:
                stage = db.scalars(
                    select(RunStage.stage).where(
                        RunStage.run_id == rid, RunStage.status == "running"
                    )
                ).first()
            beats[str(stage)] = beats.get(str(stage), 0) + 1

        return beat

    monkeypatch.setattr(runs, "_throttled_beat", beating)
    runs.execute(runs.start_run(CLI, "cli", sources=["greenhouse"]))
    assert {"raw_store", "normalize", "dedupe"} <= set(beats) and beats["dedupe"] == 10


def test_a_run_that_beats_just_before_recovery_is_kept(sessions: sessionmaker[Session]) -> None:
    runs = _runs(sessions)
    rid = runs.start_run(CLI, "cli")
    old = datetime.now(UTC) - timedelta(hours=1)
    with sessions() as db, db.begin():
        db.execute(update(Run).where(Run.id == uuid.UUID(rid))
                   .values(status="running", heartbeat_at=old))  # fmt: skip
    signs = runs.last_signs()
    assert signs == {rid: old}
    assert runs.recover_stale(only={rid: old - timedelta(minutes=1)}) == 0
    assert runs.recover_stale(only={}) == 0
    assert runs.recover_stale(only=signs) == 1


def test_next_queued_skips_fixture_runs_and_tracks_schedule(
    sessions: sessionmaker[Session],
) -> None:
    runs = _runs(sessions)
    runs.start_run(CLI, "cli", is_fixture=True)
    assert runs.next_queued() is None
    with sessions() as db, db.begin():
        db.execute(update(Run).values(status="cancelled"))
    s = ScheduleService(sessions).create(CLI, "x", "pipeline", "hourly")
    rid = runs.start_run(Actor(ActorKind.SCHEDULER), "schedule", schedule_id=s.id)
    assert runs.next_queued() == rid
    assert runs.get_run(rid).schedule_id == s.id
