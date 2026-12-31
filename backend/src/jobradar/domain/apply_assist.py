"""Apply assist (Phase 8): which application pages may be opened and what may be filled.

Rules (spec §8 and rule 8), enforced here so every interface behaves the same:
- Off by default. The owner turns it on and then starts each assist by hand.
- Only company application forms on Greenhouse, Lever and Ashby. Every other site,
  including LinkedIn, Naukri, Indeed and Instahyre whose terms forbid automation, is
  refused with a reason.
- Only identity fields, links, the resume and cover letter the owner reviewed, and answers
  the owner saved are filled, and only after the owner approved every value on the review
  page (JR-P3-01). A question without such an answer is left for the owner.
- Nothing is ever submitted: a fill plan has no submit step, and the browser adapter
  has no code that presses a submit control. The owner checks the page and submits.
- A CAPTCHA, a sign-in wall or any other access control stops the assist; it is never
  bypassed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from jobradar.domain.answers import Answer


class Ats(StrEnum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"


class AssistStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    READY = "ready"  # form filled, window open, waiting for the owner
    NEEDS_YOU = "needs_you"  # CAPTCHA, sign-in or an unknown form: the owner takes over
    CLOSED = "closed"  # the owner closed the window (or it timed out)
    FAILED = "failed"


ACTIVE_STATUSES = frozenset({AssistStatus.QUEUED, AssistStatus.RUNNING, AssistStatus.READY})

# Hosts whose public application forms apply assist may open, by ATS.
ALLOWED_HOSTS: dict[str, Ats] = {
    "boards.greenhouse.io": Ats.GREENHOUSE,
    "job-boards.greenhouse.io": Ats.GREENHOUSE,
    "job-boards.eu.greenhouse.io": Ats.GREENHOUSE,
    "jobs.lever.co": Ats.LEVER,
    "jobs.eu.lever.co": Ats.LEVER,
    "jobs.ashbyhq.com": Ats.ASHBY,
}

# Sites whose terms of use forbid automated access. Named so the refusal says why.
PROHIBITED_DOMAINS: dict[str, str] = {
    "linkedin.com": "LinkedIn",
    "naukri.com": "Naukri",
    "indeed.com": "Indeed",
    "indeed.co.in": "Indeed",
    "instahyre.com": "Instahyre",
    "glassdoor.com": "Glassdoor",
    "glassdoor.co.in": "Glassdoor",
    "wellfound.com": "Wellfound",
    "angel.co": "Wellfound",
    "foundit.in": "foundit",
    "monster.com": "Monster",
    "hirist.tech": "hirist",
    "iimjobs.com": "iimjobs",
    "cutshort.io": "Cutshort",
    "workday.com": "Workday",
    "myworkdayjobs.com": "Workday",
}


class AssistRefused(ValueError):
    """The page may not be opened by apply assist; the message says why."""


@dataclass(frozen=True, slots=True)
class Target:
    ats: Ats
    form_url: str


def _domain_matches(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def target_for(url: str | None) -> Target:
    """The application form to open for a job's apply URL, or AssistRefused."""
    if not url or not url.strip():
        raise AssistRefused("this job has no application link")
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().rstrip(".")
    if parts.scheme not in ("http", "https") or not host:
        raise AssistRefused("this job has no application link")
    if parts.scheme != "https":
        raise AssistRefused("the application link is not an https address")
    if parts.username or parts.password or parts.port not in (None, 443):
        raise AssistRefused("the application link has credentials or an unusual port")
    for domain, name in PROHIBITED_DOMAINS.items():
        if _domain_matches(host, domain):
            raise AssistRefused(
                f"{name}'s terms do not allow automated tools, so apply assist never opens it"
            )
    ats = ALLOWED_HOSTS.get(host)
    if ats is None:
        raise AssistRefused(
            f"{host} is not a supported application form (only Greenhouse, Lever and Ashby)"
        )
    segments = [s for s in parts.path.split("/") if s]
    if ats is Ats.LEVER:
        # jobs.lever.co/<company>/<posting id>[/apply]
        if len(segments) < 2:
            raise AssistRefused("the Lever link does not point at a single job")
        path = "/" + "/".join([*segments[:2], "apply"])
    elif ats is Ats.ASHBY:
        # jobs.ashbyhq.com/<company>/<posting id>[/application]
        if len(segments) < 2:
            raise AssistRefused("the Ashby link does not point at a single job")
        path = "/" + "/".join([*segments[:2], "application"])
    else:
        # boards.greenhouse.io/<company>/jobs/<id>; the form is on the job page.
        if "jobs" not in segments and "gh_jid" not in parts.query:
            raise AssistRefused("the Greenhouse link does not point at a single job")
        path = parts.path or "/"
    query = parts.query if ats is Ats.GREENHOUSE else ""
    return Target(ats, urlunsplit(("https", host, path, query, "")))


# ---------------------------------------------------------------- what to fill


class FieldKind(StrEnum):
    TEXT = "text"
    FILE = "file"
    CHOICE = "choice"  # one of the options the form lists


@dataclass(frozen=True, slots=True)
class FieldFill:
    """One field to fill. ``selectors`` are tried in order; ``labels`` are matched against
    the visible label text when no selector matches."""

    key: str
    label: str
    value: str
    kind: FieldKind = FieldKind.TEXT
    selectors: tuple[str, ...] = ()
    labels: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FillPlan:
    target: Target
    fields: tuple[FieldFill, ...]
    skipped: tuple[str, ...] = ()  # profile details the form wants but we don't have
    # Approved answers for questions only seen once the form is open (Lever, Ashby).
    if_asked: tuple[Answer, ...] = ()
    job_countries: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Contact:
    name: str
    email: str
    phone: str | None = None
    location: str | None = None
    links: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_profile(cls, contact: dict[str, Any]) -> Contact:
        name = str(contact.get("name") or "").strip()
        email = str(contact.get("email") or "").strip()
        if not name or not email:
            raise AssistRefused("the approved profile needs a contact name and email")
        raw_links = contact.get("links") or {}
        links = {
            str(k).strip(): str(v).strip()
            for k, v in (raw_links.items() if isinstance(raw_links, dict) else [])
            if str(v).strip().startswith("https://")
        }
        return cls(
            name=name,
            email=email,
            phone=(str(contact.get("phone")).strip() or None) if contact.get("phone") else None,
            location=(str(contact.get("location")).strip() or None)
            if contact.get("location")
            else None,
            links=links,
        )


def split_name(name: str) -> tuple[str, str]:
    parts = name.split()
    if len(parts) == 1:
        return parts[0], ""
    return " ".join(parts[:-1]), parts[-1]


def _link(contact: Contact, *names: str) -> str | None:
    wanted = {n.lower() for n in names}
    for key, value in contact.links.items():
        if key.lower() in wanted:
            return value
    host_hint = {"linkedin": "linkedin.com", "github": "github.com"}
    for n in names:
        hint = host_hint.get(n.lower())
        if hint:
            for value in contact.links.values():
                if hint in value:
                    return value
    return None


def _website(contact: Contact) -> str | None:
    named = _link(contact, "website", "portfolio", "site", "blog", "homepage")
    if named:
        return named
    for value in contact.links.values():
        if "linkedin.com" not in value and "github.com" not in value:
            return value
    return None


def fill_plan(
    target: Target, contact: Contact, resume_path: str, cover_letter_path: str | None
) -> FillPlan:
    first, last = split_name(contact.name)
    linkedin = _link(contact, "linkedin")
    github = _link(contact, "github")
    website = _website(contact)
    fields: list[FieldFill] = []
    skipped: list[str] = []

    def add(
        key: str,
        label: str,
        value: str | None,
        sel: tuple[str, ...],
        lab: tuple[str, ...],
        kind: FieldKind = FieldKind.TEXT,
    ) -> None:
        if value:
            fields.append(FieldFill(key, label, value, kind, sel, lab))
        else:
            skipped.append(label)

    if target.ats is Ats.GREENHOUSE:
        add("first_name", "First name", first, ("#first_name",), ("first name",))
        add("last_name", "Last name", last, ("#last_name",), ("last name",))
        add("email", "Email", contact.email, ("#email",), ("email",))
        add("phone", "Phone", contact.phone, ("#phone",), ("phone",))
        add(
            "resume",
            "Resume",
            resume_path,
            (
                "input[type=file]#resume",
                "#resume_fieldset input[type=file]",
                "input[type=file][id*=resume]",
            ),
            ("resume", "resume/cv"),
            FieldKind.FILE,
        )
        add(
            "cover_letter",
            "Cover letter",
            cover_letter_path,
            (
                "input[type=file]#cover_letter",
                "#cover_letter_fieldset input[type=file]",
                "input[type=file][id*=cover]",
            ),
            ("cover letter",),
            FieldKind.FILE,
        )
        add("linkedin", "LinkedIn", linkedin, (), ("linkedin profile", "linkedin"))
        add("github", "GitHub", github, (), ("github",))
        add("website", "Website", website, (), ("website", "portfolio"))
    elif target.ats is Ats.LEVER:
        add(
            "resume",
            "Resume",
            resume_path,
            ("input[type=file][name=resume]",),
            ("resume/cv", "resume"),
            FieldKind.FILE,
        )
        add("name", "Full name", contact.name, ("input[name=name]",), ("full name",))
        add("email", "Email", contact.email, ("input[name=email]",), ("email",))
        add("phone", "Phone", contact.phone, ("input[name=phone]",), ("phone",))
        add(
            "location",
            "Current location",
            contact.location,
            ("input[name=location]",),
            ("current location",),
        )
        add("linkedin", "LinkedIn", linkedin, ("input[name='urls[LinkedIn]']",), ("linkedin",))
        add("github", "GitHub", github, ("input[name='urls[GitHub]']",), ("github",))
        add(
            "website",
            "Website",
            website,
            ("input[name='urls[Portfolio]']", "input[name='urls[Other]']"),
            ("portfolio", "website"),
        )
        add(
            "cover_letter", "Cover letter", cover_letter_path, (), ("cover letter",), FieldKind.FILE
        )
    else:  # Ashby
        add("name", "Name", contact.name, ("input[name=_systemfield_name]",), ("name",))
        add("email", "Email", contact.email, ("input[name=_systemfield_email]",), ("email",))
        add(
            "resume",
            "Resume",
            resume_path,
            (
                "input[type=file][id=_systemfield_resume]",
                "input[type=file][name=_systemfield_resume]",
            ),
            ("resume",),
            FieldKind.FILE,
        )
        add("phone", "Phone", contact.phone, (), ("phone", "phone number"))
        add("linkedin", "LinkedIn", linkedin, (), ("linkedin", "linkedin profile"))
        add("github", "GitHub", github, (), ("github",))
        add("website", "Website", website, (), ("website", "portfolio"))
        add(
            "cover_letter", "Cover letter", cover_letter_path, (), ("cover letter",), FieldKind.FILE
        )
    return FillPlan(target, tuple(fields), tuple(skipped))


# ------------------------------------------------- questions a Greenhouse form asks

_GH_FIELD = re.compile(r"^[A-Za-z0-9_]{1,80}$")
_GH_IDENTITY = frozenset({"first_name", "last_name", "email", "phone", "resume", "resume_text",
                          "cover_letter", "cover_letter_text", "location"})  # fmt: skip
MAX_QUESTIONS = 60


def greenhouse_ref(target: Target) -> tuple[str, str] | None:
    """(board, job id) of a Greenhouse form, to read its questions from the public API."""
    parts = urlsplit(target.form_url)
    if target.ats is not Ats.GREENHOUSE or ".eu." in (parts.hostname or ""):
        return None
    m = re.fullmatch(r"/([A-Za-z0-9_-]{1,80})/jobs/(\d{1,20})/?", parts.path)
    return (m.group(1), m.group(2)) if m else None


def greenhouse_questions(payload: Any) -> list[dict[str, Any]]:
    """The form's own questions as [{key, question, required, kind, options}]. ``kind`` is
    text, choice, or other (files, several choices): those stay with the owner."""
    out: list[dict[str, Any]] = []
    rows = payload.get("questions") if isinstance(payload, dict) else None
    for row in rows if isinstance(rows, list) else []:
        fields = row.get("fields") if isinstance(row, dict) else None
        first = fields[0] if isinstance(fields, list) and fields else None
        if not isinstance(first, dict):
            continue
        name = str(first.get("name") or "")
        label = " ".join(str(row.get("label") or "").split())[:500]
        if not label or not _GH_FIELD.match(name.removesuffix("[]")) or name in _GH_IDENTITY:
            continue
        kind = {"input_text": "text", "textarea": "text", "multi_value_single_select": "choice"
                }.get(str(first.get("type")), "other")  # fmt: skip
        if first.get("type") == "input_hidden":
            continue
        values = first.get("values")
        options = [str(v["label"])[:200] for v in (values if isinstance(values, list) else [])
                   if isinstance(v, dict) and v.get("label")][:100]  # fmt: skip
        out.append(
            {
                "key": name.removesuffix("[]"),
                "question": label,
                "required": bool(row.get("required")),
                "kind": kind,
                "options": options,
            }
        )
        if len(out) >= MAX_QUESTIONS:
            break
    return out


# ---------------------------------------------------------------- page checks

# Signs that the page wants a human: CAPTCHAs, sign-in walls, bot checks. The assist
# stops when it sees one and never tries to get past it.
_BLOCKER_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bcaptcha\b|i'?m not a robot", re.I), "the page shows a CAPTCHA"),
    (
        re.compile(r"verify (that )?you are (a )?human|are you a robot|unusual traffic", re.I),
        "the page asks you to prove you are human",
    ),
    (
        re.compile(r"\b(sign in|log in|create (an )?account) to (apply|continue)\b", re.I),
        "the page asks you to sign in",
    ),
)


def blocker_in(visible_text: str) -> str | None:
    """A reason the assist must stop, judged from the page's visible text, or None.

    Only what the owner would see counts: many forms load an invisible CAPTCHA that is
    checked when the owner presses Submit, which is the owner's step, not ours."""
    for pattern, reason in _BLOCKER_PATTERNS:
        if pattern.search(visible_text):
            return reason
    return None


_SUBMIT_HINT = re.compile(r"\b(submit|send) (application|my application)\b|^submit$", re.I)


def looks_like_submit(text: str) -> bool:
    """True for a control that would send the application. Used only to tell the owner
    where it is; the assist itself never presses it."""
    return bool(_SUBMIT_HINT.search(text.strip()))
