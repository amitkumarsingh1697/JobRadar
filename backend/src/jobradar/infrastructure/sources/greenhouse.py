"""Greenhouse Job Board API (SOURCE_FEASIBILITY #1, GO).

GET https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true
No auth for reading. No structured remote flag: remote/India eligibility comes from the
location text and description, so ``remote_type`` is set only from explicit words.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import ClassVar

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
    parse_iso,
    text_or_none,
)
from jobradar.infrastructure.sources.common import remote_type_from_text

API = "https://boards-api.greenhouse.io/v1/boards/{token}/jobs"


class GreenhouseAdapter:
    key: ClassVar[str] = "greenhouse"
    display_name: ClassVar[str] = "Greenhouse"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.ATS
    feasibility: ClassVar[Feasibility] = Feasibility.GO
    capability: ClassVar[Capability] = Capability(
        structured_remote=False,
        structured_regions=False,
        salary=False,
        posted_at_meaning="first_published when present, else updated_at",
        full_description=True,
        notes="Remote and India eligibility must be inferred from text.",
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=1.0)
    attribution: ClassVar[str] = "Company careers page (Greenhouse)"
    hosts: ClassVar[tuple[str, ...]] = ("boards-api.greenhouse.io",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        payloads = []
        for board in boards:
            url = API.format(token=board.board_token)
            response = await fetcher.get(
                url, params={"content": "true"}, allowed_content_types=["application/json"]
            )
            payloads.append(
                RawPayload(
                    self.key,
                    response.url,
                    response.content_type,
                    response.body,
                    now_utc(),
                    board=board,
                )
            )
        return payloads

    def parse(self, payload: RawPayload) -> ParseResult:
        result = ParseResult()
        data = load_json(payload)
        board = payload.board
        for item in data.get("jobs", []):
            job_id = str(item.get("id") or "")
            title = text_or_none(item.get("title"))
            url = text_or_none(item.get("absolute_url"))
            if not job_id or not title or not url:
                result.rejected.append(
                    RejectedRecord(self.key, job_id or None, "missing id, title or absolute_url")
                )
                continue
            location = text_or_none((item.get("location") or {}).get("name"))
            offices = [text_or_none(o.get("name")) for o in item.get("offices") or []]
            locations = [x for x in [location, *offices] if x]
            locations = list(dict.fromkeys(locations))
            first_published = parse_iso(item.get("first_published"))
            updated = parse_iso(item.get("updated_at"))
            description = html_to_text(item.get("content"))
            departments = [d.get("name") for d in item.get("departments") or [] if d.get("name")]
            company = board.company_name if board else text_or_none(item.get("company_name")) or ""
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=f"{board.board_token if board else ''}:{job_id}",
                    company_name=company,
                    title=title,
                    url=url,
                    apply_url=url,
                    locations=locations,
                    remote_type=remote_type_from_text(" ".join(locations)),
                    posted_at=first_published or updated,
                    posted_at_kind=(
                        PostedAtKind.ORIGINAL
                        if first_published
                        else PostedAtKind.LAST_UPDATED
                        if updated
                        else PostedAtKind.UNKNOWN
                    ),
                    description_text=description,
                    department=departments[0] if departments else None,
                    careers_url=f"https://boards.greenhouse.io/{board.board_token}"
                    if board
                    else None,
                    attribution=self.attribution,
                    raw_fields={"internal_job_id": item.get("internal_job_id")},
                )
            )
        return result
