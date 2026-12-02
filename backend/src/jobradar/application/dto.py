"""Plain data returned to interfaces (CLI now; API and Telegram later). No ORM objects leak."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True, slots=True)
class SourceView:
    key: str
    display_name: str
    enabled: bool
    feasibility: str
    adapter_version: str
    health: str
    last_success_at: datetime | None
    last_probe_at: datetime | None
    last_probe_ok: bool | None
    attribution: str
    capability: dict[str, Any]


@dataclass(frozen=True, slots=True)
class BoardView:
    ats: str
    board_token: str
    verification_status: str
    verified_at: datetime | None
    last_job_count: int | None
    last_error: str | None


@dataclass(frozen=True, slots=True)
class CompanyView:
    id: str
    name: str
    status: str
    domain: str | None
    boards: list[BoardView] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class RunSourceView:
    source_key: str
    status: str
    fetched: int
    normalized: int
    rejected: int
    deduplicated: int
    retained: int
    duration_ms: int
    requests: int
    error_kind: str | None
    error_detail: str | None
    skip_reason: str | None


@dataclass(frozen=True, slots=True)
class RunView:
    id: str
    status: str
    trigger: str
    is_fixture: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    totals: dict[str, Any]
    error_summary: str | None
    stages: list[tuple[str, str, dict[str, Any]]] = field(default_factory=list)
    sources: list[RunSourceView] = field(default_factory=list)
    kind: str = "pipeline"
    schedule_id: str | None = None


@dataclass(frozen=True, slots=True)
class JobView:
    id: str
    title: str
    company: str
    locations: list[str]
    remote_type: str
    posted_at: datetime | None
    posted_at_kind: str
    first_seen_at: datetime
    sources: list[str]
    url: str
    apply_url: str | None
    salary: dict[str, Any]
    is_fixture: bool
    eligibility: str = "unevaluated"
    priority: float | None = None
    india_eligibility: str = "unknown"
    location_tier: int | None = None
    verification_state: str = "unverified"
    # Other open postings with the same company and title (grouped listings only).
    similar_ids: list[str] = field(default_factory=list)
    # The owner's tracker status for this job, if any (None = not tracked).
    application_status: str | None = None
    experience_min: float | None = None
    experience_max: float | None = None
    seniority: str = "unknown"
    employment_type: str | None = None


@dataclass(frozen=True, slots=True)
class JobPostingView:
    """The posting text and facts shown on the job detail page."""

    description: str
    tags: list[str]
    department: str | None
    employment_type: str | None
    seniority: str
    experience_min: float | None
    experience_max: float | None
    experience_evidence: str | None
    last_seen_at: datetime | None
    closed_at: datetime | None


@dataclass(frozen=True, slots=True)
class JobCounts:
    """Counts behind the Discover quick views (grouped like the list)."""

    top: int
    new: int
    review: int
    saved: int
    all: int
