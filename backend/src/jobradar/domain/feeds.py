"""Read any public RSS or Atom job feed (JR-P2-08). Pure: no network, no database.

Feeds name the company in different ways, so the way is found once from the whole feed and
then kept with it: an own field, "Title at Company", "Company: Title", or one company for
every item. An item whose company can't be read is rejected, never guessed.
XML goes through defusedxml first, which refuses entity-expansion attacks.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

import defusedxml.ElementTree as SafeET
import feedparser
from selectolax.lexbor import LexborHTMLParser

from jobradar.domain.text import html_to_text, repair_mojibake

MAX_ITEMS = 300
STYLES = ("field", "title_at_company", "company_colon_title", "single")
_ENOUGH = 0.8  # of the items must fit a way of naming the company

_COMPANY = ("company", "company_name", "job_listing_company", "hiringorganization", "employer")
_LOCATION = ("location", "job_listing_location", "joblocation", "region", "city")
_TYPE = ("job_listing_job_type", "jobtype", "job_type", "employmenttype", "type")
_SALARY = ("salary", "job_listing_salary")
_AT = re.compile(r"^(?P<title>.+)\s+(?:at|@)\s+(?P<company>[^|]{2,100})$", re.IGNORECASE)
_COLON = re.compile(r"^(?P<company>[^:]{2,100}):\s+(?P<title>.{3,})$")
_ROLE = re.compile(
    r"\b(engineer(ing)?|developer|programmer|architect|manager|analyst|lead|designer|recruiter|"
    r"intern(ship)?|specialist|consultant|director|head of|officer|associate|executive|"
    r"scientist|administrator|coordinator|assistant|partner|representative|writer|editor|"
    r"marketer|accountant|sdet|qa|devops|sre|teacher|nurse|technician|support|sales|"
    r"product owner|scrum master|hr|trainee|vice president|vp)\b",
    re.IGNORECASE,
)


class NotAFeedError(ValueError):
    """The body is not RSS or Atom that is safe to read."""


@dataclass(frozen=True, slots=True)
class FeedItem:
    guid: str
    title: str
    company: str
    url: str
    location: str | None
    job_type: str | None
    posted_at: datetime | None
    text: str


@dataclass(frozen=True, slots=True)
class Feed:
    title: str | None
    style: str | None  # how items name the company; None: it can't be told
    items: tuple[FeedItem, ...]
    unreadable: int  # items without a link, title or company
    total: int
    about_jobs: bool  # most items have a job title, a company field or a location


def looks_like_feed(body: bytes) -> bool:
    head = body.lstrip(b"\xef\xbb\xbf \t\r\n")[:2000].lower()
    return head.startswith(b"<") and any(t in head for t in (b"<rss", b"<feed", b"<rdf:rdf"))


def read_feed(
    body: bytes, base_url: str, *, style: str | None = None, company: str | None = None
) -> Feed:
    """``style`` is what an earlier reading found; ``company`` names it for every item that
    doesn't name one itself."""
    if not looks_like_feed(body):
        raise NotAFeedError("not an RSS or Atom feed")
    try:
        SafeET.fromstring(body)
    except Exception as exc:  # defusedxml raises several types; all mean "do not parse"
        raise NotAFeedError(f"unsafe or invalid XML: {type(exc).__name__}") from exc
    parsed = feedparser.parse(body)
    entries = list(parsed.entries)[:MAX_ITEMS]
    company = _clean(company)
    if style is None:
        style = "single" if company else _style(entries)
    items: list[FeedItem] = []
    for entry in entries:
        item = _item(entry, base_url, style, company)
        if item is not None:
            items.append(item)
    jobs = sum(
        bool(_first(entry, _COMPANY) or _first(entry, _LOCATION) or _ROLE.search(_title(entry)))
        for entry in entries
    )
    return Feed(
        _clean(parsed.feed.get("title")),
        style,
        tuple(items),
        len(entries) - len(items),
        len(entries),
        bool(entries) and jobs / len(entries) >= 0.5,
    )


def feed_links(markup: str, base_url: str) -> list[str]:
    """The feeds a page announces for itself, job feeds first."""
    found: list[tuple[bool, str]] = []
    for node in LexborHTMLParser(markup).css('link[rel~="alternate"][href]'):
        kind = (node.attributes.get("type") or "").lower()
        if kind not in ("application/rss+xml", "application/atom+xml"):
            continue
        url = urljoin(base_url, (node.attributes.get("href") or "").strip())
        if not url.startswith(("https://", "http://")):
            continue
        label = f"{url} {node.attributes.get('title') or ''}".lower()
        found.append(("comment" in label or "job" not in label, url))
    return list(dict.fromkeys(url for _, url in sorted(found, key=lambda f: f[0])))[:3]


def _style(entries: list[Any]) -> str | None:
    if not entries:
        return None
    ways: list[tuple[str, Callable[[Any], bool]]] = [
        ("field", lambda e: bool(_first(e, _COMPANY))),
        ("title_at_company", lambda e: bool(_AT.match(_title(e)))),
        # "Senior Engineer: Payments" is one title, so the left side must not read as a role.
        (
            "company_colon_title",
            lambda e: bool((m := _COLON.match(_title(e))) and not _ROLE.search(m["company"])),
        ),
    ]
    for name, fits in ways:
        if sum(fits(e) for e in entries) / len(entries) >= _ENOUGH:
            return name
    return None


def _item(entry: Any, base_url: str, style: str | None, company: str | None) -> FeedItem | None:
    title = _title(entry)
    link = _clean(entry.get("link"))
    if link:
        link = urljoin(base_url, link)
    if not title or not link or not link.startswith(("https://", "http://")):
        return None
    named = _first(entry, _COMPANY)
    if named is None and style in ("title_at_company", "company_colon_title"):
        match = (_AT if style == "title_at_company" else _COLON).match(title)
        if match:
            title, named = match["title"].strip(), match["company"].strip()
    named = named or company
    if not named:
        return None
    text = html_to_text(_body(entry))
    if salary := _first(entry, _SALARY):
        text = f"Salary: {salary}\n\n{text}"
    published = entry.get("published_parsed") or entry.get("updated_parsed")
    return FeedItem(
        guid=_clean(entry.get("id")) or link,
        title=title[:300],
        company=named[:200],
        url=link,
        location=_first(entry, _LOCATION),
        job_type=_first(entry, _TYPE),
        posted_at=_when(published),
        text=text,
    )


def _when(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromtimestamp(calendar.timegm(value), tz=UTC)
    except (ValueError, OverflowError, TypeError):
        return None


def _body(entry: Any) -> str:
    content = entry.get("content")
    if isinstance(content, list) and content and content[0].get("value"):
        return str(content[0]["value"])
    return str(entry.get("summary") or entry.get("description") or "")


def _title(entry: Any) -> str:
    return _clean(html_to_text(str(entry.get("title") or ""))) or ""


def _first(entry: Any, names: tuple[str, ...]) -> str | None:
    for name in names:
        value = entry.get(name)
        if isinstance(value, str) and (text := _clean(value)):
            return text
    return None


def _clean(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return repair_mojibake(" ".join(value.split())) or None
