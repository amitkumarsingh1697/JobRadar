"""Saved answers, the review before a form opens, and what gets filled (JR-P3-01)."""

from __future__ import annotations

import json
import threading
import uuid
from datetime import UTC, datetime, timedelta
from email import message_from_bytes
from email.policy import default
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.answers import AnswerService
from jobradar.application.apply_prep import ApplyPrepService
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.application.gmail import SavedDraft
from jobradar.application.tracker import TrackerService
from jobradar.domain.apply_assist import greenhouse_questions
from jobradar.infrastructure.browser.apply_browser import FillOutcome
from jobradar.infrastructure.db.models import Application, AuditEvent, Job, JobLocation
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.net.safe_fetch import SafeFetcher
from tests.integration.helpers import ACTOR
from tests.integration.test_apply_assist import FakeBrowser, Setup, _real_browser, needs_browser
from tests.integration.test_apply_assist import setup as setup  # noqa: PLC0414 (fixture)

pytestmark = [pytest.mark.integration, pytest.mark.personal]
GREENHOUSE = "https://boards.greenhouse.io/acme/jobs/1"


def _q(name: str, label: str, kind: str = "input_text", values: Any = (), *, required: bool = True
       ) -> dict[str, Any]:  # fmt: skip
    return {"label": label, "required": required,
            "fields": [{"name": name, "type": kind,
                        "values": [{"label": v, "value": i} for i, v in enumerate(values)]}]}  # fmt: skip


FORM = {"questions": [
    _q("first_name", "First Name"),
    _q("resume", "Resume/CV", "input_file"),
    _q("question_1", "What is your notice period?"),
    _q("question_2", "Are you legally authorized to work in India?",
       "multi_value_single_select", ["Yes", "No"]),
    _q("question_3", "Willing to relocate?", "multi_value_single_select", ["Yes", "No"],
       required=False),
    _q("question_4", "Why Acme?", "textarea"),
    _q("question_5", "Gender", "multi_value_single_select", ["Yes"]),
    _q("question_6[]", "Which offices?", "multi_value_multi_select", ["A", "B"]),
]}  # fmt: skip


class Prep:
    def __init__(self, setup: Setup) -> None:
        self.setup, self.job = setup, setup.job
        self.calls: list[str] = []
        self.status = 200
        self.now = datetime.now(UTC)
        self.answers = AnswerService(setup.sessions)
        self.service = ApplyPrepService(
            setup.sessions, self.answers, fetcher=self._fetcher, clock=lambda: self.now
        )

    def _fetcher(self) -> SafeFetcher:
        def reply(request: httpx.Request) -> httpx.Response:
            self.calls.append(request.url.path + "?" + request.url.query.decode())
            return httpx.Response(self.status, json=FORM)

        async def resolver(_h: str, _p: int) -> list[str]:
            return ["93.184.216.34"]

        return SafeFetcher(user_agent="t", transport=httpx.MockTransport(reply),
                           resolver=resolver, max_attempts=1)  # fmt: skip

    def greenhouse(self) -> None:
        with transaction(self.setup.sessions) as s:
            s.execute(update(Job).where(Job.id == self.job).values(apply_url=GREENHOUSE))
            s.query(JobLocation).filter(JobLocation.job_id == self.job).delete()
            s.add(JobLocation(job_id=self.job, raw="Pune, India", country_code="IN", kind="office"))

    def save(self) -> None:
        for topic, answer, country in (("notice_period", "60 days", None),
                                       ("work_authorization", "Yes", "IN"),
                                       ("relocation", "yes", None)):  # fmt: skip
            self.answers.save(ACTOR, topic=topic, answer=answer, country_code=country)


@pytest.fixture
def prep(setup: Setup) -> Prep:
    setup.enable()
    return Prep(setup)


def test_review_lists_every_value_and_every_gap(prep: Prep) -> None:
    prep.greenhouse()
    prep.save()
    assert prep.service.review(prep.job).blockers == [
        "Mark a resume for this job as reviewed first."
    ]
    resume = prep.setup.reviewed_resume()
    r = prep.service.review(prep.job)
    assert prep.calls == ["/v1/boards/acme/jobs/1?questions=true"]  # once, not per view
    assert r.route == "form" and r.ats == "greenhouse" and r.resume_id == resume and not r.blockers
    assert {f.question: f.source for f in r.fields}["Email"] == "Your profile"
    got = {q.key: q for q in r.questions}
    assert set(got) == {f"question_{i}" for i in range(1, 7)}  # name and resume are not asked twice
    assert (got["question_1"].value, got["question_1"].source) == ("60 days", "Your saved answer")
    assert (
        got["question_2"].value == "Yes" and got["question_3"].value == "Yes"
    )  # the form's wording
    assert got["question_4"].value is None and got["question_4"].editable
    assert got["question_5"].yours and got["question_6"].yours
    assert not r.approved and r.questions_known and r.if_asked == []


def test_nothing_opens_before_approval_and_changes_undo_it(prep: Prep) -> None:
    prep.greenhouse()
    prep.save()
    prep.setup.reviewed_resume()
    browser = FakeBrowser(FillOutcome("ready", ["Email"], [], "Check."))
    assist = prep.setup.service(browser)
    asked: list[Any] = []
    assist.require_approval(prep.service.approved)
    assist.ask_when_closed(asked.append)
    with pytest.raises(ValidationFailedError, match="approve this application first"):
        assist.start(ACTOR, prep.job, background=False)

    prep.service.review(prep.job)
    r = prep.service.update(ACTOR, prep.job, {"answers": {"question_4": "The payments work."}})
    r = prep.service.approve(ACTOR, prep.job, r.fingerprint)
    assert r.approved and r.approved_at
    assist.start(ACTOR, prep.job, background=False)
    plan = browser.plans[0]
    filled = {f.key: (f.value, f.kind.value) for f in plan.fields}
    assert filled["question_1"] == ("60 days", "text")
    assert filled["question_2"] == ("Yes", "choice")
    assert filled["question_4"] == ("The payments work.", "text")
    assert "question_5" not in filled and "Gender" in plan.skipped
    # Closing the window asks; it never marks the job as applied.
    assert [a.job_id for a in asked] == [prep.job]
    assert TrackerService(prep.setup.sessions).get(prep.job).applied_at is None

    prep.answers.save(ACTOR, topic="notice_period", answer="30 days")
    assert not prep.service.review(prep.job).approved
    with pytest.raises(ValidationFailedError, match="approve this application first"):
        assist.start(ACTOR, prep.job, background=False)
    with pytest.raises(ConflictError):  # an old page can't approve new values
        prep.service.approve(ACTOR, prep.job, r.fingerprint)


def test_answers_for_one_job_are_checked(prep: Prep) -> None:
    prep.greenhouse()
    prep.setup.reviewed_resume()
    prep.service.review(prep.job)
    change = prep.service.update
    for bad in ({"question_2": "Maybe"}, {"question_5": "Yes"}, {"nope": "x"}):
        with pytest.raises(ValidationFailedError):
            change(ACTOR, prep.job, {"answers": bad})
    with pytest.raises(ValidationFailedError):
        change(ACTOR, prep.job, {"resume_id": str(uuid.uuid4())})
    r = change(ACTOR, prep.job, {"answers": {"question_2": "No"}, "cover_letter_id": None})
    assert {q.key: q.value for q in r.questions}["question_2"] == "No"
    r = change(ACTOR, prep.job, {"answers": {"question_2": ""}})
    assert {q.key: q.value for q in r.questions}["question_2"] is None


def test_form_that_hides_its_questions(prep: Prep) -> None:
    prep.save()  # the job applies through Lever
    prep.setup.reviewed_resume()
    with transaction(prep.setup.sessions) as s:
        s.query(JobLocation).filter(JobLocation.job_id == prep.job).delete()
    r = prep.service.review(prep.job)
    assert prep.calls == [] and not r.questions_known
    # No country on the posting: the India answer is not offered to it.
    assert [i.question for i in r.if_asked] == ["Notice period", "Willing to relocate"]
    prep.service.approve(ACTOR, prep.job, r.fingerprint)
    go = prep.service.approved(prep.job)
    assert [a.topic for a in go.if_asked] == ["notice_period", "relocation"] and go.answers == ()


def test_questions_unavailable_or_closed_site(prep: Prep) -> None:
    prep.greenhouse()
    prep.setup.reviewed_resume()
    prep.status = 404
    r = prep.service.review(prep.job)
    assert r.route == "form" and not r.questions_known and not r.blockers
    prep.now += timedelta(days=2)
    prep.status = 200
    assert prep.service.review(prep.job).questions_known
    with transaction(prep.setup.sessions) as s:
        s.execute(update(Job).where(Job.id == prep.job)
                  .values(apply_url="https://www.linkedin.com/jobs/view/1"))  # fmt: skip
    r = prep.service.review(prep.job)
    assert r.route == "manual" and "LinkedIn" in (r.route_note or "") and r.questions == []
    with pytest.raises(ValidationFailedError, match="LinkedIn"):
        prep.service.approve(ACTOR, prep.job, r.fingerprint)
    with pytest.raises(NotFoundError):
        prep.service.review(str(uuid.uuid4()))


def test_saved_answers(prep: Prep) -> None:
    svc = prep.answers
    a = svc.save(ACTOR, topic="notice_period", answer=" 60 days ")
    b = svc.save(ACTOR, topic="notice_period", answer="45 days")
    assert a["id"] == b["id"] and [x["answer"] for x in svc.overview()["answers"]] == ["45 days"]
    svc.save(ACTOR, question="Why payments?", answer="I like it.")
    svc.save(ACTOR, question="why  payments", answer="I still like it.")
    assert len(svc.overview()["answers"]) == 2
    for bad in ({"topic": "work_authorization", "answer": "Yes"}, {"topic": "x", "answer": "y"},
                {"question": "Your gender?", "answer": "x"}, {"question": " ", "answer": "x"},
                {"topic": "sponsorship", "answer": "No", "country_code": "ZZ"}):  # fmt: skip
        with pytest.raises(ValidationFailedError):
            svc.save(ACTOR, **bad)
    svc.remove(ACTOR, a["id"])
    with pytest.raises(NotFoundError):
        svc.remove(ACTOR, a["id"])
    with prep.setup.sessions() as s:  # answers can hold pay: the audit never does
        log = json.dumps([e.details for e in s.scalars(select(AuditEvent))], default=str)
    assert "45 days" not in log and "like it" not in log


def test_submission_is_only_what_the_user_says(prep: Prep) -> None:
    tracker = TrackerService(prep.setup.sessions)
    day = datetime.now(UTC) - timedelta(days=2)
    v = tracker.record_submission(ACTOR, prep.job, applied_at=day, via="form", reference=" AB  12 ")
    assert (v.status, v.applied_at, v.applied_via, v.applied_reference) == (
        "applied",
        day,
        "form",
        "AB 12",
    )
    tracker.set_status(ACTOR, prep.job, "interview")
    v = tracker.record_submission(ACTOR, prep.job, reference="")
    assert v.status == "interview" and v.applied_reference is None and v.applied_via == "form"
    for bad in ({"via": "fax"}, {"applied_at": day.replace(year=2001)}, {"reference": "x" * 201}):
        with pytest.raises(ValidationFailedError):
            tracker.record_submission(ACTOR, prep.job, **bad)  # type: ignore[arg-type]
    with prep.setup.sessions() as s:
        assert len(s.scalars(select(Application)).all()) == 1


def test_greenhouse_payload_is_read_defensively() -> None:
    assert greenhouse_questions(None) == [] and greenhouse_questions({"questions": "x"}) == []
    odd = {"questions": [None, {"label": "A"}, _q("a b'] c", "Bad name"), _q("ok", ""),
                         _q("h", "Hidden", "input_hidden")]}  # fmt: skip
    assert greenhouse_questions(odd) == []


@needs_browser
def test_real_browser_fills_approved_answers_only(
    prep: Prep, tmp_path: Path, sessions: sessionmaker[Session]
) -> None:
    prep.greenhouse()
    prep.save()
    prep.setup.reviewed_resume()
    submitted: list[str] = []
    browser = _real_browser(
        tmp_path, {"https://boards.greenhouse.io/": "greenhouse_questions.html"}, submitted
    )
    svc = prep.setup.service(browser)
    svc.require_approval(prep.service.approved)
    r = prep.service.review(prep.job)
    prep.service.approve(ACTOR, prep.job, r.fingerprint)
    first = svc.start(ACTOR, prep.job)
    for _ in range(100):
        if svc.get(first.id).status not in ("queued", "running"):
            break
        threading.Event().wait(0.2)
    view = svc.get(first.id)
    svc.stop(ACTOR, first.id)
    assert view.status == "ready", view.note
    assert {"What is your notice period?", "Are you legally authorized to work in India?",
            "Willing to relocate?"} <= set(view.filled)  # fmt: skip
    assert "Why Acme?" in view.left_for_you and "Gender" in view.left_for_you
    assert view.left_for_you.count("Gender") == 1
    assert submitted == []


@needs_browser
def test_real_browser_answers_questions_seen_only_on_the_page(prep: Prep, tmp_path: Path) -> None:
    prep.greenhouse()
    prep.save()
    prep.setup.reviewed_resume()
    prep.status = 404  # the questions could not be read beforehand
    browser = _real_browser(
        tmp_path, {"https://boards.greenhouse.io/": "greenhouse_questions.html"}, []
    )
    svc = prep.setup.service(browser)
    svc.require_approval(prep.service.approved)
    prep.service.approve(ACTOR, prep.job, prep.service.review(prep.job).fingerprint)
    first = svc.start(ACTOR, prep.job)
    for _ in range(100):
        if svc.get(first.id).status not in ("queued", "running"):
            break
        threading.Event().wait(0.2)
    view = svc.get(first.id)
    svc.stop(ACTOR, first.id)
    assert {"What is your notice period?", "Are you legally authorized to work in India?",
            "Willing to relocate?"} <= set(view.filled)  # fmt: skip
    assert {"Why Acme?", "Gender"} <= set(view.left_for_you)


# ------------------------------------------------------- applications by email (part 2)

POSTING = (
    "Build payment services in Java. We are hiring now.\n"
    "Send your CV to careers@acme.example with the job title in the subject.\n"
    "Questions about privacy: privacy@acme.example. Our office manager is ravi@acme.example."
)


class FakeGmail:
    def __init__(self, *, drafts: bool) -> None:
        self.can_draft = drafts
        self.saved: list[tuple[bytes, Any]] = []

    def accounts(self) -> list[Any]:
        return [SimpleNamespace(email="me@example.com", can_draft=self.can_draft,
                                status="connected")]  # fmt: skip

    def save_draft(self, actor: Any, raw: bytes, *, replace: Any = None) -> SavedDraft:
        self.saved.append((raw, replace))
        return SavedDraft("d1", 1, "me@example.com")


def _by_email(prep: Prep, gmail: FakeGmail, apply_url: str = "https://acme.example/jobs/7") -> None:
    prep.service = ApplyPrepService(
        prep.setup.sessions, prep.answers, data_dir=prep.setup.data, gmail=gmail,  # type: ignore[arg-type]
        clock=lambda: prep.now,
    )  # fmt: skip
    with transaction(prep.setup.sessions) as s:
        s.execute(update(Job).where(Job.id == prep.job)
                  .values(apply_url=apply_url, description_text=POSTING))  # fmt: skip


def test_email_application_is_reviewed_then_saved_as_a_draft(prep: Prep) -> None:
    gmail = FakeGmail(drafts=True)
    _by_email(prep, gmail)
    prep.setup.reviewed_resume()
    r = prep.service.review(prep.job)
    assert r.route == "email" and r.email is not None and not r.blockers
    assert [a.email for a in r.email.addresses] == ["careers@acme.example"]  # not a person's
    assert "Send your CV to careers@acme.example" in (r.email.addresses[0].context or "")
    assert r.title in r.email.subject and r.company in r.email.body
    assert "My resume is attached." in r.email.body and r.email.accounts == ["me@example.com"]
    with pytest.raises(ValidationFailedError, match="approve this email first"):
        prep.service.save_draft(ACTOR, prep.job)

    for bad in ({"to": "boss@else.example"}, {"subject": "x" * 201}):
        with pytest.raises(ValidationFailedError):
            prep.service.update(ACTOR, prep.job, {"email": bad})
    r = prep.service.update(ACTOR, prep.job, {"email": {
        "subject": "Java role\nBcc: x@evil.example", "body": "Hello,\n\nPlease see my resume."}})  # fmt: skip
    assert r.email is not None and r.email.edited
    prep.service.approve(ACTOR, prep.job, r.fingerprint)
    r = prep.service.save_draft(ACTOR, prep.job)
    assert r.email is not None and r.email.draft_current and r.email.draft_in == "me@example.com"
    msg = message_from_bytes(gmail.saved[0][0], policy=default)
    assert msg["To"] == "careers@acme.example" and msg["Bcc"] is None and msg["From"] is None
    assert msg["Subject"] == "Java role Bcc: x@evil.example"
    files = list(msg.iter_attachments())
    assert [f.get_filename() for f in files] == [r.email.attachment]
    assert files[0].get_content()[:2] == b"PK"  # the real document
    assert "Please see my resume." in msg.get_body().get_content()  # type: ignore[union-attr]
    # Saving a draft is not applying.
    assert TrackerService(prep.setup.sessions).get(prep.job).applied_at is None

    # Changed again: approve again, and the same draft is replaced.
    r = prep.service.update(ACTOR, prep.job, {"email": {"subject": None, "body": None}})
    assert r.email and not r.email.edited and not r.approved and not r.email.draft_current
    prep.service.approve(ACTOR, prep.job, r.fingerprint)
    prep.service.save_draft(ACTOR, prep.job)
    assert gmail.saved[1][1] == (1, "d1")
    with prep.setup.sessions() as s:
        log = json.dumps([e.details for e in s.scalars(select(AuditEvent))], default=str)
    assert "Please see my resume" not in log and "careers@" not in log


def test_reviewed_cover_letter_becomes_the_email(prep: Prep) -> None:
    _by_email(prep, FakeGmail(drafts=False), "mailto:jobs@acme.example?subject=Ref%20JR-7")
    prep.setup.reviewed_resume()
    letter = prep.setup.materials.generate(ACTOR, prep.job, "cover_letter", tailor=False)
    prep.setup.materials.mark_reviewed(ACTOR, letter.id)
    r = prep.service.review(prep.job)
    assert r.email is not None and r.email.to == "jobs@acme.example" and r.email.accounts == []
    assert r.email.subject == "Ref JR-7"  # the link's own wording
    assert r.email.body.startswith("Dear Hiring Team,") and len(r.email.body) > 200
    r = prep.service.update(ACTOR, prep.job, {"cover_letter_id": None})
    assert r.email is not None and len(r.email.body) < 400


def test_no_email_route_without_an_address_or_with_a_form(prep: Prep) -> None:
    gmail = FakeGmail(drafts=True)
    _by_email(prep, gmail)
    prep.setup.reviewed_resume()
    with transaction(prep.setup.sessions) as s:
        s.execute(update(Job).where(Job.id == prep.job).values(description_text="Java."))
    r = prep.service.review(prep.job)
    assert r.route == "manual" and r.email is None
    with pytest.raises(ValidationFailedError, match="by email"):
        prep.service.save_draft(ACTOR, prep.job)
    with pytest.raises(ValidationFailedError, match="by email"):
        prep.service.update(ACTOR, prep.job, {"email": {"subject": "x"}})
    _by_email(prep, gmail, GREENHOUSE)
    r = prep.service.review(prep.job)
    assert r.route == "form" and r.email is None and r.emails == ["careers@acme.example"]
