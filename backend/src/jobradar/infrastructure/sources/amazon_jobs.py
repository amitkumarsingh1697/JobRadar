"""Amazon careers (amazon.jobs) search, owner override for one personal install.

amazon.jobs publishes no job API terms; its robots.txt disallows only ``/internal``
paths, and the site's own search page reads this JSON:
  GET https://www.amazon.jobs/en/search.json?base_query=..&normalized_country_code[]=IND
      &offset=0&result_limit=100&sort=recent
(``loc_query`` is ignored by the site; the country code filters.) The source is
GO-VERIFY (off until a live probe passes), flagged for legal review, never used in SaaS,
and gentle: a few search terms, at most 200 postings per term, one request every 3 s.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar

from jobradar.config.settings import get_settings
from jobradar.domain.jobs import NormalizedJob, PostedAtKind, RejectedRecord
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
    text_or_none,
)
from jobradar.infrastructure.sources.common import remote_type_from_text

SITE = "https://www.amazon.jobs"
API = f"{SITE}/en/search.json"
PAGE = 100
MAX_PER_QUERY = 200
COMPANY = "Amazon"


def _csv(raw: str, limit: int) -> list[str]:
    return list(dict.fromkeys(t.strip() for t in raw.split(",") if t.strip()))[:limit]


def queries() -> list[tuple[str, str]]:
    """(search term, ISO-3 country) pairs from JR_CAREERS_SEARCH_TERMS and
    JR_CAREERS_COUNTRY_CODES; empty settings mean one unfiltered query."""
    s = get_settings()
    terms = _csv(s.careers_search_terms, 8) or [""]
    countries = [c.upper() for c in _csv(s.careers_country_codes, 4)] or [""]
    return [(t, c) for t in terms for c in countries]


def posted(value: Any) -> datetime | None:
    """ "December 17, 2026" -> that date (UTC)."""
    text = text_or_none(value)
    if not text:
        return None
    try:
        return datetime.strptime(text, "%B %d, %Y").replace(tzinfo=UTC)
    except ValueError:
        return None


class AmazonJobsAdapter:
    key: ClassVar[str] = "amazon_jobs"
    display_name: ClassVar[str] = "Amazon careers"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.BOARD
    feasibility: ClassVar[Feasibility] = Feasibility.GO_VERIFY
    capability: ClassVar[Capability] = Capability(
        structured_remote=False,
        structured_regions=True,
        salary=False,
        posted_at_meaning="posted_date (day only)",
        full_description=True,
        notes="Owner override (no published API terms; robots.txt allows the search). "
        "Searches JR_CAREERS_SEARCH_TERMS in JR_CAREERS_COUNTRY_CODES, 200 per query.",
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=3.0)
    attribution: ClassVar[str] = "Amazon careers (amazon.jobs)"
    hosts: ClassVar[tuple[str, ...]] = ("www.amazon.jobs",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        payloads: list[RawPayload] = []
        seen: set[str] = set()
        for term, country in queries():
            for offset in range(0, MAX_PER_QUERY, PAGE):
                params = {"base_query": term, "offset": str(offset),
                          "result_limit": str(PAGE), "sort": "recent"}  # fmt: skip
                if country:
                    params["normalized_country_code[]"] = country
                response = await fetcher.get(
                    API, params=params, allowed_content_types=["application/json"]
                )
                data = json.loads(response.body or b"{}")
                jobs = data.get("jobs") or []
                fresh = [j for j in jobs if str(j.get("id_icims") or j.get("id")) not in seen]
                seen.update(str(j.get("id_icims") or j.get("id")) for j in fresh)
                body = json.dumps({"jobs": fresh}).encode()
                payloads.append(
                    RawPayload(
                        self.key,
                        response.url,
                        response.content_type,
                        body,
                        now_utc(),
                        page=len(payloads),
                    )
                )
                if len(jobs) < PAGE:
                    break
        return payloads

    def parse(self, payload: RawPayload) -> ParseResult:
        result = ParseResult()
        for item in load_json(payload).get("jobs") or []:
            job_id = text_or_none(item.get("id_icims")) or text_or_none(item.get("id"))
            title = text_or_none(item.get("title"))
            path = text_or_none(item.get("job_path"))
            if not job_id or not title or not path or not path.startswith("/"):
                result.rejected.append(
                    RejectedRecord(self.key, job_id, "missing id, title or path")
                )
                continue
            url = f"{SITE}{path}"
            apply_url = text_or_none(item.get("url_next_step"))
            if not (apply_url or "").startswith("https://"):
                apply_url = url
            places = [text_or_none(item.get("normalized_location")),
                      text_or_none(item.get("location"))]  # fmt: skip
            locations = list(dict.fromkeys(p for p in places if p))
            when = posted(item.get("posted_date"))
            sections = [
                html_to_text(item.get("description")),
                "Basic qualifications\n" + html_to_text(item.get("basic_qualifications"))
                if item.get("basic_qualifications")
                else "",
                "Preferred qualifications\n" + html_to_text(item.get("preferred_qualifications"))
                if item.get("preferred_qualifications")
                else "",
            ]
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=job_id,
                    company_name=COMPANY,
                    title=title,
                    url=url,
                    apply_url=apply_url,
                    locations=locations,
                    remote_type=remote_type_from_text(" ".join(locations)),
                    posted_at=when,
                    posted_at_kind=PostedAtKind.LAST_PUBLISHED if when else PostedAtKind.UNKNOWN,
                    description_text="\n\n".join(x for x in sections if x).strip(),
                    employment_type=text_or_none(item.get("job_schedule_type")),
                    department=text_or_none(item.get("job_category")),
                    company_domain="amazon.com",
                    careers_url=SITE,
                    attribution=self.attribution,
                    raw_fields={
                        "team": item.get("team"),
                        "is_manager": item.get("is_manager"),
                        "country_code": item.get("country_code"),
                    },
                )
            )
        return result
