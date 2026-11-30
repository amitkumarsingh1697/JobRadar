"""Himalayas public jobs API (SOURCE_FEASIBILITY #14, GO; best remote-eligibility signal).

GET https://himalayas.app/jobs/api?limit=20&offset=N  (≤ 20 per page)
``locationRestrictions`` empty means worldwide; listing "India" means India is allowed.
``pubDate`` is the last update, not the original posting. ``salaryPeriod`` must be honoured
(salaries are not normalized to annual since 2026-06-08). Field names other than those
quoted in the docs are verified by the live probe.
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
    parse_epoch,
    parse_iso,
    text_or_none,
    to_decimal,
)
from jobradar.infrastructure.sources.common import salary_period

API = "https://himalayas.app/jobs/api"
PAGE_SIZE = 20


class HimalayasAdapter:
    key: ClassVar[str] = "himalayas"
    display_name: ClassVar[str] = "Himalayas"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.BOARD
    feasibility: ClassVar[Feasibility] = Feasibility.GO
    capability: ClassVar[Capability] = Capability(
        structured_remote=True,
        structured_regions=True,
        salary=True,
        posted_at_meaning="last_updated",
        full_description=True,
        notes="Remote-only board; ≤24 h delayed. Apply must use applicationLink.",
    )
    # Without a key: 60 requests/min documented; we stay far below.
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=2.0, max_pages=5)
    attribution: ClassVar[str] = "Himalayas (himalayas.app)"
    hosts: ClassVar[tuple[str, ...]] = ("himalayas.app",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        payloads = []
        for page in range(self.rate_policy.max_pages):
            response = await fetcher.get(
                API,
                params={"limit": str(PAGE_SIZE), "offset": str(page * PAGE_SIZE)},
                allowed_content_types=["application/json"],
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
            if len(load_json(payloads[-1]).get("jobs", [])) < PAGE_SIZE:
                break
        return payloads

    def parse(self, payload: RawPayload) -> ParseResult:
        result = ParseResult()
        for item in load_json(payload).get("jobs", []):
            guid = text_or_none(item.get("guid")) or text_or_none(item.get("applicationLink"))
            title = text_or_none(item.get("title"))
            company = text_or_none(item.get("companyName"))
            apply_url = text_or_none(item.get("applicationLink"))
            if not guid or not title or not company or not apply_url:
                result.rejected.append(
                    RejectedRecord(
                        self.key, guid, "missing guid, title, companyName or applicationLink"
                    )
                )
                continue
            restrictions = [str(x) for x in item.get("locationRestrictions") or [] if x]
            evidence = [
                EligibilityEvidence(
                    quote="locationRestrictions: "
                    + (", ".join(restrictions) if restrictions else "[] (worldwide)"),
                    source_key=self.key,
                    field="locationRestrictions",
                )
            ]
            updated = parse_epoch(item.get("pubDate")) or parse_iso(item.get("pubDate"))
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=guid,
                    company_name=company,
                    title=title,
                    url=text_or_none(item.get("guid")) or apply_url,
                    apply_url=apply_url,
                    locations=restrictions or ["Worldwide"],
                    remote_type=RemoteType.REMOTE,
                    allowed_regions=restrictions or ["*"],
                    eligibility_evidence=evidence,
                    posted_at=updated,
                    posted_at_kind=PostedAtKind.LAST_UPDATED if updated else PostedAtKind.UNKNOWN,
                    description_text=html_to_text(item.get("description"))
                    or (text_or_none(item.get("excerpt")) or ""),
                    salary=Salary(
                        min=to_decimal(item.get("minSalary")),
                        max=to_decimal(item.get("maxSalary")),
                        currency=text_or_none(item.get("currency") or item.get("salaryCurrency")),
                        period=salary_period(item.get("salaryPeriod")),
                        kind=None,
                    ),
                    employment_type=text_or_none(item.get("employmentType")),
                    tags=[str(c) for c in item.get("categories") or []],
                    attribution=self.attribution,
                    raw_fields={
                        "seniority": item.get("seniority"),
                        "timezoneRestrictions": item.get("timezoneRestrictions"),
                    },
                )
            )
        return result
