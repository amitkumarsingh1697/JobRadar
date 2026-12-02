"""Apply assist rules (Phase 8): which pages may be opened and what is filled."""

from __future__ import annotations

import pytest

from jobradar.domain.apply_assist import (
    AssistRefused,
    Ats,
    Contact,
    FieldKind,
    blocker_in,
    fill_plan,
    looks_like_submit,
    split_name,
    target_for,
)

CONTACT = Contact(
    name="Asha Example",
    email="asha@example.org",
    phone="+91-90000-00000",
    location="Pune, India",
    links={"GitHub": "https://github.com/example", "LinkedIn": "https://www.linkedin.com/in/x"},
)


@pytest.mark.parametrize(
    ("url", "ats", "form"),
    [
        (
            "https://jobs.lever.co/acme/1111-2222",
            Ats.LEVER,
            "https://jobs.lever.co/acme/1111-2222/apply",
        ),
        (
            "https://jobs.lever.co/acme/1111-2222/apply?lever-source=x",
            Ats.LEVER,
            "https://jobs.lever.co/acme/1111-2222/apply",
        ),
        (
            "https://jobs.ashbyhq.com/acme/abcd-ef",
            Ats.ASHBY,
            "https://jobs.ashbyhq.com/acme/abcd-ef/application",
        ),
        (
            "https://boards.greenhouse.io/acme/jobs/123?gh_src=a",
            Ats.GREENHOUSE,
            "https://boards.greenhouse.io/acme/jobs/123?gh_src=a",
        ),
        (
            "https://job-boards.greenhouse.io/acme/jobs/123",
            Ats.GREENHOUSE,
            "https://job-boards.greenhouse.io/acme/jobs/123",
        ),
        (
            "https://JOBS.LEVER.CO./acme/1111",
            Ats.LEVER,
            "https://jobs.lever.co/acme/1111/apply",
        ),
    ],
)
def test_supported_forms(url: str, ats: Ats, form: str) -> None:
    target = target_for(url)
    assert target.ats is ats and target.form_url == form


@pytest.mark.parametrize(
    ("url", "why"),
    [
        ("https://www.linkedin.com/jobs/view/1", "LinkedIn"),
        ("https://in.linkedin.com/jobs/view/1", "LinkedIn"),
        ("https://www.naukri.com/job-listings-x", "Naukri"),
        ("https://in.indeed.com/viewjob?jk=1", "Indeed"),
        ("https://www.instahyre.com/job-1", "Instahyre"),
        ("https://acme.wd5.myworkdayjobs.com/x/job/1", "Workday"),
        ("https://careers.acme.com/jobs/1", "not a supported application form"),
        ("https://jobs.lever.co.evil.com/acme/1", "not a supported application form"),
        ("http://jobs.lever.co/acme/1", "https"),
        ("https://user:pw@jobs.lever.co/acme/1", "credentials"),
        ("https://jobs.lever.co:8443/acme/1", "unusual port"),
        ("https://jobs.lever.co/acme", "single job"),
        ("https://jobs.ashbyhq.com/acme", "single job"),
        ("https://boards.greenhouse.io/acme", "single job"),
        ("javascript:alert(1)", "no application link"),
        ("manual:abc", "no application link"),
        ("", "no application link"),
        (None, "no application link"),
    ],
)
def test_refused_pages_say_why(url: str | None, why: str) -> None:
    with pytest.raises(AssistRefused, match=why):
        target_for(url)


def test_fill_plan_has_identity_links_and_documents_only() -> None:
    plan = fill_plan(target_for("https://jobs.lever.co/acme/1"), CONTACT, "/r.docx", "/c.docx")
    keys = [f.key for f in plan.fields]
    assert keys == [
        "resume",
        "name",
        "email",
        "phone",
        "location",
        "linkedin",
        "github",
        "cover_letter",
    ]
    assert {f.key for f in plan.fields if f.kind is FieldKind.FILE} == {"resume", "cover_letter"}
    assert plan.skipped == ("Website",)
    # Nothing in a plan can press a button: there is no submit step at all.
    assert not any("submit" in s.lower() for f in plan.fields for s in f.selectors)


def test_greenhouse_plan_splits_the_name_and_skips_what_is_missing() -> None:
    contact = Contact(name="Asha Example", email="a@example.org")
    plan = fill_plan(target_for("https://boards.greenhouse.io/a/jobs/1"), contact, "/r", None)
    values = {f.key: f.value for f in plan.fields}
    assert values["first_name"] == "Asha" and values["last_name"] == "Example"
    assert set(plan.skipped) == {"Phone", "Cover letter", "LinkedIn", "GitHub", "Website"}


def test_contact_from_profile() -> None:
    contact = Contact.from_profile(
        {
            "name": " Asha Example ",
            "email": "asha@example.org",
            "links": {"GitHub": "https://github.com/x", "Bad": "javascript:alert(1)"},
        }
    )
    assert contact.name == "Asha Example" and contact.links == {"GitHub": "https://github.com/x"}
    with pytest.raises(AssistRefused, match="contact name and email"):
        Contact.from_profile({"name": "Asha"})


def test_split_name() -> None:
    assert split_name("Asha") == ("Asha", "")
    assert split_name("Mary Ann Example") == ("Mary Ann", "Example")


@pytest.mark.parametrize(
    ("text", "blocked"),
    [
        ("Please complete the CAPTCHA to continue", True),
        ("I'm not a robot", True),
        ("Verify you are human", True),
        ("Sign in to apply", True),
        ("This site is protected by reCAPTCHA and the Google Privacy Policy.", False),
        ("Apply for this job. First name. Email.", False),
    ],
)
def test_blockers(text: str, blocked: bool) -> None:
    assert (blocker_in(text) is not None) is blocked


def test_submit_hint() -> None:
    assert looks_like_submit("Submit application")
    assert looks_like_submit("Submit")
    assert not looks_like_submit("Upload file")
