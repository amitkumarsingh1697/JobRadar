"""Lever public Postings API (SOURCE_FEASIBILITY #3, GO-VERIFY).

GET https://api.lever.co/v0/postings/{site}?mode=json
The official doc could not be read in Phase 0 and the endpoint was not reachable from
the documentation tool. The adapter is **disabled by default** and is enabled only after
a live probe from the owner's host returns JSON for a known company (Phase 1 gate).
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
    text_or_none,
    to_decimal,
)
from jobradar.infrastructure.sources.common import remote_type_from_text, salary_period

API = "https://api.lever.co/v0/postings/{token}"

_WORKPLACE = {"remote": RemoteType.REMOTE, "hybrid": RemoteType.HYBRID, "onsite": RemoteType.ONSITE}


class LeverAdapter:
    key: ClassVar[str] = "lever"
    display_name: ClassVar[str] = "Lever"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.ATS
    feasibility: ClassVar[Feasibility] = Feasibility.GO_VERIFY
    capability: ClassVar[Capability] = Capability(
        structured_remote=True,
        structured_regions=False,
        salary=True,
        posted_at_meaning="createdAt (assumed original; unverified)",
        full_description=True,
        notes="Field names from third-party documentation; verified only by the live probe.",
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=1.0)
    attribution: ClassVar[str] = "Company careers page (Lever)"
    hosts: ClassVar[tuple[str, ...]] = ("api.lever.co",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        payloads = []
        for board in boards:
            response = await fetcher.get(
                API.format(token=board.board_token),
                params={"mode": "json"},
                allowed_content_types=["application/json"],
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
        if not isinstance(data, list):
            result.rejected.append(RejectedRecord(self.key, None, "response is not a JSON list"))
            return result
        for item in data:
            job_id = text_or_none(item.get("id"))
            title = text_or_none(item.get("text"))
            url = text_or_none(item.get("hostedUrl"))
            if not job_id or not title or not url:
                result.rejected.append(
                    RejectedRecord(self.key, job_id, "missing id, text or hostedUrl")
                )
                continue
            cats = item.get("categories") or {}
            locs = [x for x in (cats.get("allLocations") or [cats.get("location")]) if x]
            workplace = str(item.get("workplaceType") or "").lower()
            remote = _WORKPLACE.get(workplace) or remote_type_from_text(" ".join(locs))
            created = parse_epoch(item.get("createdAt"), millis=True)
            sections = [html_to_text(s.get("content")) for s in item.get("lists") or []]
            description = "\n\n".join(
                x
                for x in [
                    text_or_none(item.get("descriptionPlain"))
                    or html_to_text(item.get("description")),
                    *sections,
                    html_to_text(item.get("additional")),
                ]
                if x
            )
            sal = item.get("salaryRange") or {}
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=f"{board.board_token if board else ''}:{job_id}",
                    company_name=board.company_name if board else "",
                    title=title,
                    url=url,
                    apply_url=text_or_none(item.get("applyUrl")) or url,
                    locations=list(dict.fromkeys(locs)),
                    remote_type=remote,
                    eligibility_evidence=[
                        EligibilityEvidence(
                            quote=(
                                f"workplaceType={item.get('workplaceType')}, "
                                f"country={item.get('country')}"
                            ),
                            source_key=self.key,
                            field="workplaceType/country",
                        )
                    ]
                    if workplace
                    else [],
                    posted_at=created,
                    posted_at_kind=PostedAtKind.ORIGINAL if created else PostedAtKind.UNKNOWN,
                    description_text=description,
                    salary=Salary(
                        min=to_decimal(sal.get("min")),
                        max=to_decimal(sal.get("max")),
                        currency=text_or_none(sal.get("currency")),
                        period=salary_period(sal.get("interval")),
                        kind="base",
                    )
                    if sal
                    else Salary(),
                    employment_type=text_or_none(cats.get("commitment")),
                    department=text_or_none(cats.get("department") or cats.get("team")),
                    careers_url=f"https://jobs.lever.co/{board.board_token}" if board else None,
                    attribution=self.attribution,
                )
            )
        return result
