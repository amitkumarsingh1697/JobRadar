"""An application email for a posting that asks for one (JR-P3-01, part 2).

The address always comes from the posting itself (its text or its apply link). The words
come from the job, the reviewed cover letter and the profile's contact details, so there
is nothing in the email the user has not already approved elsewhere. Nothing here sends.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from jobradar.domain.apply_assist import Contact
from jobradar.domain.contacts import posted_contacts

MAX_SUBJECT = 200
MAX_BODY = 10_000
_ASKS = re.compile(
    r"\b(resumes?|résumés?|cvs?|curriculum|apply|applying|applications?|send (?:us )?your|"
    r"cover letters?|interested candidates?|share your (?:profile|details))\b",
    re.IGNORECASE,
)
_SUBTYPES = {
    ".docx": ("application", "vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".pdf": ("application", "pdf"),
}


@dataclass(frozen=True, slots=True)
class Address:
    """Somewhere the posting asks for applications, and why we think so."""

    email: str
    why: str
    context: str | None  # the posting's own words around it
    warning: str | None  # what to check before sending


def application_addresses(
    text: str | None, apply_url: str | None, company: str, company_domains: Iterable[str]
) -> list[Address]:
    """Addresses this posting wants applications sent to, surest first."""
    linked = _mailto(apply_url)[0]
    domains = {d.lower() for d in company_domains}
    out: list[tuple[int, Address]] = []
    for contact in posted_contacts(text, apply_url):
        context = _around(text or "", contact.email)
        if contact.email == linked:
            rank, why = 0, "The posting's apply link opens an email to this address."
        elif context and _ASKS.search(context):
            rank, why = 1, "The posting asks for applications at this address."
        elif contact.kind == "hr":
            rank, why = 2, "The posting gives this hiring address."
        else:
            continue  # someone's address, but not one the posting wants applications at
        host = contact.email.partition("@")[2]
        warning = None
        if domains and not any(host == d or host.endswith(f".{d}") for d in domains):
            warning = f"This address isn't on {company}'s own website domain. Check it's genuine."
        elif not domains:
            warning = f"{company}'s website isn't known, so check this address is genuine."
        out.append((rank, Address(contact.email, why, context, warning)))
    out.sort(key=lambda pair: (pair[0], pair[1].warning is not None))
    return [a for _rank, a in out]


def subject_for(title: str, contact: Contact | None, apply_url: str | None) -> str:
    """The subject the apply link asks for, else the job and the name."""
    wanted = _mailto(apply_url)[1]
    if wanted:
        return one_line(wanted)[:MAX_SUBJECT]
    name = f" - {contact.name}" if contact else ""
    return one_line(f"Application for {title}")[: MAX_SUBJECT - len(name)] + name


def body_for(
    title: str, company: str, contact: Contact | None, letter: dict[str, Any] | None
) -> str:
    """The reviewed cover letter as an email, or two plain sentences without one."""
    if letter and letter.get("paragraphs"):
        parts = [str(letter.get("greeting") or "Dear Hiring Team,")]
        parts += [str(sentence.get("text") or "").strip() for _h, sentence in letter["paragraphs"]]
        parts.append("My resume is attached.")
        sign = str(letter.get("signoff") or "Sincerely,")
    else:
        parts = [
            "Dear Hiring Team,",
            f"I'm applying for the {title.strip()} role at {company.strip()}. "
            "My resume is attached.",
        ]
        sign = "Sincerely,"
    if contact is not None:
        lines = [sign, contact.name, contact.phone, contact.email, *contact.links.values()]
        parts.append("\n".join(x for x in lines if x))
    return "\n\n".join(p for p in parts if p)[:MAX_BODY]


def build_message(to: str, subject: str, body: str, files: Sequence[tuple[str, Path]]) -> bytes:
    """The finished message. Gmail fills in the sender from the account it is saved in."""
    msg = EmailMessage(policy=SMTP)
    msg["To"] = to
    msg["Subject"] = one_line(subject)
    msg.set_content(body)
    for name, path in files:
        main, sub = _SUBTYPES.get(path.suffix.lower(), ("application", "octet-stream"))
        msg.add_attachment(path.read_bytes(), maintype=main, subtype=sub, filename=name)
    return msg.as_bytes()


def one_line(text: str) -> str:
    """One line without control characters, so no header can be added through it."""
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())


def _mailto(url: str | None) -> tuple[str | None, str | None]:
    if not url or not url.lower().startswith("mailto:"):
        return None, None
    parts = urlsplit(url)
    subject = parse_qs(parts.query).get("subject", [""])[0].strip()
    return unquote(parts.path).strip().lower() or None, subject or None


def _around(text: str, email: str) -> str | None:
    at = text.lower().find(email)
    if at < 0:
        return None
    start = max(0, at - 160)
    end = min(len(text), at + len(email) + 120)
    before, after = text[start:at], text[at + len(email) : end]
    # Keep to the sentence or line the address is in.
    before = re.split(r"(?<=[.!?])\s+|\n", before)[-1]
    after = re.split(r"(?<=[.!?])\s+|\n", after)[0]
    return one_line(before + text[at : at + len(email)] + after) or None
