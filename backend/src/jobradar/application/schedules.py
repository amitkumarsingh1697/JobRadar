"""Recurring runs (ARCHITECTURE.md §4, ADR-003): a small PostgreSQL scheduler.

A schedule is a cron expression read in an IANA timezone (default Asia/Kolkata), so
"every day at 9" stays at 9 across DST changes. ``claim_due`` hands out due schedules
with ``FOR UPDATE SKIP LOCKED`` and moves ``next_run_at`` forward in the same
transaction, so two scheduler processes can never fire the same slot twice. If the
machine was asleep through several slots, the schedule fires once on wake (catch-up),
not once per missed slot.
"""

from __future__ import annotations

import itertools
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit, refs
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.infrastructure.db.models import Schedule, ScheduleEvent
from jobradar.infrastructure.db.session import transaction

KINDS = ("pipeline", "company_discovery", "gmail_sync", "backup")
DEFAULT_TZ = "Asia/Kolkata"
MIN_INTERVAL = timedelta(minutes=30)  # protects the job sources from over-fetching
MAX_SCHEDULES = 20
EVENT_KINDS = ("fired", "skipped_overlap", "missed", "paused", "resumed", "failed")
OWNER_ACTORS = (ActorKind.CLI, ActorKind.WEB, ActorKind.TELEGRAM)
_NAME = re.compile(r"^[\w .,:()&+/-]{1,80}$")

# Friendly presets shown in the UI and Telegram; each maps to one cron expression.
PRESETS: dict[str, str] = {
    "hourly": "0 * * * *",
    "every_3_hours": "0 */3 * * *",
    "every_6_hours": "0 */6 * * *",
    "every_12_hours": "0 */12 * * *",
    "daily_9am": "0 9 * * *",
    "twice_daily": "0 9,18 * * *",
    "weekdays_9am": "0 9 * * 1-5",
    "weekly_sunday_7am": "0 7 * * 0",
}

# Created once by migrations 0006 and 0008; the owner can change, pause or delete them.
DEFAULTS: tuple[tuple[str, str, str], ...] = (
    ("Job search", "pipeline", PRESETS["every_6_hours"]),
    ("Company discovery", "company_discovery", PRESETS["weekly_sunday_7am"]),
    ("Gmail sync", "gmail_sync", "20 * * * *"),
    ("Nightly backup", "backup", "30 2 * * *"),
)


def now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class ScheduleView:
    id: str
    name: str
    kind: str
    cron: str
    timezone: str
    enabled: bool
    next_run_at: datetime | None
    last_run_id: str | None
    params: dict[str, Any]


@dataclass(frozen=True, slots=True)
class ScheduleEventView:
    at: datetime
    kind: str
    run_id: str | None
    detail: str | None


@dataclass(frozen=True, slots=True)
class DueSchedule:
    id: str
    name: str
    kind: str
    params: dict[str, Any]
    late_by: timedelta


class ScheduleService:
    def __init__(
        self, sessions: sessionmaker[Session], clock: Callable[[], datetime] = now
    ) -> None:
        self._sessions = sessions
        self._now = clock

    # ------------------------------------------------------------------ reads

    def all(self) -> list[ScheduleView]:
        with self._sessions() as session:
            rows = session.scalars(select(Schedule).order_by(Schedule.created_at))
            return [_view(r) for r in rows]

    def get(self, schedule_id: str) -> ScheduleView:
        with self._sessions() as session:
            return _view(_load(session, schedule_id))

    def resolve(self, ref: str) -> str:
        return refs.resolve(self._sessions, Schedule, ref, "schedule")

    def events(self, schedule_id: str, limit: int = 20) -> list[ScheduleEventView]:
        limit = max(1, min(limit, 200))
        with self._sessions() as session:
            _load(session, schedule_id)
            rows = session.scalars(
                select(ScheduleEvent)
                .where(ScheduleEvent.schedule_id == _uuid(schedule_id))
                .order_by(ScheduleEvent.at.desc())
                .limit(limit)
            )
            return [
                ScheduleEventView(e.at, e.kind, str(e.run_id) if e.run_id else None, e.detail)
                for e in rows
            ]

    def preview(self, cron: str, timezone: str = DEFAULT_TZ, count: int = 5) -> list[datetime]:
        cron, tz = resolve_cron(cron), _zone(timezone)
        return _fires(cron, tz, self._now(), max(1, min(count, 20)))

    # ----------------------------------------------------------------- writes

    def create(
        self,
        actor: Actor,
        name: str,
        kind: str,
        cron: str,
        *,
        timezone: str = DEFAULT_TZ,
        enabled: bool = True,
        params: dict[str, Any] | None = None,
    ) -> ScheduleView:
        _require_owner(actor)
        name = _check_name(name)
        if kind not in KINDS:
            raise ValidationFailedError(f"kind must be one of: {', '.join(KINDS)}")
        cron, tz = resolve_cron(cron), _zone(timezone)
        params = _check_params(kind, params or {})
        with transaction(self._sessions) as session:
            count = len(list(session.scalars(select(Schedule.id))))
            if count >= MAX_SCHEDULES:
                raise ValidationFailedError(f"at most {MAX_SCHEDULES} schedules")
            row = Schedule(
                name=name,
                kind=kind,
                cron=cron,
                timezone=tz.key,
                params=params,
                enabled=enabled,
                next_run_at=_fires(cron, tz, self._now(), 1)[0] if enabled else None,
            )
            session.add(row)
            session.flush()
            audit.record(session, actor, "schedule.created", "schedule", str(row.id), cron=cron)
            return _view(row)

    def update(
        self,
        actor: Actor,
        schedule_id: str,
        *,
        name: str | None = None,
        cron: str | None = None,
        timezone: str | None = None,
        params: dict[str, Any] | None = None,
    ) -> ScheduleView:
        _require_owner(actor)
        with transaction(self._sessions) as session:
            row = _load(session, schedule_id, lock=True)
            if name is not None:
                row.name = _check_name(name)
            if cron is not None:
                row.cron = resolve_cron(cron)
            if timezone is not None:
                row.timezone = _zone(timezone).key
            if params is not None:
                row.params = _check_params(row.kind, params)
            if row.enabled:
                row.next_run_at = _fires(row.cron, _zone(row.timezone), self._now(), 1)[0]
            row.updated_at = self._now()
            audit.record(session, actor, "schedule.updated", "schedule", schedule_id)
            return _view(row)

    def set_enabled(self, actor: Actor, schedule_id: str, enabled: bool) -> ScheduleView:
        _require_owner(actor)
        with transaction(self._sessions) as session:
            row = _load(session, schedule_id, lock=True)
            if row.enabled != enabled:
                row.enabled = enabled
                row.next_run_at = (
                    _fires(row.cron, _zone(row.timezone), self._now(), 1)[0] if enabled else None
                )
                row.updated_at = self._now()
                kind = "resumed" if enabled else "paused"
                session.add(ScheduleEvent(schedule_id=row.id, kind=kind, at=self._now()))
                audit.record(session, actor, f"schedule.{kind}", "schedule", schedule_id)
            return _view(row)

    def delete(self, actor: Actor, schedule_id: str) -> None:
        _require_owner(actor)
        with transaction(self._sessions) as session:
            row = _load(session, schedule_id, lock=True)
            session.delete(row)
            audit.record(session, actor, "schedule.deleted", "schedule", schedule_id)

    # -------------------------------------------------------------- scheduler

    def claim_due(self) -> list[DueSchedule]:
        """Due schedules, each moved to its next slot in the same transaction."""
        current = self._now()
        with transaction(self._sessions) as session:
            # Enabled schedules without a slot (e.g. the migration's defaults) get one now.
            for row in session.scalars(
                select(Schedule)
                .where(Schedule.enabled.is_(True), Schedule.next_run_at.is_(None))
                .with_for_update(skip_locked=True)
            ):
                row.next_run_at = _fires(row.cron, _zone(row.timezone), current, 1)[0]
            due = list(
                session.scalars(
                    select(Schedule)
                    .where(Schedule.enabled.is_(True), Schedule.next_run_at <= current)
                    .order_by(Schedule.next_run_at)
                    .with_for_update(skip_locked=True)
                )
            )
            out = []
            for row in due:
                late = current - (row.next_run_at or current)
                out.append(DueSchedule(str(row.id), row.name, row.kind, dict(row.params), late))
                row.next_run_at = _fires(row.cron, _zone(row.timezone), current, 1)[0]
            return out

    def record(
        self,
        schedule_id: str,
        kind: str,
        *,
        run_id: str | None = None,
        detail: str | None = None,
    ) -> None:
        if kind not in EVENT_KINDS:
            raise ValidationFailedError("unknown schedule event")
        with transaction(self._sessions) as session:
            row = session.get(Schedule, _uuid(schedule_id))
            if row is None:  # deleted while its run was starting
                return
            rid = _uuid(run_id) if run_id else None
            session.add(
                ScheduleEvent(
                    schedule_id=row.id,
                    kind=kind,
                    run_id=rid,
                    detail=(detail or None) and detail[:300],
                    at=self._now(),
                )
            )
            if kind == "fired" and rid is not None:
                row.last_run_id = rid
            audit.record(
                session,
                Actor(ActorKind.SCHEDULER, "scheduler"),
                f"schedule.{kind}",
                "schedule",
                schedule_id,
                run_id=run_id,
            )


# ---------------------------------------------------------------------- helpers


def resolve_cron(value: str) -> str:
    """A preset name or a 5-field cron expression, checked and normalised."""
    value = " ".join((value or "").split())
    cron = PRESETS.get(value.lower(), value)
    if len(cron) > 100 or len(cron.split(" ")) != 5 or not croniter.is_valid(cron):
        raise ValidationFailedError(
            "schedule must be a preset or a 5-field cron expression, e.g. '0 9 * * *'"
        )
    # The shortest gap between two fires over the next few days must respect the floor.
    fires = _fires(cron, ZoneInfo("UTC"), datetime(2026, 1, 5, tzinfo=UTC), 200)
    gaps = [b - a for a, b in itertools.pairwise(fires)]
    if gaps and min(gaps) < MIN_INTERVAL:
        raise ValidationFailedError("schedules may run at most every 30 minutes")
    return cron


def _fires(cron: str, tz: ZoneInfo, after: datetime, count: int) -> list[datetime]:
    it = croniter(cron, after.astimezone(tz))
    return [it.get_next(datetime).astimezone(UTC) for _ in range(count)]


def _zone(name: str) -> ZoneInfo:
    name = (name or "").strip()
    if not name or len(name) > 64 or ".." in name or name.startswith("/"):
        raise ValidationFailedError("timezone must be an IANA name such as Asia/Kolkata")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValidationFailedError("timezone must be an IANA name such as Asia/Kolkata") from exc


def _check_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not _NAME.match(name):
        raise ValidationFailedError(
            "name must be 1-80 letters, digits, spaces or simple punctuation"
        )
    return name


def _check_params(kind: str, params: dict[str, Any]) -> dict[str, Any]:
    allowed = {
        "pipeline": {"sources"},
        "company_discovery": {"max_probes"},
        "gmail_sync": {"max_messages"},
        "backup": {"verify"},
    }[kind]
    extra = set(params) - allowed
    if extra:
        raise ValidationFailedError(f"unknown schedule option(s): {', '.join(sorted(extra))}")
    out: dict[str, Any] = {}
    if "sources" in params and params["sources"] is not None:
        sources = params["sources"]
        if not isinstance(sources, list) or not all(
            isinstance(s, str) and re.fullmatch(r"[a-z0-9_]{1,40}", s) for s in sources
        ):
            raise ValidationFailedError("sources must be a list of source keys")
        out["sources"] = sources[:50]
    if "max_probes" in params and params["max_probes"] is not None:
        value = params["max_probes"]
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 2000:
            raise ValidationFailedError("max_probes must be between 0 and 2000")
        out["max_probes"] = value
    if "max_messages" in params and params["max_messages"] is not None:
        value = params["max_messages"]
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 500:
            raise ValidationFailedError("max_messages must be between 1 and 500")
        out["max_messages"] = value
    if "verify" in params and params["verify"] is not None:
        if not isinstance(params["verify"], bool):
            raise ValidationFailedError("verify must be true or false")
        out["verify"] = params["verify"]
    return out


def _require_owner(actor: Actor) -> None:
    if actor.kind not in OWNER_ACTORS:
        raise ValidationFailedError("only the owner can change schedules")


def _load(session: Session, schedule_id: str, *, lock: bool = False) -> Schedule:
    row = session.get(Schedule, _uuid(schedule_id), with_for_update=lock or None)
    if row is None:
        raise NotFoundError("schedule not found")
    return row


def _view(row: Schedule) -> ScheduleView:
    return ScheduleView(
        id=str(row.id),
        name=row.name,
        kind=row.kind,
        cron=row.cron,
        timezone=row.timezone,
        enabled=row.enabled,
        next_run_at=row.next_run_at,
        last_run_id=str(row.last_run_id) if row.last_run_id else None,
        params=dict(row.params),
    )


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise NotFoundError("schedule not found") from exc
