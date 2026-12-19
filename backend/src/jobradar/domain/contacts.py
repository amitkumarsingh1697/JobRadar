"""Contact emails a job posting publishes itself (e.g. "send your CV to hr@acme.in").

Only addresses written in the posting or its apply link are returned: nothing is guessed,
looked up or scraped from elsewhere. Addresses that are not for applications (no-reply,
privacy, legal, accommodation requests, image file names) are left out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Conservative: a dotted domain with a 2-24 letter TLD.
_EMAIL = re.compile(
    r"(?<![\w.+-])([a-z0-9][a-z0-9._%+-]{0,63}@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,24})(?![\w-])",
    re.IGNORECASE,
)
_SKIP_LOCAL = re.compile(
    r"^(no-?reply|do-?not-?reply|donotreply|privacy|legal|gdpr|dpo|data-?protection|security|"
    r"abuse|unsubscribe|accommodations?|accessibility|disability|compliance|ethics|"
    r"whistleblow\w*|press|media|investors?|ir)$"
)
_SKIP_DOMAIN = re.compile(r"(^|\.)(example\.(com|org|net)|sentry\.io|domain\.com|email\.com)$")
_FILE_TLD = {"png", "jpg", "jpeg", "gif", "svg", "webp", "pdf"}
_HR_LOCAL = re.compile(
    r"(hr|human|career|careers|jobs?|talent|recruit\w*|hiring|people|resume|cv|apply|"
    r"applications?|ta|staffing|hire)"
)
MAX_CONTACTS = 5


@dataclass(frozen=True, slots=True)
class Contact:
    email: str
    kind: str  # "hr" (an application/HR mailbox) or "general"


def posted_contacts(text: str | None, apply_url: str | None = None) -> list[Contact]:
    """Application emails the posting itself publishes, HR mailboxes first."""
    found: list[str] = []
    if apply_url and apply_url.lower().startswith("mailto:"):
        found.append(apply_url[7:].split("?", 1)[0])
    found.extend(m.group(1) for m in _EMAIL.finditer(text or ""))
    seen: set[str] = set()
    out: list[Contact] = []
    for raw in found:
        email = raw.strip().strip(".").lower()
        if email in seen or "@" not in email:
            continue
        seen.add(email)
        local, _, domain = email.partition("@")
        if domain.rsplit(".", 1)[-1] in _FILE_TLD or _SKIP_DOMAIN.search(domain):
            continue
        if _SKIP_LOCAL.match(local) or not _EMAIL.fullmatch(email):
            continue
        out.append(Contact(email, "hr" if _HR_LOCAL.search(local) else "general"))
    out.sort(key=lambda c: c.kind != "hr")
    return out[:MAX_CONTACTS]
