"""JR-P1-02: new categories and when an email may change the tracker by itself."""

from __future__ import annotations

from email.message import EmailMessage as Mime

import pytest

from jobradar.domain.email import EmailKind, classify, parse_rfc822, route


def _parsed(subject: str, body: str, sender: str = "Acme <jobs@acme-synthetic.com>",
            bulk: bool = False):  # fmt: skip
    m = Mime()
    m["From"], m["To"], m["Subject"] = sender, "me@example.com", subject
    if bulk:
        m["List-Unsubscribe"] = "<mailto:x@example.com>"
    m.set_content(body)
    return parse_rfc822(m.as_bytes())


@pytest.mark.parametrize(
    ("subject", "body", "kind"),
    [
        ("Quick question", "Could you share your current CTC and notice period?", "info_request"),
        ("Hello", "Please send us your updated resume.", "info_request"),
        ("Update", "The position has been put on hold.", "position_closed"),
        ("Update", "This role is no longer available.", "position_closed"),
        ("Weekly digest", "Ten tips for interviews.", "promotional"),
    ],
)
def test_new_categories(subject: str, body: str, kind: str) -> None:
    parsed = _parsed(subject, body, bulk=kind == "promotional")
    assert classify(parsed).kind.value == kind


def test_a_rejection_still_beats_a_closed_role() -> None:
    p = _parsed("Your application", "We regret to inform you the position has been filled.")
    assert classify(p).kind == EmailKind.REJECTION


@pytest.mark.parametrize(
    ("kind", "confidence", "matched", "current", "auto", "review"),
    [
        (EmailKind.APPLICATION_RECEIVED, "high", True, None, "applied", False),
        (EmailKind.APPLICATION_RECEIVED, "high", True, "applied", None, False),  # already
        (EmailKind.APPLICATION_RECEIVED, "high", True, "interview", None, True),  # backwards
        (EmailKind.APPLICATION_RECEIVED, "medium", True, None, None, True),
        (EmailKind.APPLICATION_RECEIVED, "high", False, None, None, True),  # no job
        (EmailKind.INTERVIEW, "high", True, "applied", "interview", False),
        (EmailKind.REJECTION, "high", True, "interview", "rejected", False),
        (EmailKind.INTERVIEW, "high", True, "rejected", None, True),  # out of an ended state
        (EmailKind.OFFER, "high", True, "interview", None, True),  # offers: always you
        (EmailKind.POSITION_CLOSED, "high", True, "applied", "closed", False),
        (EmailKind.JOB_ALERT, "high", False, None, None, False),
    ],
)
def test_route(
    kind: EmailKind, confidence: str, matched: bool, current: str | None,
    auto: str | None, review: bool,
) -> None:  # fmt: skip
    r = route(kind, confidence, job_matched=matched, current=current)
    assert (r.apply_status, r.needs_review) == (auto, review)


def test_actions() -> None:
    for kind in (EmailKind.INTERVIEW, EmailKind.ASSESSMENT, EmailKind.OFFER,
                 EmailKind.INFO_REQUEST, EmailKind.RECRUITER):  # fmt: skip
        assert route(kind, "low", job_matched=False, current=None).needs_action
    for kind in (EmailKind.REJECTION, EmailKind.JOB_ALERT, EmailKind.APPLICATION_RECEIVED):
        assert not route(kind, "high", job_matched=True, current=None).needs_action
