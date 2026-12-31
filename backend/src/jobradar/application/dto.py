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
    permission_status: str = "unknown"  # CANONICAL §4; SaaS collects only reviewed ones
    saas_collectable: bool = False


@dataclass(frozen=True, slots=True)
class PermissionReviewView:
    provider_key: str
    decision: str
    notes: str
    evidence_urls: list[str]
    reviewed_at: datetime
    expires_at: datetime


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
class OtherPostingView:
    """Another stored posting with the same company and title as a listed job.

    Interim (DEC-10.10): the list groups by company + title only, so these may be
    separate openings. They are never treated as duplicates; each keeps its own
    id, links, eligibility and tracker status. EB-074 (V2-4) replaces this.
    """

    id: str
    place: str
    locations: list[str]
    remote_type: str
    sources: list[str]
    url: str
    apply_url: str | None
    eligibility: str
    application_status: str | None
    priority: float | None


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
    # The match score, 0-100: the per-user matching's rank score, or the old evaluator's
    # priority with JR_MATCH_SOURCE=v1. None = not scored yet.
    priority: float | None = None
    india_eligibility: str = "unknown"
    location_tier: int | None = None
    verification_state: str = "unverified"
    # Retired with the v1 grouping (M4.5); always empty, kept for older consumers.
    similar_ids: list[str] = field(default_factory=list)
    # The owner's tracker status for this job, if any (None = not tracked).
    application_status: str | None = None
    experience_min: float | None = None
    experience_max: float | None = None
    seniority: str = "unknown"
    employment_type: str | None = None
    # Lifecycle (CANONICAL §3, migration 0016b): open_verified, stale, removed_from_source …
    lifecycle_status: str = "discovered"
    # Retired with the v1 grouping (M4.5); always empty, kept for older consumers.
    other_postings: list[OtherPostingView] = field(default_factory=list)
    other_postings_total: int = 0
    # EB-074: more postings merged into this job by a deterministic key (same job,
    # another site or link). Inspect them with GET /api/v2/jobs/{id}/postings.
    also_posted: int = 0
    # Who decided ``eligibility`` (JR-P1-01): "you" (your own verdict), "matching" (the
    # per-user matching) or "v1" (the old evaluator, when no match exists).
    eligibility_source: str = "v1"
    salary_status: str | None = None
    # How well the job fits the profile: strong | good | partial | weak (matching only).
    band: str | None = None
    # Why the job is in "Worth a look" (JR-P2-03); filled in that view only.
    worth_reasons: list[str] = field(default_factory=list)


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
