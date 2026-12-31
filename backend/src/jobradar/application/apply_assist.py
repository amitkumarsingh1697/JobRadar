"""Apply assist (Phase 8): open a job's application form on this computer and fill it.

The owner starts every assist by hand, from the web app, Telegram or the CLI, and
submits the form themselves. See ``jobradar.domain.apply_assist`` for the rules. This
service checks them, records each assist, runs the browser on its own thread, and tells
the owner (Telegram) when the form is ready or when it needs them.
"""

from __future__ import annotations

import dataclasses
import re
import shutil
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import structlog
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.application.preferences import PreferenceService
from jobradar.application.profile_details import chosen_name
from jobradar.domain.answers import Answer
from jobradar.domain.apply_assist import (
    ACTIVE_STATUSES,
    AssistRefused,
    AssistStatus,
    Contact,
    FieldFill,
    FillPlan,
    fill_plan,
    target_for,
)
from jobradar.infrastructure.db.models import (
    ApplyAssistRun,
    AppUser,
    Artifact,
    CandidateProfile,
    Company,
    Job,
    Material,
    ProfileRevision,
)
from jobradar.infrastructure.db.scope import scoped_user_id
from jobradar.infrastructure.db.session import transaction
from jobradar.observability.logging import redact

log = structlog.get_logger(__name__)
OWNER_ACTORS = (ActorKind.CLI, ActorKind.WEB, ActorKind.TELEGRAM)
RESUME_KINDS = ("resume_in", "resume_us")


class OutcomeLike(Protocol):
    status: str
    filled: list[str]
    left_for_you: list[str]
    note: str | None
    final_url: str | None
    screenshot: Path | None


class BrowserPort(Protocol):
    def run(
        self,
        plan: FillPlan,
        screenshot: Path,
        *,
        on_ready: Callable[[Any], None],
        stop: threading.Event,
        hold_s: float,
    ) -> OutcomeLike: ...


@dataclass(frozen=True, slots=True)
class AssistView:
    id: str
    job_id: str
    job_title: str
    company: str
    ats: str
    form_url: str
    status: str
    filled: list[str]
    left_for_you: list[str]
    note: str | None
    final_url: str | None
    has_screenshot: bool
    resume_material_id: str | None
    cover_letter_material_id: str | None
    created_at: datetime | None
    ready_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True, slots=True)
class Readiness:
    """What the owner sees before starting: can this job be assisted, and with what."""

    enabled: bool
    allowed: bool
    reason: str | None
    ats: str | None
    form_url: str | None
    resumes: list[str]  # reviewed, valid resume material ids for this job
    cover_letters: list[str]
    active: AssistView | None


def now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class Approved:
    """Exactly what the owner approved on the review page (JR-P3-01)."""

    resume_id: str
    cover_letter_id: str | None
    answers: tuple[FieldFill, ...] = ()
    if_asked: tuple[Answer, ...] = ()
    left_blank: tuple[str, ...] = ()
    job_countries: tuple[str, ...] = ()


class ApplyAssistService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        data_dir: Path,
        preferences: PreferenceService,
        browser: Callable[[], BrowserPort],
        notify: Callable[[str, str], object] | None = None,
        notify_file: Callable[[str, str, str, str, str], object] | None = None,
    ) -> None:
        self._sessions = sessions
        self._data_dir = data_dir
        self._preferences = preferences
        self._browser = browser
        self._notify = notify
        self._notify_file = notify_file
        self._ask: Callable[[AssistView], object] | None = None
        self._approved: Callable[[str], Approved] | None = None
        self._lock = threading.Lock()
        self._stops: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}

    def ask_when_closed(self, ask: Callable[[AssistView], object]) -> None:
        """Called when a form window closes, to ask whether the owner submitted it."""
        self._ask = ask

    def require_approval(self, approved: Callable[[str], Approved]) -> None:
        """Open a form only with what the owner approved; ``approved`` raises otherwise."""
        self._approved = approved

    # ------------------------------------------------------------ queries

    def readiness(self, job_id: str) -> Readiness:
        enabled = self._preferences.current().prefs.apply_assist.enabled
        with self._sessions() as session:
            job = _job(session, job_id)
            allowed, reason, ats, form_url = True, None, None, None
            try:
                target = target_for(job.apply_url or job.canonical_url)
                ats, form_url = target.ats.value, target.form_url
            except AssistRefused as exc:
                allowed, reason = False, str(exc)
            mats = session.scalars(
                select(Material)
                .where(
                    Material.job_id == job.id,
                    Material.status == "valid",
                    Material.reviewed_at.is_not(None),
                )
                .order_by(Material.created_at.desc())
            ).all()
            active = session.scalar(
                select(ApplyAssistRun)
                .where(ApplyAssistRun.job_id == job.id)
                .order_by(ApplyAssistRun.created_at.desc())
                .limit(1)
            )
            return Readiness(
                enabled=enabled,
                allowed=allowed,
                reason=reason,
                ats=ats,
                form_url=form_url,
                resumes=[
                    str(m.id)
                    for m in sorted(
                        (m for m in mats if m.kind in RESUME_KINDS),
                        key=lambda m: RESUME_KINDS.index(m.kind),
                    )
                ],
                cover_letters=[str(m.id) for m in mats if m.kind == "cover_letter"],
                active=_view(session, active) if active is not None else None,
            )

    def get(self, assist_id: str) -> AssistView:
        with self._sessions() as session:
            row = session.get(ApplyAssistRun, _uuid(assist_id))
            if row is None:
                raise NotFoundError("apply assist not found")
            return _view(session, row)

    def recent(self, limit: int = 20) -> list[AssistView]:
        with self._sessions() as session:
            rows = session.scalars(
                select(ApplyAssistRun)
                .order_by(ApplyAssistRun.created_at.desc())
                .limit(max(1, min(limit, 100)))
            ).all()
            return [_view(session, r) for r in rows]

    def screenshot_path(self, assist_id: str) -> Path:
        with self._sessions() as session:
            row = session.get(ApplyAssistRun, _uuid(assist_id))
            if row is None or not row.screenshot_path:
                raise NotFoundError("no screenshot for this apply assist")
            root = (self._data_dir / "apply-assist").resolve()
            path = (self._data_dir / row.screenshot_path).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                raise NotFoundError("no screenshot for this apply assist")
            return path

    # ------------------------------------------------------------ commands

    def start(
        self,
        actor: Actor,
        job_id: str,
        resume_id: str | None = None,
        cover_letter_id: str | None = None,
        *,
        background: bool = True,
    ) -> AssistView:
        if actor.kind not in OWNER_ACTORS:
            raise ValidationFailedError("only the owner can start apply assist")
        prefs = self._preferences.current().prefs.apply_assist
        if not prefs.enabled:
            raise ValidationFailedError(
                "apply assist is off. Turn it on in Settings → Apply assist first."
            )
        go = self._approved(job_id) if self._approved is not None else None
        if go is not None:
            if (resume_id or go.resume_id) != go.resume_id or (
                cover_letter_id and cover_letter_id != go.cover_letter_id
            ):
                raise ValidationFailedError("that isn't the document you approved")
            resume_id, cover_letter_id = go.resume_id, go.cover_letter_id
        with self._lock, transaction(self._sessions) as session:
            if self._threads:
                raise ConflictError(
                    "another apply assist window is still open. Close it or stop it first."
                )
            busy = session.scalar(
                select(ApplyAssistRun.id)
                .where(ApplyAssistRun.status.in_([s.value for s in ACTIVE_STATUSES]))
                .limit(1)
            )
            if busy is not None:
                raise ConflictError(
                    "another apply assist is still open. Close its window or stop it first."
                )
            job = _job(session, job_id)
            try:
                target = target_for(job.apply_url or job.canonical_url)
            except AssistRefused as exc:
                raise ValidationFailedError(str(exc)) from exc
            resume = _reviewed(session, job, resume_id, RESUME_KINDS, "resume")
            if resume is None:
                raise ValidationFailedError(
                    "mark a resume for this job as reviewed first (Application & resume tab)"
                )
            letter = (
                _reviewed(session, job, cover_letter_id, ("cover_letter",), "cover letter")
                if cover_letter_id
                else None
            )
            contact = contact_of(session)
            resume_path = self._file(session, resume)
            letter_path = self._file(session, letter) if letter is not None else None
            row = ApplyAssistRun(
                job_id=job.id,
                resume_material_id=resume.id,
                cover_letter_material_id=letter.id if letter is not None else None,
                ats=target.ats.value,
                form_url=target.form_url,
                status=AssistStatus.QUEUED.value,
                actor_kind=actor.kind.value,
                filled=[],
                left_for_you=[],
            )
            session.add(row)
            session.flush()
            audit.record(
                session,
                actor,
                "apply_assist.started",
                "job",
                str(job.id),
                assist=str(row.id),
                ats=target.ats.value,
                resume=str(resume.id),
                cover_letter=str(letter.id) if letter is not None else None,
            )
            assist_id = str(row.id)
            # Upload copies named for a recruiter, not the internal file names.
            stem = file_stem(contact.name)
            folder = self._data_dir / "apply-assist" / assist_id
            resume_copy = _copy(resume_path, folder / f"{stem}-Resume{resume_path.suffix}")
            letter_copy = (
                _copy(letter_path, folder / f"{stem}-Cover-Letter{letter_path.suffix}")
                if letter_path is not None
                else None
            )
            plan = fill_plan(
                target, contact, str(resume_copy), str(letter_copy) if letter_copy else None
            )
            if go is not None:
                plan = dataclasses.replace(
                    plan, fields=plan.fields + go.answers, if_asked=go.if_asked,
                    skipped=plan.skipped + go.left_blank, job_countries=go.job_countries,
                )  # fmt: skip
            view = _view(session, row)
        stop = threading.Event()
        self._stops[assist_id] = stop
        hold_s = prefs.hold_minutes * 60.0
        if background:
            thread = threading.Thread(
                target=self._run,
                args=(assist_id, plan, stop, hold_s),
                name=f"jr-apply-{assist_id[:8]}",
                daemon=True,
            )
            self._threads[assist_id] = thread
            thread.start()
        else:
            self._run(assist_id, plan, stop, hold_s)
            view = self.get(assist_id)
        return view

    def stop(self, actor: Actor, assist_id: str) -> AssistView:
        if actor.kind not in OWNER_ACTORS:
            raise ValidationFailedError("only the owner can stop apply assist")
        event = self._stops.get(assist_id)
        if event is not None:
            event.set()
        with transaction(self._sessions) as session:
            row = session.get(ApplyAssistRun, _uuid(assist_id))
            if row is None:
                raise NotFoundError("apply assist not found")
            if row.status in {s.value for s in ACTIVE_STATUSES} and event is None:
                # Nothing is running here (e.g. after a restart): just close the record.
                row.status = AssistStatus.CLOSED.value
                row.finished_at = now()
                row.note = "Stopped."
            audit.record(
                session, actor, "apply_assist.stopped", "job", str(row.job_id), assist=assist_id
            )
            session.flush()
        thread = self._threads.get(assist_id)
        if thread is not None:
            thread.join(timeout=10)
        return self.get(assist_id)

    def recover(self) -> int:
        """At server start: a window can't survive a restart, so close open records."""
        with transaction(self._sessions) as session:
            result = session.execute(
                update(ApplyAssistRun)
                .where(ApplyAssistRun.status.in_([s.value for s in ACTIVE_STATUSES]))
                .values(
                    status=AssistStatus.CLOSED.value,
                    finished_at=now(),
                    note="Closed because the app restarted.",
                )
            )
            return int(getattr(result, "rowcount", 0) or 0)

    # ------------------------------------------------------------ internals

    def _file(self, session: Session, material: Material) -> Path:
        return material_file(session, self._data_dir, material)

    def _set(self, assist_id: str, **values: Any) -> AssistView:
        with transaction(self._sessions) as session:
            row = session.get(ApplyAssistRun, uuid.UUID(assist_id))
            if row is None:
                raise NotFoundError("apply assist not found")
            for key, value in values.items():
                setattr(row, key, value)
            session.flush()
            return _view(session, row)

    def _run(self, assist_id: str, plan: FillPlan, stop: threading.Event, hold_s: float) -> None:
        rel = Path("apply-assist") / f"{assist_id}.png"
        self._set(assist_id, status=AssistStatus.RUNNING.value)

        def ready(outcome: OutcomeLike) -> None:
            view = self._set(
                assist_id,
                status=outcome.status,
                filled=list(outcome.filled),
                left_for_you=list(outcome.left_for_you),
                note=outcome.note,
                final_url=outcome.final_url,
                screenshot_path=rel.as_posix() if outcome.screenshot else None,
                ready_at=now(),
            )
            self._tell(view)

        try:
            final = self._browser().run(
                plan, self._data_dir / rel, on_ready=ready, stop=stop, hold_s=hold_s
            )
            current = self.get(assist_id)
            values: dict[str, Any] = {"final_url": final.final_url, "finished_at": now()}
            if current.status in (AssistStatus.RUNNING.value, AssistStatus.QUEUED.value):
                # The browser failed before the form was ready.
                values.update(
                    status=final.status,
                    note=final.note,
                    filled=list(final.filled),
                    left_for_you=list(final.left_for_you),
                )
                if final.screenshot:
                    values["screenshot_path"] = rel.as_posix()
            elif current.status == AssistStatus.READY.value:
                values.update(status=AssistStatus.CLOSED.value, note=final.note)
            view = self._set(assist_id, **values)
            if view.status == AssistStatus.FAILED.value:
                self._tell(view)
            elif self._ask is not None:
                self._ask(view)  # never assume: opening or filling is not applying
        except Exception as exc:  # the owner must hear about any failure
            log.warning("apply_assist.failed", assist=assist_id, error=redact(str(exc)))
            view = self._set(
                assist_id,
                status=AssistStatus.FAILED.value,
                note=str(exc)[:500],
                finished_at=now(),
            )
            self._tell(view)
        finally:
            self._stops.pop(assist_id, None)
            self._threads.pop(assist_id, None)

    def _tell(self, view: AssistView) -> None:
        if self._notify is None:
            return
        head = f"{view.job_title} at {view.company}"
        if view.status == AssistStatus.READY.value:
            text = (
                f"📝 Application form ready on your Mac: {head}.\n"
                f"Filled: {', '.join(view.filled) or 'nothing'}.\n"
                + (f"Left for you: {', '.join(view.left_for_you)}.\n" if view.left_for_you else "")
                + "Nothing was submitted. Check the form and submit it yourself."
            )
        elif view.status == AssistStatus.NEEDS_YOU.value:
            text = f"✋ Apply assist needs you: {head}. {view.note or ''}".strip()
        else:
            text = f"⚠️ Apply assist failed: {head}. {view.note or ''}".strip()
        try:
            self._notify(f"apply_assist:{view.id}:{view.status}", text)
            if self._notify_file is not None and view.has_screenshot:
                self._notify_file(
                    f"apply_assist:{view.id}:{view.status}:shot",
                    f"apply-assist/{view.id}.png",
                    "application-form.png",
                    "image/png",
                    f"The form as filled: {head}",
                )
        except Exception as exc:  # notification problems never break the assist
            log.warning("apply_assist.notify_failed", error=redact(str(exc)))


def file_stem(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-")
    return cleaned[:60] or "Applicant"


def _copy(source: Path, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    return dest


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise NotFoundError("not found") from exc


def _job(session: Session, job_id: str) -> Job:
    job = session.get(Job, _uuid(job_id))
    if job is None:
        raise NotFoundError("job not found")
    return job


def _reviewed(
    session: Session,
    job: Job,
    material_id: str | None,
    kinds: tuple[str, ...],
    label: str,
) -> Material | None:
    query = select(Material).where(
        Material.job_id == job.id,
        Material.kind.in_(kinds),
        Material.status == "valid",
        Material.reviewed_at.is_not(None),
    )
    if material_id:
        row = session.scalar(query.where(Material.id == _uuid(material_id)))
        if row is None:
            raise ValidationFailedError(
                f"that {label} is not a reviewed, valid document for this job"
            )
        return row
    return session.scalar(query.order_by(Material.reviewed_at.desc()).limit(1))


def _view(session: Session, row: ApplyAssistRun) -> AssistView:
    job = session.get(Job, row.job_id)
    company = session.get(Company, job.company_id) if job else None
    return AssistView(
        id=str(row.id),
        job_id=str(row.job_id),
        job_title=job.title if job else "",
        company=company.name if company else "",
        ats=row.ats,
        form_url=row.form_url,
        status=row.status,
        filled=list(row.filled or []),
        left_for_you=list(row.left_for_you or []),
        note=row.note,
        final_url=row.final_url,
        has_screenshot=bool(row.screenshot_path),
        resume_material_id=str(row.resume_material_id) if row.resume_material_id else None,
        cover_letter_material_id=(
            str(row.cover_letter_material_id) if row.cover_letter_material_id else None
        ),
        created_at=row.created_at,
        ready_at=row.ready_at,
        finished_at=row.finished_at,
    )


def material_file(session: Session, data_dir: Path, material: Material) -> Path:
    """A reviewed document's file, only from inside the documents folder."""
    artifact = session.get(Artifact, material.artifact_id) if material.artifact_id else None
    if artifact is None:
        raise ValidationFailedError("the reviewed document has no file; generate it again")
    root = (data_dir / "materials").resolve()
    path = (data_dir / artifact.rel_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValidationFailedError("the reviewed document's file is missing; generate it again")
    return path


def contact_of(session: Session) -> Contact:
    """The contact details a form gets, from the approved profile and the Profile page."""
    profile = session.scalar(
        select(ProfileRevision)
        .where(ProfileRevision.status == "approved")
        .order_by(ProfileRevision.revision.desc())
        .limit(1)
    )
    if profile is None:
        raise ValidationFailedError("approve your profile first (Resume Studio)")
    try:
        return Contact.from_profile(
            _with_details(session, dict((profile.data or {}).get("contact") or {}))
        )
    except AssistRefused as exc:
        raise ValidationFailedError(str(exc)) from exc


def _with_details(session: Session, contact: dict[str, Any]) -> dict[str, Any]:
    """The profile file's contact block, with the name, phone and city edited on the
    Profile page taking precedence (JR-P1-05). CTC and notice period are never read here:
    a form gets them only from an answer the owner saved (application/apply_prep.py)."""
    uid = scoped_user_id(session)
    if uid is None:
        return contact
    user = session.execute(
        select(AppUser.display_name, AppUser.email).where(AppUser.id == uid)
    ).first()
    name = chosen_name(user.display_name, user.email) if user is not None else None
    row = session.execute(
        select(CandidateProfile.phone, CandidateProfile.city).where(CandidateProfile.user_id == uid)
    ).first()
    out = dict(contact)
    if name:
        out["name"] = name
    if row is not None and row.phone:
        out["phone"] = row.phone
    if row is not None and row.city:
        out["location"] = row.city
    return out
