"""The review queue (PRD-UX-014, SCR-30, EB-070): only items that need a human.

Four categories, kept apart: ``needs_decision`` (Gmail-suggested status changes,
discovered companies, profile readings to confirm), ``needs_verification``
(eligibility unclear, possible duplicates), ``system_issue`` (a connection that needs
the user, such as an expired Gmail sign-in) and ``awaiting_external`` (applications
waiting on an employer past a threshold). Routine notifications never appear here.
Each item carries a count, a plain sentence and the screen that resolves it.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.infrastructure.db.models import (
    Application,
    CandidateProfile,
    CandidateSkill,
    Company,
    DedupeCandidate,
    EmailMessage,
    GmailAccount,
    JobMatch,
)
from jobradar.infrastructure.db.scope import mine

CATEGORIES = ("needs_decision", "needs_verification", "system_issue", "awaiting_external")
AWAITING_AFTER = timedelta(days=14)  # an application this long without news is "awaiting"


def _item(kind: str, count: int, text: str, to: str) -> dict[str, Any]:
    return {"kind": kind, "count": count, "text": text, "to": to}


class ReviewService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        personal: bool,
        unclear_jobs: Callable[[], int],
    ) -> None:
        self._sessions = sessions
        # The same count as the Jobs "Needs review" view, so the link shows these jobs.
        self._unclear_jobs = unclear_jobs
        # Gmail and company discovery review are personal-edition features (DEC-12).
        self._personal = personal

    def queue(self, now: datetime | None = None) -> dict[str, Any]:
        now = now or datetime.now(UTC)
        out: dict[str, list[dict[str, Any]]] = {c: [] for c in CATEGORIES}
        with self._sessions() as session, session.begin():
            self._decisions(session, out["needs_decision"])
            self._verification(session, out["needs_verification"])
            self._system(session, out["system_issue"])
            waiting = session.scalar(
                select(func.count())
                .select_from(Application)
                .where(
                    mine(session, Application.user_id),
                    Application.status == "applied",
                    Application.status_changed_at < now - AWAITING_AFTER,
                )
            )
            if waiting:
                out["awaiting_external"].append(
                    _item(
                        "applications_waiting",
                        int(waiting),
                        f"{_n(waiting, 'application')} with no reply for over "
                        f"{AWAITING_AFTER.days} days.",
                        "/applications?stage=applied",
                    )
                )
        return {
            "categories": [
                {"key": c, "items": out[c], "count": sum(i["count"] for i in out[c])}
                for c in CATEGORIES
            ],
            "total": sum(i["count"] for c in CATEGORIES for i in out[c]),
        }

    def _decisions(self, session: Session, items: list[dict[str, Any]]) -> None:
        if self._personal:
            pending = session.scalar(
                select(func.count())
                .select_from(EmailMessage)
                .where(EmailMessage.review_state == "pending")
            )
            if pending:
                items.append(_item("email_suggestions", int(pending),
                                   f"{_n(pending, 'email')} suggest an application update.",
                                   "/applications/inbox"))  # fmt: skip
            todo = session.scalar(
                select(func.count())
                .select_from(EmailMessage)
                .where(EmailMessage.review_state != "pending", EmailMessage.needs_action.is_(True),
                       EmailMessage.action_done_at.is_(None))
            )  # fmt: skip
            if todo:
                items.append(_item("email_actions", int(todo),
                                   f"{_n(todo, 'email')} ask you to reply or do something.",
                                   "/applications/inbox"))  # fmt: skip
            suggested = session.scalar(
                select(func.count()).select_from(Company).where(Company.status == "suggested")
            )
            if suggested:
                what = _n(suggested, "discovered company", "discovered companies")
                items.append(_item("company_suggestions", int(suggested),
                                   f"{what} to approve or skip.",
                                   "/companies?tab=suggestions"))  # fmt: skip
        prof = session.scalar(
            select(CandidateProfile).where(mine(session, CandidateProfile.user_id))
        )
        if prof is not None and prof.status != "confirmed":
            unconfirmed = session.scalar(
                select(func.count())
                .select_from(CandidateSkill)
                .where(
                    mine(session, CandidateSkill.user_id),
                    CandidateSkill.removed_by_user.is_(False),
                    CandidateSkill.provenance.notin_(("user_confirmed", "user_entered")),
                )
            )
            if unconfirmed:
                items.append(_item("profile_unconfirmed", int(unconfirmed),
                                   f"{_n(unconfirmed, 'skill')} read from your resume, not "
                                   "confirmed yet.", "/profile"))  # fmt: skip

    def _verification(self, session: Session, items: list[dict[str, Any]]) -> None:
        matched = select(JobMatch.job_id).where(
            mine(session, JobMatch.user_id), JobMatch.scoring_version != "none"
        )
        unclear = self._unclear_jobs()
        if unclear:
            items.append(_item("eligibility_unclear", int(unclear),
                               f"{_n(unclear, 'job')} where it's unclear you can apply.",
                               "/jobs?view=review"))  # fmt: skip
        dupes = session.scalar(
            select(func.count())
            .select_from(DedupeCandidate)
            .where(
                DedupeCandidate.status == "pending",
                or_(DedupeCandidate.job_a.in_(matched), DedupeCandidate.job_b.in_(matched)),
            )
        )
        if dupes:
            items.append(_item("possible_duplicates", int(dupes),
                               f"{_n(dupes, 'possible duplicate')} among your jobs. Each stays "
                               "separate until checked.", "/jobs"))  # fmt: skip

    def _system(self, session: Session, items: list[dict[str, Any]]) -> None:
        if not self._personal:
            return
        for email in session.scalars(
            select(GmailAccount.email)
            .where(GmailAccount.status == "invalid_grant")
            .order_by(GmailAccount.id)
        ):
            items.append(_item("gmail_signin", 1,
                               f"The Gmail sign-in for {email or 'your account'} expired. Connect "
                               "it again to keep updates coming.",
                               "/settings/integrations"))  # fmt: skip


def _n(count: int | None, word: str, plural: str | None = None) -> str:
    n = int(count or 0)
    return f"{n} {word if n == 1 else (plural or word + 's')}"
