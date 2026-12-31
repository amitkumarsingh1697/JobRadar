"""Application tracker (spec §9): status per job with an append-only history.

Status changes are idempotent: an interface passes an idempotency key (for example a
Telegram callback token or an HTTP Idempotency-Key header), and the same key never
applies twice. Setting the status a job already has is a no-op and adds no event.
JobRadar never applies on the owner's behalf: ``applied`` is something the owner records.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.domain.tracker import AppStatus
from jobradar.infrastructure.db.models import (
    Application,
    ApplicationEvent,
    Company,
    EmailMessage,
    Job,
    JobMatch,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

MAX_NOTE = 2000
APPLIED_VIA = ("form", "email", "company_site", "job_board", "referral", "other")
BEFORE_APPLYING = ("new", "shortlisted", "skipped")


@dataclass(frozen=True, slots=True)
class StatusEventView:
    at: datetime
    from_status: str | None
    to_status: str
    actor: str
    note: str | None


@dataclass(frozen=True, slots=True)
class ApplicationView:
    job_id: str
    title: str
    company: str
    status: str
    status_changed_at: datetime
    applied_at: datetime | None
    follow_up_at: datetime | None
    apply_url: str | None
    history: list[StatusEventView]
    applied_via: str | None = None
    applied_reference: str | None = None
    acknowledgement: dict[str, Any] | None = None  # the email that confirmed it


@dataclass(frozen=True, slots=True)
class StatusChange:
    application: ApplicationView
    changed: bool
    duplicate_request: bool


class TrackerService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def set_status(
        self,
        actor: Actor,
        job_id: str,
        status: str,
        *,
        note: str | None = None,
        follow_up_at: datetime | None = None,
        idempotency_key: str | None = None,
    ) -> StatusChange:
        try:
            new = AppStatus(status.strip().lower())
        except ValueError as exc:
            allowed = ", ".join(s.value for s in AppStatus)
            raise ValidationFailedError(f"unknown status; use one of: {allowed}") from exc
        if note is not None and len(note) > MAX_NOTE:
            raise ValidationFailedError(f"note is longer than {MAX_NOTE} characters")
        if follow_up_at is not None and follow_up_at.tzinfo is None:
            raise ValidationFailedError("follow-up time must include a timezone")
        key = (idempotency_key or f"auto:{uuid.uuid4()}").strip()
        if not key or len(key) > 200:
            raise ValidationFailedError("idempotency key must be 1–200 characters")
        jid = _uuid(job_id)
        now = datetime.now(UTC)
        with transaction(self._sessions) as session:
            job = session.get(Job, jid)
            if job is None:
                raise NotFoundError("job not found")
            if session.scalar(
                select(ApplicationEvent.id).where(
                    ApplicationEvent.idempotency_key == key,
                    mine(session, ApplicationEvent.user_id),
                )
            ):
                return StatusChange(_view(session, jid), changed=False, duplicate_request=True)
            app = _application(session, jid, for_update=True)
            previous = app.status if app else None
            if app is not None and app.status == new.value and follow_up_at is None and not note:
                return StatusChange(_view(session, jid), changed=False, duplicate_request=False)
            if app is None:
                app = Application(job_id=jid, status=new.value, status_changed_at=now)
                session.add(app)
            elif app.status != new.value:
                app.status = new.value
                app.status_changed_at = now
            if new == AppStatus.APPLIED and app.applied_at is None:
                app.applied_at = now
            if follow_up_at is not None:
                app.follow_up_at = follow_up_at
            if AppStatus.SKIPPED.value in (previous, new.value):
                _mirror_skip(session, jid, skipped=new == AppStatus.SKIPPED, now=now)
            session.add(
                ApplicationEvent(
                    job_id=jid,
                    from_status=previous,
                    to_status=new.value,
                    at=now,
                    actor_kind=actor.kind.value,
                    actor_ref=actor.ref,
                    idempotency_key=key,
                    note=(note or None),
                )
            )
            session.flush()
            audit.record(
                session,
                actor,
                "application.status_changed",
                "job",
                str(jid),
                from_status=previous,
                to_status=new.value,
            )
            return StatusChange(_view(session, jid), changed=True, duplicate_request=False)

    def record_submission(
        self,
        actor: Actor,
        job_id: str,
        *,
        applied_at: datetime | None = None,
        via: str | None = None,
        reference: str | None = None,
        idempotency_key: str | None = None,
    ) -> ApplicationView:
        """The user says they sent this application: when, how, and the confirmation number.
        Called again it corrects those facts; a later stage (interview …) is kept."""
        now = datetime.now(UTC)
        if applied_at is not None:
            if applied_at.tzinfo is None:
                raise ValidationFailedError("the date must include a timezone")
            if not now - timedelta(days=730) <= applied_at <= now + timedelta(days=1):
                raise ValidationFailedError("The date must be within the last two years.")
        if via is not None and via not in APPLIED_VIA:
            raise ValidationFailedError(f"via is one of: {', '.join(APPLIED_VIA)}")
        ref = " ".join((reference or "").split()) or None
        if ref is not None and len(ref) > 200:
            raise ValidationFailedError("The reference is at most 200 characters.")
        current = self.get(job_id)
        if current.applied_at is None or current.status in BEFORE_APPLYING:
            self.set_status(actor, job_id, "applied", idempotency_key=idempotency_key)
        jid = _uuid(job_id)
        with transaction(self._sessions) as session:
            app = _application(session, jid, for_update=True)
            if app is None:
                raise NotFoundError("application not found")
            if applied_at is not None:
                app.applied_at = min(applied_at, now)
            if via is not None:
                app.applied_via = via
            if reference is not None:
                app.applied_reference = ref
            session.flush()
            audit.record(session, actor, "application.submission_recorded", "job", str(jid),
                         via=app.applied_via)  # fmt: skip
            return _view(session, jid)

    def get(self, job_id: str) -> ApplicationView:
        with self._sessions() as session:
            return _view(session, _uuid(job_id))

    def list(self, status: str | None = None, limit: int = 100) -> list[ApplicationView]:
        limit = max(1, min(limit, 500))
        if status is not None:
            try:
                AppStatus(status)
            except ValueError as exc:
                raise ValidationFailedError("unknown status") from exc
        with self._sessions() as session:
            q = (
                select(Application.job_id)
                .where(mine(session, Application.user_id))
                .order_by(Application.status_changed_at.desc())
                .limit(limit)
            )
            if status is not None:
                q = q.where(Application.status == status)
            return [_view(session, jid) for jid in session.scalars(q)]


def _mirror_skip(session: Session, jid: uuid.UUID, *, skipped: bool, now: datetime) -> None:
    """Dual-write (0016b, CANONICAL §9): v1 ``skipped`` is ``job_match`` "dismissed"."""
    uid = scoped_user_id(session)
    if uid is None:
        return
    state = {
        "user_state": "dismissed" if skipped else "seen",
        "dismissed_at": now if skipped else None,
    }
    session.execute(
        pg_insert(JobMatch)
        .values(user_id=uid, job_id=jid, **state)
        .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=state)
    )


def _application(
    session: Session, jid: uuid.UUID, *, for_update: bool = False
) -> Application | None:
    """The scope's user's application for ``jid`` (one per user and job, 0016a)."""
    q = select(Application).where(Application.job_id == jid, mine(session, Application.user_id))
    return session.scalar(q.with_for_update() if for_update else q)


def _view(session: Session, jid: uuid.UUID) -> ApplicationView:
    row = session.execute(
        select(Job, Company.name).join(Company, Company.id == Job.company_id).where(Job.id == jid)
    ).first()
    if row is None:
        raise NotFoundError("job not found")
    job, company = row
    app = _application(session, jid)
    events = session.scalars(
        select(ApplicationEvent)
        .where(ApplicationEvent.job_id == jid, mine(session, ApplicationEvent.user_id))
        .order_by(ApplicationEvent.at)
    )
    history = [
        StatusEventView(e.at, e.from_status, e.to_status, e.actor_kind, e.note) for e in events
    ]
    if app is None:
        return ApplicationView(
            str(jid),
            job.title,
            company,
            AppStatus.NEW.value,
            job.first_seen_at,
            None,
            None,
            job.apply_url,
            history,
        )
    return ApplicationView(
        str(jid),
        job.title,
        company,
        app.status,
        app.status_changed_at,
        app.applied_at,
        app.follow_up_at,
        job.apply_url,
        history,
        app.applied_via,
        app.applied_reference,
        _acknowledgement(session, jid),
    )


def _acknowledgement(session: Session, jid: uuid.UUID) -> dict[str, Any] | None:
    """The first email that says this application arrived, matched by the Gmail sync."""
    row = session.scalar(
        select(EmailMessage)
        .where(EmailMessage.job_id == jid, mine(session, EmailMessage.user_id),
               EmailMessage.kind == "application_received",
               EmailMessage.review_state != "dismissed")
        .order_by(EmailMessage.received_at)
        .limit(1)
    )  # fmt: skip
    if row is None:
        return None
    return {"subject": row.subject, "received_at": row.received_at,
            "sender": row.sender_name or row.sender_domain}  # fmt: skip


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationFailedError("invalid job id") from exc
