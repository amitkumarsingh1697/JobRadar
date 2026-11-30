"""Remotive public API (SOURCE_FEASIBILITY #12, GO with strict limits).

GET https://remotive.com/api/remote-jobs
Docs: "max. 4 times a day"; "more than 2x per minute will be blocked"; jobs are delayed by
24 hours; link back to the Remotive URL and mention Remotive as the source; do not
submit Remotive jobs to third-party sites. The 4-per-24-hours cap is enforced from the
database by the run service (``rate_policy.max_fetches_per_24h``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import ClassVar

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
    parse_iso,
    text_or_none,
)

API = "https://remotive.com/api/remote-jobs"


class RemotiveAdapter:
    key: ClassVar[str] = "remotive"
    display_name: ClassVar[str] = "Remotive"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.BOARD
    feasibility: ClassVar[Feasibility] = Feasibility.GO
    capability: ClassVar[Capability] = Capability(
        structured_remote=True,
        structured_regions=True,
        salary=False,
        posted_at_meaning="publication_date (original; shown 24 h delayed)",
        full_description=True,
        notes="candidate_required_location is the eligibility text; salary is free text.",
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=60.0, max_fetches_per_24h=4)
    attribution: ClassVar[str] = "Remotive (remotive.com)"
    hosts: ClassVar[tuple[str, ...]] = ("remotive.com",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        response = await fetcher.get(
            API, params={"category": "software-dev"}, allowed_content_types=["application/json"]
        )
        return [RawPayload(self.key, response.url, response.content_type, response.body, now_utc())]

    def parse(self, payload: RawPayload) -> ParseResult:
        result = ParseResult()
        for item in load_json(payload).get("jobs", []):
            job_id = text_or_none(str(item.get("id") or ""))
            title = text_or_none(item.get("title"))
            company = text_or_none(item.get("company_name"))
            url = text_or_none(item.get("url"))
            if not job_id or not title or not company or not url:
                result.rejected.append(
                    RejectedRecord(self.key, job_id, "missing id, title, company_name or url")
                )
                continue
            region = text_or_none(item.get("candidate_required_location"))
            posted = parse_iso(item.get("publication_date"))
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=job_id,
                    company_name=company,
                    title=title,
                    url=url,
                    apply_url=url,
                    locations=[region] if region else [],
                    remote_type=RemoteType.REMOTE,
                    allowed_regions=[r.strip() for r in region.split(",")] if region else [],
                    eligibility_evidence=[
                        EligibilityEvidence(
                            quote=f"candidate_required_location: {region}",
                            source_key=self.key,
                            field="candidate_required_location",
                        )
                    ]
                    if region
                    else [],
                    posted_at=posted,
                    posted_at_kind=PostedAtKind.ORIGINAL if posted else PostedAtKind.UNKNOWN,
                    description_text=html_to_text(item.get("description")),
                    salary=Salary(raw=text_or_none(item.get("salary"))),
                    employment_type=text_or_none(item.get("job_type")),
                    tags=[str(t) for t in item.get("tags") or []],
                    attribution=self.attribution,
                )
            )
        return result
