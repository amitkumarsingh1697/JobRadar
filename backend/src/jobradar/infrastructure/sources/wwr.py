"""We Work Remotely RSS (SOURCE_FEASIBILITY #15, GO).

GET https://weworkremotely.com/categories/remote-programming-jobs.rss (and other categories)
"Anyone can use the feed, all we ask is that you attribute the links back."
Item titles are "Company: Job title". The ``region`` element carries eligibility text.
XML is parsed with defusedxml first (rejects entity-expansion attacks), then feedparser.
"""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from typing import ClassVar

import defusedxml.ElementTree as SafeET
import feedparser

from jobradar.domain.jobs import (
    EligibilityEvidence,
    NormalizedJob,
    PostedAtKind,
    RejectedRecord,
    RemoteType,
)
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
    now_utc,
    parse_epoch,
    text_or_none,
)

FEEDS = (
    "https://weworkremotely.com/categories/remote-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-back-end-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-full-stack-programming-jobs.rss",
    "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
)


class WeWorkRemotelyAdapter:
    key: ClassVar[str] = "wwr"
    display_name: ClassVar[str] = "We Work Remotely"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.BOARD
    feasibility: ClassVar[Feasibility] = Feasibility.GO
    capability: ClassVar[Capability] = Capability(
        structured_remote=True,
        structured_regions=True,
        salary=False,
        posted_at_meaning="pubDate (original)",
        full_description=True,
        notes="No salary field. Category feeds only.",
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=5.0)
    attribution: ClassVar[str] = "We Work Remotely (weworkremotely.com)"
    hosts: ClassVar[tuple[str, ...]] = ("weworkremotely.com",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        payloads = []
        for page, url in enumerate(FEEDS):
            response = await fetcher.get(
                url, allowed_content_types=["application/rss+xml", "application/xml", "text/xml"]
            )
            payloads.append(
                RawPayload(
                    self.key,
                    response.url,
                    response.content_type,
                    response.body,
                    now_utc(),
                    page=page,
                )
            )
        return payloads

    def parse(self, payload: RawPayload) -> ParseResult:
        result = ParseResult()
        try:
            SafeET.fromstring(payload.body)
        except Exception as exc:  # defusedxml raises several types; all mean "do not parse"
            result.rejected.append(
                RejectedRecord(self.key, None, f"unsafe or invalid XML: {type(exc).__name__}")
            )
            return result
        feed = feedparser.parse(payload.body)
        for entry in feed.entries:
            link = text_or_none(entry.get("link"))
            guid = text_or_none(entry.get("id")) or link
            raw_title = text_or_none(entry.get("title")) or ""
            company, _, title = raw_title.partition(": ")
            if not guid or not link or not title or not company:
                result.rejected.append(
                    RejectedRecord(self.key, guid, "missing link or 'Company: Title' format")
                )
                continue
            region = text_or_none(entry.get("region"))
            published = entry.get("published_parsed")
            posted = parse_epoch(calendar.timegm(published)) if published else None
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=guid,
                    company_name=company.strip(),
                    title=title.strip(),
                    url=link,
                    apply_url=link,
                    locations=[region] if region else [],
                    remote_type=RemoteType.REMOTE,
                    allowed_regions=[r.strip() for r in region.split(",")] if region else [],
                    eligibility_evidence=[
                        EligibilityEvidence(
                            quote=f"region: {region}", source_key=self.key, field="region"
                        )
                    ]
                    if region
                    else [],
                    posted_at=posted,
                    posted_at_kind=PostedAtKind.ORIGINAL if posted else PostedAtKind.UNKNOWN,
                    description_text=html_to_text(entry.get("summary") or entry.get("description")),
                    employment_type=text_or_none(entry.get("type")),
                    tags=[text_or_none(entry.get("category")) or ""]
                    if entry.get("category")
                    else [],
                    attribution=self.attribution,
                )
            )
        return result
