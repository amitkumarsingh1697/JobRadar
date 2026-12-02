"""Background work for the running server: scheduled runs, queued runs, generation.

JobRadar runs on one machine, so this is an in-process engine rather than Celery and
Redis (PHASE4_REPORT.md explains the change). It keeps the same guarantees:

* PostgreSQL holds every durable fact. Runs are rows; a queued run survives a restart
  and is picked up again. Runs left "running" by a crash are marked failed at start.
* Only one scheduler is active at a time (a PostgreSQL advisory lock), so a second
  server or a CLI process can never fire the same schedule twice.
* Long work runs on worker threads, never on the request thread. The web page and
  Telegram get an id at once and poll for the result.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

import structlog
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.backups import BackupService
from jobradar.application.discovery import DiscoveryService
from jobradar.application.errors import AppError, NotFoundError, RunAlreadyActiveError
from jobradar.application.gmail import GmailService, SyncResult
from jobradar.application.materials import MaterialsService
from jobradar.application.retention import RetentionService
from jobradar.application.runs import RunService
from jobradar.application.schedules import DueSchedule, ScheduleService
from jobradar.observability.logging import redact

log = structlog.get_logger(__name__)
SCHEDULER_LOCK = 0x4A0B_5241  # "JRAR": pg advisory lock key for the single scheduler
SCHEDULER = Actor(ActorKind.SCHEDULER, "scheduler")
MAX_TASKS_KEPT = 200


@dataclass(frozen=True, slots=True)
class TaskView:
    id: str
    kind: str
    status: str  # queued | running | succeeded | failed
    created_at: datetime
    finished_at: datetime | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


class Worker:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        runs: RunService,
        discovery: DiscoveryService,
        materials: MaterialsService,
        schedules: ScheduleService,
        *,
        tick_s: float = 15.0,
        on_run_finished: Callable[[str], object] | None = None,
        gmail: GmailService | None = None,
        on_mail_synced: Callable[[SyncResult], object] | None = None,
        backups: BackupService | None = None,
        alert: Callable[[str, str], object] | None = None,
        retention: RetentionService | None = None,
    ) -> None:
        self._backups = backups
        self._alert = alert
        self._retention = retention
        self._on_run_finished = on_run_finished
        self._gmail = gmail
        self._on_mail_synced = on_mail_synced
        self._sessions = sessions
        self._runs = runs
        self._discovery = discovery
        self._materials = materials
        self._schedules = schedules
        self._tick_s = tick_s
        # One lane per workflow, so a long company discovery never delays a job search,
        # and a slow local model never delays either.
        self._pipeline = ThreadPoolExecutor(1, thread_name_prefix="jr-pipeline")
        self._company = ThreadPoolExecutor(1, thread_name_prefix="jr-discovery")
        self._generate = ThreadPoolExecutor(1, thread_name_prefix="jr-materials")
        self._mail = ThreadPoolExecutor(1, thread_name_prefix="jr-upkeep")
        self._lock = threading.Lock()
        self._tasks: dict[str, TaskView] = {}
        self._inflight: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._leader: Connection | None = None

    # ------------------------------------------------------------- lifecycle

    def start(self) -> None:
        """Recover from a crash, then run the scheduler loop on a daemon thread."""
        if self._thread is not None:
            return
        recovered = self._runs.recover_stale()
        if recovered:
            log.warning("worker.recovered_stale_runs", count=recovered)
        self._thread = threading.Thread(target=self._loop, name="jr-scheduler", daemon=True)
        self._thread.start()

    def stop(self, wait: bool = False) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        for pool in (self._pipeline, self._company, self._generate, self._mail):
            pool.shutdown(wait=wait, cancel_futures=True)
        self._release_leader()

    @property
    def is_leader(self) -> bool:
        return self._leader is not None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as exc:  # the loop must survive any single failure
                log.error("worker.tick_failed", error=redact(f"{type(exc).__name__}: {exc}"))
            self._stop.wait(self._tick_s)

    # ------------------------------------------------------------------ tick

    def tick(self) -> int:
        """One scheduler pass. Returns how many pieces of work were started."""
        if not self._acquire_leader():
            return 0
        started = 0
        for due in self._schedules.claim_due():
            started += self._fire(due)
        queued = self._runs.next_queued()
        if queued and self._claim(queued):
            self._pipeline.submit(self._execute_run, queued)
            started += 1
        return started

    def _fire(self, due: DueSchedule) -> int:
        late = int(due.late_by.total_seconds() // 60)
        detail = f"late by {late} min" if late >= 5 else None
        try:
            if due.kind == "pipeline":
                run_id = self._runs.start_run(
                    SCHEDULER, "schedule", sources=due.params.get("sources"), schedule_id=due.id
                )
                self._schedules.record(due.id, "fired", run_id=run_id, detail=detail)
                if self._claim(run_id):
                    self._pipeline.submit(self._execute_run, run_id)
                return 1
            if due.kind == "backup":
                if self._backups is None:
                    return 0
                self._mail.submit(self._backup, due, detail)
                return 1
            if due.kind == "gmail_sync":
                if self._gmail is None or not self._gmail.is_connected():
                    return 0  # nothing to do until the owner connects Gmail
                self._mail.submit(self._sync_mail, due, detail)
                return 1
            # Company discovery creates its run row when it starts, on its own lane.
            self._company.submit(self._discover, due, detail)
            return 1
        except RunAlreadyActiveError as exc:
            self._schedules.record(due.id, "skipped_overlap", detail=str(exc))
        except AppError as exc:
            self._schedules.record(due.id, "failed", detail=str(exc))
        return 0

    def _discover(self, due: DueSchedule, detail: str | None) -> None:
        try:
            view = self._discovery.run(
                SCHEDULER, max_probes=due.params.get("max_probes"), schedule_id=due.id
            )
            self._schedules.record(due.id, "fired", run_id=view.id, detail=detail)
            self._finished(view.id)
        except RunAlreadyActiveError as exc:
            self._schedules.record(due.id, "skipped_overlap", detail=str(exc))
        except Exception as exc:
            self._schedules.record(due.id, "failed", detail=_safe(exc))

    def _sync_mail(self, due: DueSchedule, detail: str | None) -> None:
        if self._gmail is None:
            return
        try:
            result = self._gmail.sync(SCHEDULER, max_messages=due.params.get("max_messages", 200))
            note = f"{result.stored} new job emails, {result.to_review} to review"
            self._schedules.record(due.id, "fired", detail=f"{detail}; {note}" if detail else note)
            self._mail_synced(result)
        except Exception as exc:
            self._schedules.record(due.id, "failed", detail=_safe(exc))
            if self._gmail.status().status == "invalid_grant":
                # Testing-mode Google apps expire sign-ins after 7 days; sync then stops,
                # so tell the owner once instead of failing silently every hour.
                self._warn(
                    f"gmail-expired:{_today()}",
                    "📭 Gmail sign-in has expired, so job emails are not being read. "
                    "Reconnect on the Mac with: jobradar gmail connect",
                )

    def _backup(self, due: DueSchedule, detail: str | None) -> None:
        if self._backups is None:
            return
        purged = ""
        if self._retention is not None:  # housekeeping first, so the backup is lean
            try:
                removed = sum(self._retention.purge().values())
                purged = f", {removed} expired rows purged" if removed else ""
            except Exception as exc:
                log.warning("worker.retention_failed", error=_safe(exc))
        try:
            made = self._backups.create(SCHEDULER)
            note = f"{made.name}, {made.size_bytes // 1024} KB{purged}"
            if due.params.get("verify", True):
                check = self._backups.verify(SCHEDULER, made.name)
                if check.ok:
                    note += ", restore test passed"
                else:
                    note += ", RESTORE TEST FAILED: " + "; ".join(check.problems)[:200]
                    self._warn(f"backup-verify:{made.name}", "⚠️ Backup restore test failed: "
                               + "; ".join(check.problems)[:300])  # fmt: skip
            self._schedules.record(due.id, "fired", detail=f"{detail}; {note}" if detail else note)
        except Exception as exc:
            self._schedules.record(due.id, "failed", detail=_safe(exc))
            self._warn(
                f"backup-failed:{due.id}:{_today()}", f"⚠️ Nightly backup failed: {_safe(exc)}"
            )

    def _warn(self, key: str, message: str) -> None:
        if self._alert is None:
            return
        try:
            self._alert(key, message)
        except Exception as exc:
            log.warning("worker.alert_failed", error=_safe(exc))

    def _mail_synced(self, result: SyncResult) -> None:
        if self._on_mail_synced is None:
            return
        try:
            self._on_mail_synced(result)
        except Exception as exc:
            log.warning("worker.mail_hook_failed", error=_safe(exc))

    def sync_mail_now(self, actor: Actor, max_messages: int = 200) -> TaskView:
        if self._gmail is None:
            raise NotFoundError("Gmail is not available in this process")
        gmail = self._gmail

        def work() -> dict[str, Any]:
            result = gmail.sync(actor, max_messages=max_messages)
            self._mail_synced(result)
            return {
                "stored": result.stored, "to_review": result.to_review,
                "listed": result.listed, "by_kind": result.by_kind,
            }  # fmt: skip

        return self._submit("gmail_sync", work, self._mail)

    def _execute_run(self, run_id: str) -> None:
        try:
            self._runs.execute(run_id)
        except Exception as exc:  # recorded on the run row by RunService
            log.warning("worker.run_failed", run_id=run_id, error=_safe(exc))
        finally:
            with self._lock:
                self._inflight.discard(run_id)
        self._finished(run_id)

    def _finished(self, run_id: str) -> None:
        if self._on_run_finished is None:
            return
        try:
            self._on_run_finished(run_id)
        except Exception as exc:  # a notification problem never fails a run
            log.warning("worker.notify_failed", run_id=run_id, error=_safe(exc))

    def _claim(self, run_id: str) -> bool:
        with self._lock:
            if run_id in self._inflight:
                return False
            self._inflight.add(run_id)
            return True

    # --------------------------------------------------------- owner requests

    def run_now(self, actor: Actor, trigger: str, sources: list[str] | None = None) -> str:
        """Queue a job search run and start it at once (409 if one is active)."""
        run_id = self._runs.start_run(actor, trigger, sources=sources)
        if self._claim(run_id):
            self._pipeline.submit(self._execute_run, run_id)
        return run_id

    def discover_now(self, actor: Actor) -> TaskView:
        def work() -> dict[str, Any]:
            view = self._discovery.run(actor)
            self._finished(view.id)
            return {"run_id": view.id, "status": view.status}

        return self._submit("company_discovery", work, self._company)

    def generate(
        self,
        actor: Actor,
        job_id: str,
        kind: str,
        *,
        force: bool = False,
        on_done: Callable[[TaskView], object] | None = None,
    ) -> TaskView:
        self._runs.get_job(job_id)  # 404 at once for an unknown job
        self._materials.approved_profile()  # and a clear error if no profile is approved

        def work() -> dict[str, Any]:
            view = self._materials.generate(actor, job_id, kind, force=force)
            return {
                "material_id": view.id,
                "status": view.status,
                "cached": view.cached,
                "job_id": job_id,
                "kind": kind,
            }

        return self._submit(f"materials.{kind}", work, self._generate, on_done)

    def task(self, task_id: str) -> TaskView:
        with self._lock:
            view = self._tasks.get(task_id)
        if view is None:
            raise NotFoundError("task not found (tasks are kept until the server restarts)")
        return view

    def _submit(
        self,
        kind: str,
        work: Callable[[], dict[str, Any]],
        pool: ThreadPoolExecutor,
        on_done: Callable[[TaskView], object] | None = None,
    ) -> TaskView:
        view = TaskView(uuid.uuid4().hex, kind, "queued", datetime.now(UTC))
        with self._lock:
            self._tasks[view.id] = view
            while len(self._tasks) > MAX_TASKS_KEPT:
                self._tasks.pop(next(iter(self._tasks)))

        def run() -> None:
            self._update(view.id, status="running")
            try:
                result = work()
            except Exception as exc:
                self._update(
                    view.id, status="failed", error=_safe(exc), finished_at=datetime.now(UTC)
                )
            else:
                self._update(
                    view.id, status="succeeded", result=result, finished_at=datetime.now(UTC)
                )
            if on_done is not None:
                try:
                    on_done(self.task(view.id))
                except Exception as exc:
                    log.warning("worker.on_done_failed", task=view.kind, error=_safe(exc))

        future: Future[None] = pool.submit(run)
        del future
        return view

    def _update(self, task_id: str, **changes: Any) -> None:
        with self._lock:
            if task_id in self._tasks:
                self._tasks[task_id] = replace(self._tasks[task_id], **changes)

    # ----------------------------------------------------------------- leader

    def _acquire_leader(self) -> bool:
        if self._leader is not None:
            try:
                self._leader.execute(text("SELECT 1"))
                self._leader.commit()
                return True
            except Exception:  # connection lost: the lock went with it
                self._release_leader()
        engine = self._sessions.kw["bind"]
        conn: Connection = engine.connect()  # held open: the lock lives on this connection
        try:
            got = bool(
                conn.execute(
                    text("SELECT pg_try_advisory_lock(:k)"), {"k": SCHEDULER_LOCK}
                ).scalar()
            )
            conn.commit()
        except Exception:
            conn.close()
            raise
        if not got:
            conn.close()
            return False
        self._leader = conn
        return True

    def _release_leader(self) -> None:
        if self._leader is None:
            return
        try:
            self._leader.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": SCHEDULER_LOCK})
            self._leader.commit()
        except Exception:
            log.debug("worker.unlock_failed")
        finally:
            self._leader.close()
            self._leader = None


def _safe(exc: BaseException) -> str:
    if isinstance(exc, AppError):  # our own wording, but it can quote tool output
        return redact(str(exc))[:500]
    return redact(f"{type(exc).__name__}: {exc}")[:500]


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def wait_for(worker: Worker, task_id: str, timeout_s: float = 30.0) -> TaskView:
    """Test and CLI helper: block until a task finishes."""
    deadline = time.monotonic() + timeout_s
    while True:
        view = worker.task(task_id)
        if view.status in ("succeeded", "failed") or time.monotonic() > deadline:
            return view
        time.sleep(0.05)
