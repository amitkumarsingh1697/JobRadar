"""Reading job-related email (Phase 6). Pure functions, no I/O.

Every email is untrusted input. Nothing here follows a link, runs a script or loads an
image: messages are parsed with the standard library, HTML is reduced to text and to a
list of anchors, and the result is classified with explicit rules whose evidence is kept,
so the owner can always see why a message was labelled the way it was.

Alert emails from LinkedIn, Naukri and similar sites are read for their text only. Their
links are recorded as leads and are never fetched (those sites are never scraped).
"""

from __future__ import annotations

import email
import email.policy
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from enum import StrEnum
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from jobradar.domain.text import html_to_text, repair_mojibake
from jobradar.domain.urls import canonical_url

MAX_RAW_BYTES = 5 * 1024 * 1024  # larger messages are skipped (attachments, newsletters)
MAX_TEXT = 60_000
EXCERPT_CHARS = 4_000
MAX_LINKS = 60
MAX_LEADS = 40


class EmailKind(StrEnum):
    JOB_ALERT = "job_alert"
    APPLICATION_RECEIVED = "application_received"
    REJECTION = "rejection"
    ASSESSMENT = "assessment"
    INTERVIEW = "interview"
    OFFER = "offer"
    RECRUITER = "recruiter"
    INFO_REQUEST = "info_request"  # "please share your notice period / updated CV" (JR-P1-02)
    POSITION_CLOSED = "position_closed"  # the role was closed, filled elsewhere or put on hold
    PROMOTIONAL = "promotional"  # newsletters and marketing: kept by id only, like OTHER
    OTHER = "other"


# Kinds kept by Gmail id only: nothing to show, nothing to do.
UNSTORED = frozenset({EmailKind.OTHER, EmailKind.PROMOTIONAL})
# Kinds that ask you to do something (reply, book a slot, take a test, send details).
ACTION_KINDS = frozenset(
    {EmailKind.INTERVIEW, EmailKind.ASSESSMENT, EmailKind.OFFER, EmailKind.INFO_REQUEST,
     EmailKind.RECRUITER}
)  # fmt: skip


# What a classification suggests for the tracker. The owner confirms every change.
SUGGESTED_STATUS: dict[EmailKind, str] = {
    EmailKind.APPLICATION_RECEIVED: "applied",
    EmailKind.REJECTION: "rejected",
    EmailKind.ASSESSMENT: "assessment",
    EmailKind.INTERVIEW: "interview",
    EmailKind.OFFER: "offer",
    EmailKind.POSITION_CLOSED: "closed",
}

# How far along an application is, to apply a status only when it moves forward.
_RANK = {
    None: 0, "new": 0, "shortlisted": 1, "skipped": 1, "applied": 2, "follow_up_due": 2,
    "no_response": 2, "assessment": 3, "interview": 4, "offer": 5,
}  # fmt: skip
_ENDED = frozenset({"rejected", "withdrawn", "closed"})


@dataclass(frozen=True, slots=True)
class Route:
    """What happens to one classified email (JR-P1-02)."""

    apply_status: str | None  # set this tracker status automatically
    needs_review: bool  # a status change you have to confirm
    needs_action: bool  # you have to do something (reply, book, test, send details)


def route(kind: EmailKind, confidence: str, *, job_matched: bool, current: str | None) -> Route:
    """Automatic only when the email is high-confidence, tied to exactly one job, and the
    status moves the application forward (never back, never out of an ended state, and
    never an offer: you confirm those yourself). Otherwise a status change waits for you."""
    action = kind in ACTION_KINDS
    status = SUGGESTED_STATUS.get(kind)
    if status is None or (job_matched and current == status):
        return Route(None, False, action)
    forward = current not in _ENDED and (
        status in _ENDED or _RANK.get(status, 0) > _RANK.get(current, 0)
    )
    automatic = job_matched and confidence == "high" and forward and kind != EmailKind.OFFER
    if automatic:
        return Route(status, False, action)
    return Route(None, True, action)


# Senders of job-alert digests, keyed by registrable domain -> platform label.
ALERT_SENDERS: dict[str, str] = {
    "linkedin.com": "LinkedIn",
    "naukri.com": "Naukri",
    "instahyre.com": "Instahyre",
    "iimjobs.com": "iimjobs",
    "hirist.tech": "Hirist",
    "hirist.com": "Hirist",
    "foundit.in": "foundit",
    "indeed.com": "Indeed",
    "glassdoor.com": "Glassdoor",
    "glassdoor.co.in": "Glassdoor",
    "wellfound.com": "Wellfound",
    "cutshort.io": "Cutshort",
    "uplers.com": "Uplers",
    "turing.com": "Turing",
    "himalayas.app": "Himalayas",
    "weworkremotely.com": "We Work Remotely",
    "remoteok.com": "Remote OK",
    "remotive.com": "Remotive",
    "joinhandshake.com": "Handshake",
}

# Applicant-tracking systems that send mail on behalf of employers.
ATS_SENDERS: dict[str, str] = {
    "greenhouse.io": "Greenhouse",
    "greenhouse-mail.io": "Greenhouse",
    "lever.co": "Lever",
    "ashbyhq.com": "Ashby",
    "workablemail.com": "Workable",
    "workable.com": "Workable",
    "smartrecruiters.com": "SmartRecruiters",
    "myworkday.com": "Workday",
    "myworkdayjobs.com": "Workday",
    "icims.com": "iCIMS",
    "successfactors.com": "SuccessFactors",
    "taleo.net": "Taleo",
    "jobvite.com": "Jobvite",
    "recruitee.com": "Recruitee",
    "breezy.hr": "Breezy",
    "keka.com": "Keka",
    "darwinbox.in": "Darwinbox",
    "zohorecruit.com": "Zoho Recruit",
    "freshteam.com": "Freshteam",
    "eightfold.ai": "Eightfold",
    "oraclecloud.com": "Oracle Recruiting",
    "amazon.jobs": "Amazon careers",
}

ASSESSMENT_DOMAINS = frozenset(
    {"hackerrank.com", "codility.com", "hackerearth.com", "testgorilla.com", "codesignal.com",
     "mettl.com", "imocha.io", "coderbyte.com", "karat.com", "hirepro.in"}
)  # fmt: skip


def _rx(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(f"(?:{p})" for p in patterns), re.IGNORECASE)


_OFFER = _rx(
    r"\boffer letter\b",
    r"\bpleased to (?:extend|offer)\b",
    r"\bextend(?:ing)? (?:you )?(?:an|a formal|the) offer\b",
    r"\b(?:job|employment) offer\b",
)
_INTERVIEW = _rx(
    r"\binterview (?:invitation|invite|request|scheduled|confirmation)\b",
    r"\binterview (?:for|with|at) (?:the|our|\w)",
    r"\binvit(?:e|ing) you (?:to|for) (?:an? |the )?(?:\w+ )?"
    r"(?:interview|call|conversation|chat)\b",
    r"\bschedul(?:e|ing) (?:an?|your|the) (?:\w+ )?(?:interview|call|screen)\b",
    r"\b(?:your|share your) availability\b",
    r"\bnext (?:round|step|stage)s? (?:of|in) (?:the|our) "
    r"(?:interview|hiring|recruitment) process\b",
    r"\b(?:phone|technical|video|onsite|on-site|hr) (?:screen|interview)\b",
    r"\bcalendly\.com\b",
)
_ASSESSMENT = _rx(
    r"\b(?:online|technical|coding) (?:assessment|test|challenge|exercise)\b",
    r"\btake[- ]home (?:assignment|exercise|test|challenge)\b",
    r"\bassessment (?:link|invitation|invite)\b",
    r"\bcomplete (?:the|this|an|our) (?:\w+ )?assessment\b",
)
_REJECTION = _rx(
    r"\bnot (?:to )?(?:be )?(?:moving|move|going|progress(?:ing)?) forward\b",
    r"\bdecided (?:not )?to (?:move|proceed|pursue|go) (?:forward )?"
    r"with (?:other|another|a different)",
    r"\bnot (?:been )?selected\b",
    r"\bwill not be (?:progressing|proceeding|moving)\b",
    r"\b(?:position|role) has (?:now )?been filled\b",
    r"\bregret to inform\b",
    r"\bunable to (?:offer|move forward|proceed)\b",
    r"\bnot (?:a|the right) (?:fit|match) (?:for|at) this (?:time|role|moment)\b",
    r"\bother candidates whose\b",
)
_INFO_REQUEST = _rx(
    r"\b(?:share|send|provide|confirm|let (?:me|us) know)\b[^.\n]{0,60}"
    r"\b(?:current|expected) (?:ctc|salary|compensation)\b",
    r"\b(?:share|send|provide|confirm|let (?:me|us) know)\b[^.\n]{0,60}\bnotice period\b",
    r"\b(?:share|send) (?:me |us )?(?:your )?(?:an? )?(?:updated|latest|recent) (?:resume|cv)\b",
    r"\b(?:fill|complete) (?:out |in )?(?:the|this|our) (?:attached |following )?"
    r"(?:form|questionnaire|details)\b",
)
_CLOSED = _rx(
    r"\b(?:position|role|opening|requisition|vacancy) (?:is|has been|was) "
    r"(?:now )?(?:closed|cancelled|canceled|put on hold|on hold|withdrawn)\b",
    r"\b(?:position|role|opening) is no longer (?:open|available)\b",
    r"\bhiring (?:for this role )?(?:has been |is )?(?:paused|frozen|on hold)\b",
)
_RECEIVED = _rx(
    r"\bthank(?:s| you) for (?:applying|your application|submitting your application)\b",
    r"\b(?:we(?:'ve| have)|has been) received your application\b",
    r"\bapplication (?:has been )?(?:received|submitted)\b",
    r"\bthank(?:s| you) for your interest in (?:the|joining|working)\b",
)
_RECRUITER = _rx(
    r"\b(?:came across|reviewed|impressed by) your (?:profile|background|experience)\b",
    r"\b(?:are|would) you (?:be )?(?:open|interested) (?:to|in)\b",
    r"\b(?:exciting|great) (?:opportunity|role)\b",
    r"\bi(?:'m| am) (?:a |an )?(?:recruiter|talent|hiring)\b",
    r"\bprofile (?:has been |was )?(?:referred|shortlisted)\b",
)
_ALERT = _rx(
    r"\bjob alerts?\b",
    r"\bjobs? (?:for you|you may be interested in|matching|that match|recommended)\b",
    r"\b(?:new|recommended|top|latest) jobs?\b",
    r"\b\d+\+? (?:new )?(?:jobs|openings|roles)\b",
    r"\bis hiring\b",
    r"\binvited to apply\b",
    r"\bmissed message from\b",
)
_NOISE_LINK = _rx(
    r"unsubscribe", r"/settings", r"preferences", r"/privacy", r"/help", r"/terms",
    r"/legal", r"/feedback", r"/notifications?", r"/login", r"/signin", r"/password",
    r"/premium", r"/mynetwork", r"\.(?:png|jpe?g|gif|svg|webp)(?:$|\?)", r"/pixel", r"/open\b",
    r"/track", r"/beacon", r"facebook\.com", r"twitter\.com", r"x\.com/", r"instagram\.com",
    r"youtube\.com", r"apps\.apple\.com", r"play\.google\.com",
)  # fmt: skip
_GENERIC_ANCHOR = _rx(
    r"^(?:view|see|apply|apply now|open|click here|here|learn more|more|details|"
    r"view job|view jobs|see all jobs|see all|view all|search jobs|easy apply|save|"
    r"unsubscribe|manage alerts?|read more)$"
)
_SUBJECT_COMPANY = re.compile(
    r"\b(?:applying|application|interest|applied) (?:to|at|with|for) "
    r"(?:the [^,]{2,80}? (?:role|position) at )?(?P<name>[A-Z][\w&.,' -]{1,60}?)"
    r"(?:[!.,:;]| -|$)",
)
_ROLE_IN_SUBJECT = re.compile(
    r"\b(?:for|re:?|regarding)\s+(?:the\s+)?(?P<role>[A-Z][\w/&+,.() -]{3,80}?)"
    r"\s+(?:role|position|opening|opportunity)\b",
    re.IGNORECASE,
)
_HIRING_TEAM = re.compile(
    r"^(?P<name>.+?)\s+(?:hiring|recruiting|talent(?: acquisition)?|careers|recruitment|"
    r"people|hr)(?:\s+team)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Link:
    url: str
    text: str


@dataclass(frozen=True, slots=True)
class ParsedEmail:
    message_id: str
    sender_name: str
    sender_address: str
    sender_domain: str
    subject: str
    sent_at: datetime | None
    text: str
    links: tuple[Link, ...]
    is_bulk: bool  # List-Unsubscribe / Precedence: bulk
    lines: tuple[str, ...] = ()  # visible text, one block or table cell per line


@dataclass(frozen=True, slots=True)
class Lead:
    """A job seen in an alert email. Never fetched when its host is a restricted site."""

    title: str
    url: str  # empty when the email only has tracking or sign-in links (never stored)
    company: str | None = None
    location: str | None = None
    experience: str | None = None
    salary: str | None = None
    ref: str | None = None  # the platform's own job id, when the email carries one


@dataclass(frozen=True, slots=True)
class Classification:
    kind: EmailKind
    confidence: str  # high | medium | low
    evidence: list[str] = field(default_factory=list)
    platform: str | None = None
    company_hint: str | None = None
    role_hint: str | None = None

    @property
    def suggested_status(self) -> str | None:
        return SUGGESTED_STATUS.get(self.kind)


class EmailParseError(ValueError):
    pass


# ------------------------------------------------------------------ parsing


def parse_rfc822(raw: bytes) -> ParsedEmail:
    """Parse one raw message. Attachments are ignored; only text and HTML parts are read."""
    if len(raw) > MAX_RAW_BYTES:
        raise EmailParseError("message too large")
    try:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
    except Exception as exc:  # the email package raises many types on hostile input
        raise EmailParseError("unreadable message") from exc
    if not isinstance(msg, EmailMessage):
        raise EmailParseError("unreadable message")
    name, address = _sender(msg)
    plain, markup = _bodies(msg)
    text = plain.strip() or html_to_text(markup)
    links = _links(markup, plain)
    headers = {k.lower(): str(v) for k, v in msg.items()}
    return ParsedEmail(
        message_id=_clean(headers.get("message-id", ""))[:300],
        sender_name=_clean(name)[:200],
        sender_address=address[:320],
        sender_domain=address.rpartition("@")[2],
        subject=_clean(_header(msg, "subject"))[:500],
        sent_at=_date(headers.get("date")),
        text=repair_mojibake(text)[:MAX_TEXT],
        links=tuple(links),
        is_bulk="list-unsubscribe" in headers
        or headers.get("precedence", "").lower() in {"bulk", "list"},
        lines=tuple(_lines(markup) if markup.strip() else _plain_lines(plain)),
    )


_CELL_TAGS = ("p", "div", "br", "li", "tr", "td", "th", "table", "h1", "h2", "h3", "h4", "h5",
              "h6", "a")  # fmt: skip
MAX_LINES = 2_000


def _lines(markup: str) -> list[str]:
    """Visible text of an HTML body, one table cell or block per line (for layouts that
    put a job's title, company and location in separate cells)."""
    tree = HTMLParser(repair_mojibake(markup))
    for node in tree.css("script, style, head, title, iframe, noscript, template, object"):
        node.decompose()
    for tag in _CELL_TAGS:
        for node in tree.css(tag):
            node.insert_before("\n")
            node.insert_after("\n")
    root = tree.body or tree.root
    text = root.text(separator="", strip=False) if root is not None else ""
    return _plain_lines(text)


def _plain_lines(text: str) -> list[str]:
    out = []
    for raw in text.splitlines():
        line = re.sub(r"[\s\u200b-\u200d\u2060\ufeff\u00ad\u034f]+", " ", raw).strip()
        if line:
            out.append(line[:500])
        if len(out) >= MAX_LINES:
            break
    return out


def _header(msg: EmailMessage, name: str) -> str:
    try:
        return str(msg.get(name, "") or "")
    except Exception:
        return ""


def _sender(msg: EmailMessage) -> tuple[str, str]:
    raw = _header(msg, "from")
    pairs = getaddresses([raw])
    if not pairs:
        return "", ""
    name, address = pairs[0]
    address = address.strip().lower()
    if not re.fullmatch(r"[^@\s<>]+@[a-z0-9.-]+\.[a-z]{2,}", address):
        address = ""
    return name, address


def _bodies(msg: EmailMessage) -> tuple[str, str]:
    plain: list[str] = []
    markup: list[str] = []
    for part in msg.walk():
        if part.is_multipart() or part.get_content_disposition() == "attachment":
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            content = part.get_content()
        except Exception:
            payload = part.get_payload(decode=True)
            content = payload.decode("utf-8", "replace") if isinstance(payload, bytes) else ""
        if not isinstance(content, str):
            continue
        (plain if ctype == "text/plain" else markup).append(content[: MAX_TEXT * 4])
    return "\n".join(plain), "\n".join(markup)


def _clean(value: str) -> str:
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f]+", " ", value).strip()


def _date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


_URL_IN_TEXT = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)


def _links(markup: str, plain: str) -> list[Link]:
    found: dict[str, Link] = {}

    def add(url: str, text: str) -> None:
        url = url.strip().rstrip(".,;")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return
        if _NOISE_LINK.search(url) or len(url) > 2000:
            return
        text = re.sub(r"\s+", " ", text).strip()[:200]
        key = canonical_url(url)
        existing = found.get(key)
        if existing is None or (not existing.text and text):
            found[key] = Link(url=url, text=text)

    if markup:
        tree = HTMLParser(markup)
        for node in tree.css("a[href]"):
            add(node.attributes.get("href") or "", node.text(separator=" ", strip=True))
            if len(found) >= MAX_LINKS:
                break
    for match in _URL_IN_TEXT.finditer(plain or ""):
        if len(found) >= MAX_LINKS:
            break
        add(match.group(0), "")
    return list(found.values())


# ------------------------------------------------------------- classification


def platform_for(domain: str, table: dict[str, str]) -> str | None:
    domain = domain.lower().rstrip(".")
    for known, label in table.items():
        if domain == known or domain.endswith("." + known):
            return label
    return None


def classify(parsed: ParsedEmail) -> Classification:
    """Rule-based label with the matched phrases as evidence.

    Precedence: offer > interview > assessment > rejection > received. A rejection that
    also says "thank you for applying" is a rejection, and an interview invite that
    mentions an assessment is an interview.
    """
    subject, body = parsed.subject, parsed.text[:20_000]
    alert_platform = platform_for(parsed.sender_domain, ALERT_SENDERS)
    ats = platform_for(parsed.sender_domain, ATS_SENDERS)
    company = company_hint(parsed, ats)
    role = role_hint(subject)

    if alert_platform:
        # Job boards send alerts, invitations, recruiter nudges and marketing, never the
        # employer's own decisions: their "offer" or "interview" is not a status change.
        if _ALERT.search(subject) or _ALERT.search(body[:3000]):
            return Classification(
                EmailKind.JOB_ALERT, "high", [f"alert sender: {alert_platform}"],
                platform=alert_platform,
            )  # fmt: skip
        hit = _RECRUITER.search(subject) or _RECRUITER.search(body[:5000])
        if hit:
            return Classification(
                EmailKind.RECRUITER, "medium", [f'"{hit.group(0)}"', f"via {alert_platform}"],
                platform=alert_platform, company_hint=company, role_hint=role,
            )  # fmt: skip
        return Classification(
            EmailKind.JOB_ALERT, "medium", [f"alert sender: {alert_platform}"],
            platform=alert_platform,
        )  # fmt: skip
    if ats and _ALERT.search(subject):
        # A careers site's own job alert (Workday, Eightfold, Oracle...): the candidate
        # subscribed to new postings; it says nothing about an application.
        return Classification(
            EmailKind.JOB_ALERT, "medium", [f"job alert via {ats}"], platform=ats,
            company_hint=company,
        )  # fmt: skip
    if parsed.is_bulk and not ats:
        # Newsletters and marketing (List-Unsubscribe) talk about interviews and offers
        # in general; only an applicant-tracking system speaks for an employer in bulk.
        if _ALERT.search(subject):
            return Classification(EmailKind.JOB_ALERT, "low", ["newsletter with job listings"])
        return Classification(EmailKind.PROMOTIONAL, "low", ["newsletter"])
    for kind, pattern in (
        (EmailKind.OFFER, _OFFER),
        (EmailKind.INTERVIEW, _INTERVIEW),
        (EmailKind.ASSESSMENT, _ASSESSMENT),
        (EmailKind.REJECTION, _REJECTION),
        (EmailKind.POSITION_CLOSED, _CLOSED),
        (EmailKind.INFO_REQUEST, _INFO_REQUEST),
        (EmailKind.APPLICATION_RECEIVED, _RECEIVED),
    ):
        in_subject = pattern.search(subject)
        hit = in_subject or pattern.search(body)
        if hit is None:
            continue
        evidence = [f'"{hit.group(0)}"' + (" in subject" if in_subject else "")]
        if ats:
            evidence.append(f"sent through {ats}")
        confidence = "high" if (in_subject or ats) else "medium"
        return Classification(kind, confidence, evidence, platform=ats, company_hint=company,
                              role_hint=role)  # fmt: skip
    if platform_for(parsed.sender_domain, {d: d for d in ASSESSMENT_DOMAINS}):
        return Classification(
            EmailKind.ASSESSMENT, "medium", [f"assessment platform: {parsed.sender_domain}"],
            company_hint=company, role_hint=role,
        )  # fmt: skip
    hit = _RECRUITER.search(subject) or _RECRUITER.search(body[:5000])
    if hit:
        return Classification(
            EmailKind.RECRUITER, "medium", [f'"{hit.group(0)}"'],
            company_hint=company, role_hint=role,
        )  # fmt: skip
    return Classification(EmailKind.OTHER, "low", [], platform=ats, company_hint=company)


def company_hint(parsed: ParsedEmail, ats: str | None) -> str | None:
    """Employer name from "Acme Hiring Team" or "Thank you for applying to Acme"."""
    name = parsed.sender_name.strip().strip('"')
    team = _HIRING_TEAM.match(name)
    if team:
        return team.group("name").strip(" -|,")[:120]
    match = _SUBJECT_COMPANY.search(parsed.subject)
    if match:
        return match.group("name").strip(" -|,.")[:120]
    if ats and name and "@" not in name and not platform_for(name.lower(), ATS_SENDERS):
        lowered = name.lower()
        if lowered not in {"no-reply", "noreply", "notifications", "do not reply"}:
            return name[:120]
    return None


def role_hint(subject: str) -> str | None:
    match = _ROLE_IN_SUBJECT.search(subject)
    return match.group("role").strip()[:120] if match else None


# ----------------------------------------------------------------- alert leads

_TITLE_WORDS = re.compile(
    r"\b(engineer|developer|architect|lead|manager|scientist|analyst|sde|swe|consultant|"
    r"specialist|head|director|principal|staff|programmer|devops|sre|designer|intern|"
    # People and business roles: HR, talent acquisition, operations, analysts' peers.
    r"recruiter|recruitment|recruiting|sourcer|hr|hrbp|generalist|executive|associate|"
    r"coordinator|partner|trainee|officer|assistant|administrator|advisor|representative)\b",
    re.IGNORECASE,
)


def alert_leads(parsed: ParsedEmail) -> list[Lead]:
    """Jobs listed in an alert. Platform parsers (built from the owner's own, private
    samples) come first; otherwise links whose anchor text reads like a job title."""
    platform = platform_for(parsed.sender_domain, ALERT_SENDERS)
    parser = _PLATFORM_PARSERS.get(platform or "")
    if parser is not None:
        found = parser(parsed)
        if found:
            return found[:MAX_LEADS]
    return _generic_leads(parsed)


def _generic_leads(parsed: ParsedEmail) -> list[Lead]:
    leads: dict[str, Lead] = {}
    for link in parsed.links:
        text = link.text
        if not text or _GENERIC_ANCHOR.match(text) or not _TITLE_WORDS.search(text):
            continue
        words = text.split()
        if not 1 <= len(words) <= 16:
            continue
        key = canonical_url(link.url)
        if key not in leads:
            leads[key] = Lead(title=text, url=link.url)
        if len(leads) >= MAX_LEADS:
            break
    return list(leads.values())


def _short(value: str | None, limit: int = 160) -> str | None:
    value = re.sub(r"\s+", " ", value or "").strip(" |,-·")
    return value[:limit] or None


# Cutshort: one job per "Missed message from <company>?" reminder, in table cells:
# <title> / at <company> via <workspace> / <locations> / <a> - <b> yrs / ₹<x>L - ₹<y>L / yr.
# Links are click-tracking redirects, so no URL is kept; the job id is in a marker.
_CS_AT = re.compile(r"^at (?P<company>.+?)(?: via .+)?$", re.IGNORECASE)
_CS_JOBID = re.compile(r"csjobid-start-(?P<id>[0-9a-f]{24})-csjobid-end")
_YEARS = re.compile(r"^\d{1,2}\s*(?:-|–|to)\s*\d{1,2}\s*(?:yrs?|years?)\b", re.IGNORECASE)
_MONEY = re.compile(r"(?:₹|\$|€|£|INR|USD)\s?\d")


def _cutshort(parsed: ParsedEmail) -> list[Lead]:
    lines = parsed.lines
    found = _CS_JOBID.search(parsed.text) or _CS_JOBID.search(" ".join(lines))
    for i, line in enumerate(lines[1:], start=1):
        match = _CS_AT.match(line)
        if not match or not _TITLE_WORDS.search(lines[i - 1]):
            continue
        rest = lines[i + 1 : i + 5]
        first = rest[0] if rest else ""
        is_place = first and not (_YEARS.match(first) or _MONEY.search(first)
                                  or _GENERIC_ANCHOR.match(first.lower()))  # fmt: skip
        location = first if is_place else None
        return [Lead(
            title=_short(lines[i - 1]) or "", url="", company=_short(match.group("company")),
            location=_short(location),
            experience=_short(next((x for x in rest if _YEARS.match(x)), None)),
            salary=_short(next((x for x in rest if _MONEY.search(x)), None)),
            ref=f"cutshort:{found.group('id')}" if found else None,
        )]  # fmt: skip
    return []


# foundit: "You're invited to apply for the <title> role at <company>" with labelled rows
# (Job Title:, Experience:, Location:), or "Job | <company> | <title> (<a>-<b> yrs) | <mode>".
# Its one job link signs the owner in automatically, so it is never kept.
_FI_INVITE = re.compile(
    r"invited to apply for (?:the )?(?P<title>.+?) role at (?P<company>.+?)[.!]?$", re.IGNORECASE
)
_FI_PIPE = re.compile(r"^(?:re:\s*)?job\s*\|\s*(?P<company>[^|]+?)\s*\|\s*(?P<title>[^|(]+?)"
                      r"\s*(?:\((?P<exp>[^)]*)\))?\s*(?:\|\s*(?P<mode>[^|]+?))?"
                      r"(?:\s*-\s*follow up \d+)?\s*$", re.IGNORECASE)  # fmt: skip


def _labelled(lines: tuple[str, ...], label: str) -> str | None:
    want = label.casefold()
    for i, line in enumerate(lines):
        head, _sep, tail = line.partition(":")
        if head.strip().casefold() != want:
            continue
        if tail.strip():
            return tail.strip()
        return lines[i + 1] if i + 1 < len(lines) else None
    return None


def _foundit(parsed: ParsedEmail) -> list[Lead]:
    subject = parsed.subject
    invite = _FI_INVITE.search(subject)
    if invite:
        return [Lead(
            title=_short(_labelled(parsed.lines, "Job Title") or invite.group("title")) or "",
            url="", company=_short(invite.group("company")),
            location=_short(_labelled(parsed.lines, "Location")),
            experience=_short(_labelled(parsed.lines, "Experience")),
        )]  # fmt: skip
    pipe = _FI_PIPE.match(subject)
    if pipe:
        return [Lead(title=_short(pipe.group("title")) or "", url="",
                     company=_short(pipe.group("company")), location=_short(pipe.group("mode")),
                     experience=_short(pipe.group("exp")))]  # fmt: skip
    return []


# Wellfound digest cards: <title> / <company> / <size> Employees /
# <salary> | <work mode>, <place> | <n> years of exp | <type>, then a "Learn More" link.
_WF_COMPANY = re.compile(r"^(?P<company>.+?)\s*/\s*[\d,+\-– ]+\s*Employees$", re.IGNORECASE)
_WF_EXP = re.compile(r"\b\d+\+?\s*years? of exp", re.IGNORECASE)


def _wellfound(parsed: ParsedEmail) -> list[Lead]:
    leads: list[Lead] = []
    lines = parsed.lines
    for i, line in enumerate(lines):
        match = _WF_COMPANY.match(line)
        if not match or i == 0:
            continue
        meta = lines[i + 1] if i + 1 < len(lines) else ""
        parts = [p.strip() for p in meta.split("|")] if "|" in meta else []
        salary = next((p for p in parts if _MONEY.search(p)), None)
        exp = next((p for p in parts if _WF_EXP.search(p)), None)
        place = next((p for p in parts if p not in (salary, exp) and "," in p), None)
        leads.append(Lead(
            title=_short(lines[i - 1]) or "", url="", company=_short(match.group("company")),
            location=_short(place), experience=_short(exp), salary=_short(salary),
        ))  # fmt: skip
        if len(leads) >= MAX_LEADS:
            break
    return leads


_PLATFORM_PARSERS = {"Cutshort": _cutshort, "foundit": _foundit, "Wellfound": _wellfound}


def excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    """A short, redacted body excerpt kept for review (full bodies are never stored)."""
    redacted = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "[email]", text)
    redacted = re.sub(r"(?<!\d)(?:\+?\d[\d -]{8,}\d)(?!\d)", "[phone]", redacted)
    redacted = re.sub(r"https?://\S+", "[link]", redacted)
    redacted = re.sub(r"\n{3,}", "\n\n", redacted)
    return redacted[:limit].strip()
