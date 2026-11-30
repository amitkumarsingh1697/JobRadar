"""Ashby public Job Posting API (SOURCE_FEASIBILITY #2, GO).

GET https://api.ashbyhq.com/posting-api/job-board/{name}?includeCompensation=true
Returns all currently published postings. ``publishedAt`` is the *last* publish time,
so it is stored as ``last_published``, not as the original posting date.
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
    parse_iso,
    text_or_none,
    to_decimal,
)
from jobradar.infrastructure.sources.common import remote_type_from_text, salary_period

API = "https://api.ashbyhq.com/posting-api/job-board/{token}"

_WORKPLACE = {"remote": RemoteType.REMOTE, "hybrid": RemoteType.HYBRID, "onsite": RemoteType.ONSITE}


class AshbyAdapter:
    key: ClassVar[str] = "ashby"
    display_name: ClassVar[str] = "Ashby"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.ATS
    feasibility: ClassVar[Feasibility] = Feasibility.GO
    capability: ClassVar[Capability] = Capability(
        structured_remote=True,
        structured_regions=False,
        salary=True,
        posted_at_meaning="last_published",
        full_description=True,
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=1.0)
    attribution: ClassVar[str] = "Company careers page (Ashby)"
    hosts: ClassVar[tuple[str, ...]] = ("api.ashbyhq.com",)

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        payloads = []
        for board in boards:
            response = await fetcher.get(
                API.format(token=board.board_token),
                params={"includeCompensation": "true"},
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
        for item in data.get("jobs", []):
            job_id = text_or_none(item.get("id"))
            title = text_or_none(item.get("title"))
            url = text_or_none(item.get("jobUrl"))
            if not job_id or not title or not url:
                result.rejected.append(
                    RejectedRecord(self.key, job_id, "missing id, title or jobUrl")
                )
                continue
            locations = [text_or_none(item.get("location"))]
            locations += [
                text_or_none(s.get("location")) for s in item.get("secondaryLocations") or []
            ]
            locs = list(dict.fromkeys(x for x in locations if x))
            workplace = (
                str(item.get("workplaceType") or "").lower().replace("-", "").replace(" ", "")
            )
            remote = _WORKPLACE.get(workplace)
            if remote is None:
                remote = (
                    RemoteType.REMOTE
                    if item.get("isRemote") is True
                    else remote_type_from_text(" ".join(locs))
                )
            evidence = []
            if item.get("isRemote") is not None or workplace:
                evidence.append(
                    EligibilityEvidence(
                        quote=f"workplaceType={item.get('workplaceType')}, "
                        f"isRemote={item.get('isRemote')}, "
                        f"location={', '.join(locs) or 'n/a'}",
                        source_key=self.key,
                        field="workplaceType/isRemote/location",
                    )
                )
            published = parse_iso(item.get("publishedAt"))
            description = text_or_none(item.get("descriptionPlain")) or html_to_text(
                item.get("descriptionHtml")
            )
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=f"{board.board_token if board else ''}:{job_id}",
                    company_name=board.company_name if board else "",
                    title=title,
                    url=url,
                    apply_url=text_or_none(item.get("applyUrl")) or url,
                    locations=locs,
                    remote_type=remote,
                    eligibility_evidence=evidence,
                    posted_at=published,
                    posted_at_kind=PostedAtKind.LAST_PUBLISHED
                    if published
                    else PostedAtKind.UNKNOWN,
                    description_text=description,
                    salary=_salary(item.get("compensation")),
                    employment_type=text_or_none(item.get("employmentType")),
                    department=text_or_none(item.get("department")),
                    careers_url=f"https://jobs.ashbyhq.com/{board.board_token}" if board else None,
                    attribution=self.attribution,
                    raw_fields={"isListed": item.get("isListed")},
                )
            )
        return result


def _salary(comp: Any) -> Salary:
    if not isinstance(comp, dict):
        return Salary()
    summary = text_or_none(comp.get("compensationTierSummary"))
    for component in comp.get("summaryComponents") or []:
        if str(component.get("compensationType", "")).lower() == "salary":
            return Salary(
                raw=summary,
                min=to_decimal(component.get("minValue")),
                max=to_decimal(component.get("maxValue")),
                currency=text_or_none(component.get("currencyCode")),
                period=salary_period(component.get("interval")),
                kind="base",
            )
    return Salary(raw=summary)
