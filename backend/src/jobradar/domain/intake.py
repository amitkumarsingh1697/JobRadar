"""Manual intake (spec §5.8): turn one job page the owner chose into a NormalizedJob. Pure.

The owner may paste a URL or the posting text. JobRadar never fetches pages from sites
whose terms forbid automated access (spec §3); for those it asks for pasted text instead.
A page is parsed from schema.org ``JobPosting`` JSON-LD when present (most career sites
publish it), else from its title and visible text, and the result says which.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urlsplit

from selectolax.lexbor import LexborHTMLParser

from jobradar.domain.jobs import (
    EligibilityEvidence,
    NormalizedJob,
    PostedAtKind,
    RemoteType,
    Salary,
    SalaryPeriod,
)
from jobradar.domain.text import html_to_text

MANUAL_SOURCE = "manual"
MAX_TEXT = 100_000

# Registrable domains whose pages JobRadar must not fetch (terms / anti-bot). Pasted text is fine.
RESTRICTED_DOMAINS: frozenset[str] = frozenset(
    {
        "linkedin.com",
        "lnkd.in",
        "naukri.com",
        "indeed.com",
        "indeed.co.in",
        "glassdoor.com",
        "glassdoor.co.in",
        "monster.com",
        "foundit.in",
        "shine.com",
        "timesjobs.com",
        "instahyre.com",
        "iimjobs.com",
        "hirist.tech",
        "hirist.com",
        "cutshort.io",
        "wellfound.com",
        "angel.co",
        "ziprecruiter.com",
        "simplyhired.com",
    }
)


class IntakeRefused(ValueError):
    """The request is valid input but must not be processed (restricted site)."""


def restricted_domain(url: str) -> str | None:
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    for domain in RESTRICTED_DOMAINS:
        if host == domain or host.endswith("." + domain):
            return domain
    return None


@dataclass(frozen=True, slots=True)
class PageParse:
    job: NormalizedJob
    method: str  # "json-ld" or "page-text"
    warnings: list[str]


def has_job_posting(markup: str) -> bool:
    """The page describes one job in schema.org data."""
    tree = LexborHTMLParser(markup)
    return any(
        _is_job_posting(item)
        for node in tree.css('script[type="application/ld+json"]')
        for item in _json_ld_items(node.text() or "")
    )


def job_id_for(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:32]


def parse_job_page(html: str, url: str, *, company_hint: str | None = None) -> PageParse:
    tree = LexborHTMLParser(html)
    for node in tree.css('script[type="application/ld+json"]'):
        for item in _json_ld_items(node.text() or ""):
            if _is_job_posting(item):
                return _from_json_ld(item, url, company_hint)
    title_node = tree.css_first("title")
    title = _meta(tree, "og:title") or (title_node.text() if title_node is not None else "")
    title = " ".join(title.split())[:300]
    body = tree.body
    text = html_to_text(body.html if body is not None else html)[:MAX_TEXT]
    company = company_hint or _meta(tree, "og:site_name") or _host_label(url)
    warnings = ["no structured JobPosting data on the page: title and text taken from the page"]
    if not title:
        raise ValueError("the page has no title; paste the posting text instead")
    job = NormalizedJob(
        source_key=MANUAL_SOURCE,
        source_job_id=job_id_for(url),
        company_name=company,
        title=title,
        url=url,
        apply_url=url,
        description_text=text,
        remote_type=_remote_from_text(f"{title}\n{text[:3000]}"),
        attribution="added manually by the owner",
    )
    return PageParse(job, "page-text", warnings)


def from_pasted_text(
    title: str, company: str, text: str, url: str | None, location: str | None = None
) -> NormalizedJob:
    title = " ".join(title.split())
    company = " ".join(company.split())
    if not title or len(title) > 300:
        raise ValueError("title must be 1–300 characters")
    if not company or len(company) > 200:
        raise ValueError("company must be 1–200 characters")
    if len(text) > MAX_TEXT:
        raise ValueError(f"text is longer than {MAX_TEXT} characters")
    body = html_to_text(text) if "<" in text and ">" in text else text.strip()
    basis = url or f"{company}|{title}|{hashlib.sha256(body.encode()).hexdigest()}"
    key_url = url or f"manual://{job_id_for(basis)}"
    locations = [location.strip()[:200]] if location and location.strip() else []
    return NormalizedJob(
        source_key=MANUAL_SOURCE,
        source_job_id=job_id_for(basis),
        company_name=company,
        title=title,
        url=key_url,
        apply_url=url,
        locations=locations,
        description_text=body,
        remote_type=_remote_from_text(f"{title}\n{location or ''}\n{body[:3000]}"),
        attribution="pasted by the owner",
    )


# ----------------------------------------------------------------------- JSON-LD


def _json_ld_items(raw: str) -> list[dict[str, Any]]:
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return []
    items: list[Any] = data if isinstance(data, list) else [data]
    out: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            out.append(item)
            graph = item.get("@graph")
            if isinstance(graph, list):
                out.extend(g for g in graph if isinstance(g, dict))
    return out


def _is_job_posting(item: dict[str, Any]) -> bool:
    kind = item.get("@type")
    kinds = kind if isinstance(kind, list) else [kind]
    return "JobPosting" in kinds


def _from_json_ld(item: dict[str, Any], url: str, company_hint: str | None) -> PageParse:
    warnings: list[str] = []
    title = " ".join(str(item.get("title") or "").split())[:300]
    if not title:
        raise ValueError("the posting data has no title")
    org = item.get("hiringOrganization")
    company = company_hint or (
        str(org.get("name")) if isinstance(org, dict) and org.get("name") else _host_label(url)
    )
    description = html_to_text(str(item.get("description") or ""))[:MAX_TEXT]
    locations = _locations(item.get("jobLocation"))
    remote = RemoteType.UNKNOWN
    if str(item.get("jobLocationType") or "").upper() == "TELECOMMUTE":
        remote = RemoteType.REMOTE
    elif locations:
        remote = _remote_from_text(f"{title}\n{description[:3000]}")
        if remote == RemoteType.UNKNOWN:
            remote = RemoteType.ONSITE
    else:
        remote = _remote_from_text(f"{title}\n{description[:3000]}")
    regions = _regions(item.get("applicantLocationRequirements"))
    evidence = [
        EligibilityEvidence(r, MANUAL_SOURCE, "applicantLocationRequirements") for r in regions
    ]
    posted = _date(item.get("datePosted"))
    if item.get("datePosted") and posted is None:
        warnings.append("datePosted could not be read")
    valid_through = _date(item.get("validThrough"))
    if valid_through is not None and valid_through < datetime.now(UTC):
        warnings.append(f"the page says applications closed on {valid_through:%Y-%m-%d}")
    job = NormalizedJob(
        source_key=MANUAL_SOURCE,
        source_job_id=job_id_for(url),
        company_name=company,
        title=title,
        url=url,
        apply_url=str(item.get("url") or url)
        if str(item.get("url") or "").startswith("http")
        else url,
        locations=locations,
        remote_type=remote,
        allowed_regions=regions,
        eligibility_evidence=evidence,
        posted_at=posted,
        posted_at_kind=PostedAtKind.ORIGINAL if posted else PostedAtKind.UNKNOWN,
        description_text=description,
        salary=_salary(item.get("baseSalary")),
        employment_type=_text(item.get("employmentType")),
        attribution="added manually by the owner",
    )
    return PageParse(job, "json-ld", warnings)


def _locations(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value] if value else []
    out = []
    for loc in items:
        if not isinstance(loc, dict):
            continue
        addr = loc.get("address")
        if isinstance(addr, dict):
            parts = [
                _text(addr.get(k)) for k in ("addressLocality", "addressRegion", "addressCountry")
            ]
            text = ", ".join(p for p in parts if p)
            if text:
                out.append(text[:200])
        elif isinstance(addr, str) and addr.strip():
            out.append(addr.strip()[:200])
    return list(dict.fromkeys(out))[:20]


def _regions(value: Any) -> list[str]:
    items = value if isinstance(value, list) else [value] if value else []
    out = []
    for r in items:
        if isinstance(r, dict) and r.get("name"):
            out.append(str(r["name"])[:100])
        elif isinstance(r, str) and r.strip():
            out.append(r.strip()[:100])
    return out[:30]


def _text(value: Any) -> str | None:
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if v)
    if isinstance(value, dict):
        value = value.get("name")
    text = " ".join(str(value or "").split())
    return text[:200] or None


def _date(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


_UNIT = {
    "YEAR": SalaryPeriod.YEAR,
    "MONTH": SalaryPeriod.MONTH,
    "WEEK": SalaryPeriod.WEEK,
    "DAY": SalaryPeriod.DAY,
    "HOUR": SalaryPeriod.HOUR,
}


def _salary(value: Any) -> Salary:
    if not isinstance(value, dict):
        return Salary()
    currency = _text(value.get("currency"))
    amount = value.get("value")
    lo = hi = None
    unit = SalaryPeriod.UNKNOWN
    if isinstance(amount, dict):
        lo = _num(amount.get("minValue"))
        hi = _num(amount.get("maxValue"))
        if lo is None and hi is None:
            lo = hi = _num(amount.get("value"))
        unit = _UNIT.get(str(amount.get("unitText") or "").upper(), SalaryPeriod.UNKNOWN)
    else:
        lo = hi = _num(amount)
    if lo is None and hi is None:
        return Salary()
    cur = currency.upper() if currency and re.fullmatch(r"[A-Za-z]{3}", currency) else None
    lo_s = "" if lo is None else str(lo)
    hi_s = "" if hi is None else str(hi)
    raw = f"{cur or ''} {lo_s}–{hi_s} {unit.value}".strip()
    return Salary(raw=raw, min=lo, max=hi, currency=cur, period=unit, kind="base")


def _num(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return num if num.is_finite() and num > 0 else None


def _meta(tree: LexborHTMLParser, prop: str) -> str | None:
    node = tree.css_first(f'meta[property="{prop}"]') or tree.css_first(f'meta[name="{prop}"]')
    content = node.attributes.get("content") if node is not None else None
    return " ".join(content.split()) if content else None


def _host_label(url: str) -> str:
    host = (urlsplit(url).hostname or "unknown").lower()
    parts = [p for p in host.split(".") if p not in ("www", "jobs", "careers", "boards", "apply")]
    return (parts[0] if parts else host).capitalize()


_REMOTE = re.compile(r"\b(fully remote|remote[- ]first|100% remote|work from home|remote)\b", re.I)
_HYBRID = re.compile(r"\bhybrid\b", re.I)


def _remote_from_text(text: str) -> RemoteType:
    if _HYBRID.search(text):
        return RemoteType.HYBRID
    if _REMOTE.search(text):
        return RemoteType.REMOTE
    return RemoteType.UNKNOWN
