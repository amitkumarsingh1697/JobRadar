"""The user's saved answers to common application questions (JR-P3-01).

Saving one here is the approval to use it. Values from the profile (notice period, current
pay, minimum salary, relocation, permission to work) are only offered as suggestions: none
of them reaches a form until the user saves it as an answer.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.domain import answers as rules
from jobradar.domain import salary_display
from jobradar.infrastructure.db.models import (
    ApplicationAnswer,
    CandidateProfile,
    Country,
    UserLocationPreference,
    UserSearchPreference,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

MAX_ANSWERS = 200


class AnswerService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def overview(self) -> dict[str, Any]:
        """Saved answers, the topics that can be answered, and what the profile suggests."""
        with self._sessions() as session:
            saved = _rows(session)
            have = {(r.topic, r.country_code) for r in saved}
            suggestions = [s for s in _suggestions(session)
                           if (s["topic"], s["country_code"]) not in have]  # fmt: skip
        return {
            "answers": [_view(r) for r in saved],
            "topics": [{"key": k, "label": t.label, "example": t.example,
                        "by_country": t.by_country} for k, t in rules.TOPICS.items()],
            "suggestions": suggestions,
        }  # fmt: skip

    def all(self) -> list[rules.Answer]:
        with self._sessions() as session:
            return [rules.Answer(str(r.id), r.topic, r.question, r.answer, r.country_code)
                    for r in _rows(session)]  # fmt: skip

    def save(
        self,
        actor: Actor,
        *,
        answer: str,
        topic: str | None = None,
        question: str | None = None,
        country_code: str | None = None,
    ) -> dict[str, Any]:
        """Add an answer, or replace the one for the same topic (and country) or question."""
        text = answer.replace("\r\n", "\n").strip()
        if not text or len(text) > rules.MAX_ANSWER:
            raise ValidationFailedError(f"An answer is 1 to {rules.MAX_ANSWER:,} characters.")
        country = (country_code or "").strip().upper() or None
        if topic is not None:
            known = rules.TOPICS.get(topic)
            if known is None:
                raise ValidationFailedError("Unknown topic.")
            if known.by_country and country is None:
                raise ValidationFailedError(f"Say which country “{known.label}” is about.")
            country = country if known.by_country else None
            label, key = known.label, f"topic:{topic}"
        else:
            label, country = " ".join((question or "").split()), None
            key = rules.normalize(label)
            if not key or len(label) > rules.MAX_QUESTION:
                raise ValidationFailedError(f"A question is 1 to {rules.MAX_QUESTION} characters.")
            if rules.reply_to(label, ()).yours:
                raise ValidationFailedError(
                    "JobRadar never answers personal questions or declarations for you."
                )
        with transaction(self._sessions) as session:
            uid = scoped_user_id(session)
            if country is not None and session.get(Country, country) is None:
                raise ValidationFailedError("Unknown country.")
            total = session.scalar(
                select(func.count()).select_from(ApplicationAnswer)
                .where(mine(session, ApplicationAnswer.user_id))
            )  # fmt: skip
            if (total or 0) >= MAX_ANSWERS:
                raise ValidationFailedError(f"At most {MAX_ANSWERS} saved answers.")
            now = datetime.now(UTC)
            row_id = session.scalar(
                pg_insert(ApplicationAnswer)
                .values(id=uuid.uuid4(), user_id=uid, topic=topic, question=label,
                        question_key=key, answer=text, country_code=country,
                        created_at=now, updated_at=now)
                .on_conflict_do_update(
                    index_elements=[ApplicationAnswer.user_id, ApplicationAnswer.question_key,
                                    func.coalesce(ApplicationAnswer.country_code, "")],
                    set_={"question": label, "answer": text, "updated_at": now},
                )
                .returning(ApplicationAnswer.id)
            )  # fmt: skip
            # The audit names the question, never the answer (pay is private).
            audit.record(session, actor, "answer.saved", "application_answer", str(row_id),
                         topic=topic or "custom")  # fmt: skip
            row = session.get(ApplicationAnswer, row_id, populate_existing=True)
            assert row is not None  # noqa: S101 - just written
            return _view(row)

    def remove(self, actor: Actor, answer_id: str) -> None:
        with transaction(self._sessions) as session:
            gone = session.scalar(
                delete(ApplicationAnswer)
                .where(ApplicationAnswer.id == uuid.UUID(answer_id),
                       mine(session, ApplicationAnswer.user_id))
                .returning(ApplicationAnswer.id)
            )  # fmt: skip
            if gone is None:
                raise NotFoundError("No such answer.")
            audit.record(session, actor, "answer.removed", "application_answer", answer_id)


def _rows(session: Session) -> list[ApplicationAnswer]:
    return list(session.scalars(
        select(ApplicationAnswer).where(mine(session, ApplicationAnswer.user_id))
        .order_by(ApplicationAnswer.topic.is_(None), ApplicationAnswer.question,
                  ApplicationAnswer.country_code)
    ))  # fmt: skip


def _view(r: ApplicationAnswer) -> dict[str, Any]:
    return {"id": str(r.id), "topic": r.topic, "question": r.question, "answer": r.answer,
            "country_code": r.country_code, "updated_at": r.updated_at}  # fmt: skip


def _suggestions(session: Session) -> list[dict[str, Any]]:
    """What the profile and search preferences already say, as answers to check and save."""
    out: list[dict[str, Any]] = []

    def suggest(topic: str, answer: str, source: str, country: str | None = None) -> None:
        out.append({"topic": topic, "label": rules.TOPICS[topic].label, "answer": answer,
                    "source": source, "country_code": country})  # fmt: skip

    prof = session.scalar(
        select(CandidateProfile).where(mine(session, CandidateProfile.user_id))
    )  # fmt: skip
    if prof is not None and prof.notice_period_days is not None:
        days = prof.notice_period_days
        suggest("notice_period", "Immediately available" if days == 0 else f"{days} days",
                "Profile")  # fmt: skip
    if prof is not None and prof.current_ctc_amount is not None:
        ctc = _said(prof.current_ctc_amount, prof.current_ctc_currency, prof.current_ctc_period)
        suggest("current_pay", ctc, "Profile")
    if prof is not None and prof.total_experience_months:
        suggest("total_experience", f"{prof.total_experience_months / 12:.1f}".removesuffix(".0"),
                "Profile")  # fmt: skip
    prefs = session.scalar(
        select(UserSearchPreference).where(mine(session, UserSearchPreference.user_id))
    )
    wanted = (prefs.salary_target_amount or prefs.salary_floor_amount) if prefs else None
    if prefs is not None and wanted is not None:
        pay = _said(wanted, prefs.salary_floor_currency, prefs.salary_floor_period)
        source = "Your preferred salary" if prefs.salary_target_amount else "Your minimum salary"
        suggest("expected_pay", pay, source)
    places = session.scalars(
        select(UserLocationPreference).where(mine(session, UserLocationPreference.user_id))
        .order_by(UserLocationPreference.priority)
    ).all()  # fmt: skip
    if any(p.willing_to_relocate for p in places):
        suggest("relocation", "Yes", "Your locations")
    seen: set[tuple[str, str]] = set()
    for p in places:
        for topic, value in (("work_authorization", p.work_authorized),
                             ("sponsorship", p.needs_sponsorship)):  # fmt: skip
            if value in ("yes", "no") and (topic, p.country_code) not in seen:
                seen.add((topic, p.country_code))
                suggest(topic, value.capitalize(), "Your locations", p.country_code)
    return out


def _said(amount: Decimal, currency: str | None, period: str | None) -> str:
    pay = salary_display.Pay("base", amount, amount, currency, period or "unknown")
    return str(salary_display.describe(pay)["text"])
