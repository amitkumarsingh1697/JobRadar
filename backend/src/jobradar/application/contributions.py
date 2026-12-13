"""What people send in, and how an operator reviews it (M5.4b).

* Employer suggestions (API-EMP-05/06, API-ADM-01/02, PRD-EMP-002): a person names an
  employer or a careers URL; an operator accepts it (links an existing employer or adds
  it through discovery), marks it a duplicate of one we have, or rejects it.
* Job reports (API-JOB-12, API-OPS-11/12, PRD-JOB-009): a person reports that a job is
  closed, in the wrong place, with the wrong pay or employer, a duplicate or spam; an
  operator confirms or rejects it.

Both are global rows with a contributor (DATA_MODEL §15). A person only ever sees their
own; the operator queue never shows who sent a row, only when. The contributor gets an
inbox message when their row is decided.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from jobradar.infrastructure.db.models import (
    Company,
    EmployerSuggestion,
    Job,
    JobReport,
)
from jobradar.infrastructure.db.scope import scoped_user_id, user_scope
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.net.safe_fetch import BlockedURLError, validate_url

SUGGESTION_STATUSES = ("pending", "accepted", "duplicate", "rejected")
REPORT_KINDS = ("closed", "wrong_location", "wrong_salary", "wrong_employer", "duplicate",
                "spam", "other")  # fmt: skip
REPORT_LABELS = {
    "closed": "The job is closed",
    "wrong_location": "Wrong location",
    "wrong_salary": "Wrong salary",
    "wrong_employer": "Wrong employer",
    "duplicate": "Duplicate of another job",
    "spam": "Spam or not a real job",
    "other": "Something else",
}
REPORT_STATUSES = ("open", "confirmed", "rejected")
DAILY_SUGGESTIONS = 20
DAILY_REPORTS = 30


class DailyLimitError(AppError):
    code = "quota_exceeded"


class Seeder(Protocol):
    """Adds an employer from a careers URL (``DiscoveryService.add_seed``)."""

    def add_seed(self, actor: Actor, url: str, *, name: str | None = None) -> Any: ...


class Notifier(Protocol):
    def enqueue(self, kind: str, key: str, payload: dict[str, Any], *,
                channel: str = "telegram") -> bool: ...  # fmt: skip


@dataclass(frozen=True, slots=True)
class SuggestionRow:
    id: str
    employer_name: str
    url: str | None
    note: str | None
    status: str
    employer_id: str | None
    employer_name_linked: str | None
    review_note: str | None
    created_at: datetime
    reviewed_at: datetime | None


@dataclass(frozen=True, slots=True)
class ReportRow:
    id: str
    job_id: str
    job_title: str | None
    company: str | None
    kind: str
    kind_label: str
    note: str | None
    status: str
    resolution_note: str | None
    created_at: datetime
    resolved_at: datetime | None
    open_reports_for_job: int = 1


class ContributionService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        seeder: Seeder,
        notifications: Notifier,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._sessions = sessions
        self._seeder = seeder
        self._notifications = notifications
        self._now = clock or (lambda: datetime.now(UTC))

    # ------------------------------------------------------------ suggestions

    def suggest(self, name: str, url: str | None, note: str | None) -> SuggestionRow:
        """API-EMP-05."""
        name = " ".join((name or "").split())
        if not 1 <= len(name) <= 200:
            raise ValidationFailedError("Give the employer's name (up to 200 characters).")
        url = (url or "").strip() or None
        if url is not None:
            if len(url) > 2000:
                raise ValidationFailedError("That link is too long.")
            try:
                validate_url(url)
            except BlockedURLError as exc:
                raise ValidationFailedError(f"That link can't be used: {exc}") from exc
        note = _clip(note, 500)
        now = self._now()
        with transaction(self._sessions) as session:
            uid = _me(session)
            recent = session.scalar(
                select(func.count()).where(
                    EmployerSuggestion.user_id == uid,
                    EmployerSuggestion.created_at > now - timedelta(days=1),
                )
            )
            if (recent or 0) >= DAILY_SUGGESTIONS:
                raise DailyLimitError(f"You can suggest up to {DAILY_SUGGESTIONS} employers a day.")
            row = EmployerSuggestion(
                user_id=uid, employer_name=name, url=url, note=note, created_at=now
            )
            session.add(row)
            session.flush()
            return _suggestion(row, None)

    def my_suggestions(self, limit: int = 50) -> list[SuggestionRow]:
        """API-EMP-06."""
        with self._sessions() as session:
            uid = _me(session)
            rows = session.execute(
                select(EmployerSuggestion, Company.name)
                .outerjoin(Company, Company.id == EmployerSuggestion.employer_id)
                .where(EmployerSuggestion.user_id == uid)
                .order_by(EmployerSuggestion.created_at.desc())
                .limit(limit)
            ).all()
            return [_suggestion(s, n) for s, n in rows]

    def suggestion_queue(self, status: str = "pending", limit: int = 100) -> list[SuggestionRow]:
        """API-ADM-01: oldest first, so nothing waits forever."""
        if status not in SUGGESTION_STATUSES:
            raise ValidationFailedError("Unknown status.")
        with self._sessions() as session:
            order = (
                EmployerSuggestion.created_at
                if status == "pending"
                else EmployerSuggestion.reviewed_at.desc()
            )
            rows = session.execute(
                select(EmployerSuggestion, Company.name)
                .outerjoin(Company, Company.id == EmployerSuggestion.employer_id)
                .where(EmployerSuggestion.status == status)
                .order_by(order)
                .limit(limit)
            ).all()
            return [_suggestion(s, n) for s, n in rows]

    def decide_suggestion(
        self,
        actor: Actor,
        suggestion_id: str,
        decision: str,
        *,
        employer_id: str | None = None,
        note: str | None = None,
    ) -> SuggestionRow:
        """API-ADM-02. ``accepted`` links ``employer_id`` or, without one, adds the
        employer from the suggested URL; ``duplicate`` needs the employer we already
        have; ``rejected`` closes it."""
        if decision not in ("accepted", "duplicate", "rejected"):
            raise ValidationFailedError("Decision must be accepted, duplicate or rejected.")
        sid = _uuid(suggestion_id, "suggestion")
        note = _clip(note, 500)
        with self._sessions() as session:
            current = session.get(EmployerSuggestion, sid)
            if current is None:
                raise NotFoundError("No such suggestion.")
            if current.status != "pending":
                raise ConflictError(f"This suggestion is already {current.status}.")
            url, name = current.url, current.employer_name
        target: uuid.UUID | None = None
        if employer_id is not None:
            target = _uuid(employer_id, "employer")
        elif decision == "duplicate":
            raise ValidationFailedError("Pick the employer it duplicates.")
        elif decision == "accepted":
            if url is None:
                raise ValidationFailedError(
                    "This suggestion has no link. Pick an existing employer to link it to."
                )
            target = uuid.UUID(str(self._seeder.add_seed(actor, url, name=name).id))
        now = self._now()
        with transaction(self._sessions) as session:
            row = session.get(EmployerSuggestion, sid, with_for_update=True)
            if row is None:
                raise NotFoundError("No such suggestion.")
            if row.status != "pending":
                raise ConflictError(f"This suggestion is already {row.status}.")
            linked = None
            if target is not None:
                company = session.get(Company, target)
                if company is None:
                    raise NotFoundError("No such employer.")
                linked = company.name
            row.status = decision
            row.employer_id = target
            row.review_note = note
            row.reviewed_by = scoped_user_id(session)
            row.reviewed_at = now
            audit.record(session, actor, f"admin.suggestion_{decision}", "employer_suggestion",
                         str(sid), employer=str(target) if target else None)  # fmt: skip
            session.flush()
            view = _suggestion(row, linked)
            contributor = row.user_id
        if contributor is not None:
            verdict = {
                "accepted": f"We added {linked or name}. Its jobs appear after the next search.",
                "duplicate": f"We already have {linked or name}, so nothing new was added.",
                "rejected": f"We didn't add {name}.",
            }[decision]
            self._tell(contributor, f"suggestion:{sid}",
                       f"Your employer suggestion: {name}\n{verdict}" + _why(note))  # fmt: skip
        return view

    # ---------------------------------------------------------------- reports

    def report_job(self, job_id: str, kind: str, note: str | None) -> ReportRow:
        """API-JOB-12. A second open report of the same kind on a job is a 409."""
        if kind not in REPORT_KINDS:
            raise ValidationFailedError("Pick what is wrong with this job.")
        jid = _uuid(job_id, "job")
        note = _clip(note, 1000)
        if kind == "other" and not note:
            raise ValidationFailedError("Tell us what is wrong.")
        now = self._now()
        with transaction(self._sessions) as session:
            uid = _me(session)
            job = session.get(Job, jid)
            if job is None:
                raise NotFoundError("No such job.")
            recent = session.scalar(
                select(func.count()).where(
                    JobReport.user_id == uid, JobReport.created_at > now - timedelta(days=1)
                )
            )
            if (recent or 0) >= DAILY_REPORTS:
                raise DailyLimitError(f"You can send up to {DAILY_REPORTS} reports a day.")
            rid = session.scalar(
                pg_insert(JobReport)
                .values(
                    id=uuid.uuid4(),
                    user_id=uid,
                    job_id=jid,
                    kind=kind,
                    note=note,
                    status="open",
                    created_at=now,
                )
                .on_conflict_do_nothing(
                    index_elements=["user_id", "job_id", "kind"],
                    index_where=text("status = 'open'"),
                )
                .returning(JobReport.id)
            )
            if rid is None:
                raise ConflictError("You already reported this, and it is still open.")
            row = session.get(JobReport, rid)
            if row is None:  # pragma: no cover - inserted above
                raise NotFoundError("No such report.")
            company = session.get(Company, job.company_id) if job.company_id else None
            return _report(row, job.title, company.name if company else None)

    def my_reports(self, limit: int = 50) -> list[ReportRow]:
        with self._sessions() as session:
            uid = _me(session)
            rows = session.execute(
                select(JobReport, Job.title, Company.name)
                .join(Job, Job.id == JobReport.job_id)
                .outerjoin(Company, Company.id == Job.company_id)
                .where(JobReport.user_id == uid)
                .order_by(JobReport.created_at.desc())
                .limit(limit)
            ).all()
            return [_report(r, t, c) for r, t, c in rows]

    def report_queue(self, status: str = "open", limit: int = 100) -> list[ReportRow]:
        """API-OPS-11: oldest first, each with how many open reports its job has."""
        if status not in REPORT_STATUSES:
            raise ValidationFailedError("Unknown status.")
        with self._sessions() as session:
            open_counts = (
                select(JobReport.job_id, func.count().label("n"))
                .where(JobReport.status == "open")
                .group_by(JobReport.job_id)
                .subquery()
            )
            order = JobReport.created_at if status == "open" else JobReport.resolved_at.desc()
            rows = session.execute(
                select(JobReport, Job.title, Company.name, open_counts.c.n)
                .join(Job, Job.id == JobReport.job_id)
                .outerjoin(Company, Company.id == Job.company_id)
                .outerjoin(open_counts, open_counts.c.job_id == JobReport.job_id)
                .where(JobReport.status == status)
                .order_by(order)
                .limit(limit)
            ).all()
            return [_report(r, t, c, int(n or 0)) for r, t, c, n in rows]

    def resolve_report(
        self, actor: Actor, report_id: str, decision: str, *, note: str | None = None
    ) -> ReportRow:
        """API-OPS-12. The operator fixes the job with the usual tools (source, employer,
        duplicate review); this records the outcome and tells the reporter."""
        if decision not in ("confirmed", "rejected"):
            raise ValidationFailedError("Decision must be confirmed or rejected.")
        rid = _uuid(report_id, "report")
        note = _clip(note, 500)
        with transaction(self._sessions) as session:
            row = session.get(JobReport, rid, with_for_update=True)
            if row is None:
                raise NotFoundError("No such report.")
            if row.status != "open":
                raise ConflictError(f"This report is already {row.status}.")
            row.status = decision
            row.resolution_note = note
            row.resolved_by = scoped_user_id(session)
            row.resolved_at = self._now()
            audit.record(session, actor, f"admin.report_{decision}", "job_report", str(rid),
                         job=str(row.job_id), kind=row.kind)  # fmt: skip
            session.flush()
            job = session.get(Job, row.job_id)
            company = session.get(Company, job.company_id) if job and job.company_id else None
            title = job.title if job else None
            view = _report(row, title, company.name if company else None, 0)
            reporter = row.user_id
        if reporter is not None:
            verdict = (
                "Thanks, you were right. We've corrected it."
                if decision == "confirmed"
                else "We checked and left it as it is."
            )
            self._tell(reporter, f"report:{rid}",
                       f"Your report on {title or 'a job'}\n{verdict}" + _why(note))  # fmt: skip
        return view

    def _tell(self, user_id: uuid.UUID, key: str, text: str) -> None:
        with user_scope(user_id):
            self._notifications.enqueue("text", key, {"text": text}, channel="web")


# ------------------------------------------------------------------ helpers


def _me(session: Session) -> uuid.UUID:
    uid = scoped_user_id(session)
    if uid is None:
        raise NotFoundError("Sign in first.")
    return uid


def _uuid(value: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise NotFoundError(f"No such {what}.") from None


def _clip(text: str | None, limit: int) -> str | None:
    text = (text or "").strip()
    return text[:limit] or None


def _why(note: str | None) -> str:
    return f"\nNote from the team: {note}" if note else ""


def _suggestion(row: EmployerSuggestion, linked: str | None) -> SuggestionRow:
    return SuggestionRow(
        str(row.id), row.employer_name, row.url, row.note, row.status,
        str(row.employer_id) if row.employer_id else None, linked, row.review_note,
        row.created_at, row.reviewed_at,
    )  # fmt: skip


def _report(
    row: JobReport, title: str | None, company: str | None, open_count: int = 1
) -> ReportRow:
    return ReportRow(
        str(row.id), str(row.job_id), title, company, row.kind, REPORT_LABELS[row.kind],
        row.note, row.status, row.resolution_note, row.created_at, row.resolved_at,
        open_count,
    )  # fmt: skip
