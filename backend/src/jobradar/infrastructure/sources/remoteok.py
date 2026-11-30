"""Remote OK public API (SOURCE_FEASIBILITY #13, GO).

GET https://remoteok.com/api  -> JSON array; element 0 is the legal notice, not a job.
Terms: link back to the Remote OK URL (followed) and mention Remote OK as the source,
otherwise API access may be suspended. ``salary_min/max = 0`` means not disclosed.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar

from jobradar.domain.jobs import (
    EligibilityEvidence,
    NormalizedJob,
    PostedAtKind,
    RejectedRecord,
    RemoteType,
    Salary,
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
    load_json,
    now_utc,
    parse_epoch,
    parse_iso,
    text_or_none,
    to_decimal,
)
from jobradar.infrastructure.sources.common import salary_period

API = "https://remoteok.com/api"


class RemoteOKAdapter:
    key: ClassVar[str] = "remoteok"
    display_name: ClassVar[str] = "Remote OK"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.BOARD
    feasibility: ClassVar[Feasibility] = Feasibility.GO
    capability: ClassVar[Capability] = Capability(
        structured_remote=True,
        structured_regions=False,
        salary=True,
        posted_at_meaning="original (epoch)",
        full_description=True,
        notes="'location' is free text; eligibility inferred later.",
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=5.0)
    attribution: ClassVar[str] = "Remote OK (remoteok.com)"
    hosts: ClassVar[tuple[str, ...]] = ("remoteok.com",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        response = await fetcher.get(API, allowed_content_types=["application/json"])
        return [RawPayload(self.key, response.url, response.content_type, response.body, now_utc())]

    def parse(self, payload: RawPayload) -> ParseResult:
        result = ParseResult()
        data: Any = load_json(payload)
        if not isinstance(data, list):
            result.rejected.append(RejectedRecord(self.key, None, "response is not a JSON list"))
            return result
        for item in data:
            if not isinstance(item, dict) or "legal" in item:
                continue  # the first element is the terms notice
            job_id = text_or_none(str(item.get("id") or ""))
            title = text_or_none(item.get("position"))
            company = text_or_none(item.get("company"))
            url = text_or_none(item.get("url"))
            if not job_id or not title or not company or not url:
                result.rejected.append(
                    RejectedRecord(self.key, job_id, "missing id, position, company or url")
                )
                continue
            location = text_or_none(item.get("location"))
            posted = parse_epoch(item.get("epoch")) or parse_iso(item.get("date"))
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=job_id,
                    company_name=company,
                    title=title,
                    url=url,
                    apply_url=text_or_none(item.get("apply_url")) or url,
                    locations=[location] if location else [],
                    remote_type=RemoteType.REMOTE,
                    eligibility_evidence=[
                        EligibilityEvidence(
                            quote=f"location: {location}", source_key=self.key, field="location"
                        )
                    ]
                    if location
                    else [],
                    posted_at=posted,
                    posted_at_kind=PostedAtKind.ORIGINAL if posted else PostedAtKind.UNKNOWN,
                    description_text=html_to_text(item.get("description")),
                    salary=Salary(
                        min=to_decimal(item.get("salary_min")),
                        max=to_decimal(item.get("salary_max")),
                        currency="USD"
                        if (item.get("salary_min") or item.get("salary_max"))
                        else None,
                        period=salary_period("year")
                        if (item.get("salary_min") or item.get("salary_max"))
                        else salary_period(None),
                    ),
                    tags=[str(t) for t in item.get("tags") or []],
                    attribution=self.attribution,
                )
            )
        return result
