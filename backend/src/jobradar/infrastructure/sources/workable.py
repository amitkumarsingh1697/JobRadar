"""Workable public account endpoint (SOURCE_FEASIBILITY #5: GO-VERIFY, moved to Phase 2B).

GET https://www.workable.com/api/accounts/{subdomain}?details=true
No token: Workable's help article documents it for a company's published jobs. The
response field names below (``jobs``, ``shortcode``, ``telecommuting``, ``locations``)
are assumed from that article and third-party usage; they are confirmed only by the live
probe on the owner's Mac, so the source stays off until that probe passes.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar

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
from jobradar.infrastructure.sources.common import remote_type_from_text

API = "https://www.workable.com/api/accounts/{token}"


class WorkableAdapter:
    key: ClassVar[str] = "workable"
    display_name: ClassVar[str] = "Workable"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.ATS
    feasibility: ClassVar[Feasibility] = Feasibility.GO_VERIFY
    capability: ClassVar[Capability] = Capability(
        structured_remote=True,
        structured_regions=False,
        salary=False,
        posted_at_meaning="published_on (assumed original; unverified)",
        full_description=True,
        notes="Widget field names verified only by the live probe.",
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=1.0)
    attribution: ClassVar[str] = "Company careers page (Workable)"
    hosts: ClassVar[tuple[str, ...]] = ("www.workable.com", "apply.workable.com")

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        payloads = []
        for board in boards:
            response = await fetcher.get(
                API.format(token=board.board_token),
                params={"details": "true"},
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
        if not isinstance(data, dict):
            result.rejected.append(RejectedRecord(self.key, None, "response is not an object"))
            return result
        board = payload.board
        company = (board.company_name if board else None) or text_or_none(data.get("name")) or ""
        for item in data.get("jobs") or []:
            if not isinstance(item, dict):
                continue
            code = text_or_none(item.get("shortcode")) or text_or_none(item.get("code"))
            title = text_or_none(item.get("title"))
            url = text_or_none(item.get("url")) or text_or_none(item.get("shortlink"))
            if not code or not title or not url:
                result.rejected.append(
                    RejectedRecord(self.key, code, "missing shortcode, title or url")
                )
                continue
            locations = _locations(item)
            remote = item.get("telecommuting")
            remote_type = (
                RemoteType.REMOTE if remote is True else remote_type_from_text(" ".join(locations))
            )
            published = parse_iso(item.get("published_on"))
            created = parse_iso(item.get("created_at"))
            result.jobs.append(
                NormalizedJob(
                    source_key=self.key,
                    source_job_id=f"{board.board_token if board else ''}:{code}",
                    company_name=company,
                    title=title,
                    url=url,
                    apply_url=text_or_none(item.get("application_url")) or url,
                    locations=locations,
                    remote_type=remote_type,
                    posted_at=published or created,
                    posted_at_kind=PostedAtKind.ORIGINAL
                    if published or created
                    else PostedAtKind.UNKNOWN,
                    description_text=html_to_text(item.get("description")),
                    employment_type=text_or_none(item.get("employment_type")),
                    department=text_or_none(item.get("department")),
                    careers_url=f"https://apply.workable.com/{board.board_token}/"
                    if board
                    else None,
                    attribution=self.attribution,
                    raw_fields={"function": item.get("function"), "industry": item.get("industry")},
                )
            )
        return result


def _locations(item: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for loc in item.get("locations") or []:
        if isinstance(loc, dict) and not loc.get("hidden"):
            parts = [text_or_none(loc.get(k)) for k in ("city", "region", "country")]
            label = ", ".join(p for p in parts if p)
            if label:
                found.append(label)
    if not found:
        parts = [text_or_none(item.get(k)) for k in ("city", "state", "country")]
        label = ", ".join(p for p in parts if p)
        if label:
            found.append(label)
    return list(dict.fromkeys(found))
