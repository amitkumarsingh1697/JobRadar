"""Hacker News "Ask HN: Who is hiring?" (SOURCE_FEASIBILITY: GO-VERIFY, moved to Phase 2B).

Uses the public HN Search API by Algolia (no key):
1. GET https://hn.algolia.com/api/v1/search_by_date?tags=story,author_whoishiring
   → the latest monthly "Who is hiring?" story.
2. GET https://hn.algolia.com/api/v1/items/{id} → the story with its comment tree.
Each top-level comment is one employer post. By community convention its first line is
"Company | Role | Location | REMOTE/ONSITE | …". Posts that do not follow it are rejected
with a reason, never guessed. Field names are verified only by the live probe.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from typing import Any, ClassVar

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from jobradar.domain.jobs import NormalizedJob, PostedAtKind, RejectedRecord, RemoteType
from jobradar.domain.text import html_to_text
from jobradar.infrastructure.net.safe_fetch import SafeFetcher
from jobradar.infrastructure.sources.base import (
    BoardRef,
    Capability,
    Feasibility,
    ParseResult,
    RatePolicy,
    RawPayload,
    SourceKind,
    load_json,
    now_utc,
    parse_iso,
    text_or_none,
)

SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
ITEM = "https://hn.algolia.com/api/v1/items/{id}"
THREAD_TITLE = re.compile(r"^ask hn: who is hiring\?", re.IGNORECASE)
_ROLE = re.compile(
    r"\b(engineer|developer|programmer|architect|lead|sre|devops|scientist|manager|cto|"
    r"head of|staff|principal|swe|sde|full[- ]?stack|backend|frontend)\b",
    re.IGNORECASE,
)
# A role segment may mention the employment type ("Senior Engineer (Full Time)"), but
# links, pay and internships mean it is not a role title we can use.
_NOT_ROLE = re.compile(
    r"(https?://|www\.|\$|€|£|₹|\b\d+k\b|equity|salary|visa|\bintern(ship)?s?\b)",
    re.IGNORECASE,
)
_EMPLOYMENT_NOTE = re.compile(
    r"\s*[(\[]\s*(full[- ]?time|part[- ]?time|contract)[^)\]]*[)\]]", re.IGNORECASE
)
_REMOTE = re.compile(r"\bremote\b", re.IGNORECASE)
_ONSITE = re.compile(r"\b(onsite|on-site|in[- ]office)\b", re.IGNORECASE)
_HYBRID = re.compile(r"\bhybrid\b", re.IGNORECASE)
_NOT_LOCATION = re.compile(
    r"(https?://|www\.|\$|€|£|₹|\b\d+k\b|equity|salary|visa|full[- ]?time|part[- ]?time|"
    r"contract|intern)",
    re.IGNORECASE,
)


class HackerNewsAdapter:
    key: ClassVar[str] = "hackernews"
    display_name: ClassVar[str] = "Hacker News: Who is hiring"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.BOARD
    feasibility: ClassVar[Feasibility] = Feasibility.GO_VERIFY
    capability: ClassVar[Capability] = Capability(
        structured_remote=False,
        structured_regions=False,
        salary=False,
        posted_at_meaning="comment time (original)",
        full_description=True,
        notes="Free text; company, role and location come from the first line convention.",
    )
    # A new thread appears once a month; two fetches a day are plenty.
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=2.0, max_fetches_per_24h=2)
    attribution: ClassVar[str] = "Hacker News (news.ycombinator.com) via HN Search by Algolia"
    hosts: ClassVar[tuple[str, ...]] = ("hn.algolia.com",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        listing = await fetcher.get(
            SEARCH,
            params={"tags": "story,author_whoishiring", "hitsPerPage": "10"},
            allowed_content_types=["application/json"],
        )
        story_id = latest_thread_id(json.loads(listing.body.decode("utf-8")))
        if story_id is None:
            return []
        response = await fetcher.get(
            ITEM.format(id=story_id), allowed_content_types=["application/json"]
        )
        return [RawPayload(self.key, response.url, response.content_type, response.body, now_utc())]

    def parse(self, payload: RawPayload) -> ParseResult:
        result = ParseResult()
        data = load_json(payload)
        if not isinstance(data, dict) or not THREAD_TITLE.match(str(data.get("title") or "")):
            result.rejected.append(RejectedRecord(self.key, None, "not a Who is hiring thread"))
            return result
        for child in data.get("children") or []:
            if not isinstance(child, dict):
                continue
            job, reason = parse_post(child, self.attribution)
            if job is None:
                comment_id = str(child.get("id") or "") or None
                result.rejected.append(RejectedRecord(self.key, comment_id, reason))
            else:
                result.jobs.append(job)
        return result


def latest_thread_id(listing: Any) -> int | None:
    hits = listing.get("hits") if isinstance(listing, dict) else None
    threads = [
        h
        for h in hits or []
        if isinstance(h, dict) and THREAD_TITLE.match(str(h.get("title") or ""))
    ]
    threads.sort(key=lambda h: int(h.get("created_at_i") or 0), reverse=True)
    if not threads:
        return None
    try:
        return int(threads[0]["objectID"])
    except (KeyError, TypeError, ValueError):
        return None


def parse_post(child: dict[str, Any], attribution: str) -> tuple[NormalizedJob | None, str]:
    comment_id = child.get("id")
    markup = child.get("text")
    if not comment_id or not isinstance(markup, str) or not markup.strip():
        return None, "deleted or empty comment"
    first, links = _first_line_and_links(markup)
    parts = [p.strip() for p in first.split("|") if p.strip()]
    if len(parts) < 2:
        return None, "first line does not follow 'Company | Role | Location'"
    company = text_or_none(parts[0])
    if not company or len(company) > 120 or (_ROLE.search(company) and len(parts) == 2):
        return None, "company name not recognised in the first line"
    roles = [p for p in parts[1:] if _ROLE.search(p) and not _NOT_ROLE.search(p)]
    if not roles:
        return None, "no engineering role named in the first line"
    title = (_EMPLOYMENT_NOTE.sub("", roles[0]).strip() or roles[0])[:200]
    locations = [
        p[:100]
        for p in parts[1:]
        if p not in roles
        and not _NOT_LOCATION.search(p)
        and not _REMOTE.fullmatch(p.strip())
        and len(p) <= 100
    ][:3]
    if _HYBRID.search(first):
        remote_type = RemoteType.HYBRID
    elif _REMOTE.search(first):
        remote_type = RemoteType.REMOTE
    elif _ONSITE.search(first):
        remote_type = RemoteType.ONSITE
    else:
        remote_type = RemoteType.UNKNOWN
    posted = parse_iso(child.get("created_at"))
    url = f"https://news.ycombinator.com/item?id={int(comment_id)}"
    apply = next((link for link in links if "news.ycombinator.com" not in link), None)
    return (
        NormalizedJob(
            source_key="hackernews",
            source_job_id=str(int(comment_id)),
            company_name=company,
            title=title,
            url=url,
            apply_url=apply or url,
            locations=locations,
            remote_type=remote_type,
            posted_at=posted,
            posted_at_kind=PostedAtKind.ORIGINAL if posted else PostedAtKind.UNKNOWN,
            description_text=html_to_text(markup),
            careers_url=apply,
            attribution=attribution,
            raw_fields={"first_line": first[:500]},
        ),
        "",
    )


def _first_line_and_links(markup: str) -> tuple[str, list[str]]:
    tree = HTMLParser(markup)
    links = [
        href
        for node in tree.css("a[href]")
        if (href := (node.attributes.get("href") or "").strip()).startswith("https://")
    ]
    # HN separates paragraphs with <p>; the first paragraph is the header line.
    head = re.split(r"<p>", markup, maxsplit=1, flags=re.IGNORECASE)[0]
    first = html_to_text(head).splitlines()[0] if html_to_text(head) else ""
    return first.strip(), links
