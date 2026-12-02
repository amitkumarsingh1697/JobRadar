"""Platform alert parsers and the labelling rules learned from the owner's first sync.

The messages are SYNTHETIC: they copy only the layout described from the owner's private
samples (which cells follow which), never a real email's text, names or links.
"""

from __future__ import annotations

from email.message import EmailMessage

import pytest

from jobradar.domain.email import EmailKind, alert_leads, classify, parse_rfc822


def mail(subject: str, sender: str, html: str | None = None, *, plain: str = "",
         bulk: bool = False) -> bytes:  # fmt: skip
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = "owner@example.com"
    msg["Subject"] = subject
    if bulk:
        msg["List-Unsubscribe"] = "<https://example.com/u>"
    if html is not None and not plain:
        msg.set_content(html, subtype="html")
    else:
        msg.set_content(plain or "(no text)")
        if html is not None:
            msg.add_alternative(html, subtype="html")
    return msg.as_bytes()


CUTSHORT = """<html><body><table><tr><td>
<table><tr><td>Hi there, you have an unread message.</td></tr></table>
<table><tr><td>Senior Backend Engineer</td></tr>
<tr><td>at Acme Synthetic via Acme Hiring</td></tr>
<tr><td>Bengaluru, Pune, Remote</td></tr>
<tr><td>7 - 12 yrs</td></tr>
<tr><td>&#8377;40L - &#8377;70L / yr</td></tr></table>
<a href="https://cutshort.io/api/tracking/email-tracking/click?x=1">View full job</a>
<a href="https://cutshort.io/api/tracking/email-tracking/click?x=2">View the message</a>
<span style="display:none">csjobid-start-0123456789abcdef01234567-csjobid-end</span>
</td></tr></table></body></html>"""


def test_cutshort_reminder_gives_one_job_without_tracking_links() -> None:
    parsed = parse_rfc822(mail("Re: Missed message from Acme Synthetic?",
                               "Cutshort <voila@alerts.cutshort.io>", CUTSHORT))  # fmt: skip
    label = classify(parsed)
    assert (label.kind, label.platform) == (EmailKind.JOB_ALERT, "Cutshort")
    [lead] = alert_leads(parsed)
    assert lead.title == "Senior Backend Engineer" and lead.company == "Acme Synthetic"
    assert lead.location == "Bengaluru, Pune, Remote" and lead.experience == "7 - 12 yrs"
    assert lead.salary and "40L" in lead.salary
    assert lead.ref == "cutshort:0123456789abcdef01234567" and lead.url == ""


FOUNDIT = """<html><body><div>We think you are a strong match.</div><table>
<tr><td>Job Title:</td><td>Staff Java Engineer</td></tr>
<tr><td>Skills Required:</td><td>Java, Spring Boot, Kafka</td></tr>
<tr><td>Experience:</td><td>8-14 Years</td></tr>
<tr><td>Location:</td><td>Hyderabad</td></tr></table>
<a href="https://www.foundit.in/rio/autoLogin/seeker/SECRET-TOKEN">Apply Now</a>
</body></html>"""


def test_foundit_invitation_never_keeps_the_sign_in_link() -> None:
    parsed = parse_rfc822(mail("You're invited to apply for the Staff Java Engineer role at "
                               "Beta Synthetic", "foundit <opportunities@foundit.in>", FOUNDIT))  # fmt: skip
    assert classify(parsed).kind == EmailKind.JOB_ALERT
    [lead] = alert_leads(parsed)
    assert (lead.title, lead.company) == ("Staff Java Engineer", "Beta Synthetic")
    assert (lead.experience, lead.location) == ("8-14 Years", "Hyderabad")
    assert "SECRET" not in repr(lead)


@pytest.mark.parametrize("suffix", ["", " - Follow up 1"])
def test_foundit_recruiter_job_with_offer_words_is_not_an_offer(suffix: str) -> None:
    subject = f"Job | Gamma Synthetic | Principal Engineer (10–15 yrs) | Hybrid{suffix}"
    body = "<p>We have a great job offer for you. Reply if interested.</p>"
    parsed = parse_rfc822(mail(subject, "opportunities@foundit.in", body))
    label = classify(parsed)
    assert label.kind != EmailKind.OFFER and label.suggested_status is None
    [lead] = alert_leads(parsed)
    assert (lead.company, lead.title, lead.experience, lead.location) == (
        "Gamma Synthetic", "Principal Engineer", "10–15 yrs", "Hybrid")  # fmt: skip


def card(title: str, company: str, meta: str) -> str:
    return (f"<table><tr><td>{title}</td></tr><tr><td>{company} / 51-200 Employees</td></tr>"
            f"<tr><td>{meta}</td></tr><tr><td>Actively Hiring</td><td>B2B</td></tr>"
            f'<tr><td><a href="https://links.wellfound.com/s/c/tracking/1">Learn More</a>'
            f"</td></tr></table>")  # fmt: skip


def test_wellfound_digest_reads_every_card() -> None:
    html = "<html><body><p>3 new jobs</p>" + "".join([
        card("Backend Engineer", "Delta Synthetic",
             "₹30L–₹45L | Remote, India | 5 years of exp | Full-time"),
        card("Engineering Manager", "Epsilon Synthetic",
             "In office, Bengaluru | 8 years of exp | Full-time"),
        card("Staff Engineer", "Zeta Synthetic", "Hybrid, Pune | Full-time"),
    ]) + "</body></html>"  # fmt: skip
    parsed = parse_rfc822(mail("New jobs: Backend Engineer at Delta Synthetic and 2 more jobs",
                               "team@hi.wellfound.com", html, plain="text version", bulk=True))  # fmt: skip
    assert classify(parsed).kind == EmailKind.JOB_ALERT
    leads = alert_leads(parsed)
    assert [(x.title, x.company) for x in leads] == [
        ("Backend Engineer", "Delta Synthetic"), ("Engineering Manager", "Epsilon Synthetic"),
        ("Staff Engineer", "Zeta Synthetic")]  # fmt: skip
    assert leads[0].salary == "₹30L–₹45L" and leads[0].location == "Remote, India"
    assert leads[0].experience == "5 years of exp" and leads[1].salary is None
    assert leads[2].location == "Hybrid, Pune" and all(x.url == "" for x in leads)


def test_naukri_referral_is_recruiter_outreach() -> None:
    parsed = parse_rfc822(mail("RE: Eta Synthetic Profile Referred !!",
                               "Some Recruiter <some.recruiter.1@naukri.com>",
                               "<p>Your profile has been referred for a role.</p>"))  # fmt: skip
    label = classify(parsed)
    assert label.kind == EmailKind.RECRUITER and label.suggested_status is None


@pytest.mark.parametrize(
    ("subject", "sender", "body"),
    [
        ("10+ NEW Remote Writing Jobs", "writer+jobs@substack.com",
         "Tips for your next video interview"),
        ("2 hours left: my free book", "writer@substack.com", "My interview with you all"),
        ("Next step toward a contract: coding test", "handshake@g.joinhandshake.com",
         "Complete the coding assessment to join"),
        ("Your tryout for an engineering contract", "handshake@g.joinhandshake.com",
         "Start your online assessment"),
    ],
)  # fmt: skip
def test_newsletters_and_job_board_marketing_never_suggest_a_status(
    subject: str, sender: str, body: str
) -> None:
    label = classify(parse_rfc822(mail(subject, sender, f"<p>{body}</p>", bulk=True)))
    assert label.suggested_status is None


def test_ats_mail_still_counts_even_when_bulk() -> None:
    raw = mail("Update on your application", "noreply@darwinbox.in",
               "<p>We regret to inform you.</p>", bulk=True)  # fmt: skip
    assert classify(parse_rfc822(raw)).kind == EmailKind.REJECTION


def test_direct_employer_mail_without_bulk_headers_still_counts() -> None:
    raw = mail("Interview invitation", "Theta Synthetic Hiring Team <jobs@theta.example>",
               "<p>We would like to invite you to an interview.</p>")  # fmt: skip
    assert classify(parse_rfc822(raw)).kind == EmailKind.INTERVIEW


def test_unknown_platform_layout_falls_back_to_title_links() -> None:
    html = '<a href="https://www.wellfound.com/jobs/1">Platform Engineer</a>'
    parsed = parse_rfc822(mail("New jobs for you", "team@hi.wellfound.com", html))
    assert [x.title for x in alert_leads(parsed)] == ["Platform Engineer"]


def test_lines_ignore_scripts_and_invisible_characters() -> None:
    html = (
        "<style>.x{}</style><table><tr><td>A\u200b\u200bB</td><td><script>alert(1)"
        "</script>C</td></tr></table>"
    )
    parsed = parse_rfc822(mail("x", "a@b.example", html))
    assert "A B" in parsed.lines and "C" in parsed.lines
    assert not any("alert" in x for x in parsed.lines)
