"""Preparing one application for review (JR-P3-01, part 1).

``review`` puts together everything a form would get for one job: the documents, every
field with its value and where the value comes from, and every question that stays blank
with the reason. ``approve`` records exactly those values (a fingerprint), and a form can
only be opened with what was approved: change an answer, a document or the profile, and it
has to be approved again. Approving opens nothing and sends nothing, and neither opening
nor filling a form ever marks a job as applied.

A posting without a supported form may ask for applications by email. The review then
shows that email (address from the posting, subject, body, attached resume); once
approved it can be saved as a Gmail draft. JobRadar never sends it.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.answers import AnswerService
from jobradar.application.apply_assist import (
    RESUME_KINDS,
    Approved,
    contact_of,
    file_stem,
    material_file,
)
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.application.gmail import GmailService
from jobradar.domain import answers as rules
from jobradar.domain import application_email as mail
from jobradar.domain.apply_assist import (
    AssistRefused,
    FieldFill,
    FieldKind,
    Target,
    fill_plan,
    greenhouse_questions,
    greenhouse_ref,
    target_for,
)
from jobradar.infrastructure.db.models import (
    ApplicationPrep,
    Company,
    CompanyDomain,
    Job,
    JobCompensation,
    JobLocation,
    Material,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.net.safe_fetch import FetchError, SafeFetcher

log = structlog.get_logger(__name__)
QUESTIONS_URL = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{job}"
QUESTIONS_FRESH = timedelta(hours=24)
KIND_NAMES = {"resume_in": "India resume", "resume_us": "US resume", "cover_letter": "Cover letter"}


@dataclass(frozen=True, slots=True)
class Document:
    id: str
    name: str
    kind: str


@dataclass(frozen=True, slots=True)
class Item:
    """One field or question on the review page."""

    key: str
    question: str
    value: str | None
    source: str | None  # where the value comes from, in words
    required: bool = False
    options: list[str] = field(default_factory=list)
    note: str | None = None  # why it is blank
    yours: bool = False  # JobRadar never answers it
    editable: bool = False  # an answer for this job alone can be typed here


@dataclass(frozen=True, slots=True)
class EmailPart:
    """The application email, for a posting that asks for one."""

    to: str
    addresses: list[mail.Address]  # the posting's own; no other address can be chosen
    subject: str
    body: str
    edited: bool  # you changed the wording
    attachment: str | None  # the resume's file name
    accounts: list[str]  # Gmail accounts that let JobRadar save a draft
    draft_in: str | None = None  # the account the draft was saved in
    draft_saved_at: datetime | None = None
    draft_current: bool = False  # the saved draft says exactly this


@dataclass(frozen=True, slots=True)
class Review:
    job_id: str
    title: str
    company: str
    route: str  # form | email | manual
    route_note: str | None
    ats: str | None
    form_url: str | None
    posting_url: str | None
    emails: list[str]  # addresses the posting itself publishes for applications
    resumes: list[Document]
    cover_letters: list[Document]
    resume_id: str | None
    cover_letter_id: str | None
    fields: list[Item]  # name, contact details, links
    questions: list[Item]  # the form's own questions, when the form publishes them
    questions_known: bool
    if_asked: list[Item]  # saved answers for whatever the form turns out to ask (or to copy)
    not_stated: list[str]  # what the posting leaves out
    gaps: list[str]  # what the posting asks for and the profile lacks
    blockers: list[str]  # what must be done before this can be approved
    fingerprint: str
    approved: bool
    approved_at: datetime | None
    email: EmailPart | None = None


class ApplyPrepService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        answers: AnswerService,
        *,
        data_dir: Path | None = None,
        gmail: GmailService | None = None,
        fetcher: Callable[[], SafeFetcher] | None = None,
        explain: Callable[[uuid.UUID], dict[str, Any] | None] = lambda _id: None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._answers = answers
        self._data_dir = data_dir
        self._gmail = gmail
        self._fetcher = fetcher
        self._explain = explain
        self._now = clock

    # ------------------------------------------------------------------ review

    def review(self, job_id: str, *, refresh: bool = False) -> Review:
        jid = _uuid(job_id)
        self._load_questions(jid, refresh=refresh)
        return self._review(jid)

    def _review(self, jid: uuid.UUID) -> Review:
        saved = self._answers.all()
        gmails = [a.email or "" for a in self._gmail.accounts()
                  if a.can_draft and a.status in ("connected", "unreachable")
                  ] if self._gmail else []  # fmt: skip
        with self._sessions() as session:
            job, company = _job(session, jid)
            prep = _prep(session, jid)
            target, route_note = _target(job)
            countries = _countries(session, jid)
            docs = session.scalars(
                select(Material)
                .where(Material.job_id == jid, Material.status == "valid",
                       Material.reviewed_at.is_not(None), mine(session, Material.user_id))
                .order_by(Material.reviewed_at.desc())
            ).all()  # fmt: skip
            order = RESUME_KINDS[::-1] if countries == ["US"] else RESUME_KINDS
            resumes = sorted((_doc(m) for m in docs if m.kind in RESUME_KINDS),
                             key=lambda d: order.index(d.kind))  # fmt: skip
            letters = [_doc(m) for m in docs if m.kind == "cover_letter"]
            resume = _pick(resumes, prep.resume_material_id if prep else None)
            letter = _pick(letters, prep.cover_letter_material_id if prep else None)
            if prep is not None and prep.no_cover_letter:
                letter = None
            blockers: list[str] = []
            fields: list[Item] = []
            covered: set[str] = set()
            if resume is None:
                blockers.append("Mark a resume for this job as reviewed first.")
            contact = None
            try:
                contact = contact_of(session)
            except ValidationFailedError as exc:
                blockers.append(_sentence(str(exc)))
            else:
                if target is not None:
                    plan = fill_plan(target, contact, "resume", "letter" if letter else None)
                    for f in plan.fields:
                        covered.update(rules.normalize(x) for x in (f.label, *f.labels))
                        if f.kind is not FieldKind.FILE:
                            fields.append(Item(f.key, f.label, f.value, "Your profile"))
                    fields += [Item(label, label, None, None, note="Not on your profile.")
                               for label in plan.skipped if label != "Cover letter"]  # fmt: skip
            own = dict(prep.answers) if prep else {}
            asked = [_question(q, saved, countries, own)
                     for q in ((prep.questions or []) if prep and target else [])
                     if rules.normalize(q["question"]) not in covered]  # fmt: skip
            known = bool(prep and prep.questions is not None and target
                         and greenhouse_ref(target))  # fmt: skip
            if_asked = [] if known else [
                Item(a.id, a.question + (f" ({a.country_code})" if a.country_code else ""),
                     a.text, "Your saved answer")
                for a in _usable(saved, countries)
            ]  # fmt: skip
            stated = _not_stated(session, job)
            addresses = mail.application_addresses(
                job.description_text, job.apply_url, company, _domains(session, job.company_id)
            )
            email = None
            if target is None and addresses:
                content = next((m.content for m in docs if letter and str(m.id) == letter.id), None)
                own_words = dict(prep.email or {}) if prep else {}
                known_to = {a.email for a in addresses}
                email = EmailPart(
                    to=own_words["to"] if own_words.get("to") in known_to else addresses[0].email,
                    addresses=addresses,
                    subject=own_words.get("subject")
                    or mail.subject_for(job.title, contact, job.apply_url),
                    body=own_words.get("body")
                    or mail.body_for(job.title, company, contact, content),
                    edited=bool(own_words.get("subject") or own_words.get("body")),
                    attachment=f"{file_stem(contact.name)}-Resume.docx"
                    if contact and resume else None,
                    accounts=gmails,
                )  # fmt: skip
        match = self._explain(jid) or {}
        gaps = [r["text"] for r in match.get("reasons", []) if r["tone"] == "concern"][:6]
        print_ = (
            _fingerprint(target, resume, letter, fields + asked + if_asked) if email is None
            else _digest([email.to, email.subject, email.body, resume.id if resume else None])
        )  # fmt: skip
        if email is not None and prep is not None and prep.draft:
            email = dataclasses.replace(
                email, draft_in=prep.draft.get("email"),
                draft_saved_at=datetime.fromisoformat(prep.draft["saved_at"]),
                draft_current=prep.draft.get("fingerprint") == print_,
            )  # fmt: skip
        approved = bool(prep and not blockers and prep.approved_fingerprint == print_)
        return Review(
            job_id=str(jid), title=job.title, company=company,
            route="form" if target else "email" if email else "manual", route_note=route_note,
            ats=target.ats.value if target else None,
            form_url=target.form_url if target else None,
            posting_url=job.apply_url or job.canonical_url, emails=[a.email for a in addresses],
            resumes=resumes, cover_letters=letters,
            resume_id=resume.id if resume else None,
            cover_letter_id=letter.id if letter else None,
            fields=fields, questions=asked, questions_known=known, if_asked=if_asked,
            not_stated=stated, gaps=gaps, blockers=blockers, fingerprint=print_,
            approved=approved, approved_at=prep.approved_at if prep and approved else None,
            email=email,
        )  # fmt: skip

    # ----------------------------------------------------------------- changes

    def update(self, actor: Actor, job_id: str, changes: dict[str, Any]) -> Review:
        """Choose documents, or answer a question for this job alone (empty removes it)."""
        jid = _uuid(job_id)
        now_ = self._review(jid)
        known = {q.key: q for q in now_.questions}
        with transaction(self._sessions) as session:
            row = _ensure(session, jid)
            if "resume_id" in changes:
                if changes["resume_id"] not in {d.id for d in now_.resumes}:
                    raise ValidationFailedError("That isn't a reviewed resume for this job.")
                row.resume_material_id = uuid.UUID(changes["resume_id"])
            if "cover_letter_id" in changes:
                wanted = changes["cover_letter_id"]
                if wanted is not None and wanted not in {d.id for d in now_.cover_letters}:
                    raise ValidationFailedError("That isn't a reviewed cover letter for this job.")
                row.cover_letter_material_id = uuid.UUID(wanted) if wanted else None
                row.no_cover_letter = wanted is None
            if changes.get("answers"):
                row.answers = _merge_answers(dict(row.answers), changes["answers"], known)
            if changes.get("email"):
                row.email = _merge_email(dict(row.email or {}), changes["email"], now_.email)
            row.updated_at = self._now()
            audit.record(session, actor, "application.prepared", "job", str(jid),
                         fields=sorted(changes))  # fmt: skip
        return self._review(jid)

    def approve(self, actor: Actor, job_id: str, fingerprint: str) -> Review:
        """Approve exactly what the user is looking at. Nothing is opened or sent."""
        jid = _uuid(job_id)
        now_ = self._review(jid)
        if now_.route == "manual":
            raise ValidationFailedError(_sentence(now_.route_note or "This job has no form."))
        if now_.blockers:
            raise ValidationFailedError(now_.blockers[0])
        if fingerprint != now_.fingerprint:
            raise ConflictError("Something changed since you opened this page. Check it again.")
        with transaction(self._sessions) as session:
            row = _ensure(session, jid)
            row.approved_fingerprint, row.approved_at = fingerprint, self._now()
            audit.record(session, actor, "application.approved", "job", str(jid),
                         fingerprint=fingerprint)  # fmt: skip
        return self._review(jid)

    def save_draft(self, actor: Actor, job_id: str) -> Review:
        """Save the approved email in Gmail's Drafts, replacing the one saved before.

        It is not sent and the job is not marked as applied: both are the user's to do."""
        jid = _uuid(job_id)
        r = self._review(jid)
        if r.email is None:
            raise ValidationFailedError("This job doesn't take applications by email.")
        if r.blockers:
            raise ValidationFailedError(r.blockers[0])
        if not r.approved or r.resume_id is None:
            raise ValidationFailedError("Check and approve this email first.")
        if self._gmail is None or self._data_dir is None:
            raise ValidationFailedError("Gmail isn't available here. Copy the email instead.")
        with self._sessions() as session:
            resume = session.get(Material, uuid.UUID(r.resume_id))
            if resume is None:
                raise NotFoundError("resume not found")
            path = material_file(session, self._data_dir, resume)
            prep = _prep(session, jid)
            old = dict(prep.draft) if prep is not None and prep.draft else None
        raw = mail.build_message(r.email.to, r.email.subject, r.email.body,
                                 [(r.email.attachment or path.name, path)])  # fmt: skip
        saved = self._gmail.save_draft(
            actor, raw, replace=(int(old["account_id"]), str(old["id"])) if old else None
        )
        with transaction(self._sessions) as session:
            row = _ensure(session, jid)
            row.draft = {"id": saved.id, "account_id": saved.account_id, "email": saved.email,
                         "fingerprint": r.fingerprint,
                         "saved_at": self._now().isoformat()}  # fmt: skip
            audit.record(session, actor, "application.draft_saved", "job", str(jid),
                         fingerprint=r.fingerprint)  # fmt: skip
        return self._review(jid)

    def approved(self, job_id: str) -> Approved:
        """What a form may be filled with, or an error when nothing current is approved."""
        jid = _uuid(job_id)
        r = self._review(jid)
        if r.route != "form":
            raise ValidationFailedError(r.route_note or "this job has no form to fill")
        if r.blockers:
            raise ValidationFailedError(r.blockers[0])
        if not r.approved or r.resume_id is None:
            raise ValidationFailedError(
                "Review and approve this application first. Nothing is opened before that."
            )
        saved = {a.id: a for a in self._answers.all()}
        with self._sessions() as session:
            countries = tuple(_countries(session, jid))
        return Approved(
            resume_id=r.resume_id,
            cover_letter_id=r.cover_letter_id,
            answers=tuple(
                FieldFill(q.key, q.question, q.value,
                          FieldKind.CHOICE if q.options else FieldKind.TEXT,
                          (f"#{q.key}", f"[name='{q.key}']"), (q.question,))
                for q in r.questions if q.value
            ),
            if_asked=tuple(saved[i.key] for i in r.if_asked if i.key in saved),
            left_blank=tuple(q.question for q in r.questions if not q.value and q.required),
            job_countries=countries,
        )  # fmt: skip

    # ---------------------------------------------------------- the form's questions

    def _load_questions(self, jid: uuid.UUID, *, refresh: bool) -> None:
        """Read a Greenhouse form's questions from its public API, once a day at most."""
        with self._sessions() as session:
            job, _ = _job(session, jid)
            target, _ = _target(job)
            prep = _prep(session, jid)
            fresh = (prep is not None and prep.questions_at is not None
                     and self._now() - prep.questions_at < QUESTIONS_FRESH)  # fmt: skip
        ref = greenhouse_ref(target) if target else None
        if ref is None or self._fetcher is None or (fresh and not refresh):
            return
        fetcher = self._fetcher

        async def read() -> Any:
            async with fetcher() as http:
                r = await http.get(QUESTIONS_URL.format(board=ref[0], job=ref[1]),
                                   params={"questions": "true"},
                                   allowed_content_types=("application/json",))  # fmt: skip
                return json.loads(r.text())

        found: list[dict[str, Any]] | None = None
        try:
            found = greenhouse_questions(asyncio.run(read()))
        except (FetchError, ValueError) as exc:  # the review works without them
            log.info("apply_prep.questions_unavailable", job=str(jid), error=type(exc).__name__)
        with transaction(self._sessions) as session:
            row = _ensure(session, jid)
            row.questions_at = self._now()
            if found is not None:
                row.questions = found


def _question(
    q: dict[str, Any], saved: list[rules.Answer], countries: list[str], own: dict[str, str]
) -> Item:
    key, text, options = q["key"], q["question"], list(q["options"])

    def item(value: str | None, source: str | None, note: str | None, *, yours: bool = False,
             editable: bool = True) -> Item:  # fmt: skip
        return Item(key, text, value, source, q["required"], options, note, yours, editable)

    reply = rules.reply_to(text, saved, countries)
    if reply.yours:
        return item(None, None, reply.note, yours=True, editable=False)
    if q["kind"] == "other":
        return item(None, None, "Do this one in the form.", yours=True, editable=False)
    if own.get(key):
        if not options or own[key] in options:
            return item(own[key], "Your answer for this job", None)
        return item(None, None, "The form no longer lists the option you picked.")
    if reply.answer is None:
        return item(None, None, reply.note)
    if q["kind"] == "choice":
        option = rules.option_for(reply.answer.text, options)
        if option is None:
            return item(None, None, f"No option says “{reply.answer.text[:80]}”. Pick one.")
        return item(option, "Your saved answer", None)
    return item(reply.answer.text, "Your saved answer", None)


def _merge_email(
    current: dict[str, str], new: dict[str, str | None], email: EmailPart | None
) -> dict[str, str]:
    """Your wording of the email; an empty value goes back to the prepared one."""
    if email is None:
        raise ValidationFailedError("This job doesn't take applications by email.")
    limits = {"to": 320, "subject": mail.MAX_SUBJECT, "body": mail.MAX_BODY}
    for key, value in new.items():
        if key not in limits:
            raise ValidationFailedError("Only the address, subject and body can be changed.")
        text = (value or "").strip()
        if key != "body":
            text = mail.one_line(text)
        if len(text) > limits[key]:
            raise ValidationFailedError(f"The {key} is at most {limits[key]:,} characters.")
        if key == "to" and text and text not in {a.email for a in email.addresses}:
            raise ValidationFailedError("Pick an address the posting itself gives.")
        if text:
            current[key] = text
        else:
            current.pop(key, None)
    return current


def _domains(session: Session, company_id: uuid.UUID) -> list[str]:
    """The company's own web domains (never a job board's)."""
    known = session.scalars(
        select(CompanyDomain.domain).where(
            CompanyDomain.company_id == company_id, CompanyDomain.role != "apply"
        )
    ).all()
    main = session.scalar(select(Company.domain).where(Company.id == company_id))
    return sorted({*known, *([main] if main else [])})


def _merge_answers(
    current: dict[str, str], new: dict[str, str | None], known: dict[str, Item]
) -> dict[str, str]:
    for key, value in new.items():
        q = known.get(key)
        if q is None or not q.editable:
            raise ValidationFailedError("That question can't be answered here.")
        text = (value or "").strip()
        if len(text) > rules.MAX_ANSWER:
            raise ValidationFailedError(f"An answer is at most {rules.MAX_ANSWER:,} characters.")
        if text and q.options and text not in q.options:
            raise ValidationFailedError("Pick one of the form's own options.")
        if text:
            current[key] = text
        else:
            current.pop(key, None)
    return current


def _usable(saved: list[rules.Answer], countries: list[str]) -> list[rules.Answer]:
    """Saved answers a form for this job could get: country answers only for its country."""
    return [a for a in saved if a.country_code is None or countries == [a.country_code]]


def _fingerprint(
    target: Target | None, resume: Document | None, letter: Document | None, items: list[Item]
) -> str:
    docs = [d.id if d else None for d in (resume, letter)]
    facts = [
        target.form_url if target else None,
        docs,
        [[i.key, i.question, i.value] for i in items],
    ]
    return _digest(facts)


def _digest(facts: list[Any]) -> str:
    return hashlib.sha256(json.dumps(facts, ensure_ascii=False).encode()).hexdigest()[:16]


def _target(job: Job) -> tuple[Target | None, str | None]:
    try:
        return target_for(job.apply_url or job.canonical_url), None
    except AssistRefused as exc:
        return None, str(exc)


def _not_stated(session: Session, job: Job) -> list[str]:
    out: list[str] = []
    paid = session.scalar(
        select(JobCompensation.id)
        .where(JobCompensation.job_id == job.id, JobCompensation.amount_max.is_not(None)
               | JobCompensation.amount_min.is_not(None))
        .limit(1)
    )  # fmt: skip
    if paid is None:
        out.append("Pay")
    if job.experience_min is None and job.experience_max is None:
        out.append("Years of experience")
    if not _countries(session, job.id):
        out.append("Country")
    if len(job.description_text or "") < 400:
        out.append("A full description (read the original posting)")
    return out


def _countries(session: Session, jid: uuid.UUID) -> list[str]:
    codes = session.scalars(
        select(JobLocation.country_code).where(JobLocation.job_id == jid).distinct()
    )
    return sorted(c for c in codes if c is not None)


def _doc(m: Material) -> Document:
    return Document(str(m.id), KIND_NAMES.get(m.kind, m.kind), m.kind)


def _pick(docs: list[Document], chosen: uuid.UUID | None) -> Document | None:
    return next((d for d in docs if d.id == str(chosen)), docs[0] if docs else None)


def _prep(session: Session, jid: uuid.UUID) -> ApplicationPrep | None:
    return session.scalar(
        select(ApplicationPrep).where(ApplicationPrep.job_id == jid,
                                      mine(session, ApplicationPrep.user_id))
    )  # fmt: skip


def _ensure(session: Session, jid: uuid.UUID) -> ApplicationPrep:
    row = _prep(session, jid)
    if row is None:
        row = ApplicationPrep(user_id=scoped_user_id(session), job_id=jid, answers={})
        session.add(row)
        session.flush()
    return row


def _job(session: Session, jid: uuid.UUID) -> tuple[Job, str]:
    row = session.execute(
        select(Job, Company.name).join(Company, Company.id == Job.company_id).where(Job.id == jid)
    ).first()
    if row is None:
        raise NotFoundError("job not found")
    return row[0], row[1]


def _sentence(text: str) -> str:
    return text[:1].upper() + text[1:].rstrip(".") + "."


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise NotFoundError("job not found") from exc
