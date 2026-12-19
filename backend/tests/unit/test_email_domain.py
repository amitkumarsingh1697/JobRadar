"""Reading job email: parsing, labels with evidence, alert leads, redaction.

Every message here is SYNTHETIC, written for these tests. None is copied from a real
mailbox or imitates a real platform's layout; platform parsers are tested separately
once the owner's redacted samples exist (TEST_STRATEGY.md).
"""

from __future__ import annotations

from email.message import EmailMessage

import pytest

from jobradar.domain.email import (
    MAX_LEADS,
    MAX_RAW_BYTES,
    EmailKind,
    EmailParseError,
    alert_leads,
    classify,
    company_hint,
    excerpt,
    parse_rfc822,
    platform_for,
    role_hint,
)


def make(
    subject: str,
    body: str = "",
    *,
    sender: str = "Acme Hiring Team <no-reply@acme.example>",
    html: str | None = None,
    bulk: bool = False,
    date: str | None = "Tue, 01 Dec 2026 10:00:00 +0530",
    attachment: bytes | None = None,
) -> bytes:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "owner@example.com"
    msg["Subject"] = subject
    msg["Message-ID"] = "<synthetic-1@example.com>"
    if date:
        msg["Date"] = date
    if bulk:
        msg["List-Unsubscribe"] = "<https://example.com/unsub>"
    msg.set_content(body or "(no text)")
    if html is not None:
        msg.add_alternative(html, subtype="html")
    if attachment is not None:
        msg.add_attachment(attachment, maintype="application", subtype="pdf", filename="a.pdf")
    return msg.as_bytes()


# ------------------------------------------------------------------ parsing


def test_parse_basic_fields() -> None:
    p = parse_rfc822(make("Hello", "Body text"))
    assert p.sender_name == "Acme Hiring Team"
    assert p.sender_address == "no-reply@acme.example"
    assert p.sender_domain == "acme.example"
    assert p.subject == "Hello"
    assert p.sent_at is not None and p.sent_at.utcoffset().total_seconds() == 0  # type: ignore[union-attr]
    assert p.text == "Body text"
    assert not p.is_bulk


def test_html_only_message_is_reduced_to_text_without_scripts() -> None:
    msg = EmailMessage()
    msg["From"] = "x@acme.example"
    msg["Subject"] = "Hi"
    msg.set_content("<p>Hello <b>there</b></p><script>alert(1)</script>", subtype="html")
    p = parse_rfc822(msg.as_bytes())
    assert "Hello there" in p.text and "alert" not in p.text


def test_attachments_are_ignored() -> None:
    p = parse_rfc822(make("Docs", "See attached", attachment=b"%PDF-1.4 secret"))
    assert "PDF" not in p.text and p.text == "See attached"


def test_bad_sender_and_missing_date() -> None:
    p = parse_rfc822(make("x", "y", sender="not an address", date=None))
    assert p.sender_address == "" and p.sender_domain == "" and p.sent_at is None


def test_control_characters_are_stripped_from_headers() -> None:
    raw = b"From: a@b.example\r\nSubject: Hi\x07 there\r\n\r\nbody"
    p = parse_rfc822(raw)
    assert "\x07" not in p.subject and p.subject.startswith("Hi")


@pytest.mark.parametrize(
    "raw", [b"", b"\x00\x01\x02", b"garbage without headers", b"Subject: only\r\n\r\n"]
)
def test_hostile_or_empty_input_never_crashes(raw: bytes) -> None:
    p = parse_rfc822(raw)
    assert isinstance(p.text, str)


def test_oversized_message_is_refused() -> None:
    with pytest.raises(EmailParseError):
        parse_rfc822(b"x" * (MAX_RAW_BYTES + 1))


def test_bulk_header_is_detected() -> None:
    assert parse_rfc822(make("News", "x", bulk=True)).is_bulk


def test_links_keep_anchor_text_and_drop_noise() -> None:
    html = (
        '<a href="https://jobs.example/view/1?utm_source=mail">Senior Java Engineer</a>'
        '<a href="https://jobs.example/view/1">View job</a>'
        '<a href="https://example.com/unsubscribe?u=1">Unsubscribe</a>'
        '<a href="mailto:x@y.z">mail</a><a href="javascript:alert(1)">x</a>'
        '<img src="https://t.example/pixel.gif">'
    )
    p = parse_rfc822(make("Jobs", "text", html=html))
    urls = [link.url for link in p.links]
    assert len(urls) == 1 and urls[0].startswith("https://jobs.example/view/1")
    assert p.links[0].text == "Senior Java Engineer"  # the first, named anchor wins


def test_plain_text_urls_are_found() -> None:
    p = parse_rfc822(make("x", "Apply at https://careers.acme.example/jobs/42. Thanks"))
    assert [link.url for link in p.links] == ["https://careers.acme.example/jobs/42"]


# ---------------------------------------------------------- classification


@pytest.mark.parametrize(
    ("subject", "body", "kind"),
    [
        ("Thank you for applying to Acme", "We have received your application.",
         EmailKind.APPLICATION_RECEIVED),
        ("Your application at Acme", "Unfortunately we have decided to move forward with "
         "other candidates.", EmailKind.REJECTION),
        ("Update", "We regret to inform you that the position has been filled.",
         EmailKind.REJECTION),
        ("Interview invitation: Backend Engineer", "Please share your availability.",
         EmailKind.INTERVIEW),
        ("Next steps", "We'd like to invite you to a technical interview next week.",
         EmailKind.INTERVIEW),
        ("Acme coding assessment", "Please complete the online assessment within 3 days.",
         EmailKind.ASSESSMENT),
        ("Good news", "We are pleased to offer you the role. Your offer letter is attached.",
         EmailKind.OFFER),
    ],
)  # fmt: skip
def test_reply_kinds(subject: str, body: str, kind: EmailKind) -> None:
    label = classify(parse_rfc822(make(subject, body)))
    assert label.kind == kind
    assert label.evidence, "every label keeps the phrase that caused it"


def test_rejection_beats_thank_you_for_applying() -> None:
    body = "Thank you for applying. Unfortunately, we will not be moving forward."
    assert classify(parse_rfc822(make("Your application", body))).kind == EmailKind.REJECTION


def test_interview_beats_assessment_and_offer_beats_all() -> None:
    body = "We'd like to schedule an interview. Before that, a coding challenge."
    assert classify(parse_rfc822(make("Hi", body))).kind == EmailKind.INTERVIEW
    body = "Offer letter attached. Unfortunately the start date moved."
    assert classify(parse_rfc822(make("Hi", body))).kind == EmailKind.OFFER


def test_suggested_status_maps_to_tracker_states() -> None:
    label = classify(parse_rfc822(make("Interview invitation", "x")))
    assert label.suggested_status == "interview"
    assert classify(parse_rfc822(make("Hello", "Lunch on Friday?"))).suggested_status is None


def test_confidence_high_in_subject_medium_in_body_low_when_bulk() -> None:
    assert classify(parse_rfc822(make("Interview invitation", "x"))).confidence == "high"
    assert classify(parse_rfc822(make("Hi", "phone screen tomorrow?"))).confidence == "medium"
    bulk = classify(parse_rfc822(make("Webinar", "Ace your technical interview!", bulk=True)))
    assert bulk.confidence == "low"


def test_ats_sender_raises_confidence_and_names_the_ats() -> None:
    raw = make(
        "Update on your application", "Unfortunately we are not moving forward.",
        sender="Acme <no-reply@greenhouse.io>",
    )  # fmt: skip
    label = classify(parse_rfc822(raw))
    assert label.kind == EmailKind.REJECTION and label.confidence == "high"
    assert label.platform == "Greenhouse" and "sent through Greenhouse" in label.evidence
    assert label.company_hint == "Acme"


def test_job_alert_from_alert_sender() -> None:
    raw = make("New jobs for you: Java Lead", "5 new jobs matching your alert",
               sender="Jobs <alerts@mail.naukri.com>")  # fmt: skip
    label = classify(parse_rfc822(raw))
    assert label.kind == EmailKind.JOB_ALERT and label.platform == "Naukri"
    assert label.suggested_status is None


def test_alert_sender_without_alert_words_is_still_an_alert_with_medium_confidence() -> None:
    raw = make("Your weekly digest", "Hello", sender="x@linkedin.com")
    label = classify(parse_rfc822(raw))
    assert (label.kind, label.confidence) == (EmailKind.JOB_ALERT, "medium")


def test_recruiter_outreach() -> None:
    raw = make("Opportunity", "I came across your profile and would you be open to a chat?",
               sender="Priya <priya@talentco.example>")  # fmt: skip
    assert classify(parse_rfc822(raw)).kind == EmailKind.RECRUITER


@pytest.mark.parametrize(
    ("subject", "body"),
    [
        ("Your order has shipped", "Track your parcel."),
        ("Lunch?", "Are you free on Friday?"),
        ("Bank statement", "Your statement is ready."),
        ("", ""),
    ],
)
def test_unrelated_mail_is_other(subject: str, body: str) -> None:
    label = classify(parse_rfc822(make(subject, body, sender="x@shop.example")))
    assert label.kind == EmailKind.OTHER and label.suggested_status is None


def test_assessment_platform_sender() -> None:
    raw = make("Invitation", "Hello", sender="noreply@hackerrank.com")
    assert classify(parse_rfc822(raw)).kind == EmailKind.ASSESSMENT


def test_platform_for_matches_subdomains_only_on_label_boundary() -> None:
    table = {"lever.co": "Lever"}
    assert platform_for("hire.lever.co", table) == "Lever"
    assert platform_for("lever.co", table) == "Lever"
    assert platform_for("notlever.co", table) is None
    assert platform_for("lever.co.evil.example", table) is None


# -------------------------------------------------------------------- hints


@pytest.mark.parametrize(
    ("sender", "subject", "expected"),
    [
        ("Acme Hiring Team <a@acme.example>", "Hi", "Acme"),
        ("Globex Talent Acquisition <a@g.example>", "Hi", "Globex"),
        ("no-reply <a@x.example>", "Thank you for applying to Initech!", "Initech"),
        ("no-reply <a@x.example>", "Hello there", None),
    ],
)
def test_company_hint(sender: str, subject: str, expected: str | None) -> None:
    assert company_hint(parse_rfc822(make(subject, "x", sender=sender)), None) == expected


def test_role_hint() -> None:
    assert role_hint("Regarding the Senior Backend Engineer role") == "Senior Backend Engineer"
    assert role_hint("Hello") is None


# -------------------------------------------------------------------- leads


def test_alert_leads_keep_title_like_anchors_only() -> None:
    html = (
        '<a href="https://jobs.example/1">Senior Java Engineer</a>'
        '<a href="https://jobs.example/2">Engineering Manager - Platform</a>'
        '<a href="https://jobs.example/3">See all jobs</a>'
        '<a href="https://jobs.example/4">Acme Corp</a>'
        '<a href="https://jobs.example/5">' + "word " * 30 + "engineer</a>"
    )
    leads = alert_leads(parse_rfc822(make("Jobs for you", "x", html=html)))
    assert [lead.title for lead in leads] == [
        "Senior Java Engineer", "Engineering Manager - Platform",
    ]  # fmt: skip


def test_alert_leads_are_capped() -> None:
    html = "".join(f'<a href="https://jobs.example/{i}">Engineer {i}</a>' for i in range(200))
    assert len(alert_leads(parse_rfc822(make("Jobs", "x", html=html)))) == MAX_LEADS


# ---------------------------------------------------------------- redaction


def test_excerpt_redacts_contact_details_and_links() -> None:
    text = "Call me on +91 98765 43210 or mail hr@acme.example. Apply: https://acme.example/x"
    out = excerpt(text)
    assert "98765" not in out and "hr@acme" not in out and "https://" not in out
    assert "[phone]" in out and "[email]" in out and "[link]" in out


def test_excerpt_is_bounded() -> None:
    assert len(excerpt("a" * 10_000, 100)) == 100


@pytest.mark.parametrize(
    ("sender", "platform"),
    [
        ("Deloitte Careers <deloitte@myworkday.com>", "Workday"),
        ("Morgan Stanley <noreply@eightfold.ai>", "Eightfold"),
        ("KPMG Careers <no-reply@ejgk.fa.em2.oraclecloud.com>", "Oracle Recruiting"),
        ("Amazon Jobs <no-reply@amazon.jobs>", "Amazon careers"),
    ],
)
def test_careers_site_job_alert_is_an_alert_not_an_application_update(
    sender: str, platform: str
) -> None:
    raw = make("Job Alert: 3 new jobs match HR, India", "New jobs matching your alert",
               sender=sender)  # fmt: skip
    label = classify(parse_rfc822(raw))
    assert (label.kind, label.platform) == (EmailKind.JOB_ALERT, platform)
    assert label.suggested_status is None


def test_ats_mail_without_alert_words_is_still_about_an_application() -> None:
    raw = make("Update on your application", "Unfortunately we are not moving forward.",
               sender="Deloitte <deloitte@myworkday.com>")  # fmt: skip
    assert classify(parse_rfc822(raw)).kind == EmailKind.REJECTION


def test_alert_leads_keep_hr_and_people_titles() -> None:
    html = (
        '<a href="https://jobs.example/1">HR Executive</a>'
        '<a href="https://jobs.example/2">Talent Acquisition Partner</a>'
        '<a href="https://jobs.example/3">Recruiter - Campus Hiring</a>'
        '<a href="https://jobs.example/4">HR Operations Associate</a>'
        '<a href="https://jobs.example/5">Manage your alerts</a>'
    )
    leads = alert_leads(parse_rfc822(make("Job alert", "x", html=html)))
    assert [lead.title for lead in leads] == [
        "HR Executive", "Talent Acquisition Partner", "Recruiter - Campus Hiring",
        "HR Operations Associate",
    ]  # fmt: skip
