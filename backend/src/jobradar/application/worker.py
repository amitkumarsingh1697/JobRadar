"""Background work for the running server: scheduled runs, queued runs, generation.

JobRadar runs on one machine, so this is an in-process engine rather than Celery and
Redis (PHASE4_REPORT.md explains the change). It keeps the same guarantees:

* PostgreSQL holds every durable fact. Runs are rows; a queued run survives a restart
  and is picked up again. Runs left "running" by a crash are marked failed at start.
* Only one scheduler is active at a time (a PostgreSQL advisory lock), so a second
  server or a CLI process can never fire the same schedule twice.
* Long work runs on worker threads, never on the request thread. The web page and
  Telegram get an id at once and poll for the result.
* Owner requests (generation, company discovery, a Gmail sync) are durable tasks
  (:mod:`jobradar.application.tasks`, migration 0016c): a request survives a restart,
  each lane claims its queue's next task with a lease it renews every tick, and a task
  whose process died is picked up again once its lease runs out.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.backups import BackupService
from jobradar.application.compensation import CompensationService, FxService
from jobradar.application.discovery import DiscoveryService
from jobradar.application.errors import AppError, NotFoundError, RunAlreadyActiveError
from jobradar.application.gmail import GmailService, SyncResult
from jobradar.application.ingestion import COLLECT, PROCESS, IngestionService
from jobradar.application.matching import JOBS as MATCH_JOBS
from jobradar.application.matching import RESCORE as MATCH_RESCORE
from jobradar.application.matching import MatchService
from jobradar.application.materials import MaterialsService
from jobradar.application.retention import RetentionService
from jobradar.application.runs import RunService
from jobradar.application.schedules import DueSchedule, ScheduleService
from jobradar.application.shadow import ShadowService
from jobradar.application.tasks import ClaimedTask, TaskQueue, TaskState, worker_identity
from jobradar.infrastructure.db.scope import current_user_id, user_scope
from jobradar.observability.logging import redact

log = structlog.get_logger(__name__)
SCHEDULER_LOCK = 0x4A0B_5241  # "JRAR": pg advisory lock key for the single scheduler
SCHEDULER = Actor(ActorKind.SCHEDULER, "scheduler")
MAX_CALLBACKS = 200
FX_TASK = "maintenance.fx_fetch"
FX_AFTER_UTC = (15, 30)  # ECB reference rates appear around 16:00 CET
SHADOW_TASK = "maintenance.shadow_compare"
ACCOUNT_TASK = "maintenance.account_upkeep"  # expire data exports, erase accounts past grace
DIGEST_TASK = "maintenance.digests"  # saved-search alerts and digests, hourly (M5.3)
RECOVER_EVERY_S = 300  # look for dead runs every 5 minutes
RECOVER_AFTER = timedelta(minutes=30)  # live runs beat at least once a minute
SHADOW_AFTER_UTC = 3  # after the 02:30 IST (21:00 UTC) backup and the night's runs
# The web page and Telegram know four states; the queue has seven.
_VIEW_STATUS = {
    "queued": "queued", "retrying": "queued", "running": "running", "succeeded": "succeeded",
    "failed": "failed", "dead": "failed", "cancelled": "failed",
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class TaskView:
    id: str
    kind: str
    status: str  # queued | running | succeeded | failed
    created_at: datetime
    finished_at: datetime | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


def _view(state: TaskState) -> TaskView:
    return TaskView(
        state.id.hex, state.kind, _VIEW_STATUS.get(state.status, state.status),
        state.created_at, state.finished_at, state.result, state.last_error,
    )  # fmt: skip


@dataclass(frozen=True, slots=True)
class _Handler:
    queue: str
    lane: str
    max_attempts: int
    run: Callable[[Actor, dict[str, Any]], dict[str, Any]]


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
        ingestion: IngestionService | None = None,
        collect_due: bool = False,
        fx: FxService | None = None,
        compensation: CompensationService | None = None,
        shadow: ShadowService | None = None,
        matching: MatchService | None = None,
        account_upkeep: Callable[[], dict[str, Any]] | None = None,
        digests: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        # M5.1: once a day, expire 7-day exports and erase accounts past their grace period.
        self._account_upkeep = account_upkeep
        self._account_day: str | None = None
        self._digests = digests
        self._digest_hour: str | None = None
        # M3.4c: per-user matching runs as tasks on its own lane, beside v1 scoring.
        self._matching = matching
        # M2.5c: one v1/v2 open-set comparison a day, appended for the week-long watch.
        self._shadow = shadow
        self._shadow_day: str | None = None
        # WF-FX: a daily ECB fetch after publication (SaaS default; JR_FX_DAILY).
        self._fx = fx
        self._compensation = compensation
        self._fx_day: str | None = None
        # Collect and process lanes run operator refreshes in both editions; SaaS also
        # collects each employer source on its own interval (``collect_due``, WF-COLLECT).
        self._ingestion = ingestion
        self._collect_due = collect_due and ingestion is not None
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
        self._last_recovery = time.monotonic()
        self._watched: dict[str, tuple[datetime, float]] = {}  # run → last sign, seen since
        # One lane per workflow, so a long company discovery never delays a job search,
        # and a slow local model never delays either.
        self._pipeline = ThreadPoolExecutor(1, thread_name_prefix="jr-pipeline")
        self._company = ThreadPoolExecutor(1, thread_name_prefix="jr-discovery")
        self._generate = ThreadPoolExecutor(1, thread_name_prefix="jr-materials")
        self._mail = ThreadPoolExecutor(1, thread_name_prefix="jr-upkeep")
        self._collect = ThreadPoolExecutor(1, thread_name_prefix="jr-collect")
        self._process = ThreadPoolExecutor(1, thread_name_prefix="jr-process")
        self._match = ThreadPoolExecutor(1, thread_name_prefix="jr-match")
        self._lock = threading.Lock()
        self._queue = TaskQueue(sessions)
        self._identity = worker_identity()
        # lane → (pool, queues, kind prefixes or None for every kind of those queues)
        self._lanes: dict[
            str, tuple[ThreadPoolExecutor, tuple[str, ...], tuple[str, ...] | None]
        ] = {
            "discovery": (self._company, ("collect",), ("company_discovery",)),
            "materials": (self._generate, ("user",), None),
            "upkeep": (self._mail, ("maintenance",), None),
        }
        if matching is not None:
            self._lanes["match"] = (self._match, ("match",), None)
        if ingestion is not None:
            self._lanes["collect"] = (self._collect, ("collect",), ("collect.",))
            self._lanes["process"] = (self._process, ("process",), None)
        self._busy: dict[str, uuid.UUID] = {}  # lane → task it runs
        self._callbacks: dict[uuid.UUID, Callable[[TaskView], object]] = {}
        self._handlers: dict[str, _Handler] = {
            "company_discovery": _Handler("collect", "discovery", 1, self._run_discovery),
            "gmail_sync": _Handler("maintenance", "upkeep", 1, self._run_mail_sync),
            COLLECT: _Handler("collect", "collect", 3, self._run_collect),
            PROCESS: _Handler("process", "process", 1, self._run_process),
            FX_TASK: _Handler("maintenance", "upkeep", 3, self._run_fx),
            SHADOW_TASK: _Handler("maintenance", "upkeep", 1, self._run_shadow),
            ACCOUNT_TASK: _Handler("maintenance", "upkeep", 3, self._run_account_upkeep),
            DIGEST_TASK: _Handler("maintenance", "upkeep", 2, self._run_digests),
            MATCH_RESCORE: _Handler("match", "match", 3, self._run_rescore),
            MATCH_JOBS: _Handler("match", "match", 3, self._run_match_jobs),
        }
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
        self._dispatch_all()  # requests left by a previous process

    def stop(self, wait: bool = False) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        for pool in (
            self._pipeline, self._company, self._generate, self._mail, self._collect,
            self._process, self._match,
        ):  # fmt: skip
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
        self._renew_leases()
        started = self._dispatch_all()
        if not self._acquire_leader():
            return started
        started += self._dispatch("collect")  # operator refreshes queued since the last tick
        started += self._queue_fx(datetime.now(UTC))
        started += self._queue_shadow(datetime.now(UTC))
        started += self._queue_account_upkeep(datetime.now(UTC))
        started += self._queue_digests(datetime.now(UTC))
        self._recover_dead_runs(time.monotonic())
        for due in self._schedules.claim_due():
            started += self._fire(due)
        if self._ingestion is not None and self._collect_due:
            try:
                if self._ingestion.enqueue_due():
                    started += self._dispatch("collect")
            except Exception as exc:  # collection scheduling must not stop the tick
                log.warning("worker.collect_schedule_failed", error=_safe(exc))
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
            if result.failed:
                note += f"; {len(result.failed)} account(s) could not be read"
            self._schedules.record(due.id, "fired", detail=f"{detail}; {note}" if detail else note)
            self._mail_synced(result)
            self._gmail_expired(result.expired)
        except Exception as exc:
            self._schedules.record(due.id, "failed", detail=_safe(exc))
            self._gmail_expired(
                [a.email or "Gmail" for a in self._gmail.accounts() if a.status == "invalid_grant"]
            )

    def _gmail_expired(self, emails: list[str]) -> None:
        """Testing-mode Google apps expire sign-ins after 7 days; that account then stops
        syncing, so tell the owner once instead of failing silently every hour."""
        if not emails:
            return
        self._warn(
            f"gmail-expired:{_today()}",
            f"📭 The Gmail sign-in for {', '.join(emails)} has expired, so its job emails are "
            "not being read. Reconnect on the Mac with: jobradar gmail connect",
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
        return self._submit("gmail_sync", actor, {"max_messages": max_messages})

    def _run_mail_sync(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._gmail is None:
            raise NotFoundError("Gmail is not available in this process")
        result = self._gmail.sync(actor, max_messages=int(payload.get("max_messages", 200)))
        self._mail_synced(result)
        self._gmail_expired(result.expired)
        return {
            "stored": result.stored, "to_review": result.to_review,
            "listed": result.listed, "by_kind": result.by_kind,
            "failed": result.failed,
        }  # fmt: skip

    def _queue_fx(self, now: datetime) -> int:
        """Queue today's FX fetch once, after the ECB publishes (about 16:00 CET)."""
        if self._fx is None or now.weekday() >= 5 or (now.hour, now.minute) < FX_AFTER_UTC:
            return 0
        day = now.date().isoformat()
        if self._fx_day == day:
            return 0
        key = f"fx:{day}"
        try:
            if not self._queue.seen(key):
                self._queue.enqueue("maintenance", FX_TASK, {}, idempotency_key=key, max_attempts=3)
            self._fx_day = day
        except Exception as exc:
            log.warning("worker.fx_schedule_failed", error=_safe(exc))
            return 0
        return self._dispatch("upkeep")

    def _queue_shadow(self, now: datetime) -> int:
        """Queue today's v1/v2 comparison once (after the nightly backup window)."""
        if self._shadow is None or now.hour < SHADOW_AFTER_UTC:
            return 0
        day = now.date().isoformat()
        if self._shadow_day == day:
            return 0
        key = f"shadow:{day}"
        try:
            if not self._queue.seen(key):
                self._queue.enqueue("maintenance", SHADOW_TASK, {}, idempotency_key=key,
                                    max_attempts=1)  # fmt: skip
            self._shadow_day = day
        except Exception as exc:
            log.warning("worker.shadow_schedule_failed", error=_safe(exc))
            return 0
        return self._dispatch("upkeep")

    def _queue_account_upkeep(self, now: datetime) -> int:
        """Queue today's account upkeep once (any hour; it is idempotent)."""
        if self._account_upkeep is None:
            return 0
        day = now.date().isoformat()
        if self._account_day == day:
            return 0
        key = f"account-upkeep:{day}"
        try:
            if not self._queue.seen(key):
                self._queue.enqueue("maintenance", ACCOUNT_TASK, {}, idempotency_key=key,
                                    max_attempts=3)  # fmt: skip
            self._account_day = day
        except Exception as exc:
            log.warning("worker.account_upkeep_schedule_failed", error=_safe(exc))
            return 0
        return self._dispatch("upkeep")

    def _recover_dead_runs(self, mono: float) -> None:
        """Every few minutes, fail runs whose process stopped sending heartbeats (a CLI
        killed mid-run), so they no longer block the next run. Live runs beat at least
        once a minute.

        The wait is counted in ``mono`` seconds, which stand still while the computer
        sleeps: a run that slept along with it gets its time to go on after waking."""
        if mono - self._last_recovery < RECOVER_EVERY_S:
            return
        self._last_recovery = mono
        try:
            signs = self._runs.last_signs()
            self._watched = {
                run_id: seen
                if (seen := self._watched.get(run_id)) is not None and seen[0] == sign
                else (sign, mono)
                for run_id, sign in signs.items()
            }
            silent = {
                run_id: sign
                for run_id, (sign, since) in self._watched.items()
                if mono - since >= RECOVER_AFTER.total_seconds()
            }
            if not silent:
                return
            recovered = self._runs.recover_stale(
                RECOVER_AFTER, reason="interrupted: no progress for 30 minutes", only=silent
            )
        except Exception as exc:  # recovery must not stop the tick
            log.warning("worker.recover_failed", error=_safe(exc))
            return
        if recovered:
            log.warning("worker.recovered_stale_runs", count=recovered)

    def _queue_digests(self, now: datetime) -> int:
        """Queue this hour's saved-search alerts once."""
        if self._digests is None:
            return 0
        hour = now.strftime("%Y-%m-%dT%H")
        if self._digest_hour == hour:
            return 0
        key = f"digests:{hour}"
        try:
            if not self._queue.seen(key):
                self._queue.enqueue("maintenance", DIGEST_TASK, {}, idempotency_key=key,
                                    max_attempts=2)  # fmt: skip
            self._digest_hour = hour
        except Exception as exc:
            log.warning("worker.digests_schedule_failed", error=_safe(exc))
            return 0
        return self._dispatch("upkeep")

    def _run_digests(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._digests is None:
            raise NotFoundError("digests are not available in this process")
        return self._digests()

    def _run_account_upkeep(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._account_upkeep is None:
            raise NotFoundError("account upkeep is not available in this process")
        return self._account_upkeep()

    def _run_shadow(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._shadow is None:
            raise NotFoundError("the shadow comparison is not available in this process")
        report = self._shadow.compare(record=True)
        result: dict[str, Any] = {"jobs": report.jobs, "disagreements": report.disagreements}
        if self._matching is not None:  # the owner's new matches against v1 (M3.4c)
            result["match_jobs"] = self._matching.compare(record=True).jobs
        return result

    def _run_rescore(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._matching is None:
            raise NotFoundError("matching is not available in this process")
        r = self._matching.run()
        return {"jobs": r.jobs, "written": r.written}

    def _run_match_jobs(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._matching is None:
            raise NotFoundError("matching is not available in this process")
        ids = [uuid.UUID(str(i)) for i in payload.get("job_ids", [])]
        r = self._matching.run(ids)
        return {"jobs": r.jobs, "written": r.written}

    def _run_fx(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._fx is None:
            raise NotFoundError("FX rates are not available in this process")
        return self._fx.daily(SCHEDULER, self._compensation)

    def dispatch_collect(self) -> None:
        """Start a queued source refresh now instead of on the next tick."""
        self._dispatch("collect")

    def _run_collect(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._ingestion is None:
            raise NotFoundError("per-source collection is not enabled in this process")
        task = payload.get("_task_id")
        result = self._ingestion.collect(
            str(payload["employer_source_id"]), uuid.UUID(task) if task else None
        )
        if "pages" in result:
            self._dispatch("process")
        return result

    def _run_process(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        if self._ingestion is None:
            raise NotFoundError("per-source collection is not enabled in this process")
        return self._ingestion.process(payload)

    def _execute_run(self, run_id: str) -> None:
        try:
            self._runs.execute(run_id)
        except Exception as exc:  # recorded on the run row by RunService
            log.warning("worker.run_failed", run_id=run_id, error=_safe(exc))
        finally:
            with self._lock:
                self._inflight.discard(run_id)
        if self._matching is not None:  # the owner's matches follow the run (M3.4c)
            try:
                self._matching.request_rescore()
                self._dispatch("match")
            except Exception as exc:
                log.warning("worker.match_schedule_failed", error=_safe(exc))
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
        return self._submit("company_discovery", actor, {})

    def _run_discovery(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        view = self._discovery.run(actor)
        self._finished(view.id)
        return {"run_id": view.id, "status": view.status}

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
        payload = {"job_id": job_id, "kind": kind, "force": force}
        return self._submit(f"materials.{kind}", actor, payload, on_done)

    def _run_generate(self, actor: Actor, payload: dict[str, Any]) -> dict[str, Any]:
        job_id, kind = str(payload["job_id"]), str(payload["kind"])
        view = self._materials.generate(actor, job_id, kind, force=bool(payload.get("force")))
        return {
            "material_id": view.id,
            "status": view.status,
            "cached": view.cached,
            "job_id": job_id,
            "kind": kind,
        }

    def task(self, task_id: str) -> TaskView:
        return _view(self._queue.get(task_id))

    # ------------------------------------------------------------ task queue

    def _handler(self, kind: str) -> _Handler | None:
        if kind.startswith("materials."):
            return _Handler("user", "materials", 1, self._run_generate)
        return self._handlers.get(kind)

    def _submit(
        self,
        kind: str,
        actor: Actor,
        payload: dict[str, Any],
        on_done: Callable[[TaskView], object] | None = None,
    ) -> TaskView:
        handler = self._handler(kind)
        if handler is None:
            raise NotFoundError(f"no worker handles {kind}")
        body = {**payload, "actor": {"kind": actor.kind.value, "ref": actor.ref}}
        task_id = self._queue.enqueue(
            handler.queue, kind, body, user_id=current_user_id(),
            max_attempts=handler.max_attempts,
        )  # fmt: skip
        if on_done is not None:
            with self._lock:  # in memory: a restart loses the callback, not the task
                self._callbacks[task_id] = on_done
                while len(self._callbacks) > MAX_CALLBACKS:
                    self._callbacks.pop(next(iter(self._callbacks)))
        view = self.task(task_id.hex)
        self._dispatch(handler.lane)
        return view

    def _dispatch_all(self) -> int:
        return sum(self._dispatch(lane) for lane in self._lanes)

    def _dispatch(self, lane: str) -> int:
        """Start the lane's next task when the lane is idle. Returns 1 if one started."""
        if lane not in self._lanes:
            return 0
        pool, queues, kinds = self._lanes[lane]
        with self._lock:
            if lane in self._busy or self._stop.is_set():
                return 0
            claimed = self._queue.claim(queues, self._identity, kinds=kinds)
            if claimed is None:
                return 0
            self._busy[lane] = claimed.id
        try:
            pool.submit(self._run_task, lane, claimed)
        except RuntimeError:  # the pool is shut down: the lease lapses and it runs later
            with self._lock:
                self._busy.pop(lane, None)
            return 0
        return 1

    def _run_task(self, lane: str, task: ClaimedTask) -> None:
        handler = self._handler(task.kind)
        try:
            if handler is None:
                self._queue.fail(task.id, self._identity, f"unknown task {task.kind}",
                                 retryable=False)  # fmt: skip
            else:
                raw = task.payload.get("actor") or {}
                actor = Actor(ActorKind(raw.get("kind", "system")), raw.get("ref"))
                try:
                    with user_scope(task.user_id):
                        result = handler.run(actor, {**task.payload, "_task_id": task.id.hex})
                except AppError as exc:  # the owner's input or state: retrying won't help
                    self._queue.fail(task.id, self._identity, _safe(exc), retryable=False)
                except Exception as exc:
                    log.warning("worker.task_failed", kind=task.kind, error=_safe(exc))
                    self._queue.fail(task.id, self._identity, _safe(exc), retryable=True)
                else:
                    self._queue.complete(task.id, self._identity, result)
            with self._lock:
                callback = self._callbacks.pop(task.id, None)
            if callback is not None:
                try:
                    view = self.task(task.id.hex)
                    if view.status in ("succeeded", "failed"):
                        callback(view)
                    else:  # retrying: call back on the final attempt
                        with self._lock:
                            self._callbacks[task.id] = callback
                except Exception as exc:
                    log.warning("worker.on_done_failed", task=task.kind, error=_safe(exc))
        except Exception as exc:  # the queue itself failed: the lease lapses, it runs again
            log.error("worker.task_bookkeeping_failed", kind=task.kind, error=_safe(exc))
        finally:
            with self._lock:
                self._busy.pop(lane, None)
        self._dispatch(lane)

    def _renew_leases(self) -> None:
        with self._lock:
            held = list(self._busy.values())
        try:
            self._queue.heartbeat(held, self._identity)
            self._queue.reap()
        except Exception as exc:
            log.warning("worker.lease_renewal_failed", error=_safe(exc))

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
