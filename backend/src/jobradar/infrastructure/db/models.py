"""SQLAlchemy models for Phase 1 (DATA_MODEL.md). Later phases add tables by migration.

PostgreSQL is the single source of truth. All writes go through repositories/services.
Queries use bound parameters only (SQLAlchemy Core/ORM); no SQL is built from strings.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    FetchedValue,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, CITEXT, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

JOB_SEARCH_TSV = (
    "setweight(to_tsvector('english'::regconfig, coalesce(title, '')), 'A') || "
    "setweight(to_tsvector('english'::regconfig, left(coalesce(description_text, ''), 20000)), "
    "'B')"
)

LIFECYCLE_SQL = (
    "('discovered','open_unverified','open_verified','stale','restricted',"
    "'removed_from_source','closed','expired','rejected_invalid')"
)
ACTIVE_RUN_STATES = "('queued','running','cancelling')"

# Tables whose every row belongs to one user (DATA_MODEL §14), under their current names.
# Migration 0013 makes their user_id required and puts row-level security on them;
# ``telegram_account`` joins in 0014, when its old ``user_id`` became ``telegram_user_id``.
USER_OWNED: frozenset[str] = frozenset(
    {
        "saved_search",
        "data_export",
        "notification_preference",
        "notification_item",
        "round_up_setting",
        "application_answer",
        "application_prep",
        "ai_provider",
        "job_eligibility_override",
        "preference_revision",
        "profile_revision",
        "claim",
        "material",
        "material_claim_ref",
        "artifact",
        "export",
        "employer_score",
        "application",
        "application_event",
        "notification",
        "telegram_link_token",
        "telegram_account",
        "gmail_account",
        "email_message",
        "apply_assist_run",
        "job_match",
        "job_match_score",
        "resume",
        "resume_extraction",
        "candidate_profile",
        "candidate_profile_version",
        "candidate_skill",
        "candidate_experience",
        "candidate_education",
        "candidate_certification",
        "candidate_project",
        "candidate_role",
        "user_location_preference",
        "user_search_preference",
        "user_employer_preference",
    }
)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {dict[str, Any]: JSONB, list[str]: ARRAY(Text)}  # noqa: RUF012


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _ts(**kw: Any) -> Any:
    return mapped_column(DateTime(timezone=True), **kw)


def _owner() -> Any:
    """The owning user of a user-owned row (DATA_MODEL §14, migration 0013)."""
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )


def _optional_owner() -> Any:
    """A user the row may belong to; null means registry or global work."""
    return mapped_column(
        UUID(as_uuid=True),
        ForeignKey("app_user.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )


# CANONICAL §4: operational state and permission of a source (SOURCE_GOVERNANCE).
SOURCE_STATUSES = (
    "proposed",
    "under_review",
    "approved",
    "active",
    "degraded",
    "paused",
    "rejected",
    "retired",
)
PERMISSIONS = (
    "unknown",
    "documented_public_api",
    "official_feed",
    "licensed",
    "permitted_by_employer",
    "manual_only",
    "needs_legal_review",
    "prohibited",
)
BOARD_HEALTH_SQL = "('unknown','ok','degraded','failing','paused')"
SOURCE_RUN_STATUSES = (
    "queued",
    "running",
    "succeeded",
    "partial",
    "suspect_empty",
    "failed",
    "rate_limited",
    "blocked",
    "skipped",
    "cancelled",
)
HEALTH_EVENT_KINDS = (
    "failure",
    "recovered",
    "degraded",
    "paused",
    "schema_change_suspected",
    "suspect_empty",
    "permission_expiring",
)
SOURCE_STATUSES_SQL = "(" + ",".join(f"'{v}'" for v in SOURCE_STATUSES) + ")"
PERMISSIONS_SQL = "(" + ",".join(f"'{v}'" for v in PERMISSIONS) + ")"


class Source(Base):
    __tablename__ = "source_provider"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    feasibility: Mapped[str] = mapped_column(String(20))
    adapter_version: Mapped[str] = mapped_column(String(20))
    capability: Mapped[dict[str, Any]] = mapped_column(default=dict)
    rate_policy: Mapped[dict[str, Any]] = mapped_column(default=dict)
    attribution_text: Mapped[str] = mapped_column(Text)
    terms_checked_at: Mapped[datetime | None] = _ts(nullable=True)
    last_success_at: Mapped[datetime | None] = _ts(nullable=True)
    last_probe_at: Mapped[datetime | None] = _ts(nullable=True)
    last_probe_result: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    health: Mapped[str] = mapped_column(String(20), default="unknown")
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    # Source governance (0015, SOURCE_GOVERNANCE, CANONICAL §4)
    permission_status: Mapped[str] = mapped_column(
        Text, default="needs_legal_review", server_default="needs_legal_review"
    )
    terms_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    terms_reviewed_at: Mapped[datetime | None] = _ts(nullable=True)
    terms_snapshot_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    default_refresh_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    __table_args__ = (
        CheckConstraint(
            "health IN ('unknown','ok','degraded','failing','disabled')", name="health"
        ),
        CheckConstraint(f"permission_status IN {PERMISSIONS_SQL}", name="permission_status"),
    )


COMPANY_STATUSES = (
    "approved",
    "priority",
    "watch",
    "blocked",
    "suggested",
    "rejected",
    "discovered_low",
    "dormant",
)


class Company(Base):
    __tablename__ = "employer"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200), unique=True)
    domain: Mapped[str | None] = mapped_column(String(253), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="approved")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    # Phase 2B: company discovery (COMPANY_DISCOVERY.md §6).
    company_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hq_country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    wikidata_qid: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parent_company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("employer.id", ondelete="SET NULL"), nullable=True
    )
    website_verified: Mapped[str | None] = mapped_column(String(10), nullable=True)
    is_staffing: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    ats_status: Mapped[str] = mapped_column(
        String(40), default="not_detected", server_default="not_detected"
    )
    india_evidence: Mapped[str] = mapped_column(
        String(30), default="unknown", server_default="unknown"
    )
    active_vacancies: Mapped[int | None] = mapped_column(Integer, nullable=True)
    matching_vacancies: Mapped[int | None] = mapped_column(Integer, nullable=True)
    relevance: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    relevance_coverage: Mapped[Decimal | None] = mapped_column(Numeric(4, 3), nullable=True)
    relevance_confidence: Mapped[str | None] = mapped_column(String(10), nullable=True)
    zero_role_checks: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    first_discovered_at: Mapped[datetime | None] = _ts(nullable=True)
    discovered_via: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_checked_at: Mapped[datetime | None] = _ts(nullable=True)
    last_success_at: Mapped[datetime | None] = _ts(nullable=True)
    next_check_at: Mapped[datetime | None] = _ts(nullable=True)
    website_checked_at: Mapped[datetime | None] = _ts(nullable=True)
    wikidata_checked_at: Mapped[datetime | None] = _ts(nullable=True)
    suggested_at: Mapped[datetime | None] = _ts(nullable=True)
    decided_at: Mapped[datetime | None] = _ts(nullable=True)
    # JR-P1-03 (0030): recognised in the company registry
    tier: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    tier_evidence: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    registry_qid: Mapped[str | None] = mapped_column(String(20), nullable=True)
    __table_args__ = (
        CheckConstraint(
            "status IN ('approved','priority','watch','blocked','suggested','rejected',"
            "'discovered_low','dormant')",
            name="status",
        ),
        CheckConstraint(
            "ats_status IN ('detected_supported_verified','detected_supported_unverified',"
            "'detected_unsupported','not_detected','probe_failed')",
            name="ats_status",
        ),
        CheckConstraint(
            "india_evidence IN ('india_confirmed','india_remote_explicit',"
            "'remote_worldwide_structured','remote_region_unclear','excluded_regions_only',"
            "'unknown')",
            name="india_evidence",
        ),
        CheckConstraint(
            "website_verified IS NULL OR website_verified IN ('high','medium','low','registry')",
            name="website_verified",
        ),
        CheckConstraint("tier IS NULL OR tier BETWEEN 1 AND 3", name="tier"),
        Index("ix_employer_tier", "tier"),
        Index(
            "ux_employer_wikidata_qid",
            "wikidata_qid",
            unique=True,
            postgresql_where=text("wikidata_qid IS NOT NULL"),
        ),
        Index("ix_employer_status_next_check_at", "status", "next_check_at"),
        Index("ix_employer_status_relevance", "status", text("relevance DESC NULLS LAST")),
    )


class CompanyRegistryEntry(Base):
    """An organisation known to an open registry (Wikidata, CC0): reference data,
    global, read by everyone (JR-P1-03; 0030)."""

    __tablename__ = "company_registry"
    qid: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'::text[]")
    )
    website: Mapped[str | None] = mapped_column(Text, nullable=True)
    domain: Mapped[str | None] = mapped_column(String(253), nullable=True)
    country: Mapped[str | None] = mapped_column(String(100), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)
    employees: Mapped[int | None] = mapped_column(Integer, nullable=True)
    listed: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    tier: Mapped[int] = mapped_column(SmallInteger)
    tier_evidence: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    source: Mapped[str] = mapped_column(String(20), server_default="wikidata")
    fetched_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("tier BETWEEN 1 AND 3", name="tier"),
        Index("ix_company_registry_normalized_name", "normalized_name"),
        Index("ix_company_registry_domain", "domain"),
        Index(
            "ix_company_registry_name_trgm",
            "normalized_name",
            postgresql_using="gin",
            postgresql_ops={"normalized_name": "gin_trgm_ops"},
        ),
    )


class CompanyAlias(Base):
    """Other names a company is known by. Job runs resolve a name through its alias, so a
    merged company is never recreated by the next run."""

    __tablename__ = "employer_alias"
    alias_normalized: Mapped[str] = mapped_column(String(200), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (Index("ix_employer_alias_company_id", "company_id"),)


class CompanyDomain(Base):
    __tablename__ = "employer_domain"
    domain: Mapped[str] = mapped_column(String(253), primary_key=True)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(40))
    confidence: Mapped[str] = mapped_column(String(10))
    verified_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "role IN ('primary','careers','apply','redirect','subsidiary')", name="role"
        ),
        CheckConstraint("confidence IN ('high','medium','low')", name="confidence"),
        Index("ix_employer_domain_company_id", "company_id"),
    )


class CompanyFact(Base):
    """One field value with its evidence. A new value supersedes the old one."""

    __tablename__ = "employer_fact"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id", ondelete="CASCADE"))
    field: Mapped[str] = mapped_column(String(40))
    value: Mapped[dict[str, Any]] = mapped_column()
    source_key: Mapped[str] = mapped_column(String(40))
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    quote: Mapped[str | None] = mapped_column(String(500), nullable=True)
    confidence: Mapped[str] = mapped_column(String(10))
    observed_at: Mapped[datetime] = _ts(server_default=func.now())
    last_verified_at: Mapped[datetime | None] = _ts(nullable=True)
    superseded_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint("confidence IN ('high','medium','low')", name="confidence"),
        Index(
            "ix_employer_fact_current",
            "company_id",
            "field",
            postgresql_where=text("superseded_at IS NULL"),
        ),
    )


class CompanySnapshot(Base):
    __tablename__ = "employer_snapshot"
    company_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employer.id", ondelete="CASCADE"), primary_key=True
    )
    taken_at: Mapped[datetime] = _ts(primary_key=True)
    total_open: Mapped[int] = mapped_column(Integer)
    matching: Mapped[int] = mapped_column(Integer)
    senior_matching: Mapped[int] = mapped_column(Integer)
    remote_matching: Mapped[int] = mapped_column(Integer)
    india_matching: Mapped[int] = mapped_column(Integer)
    pay_published: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(40))
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("run.id", ondelete="SET NULL"), nullable=True
    )


class CompanyScore(Base):
    __tablename__ = "employer_score"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id", ondelete="CASCADE"))
    scoring_version: Mapped[str] = mapped_column(String(20))
    prefs_revision: Mapped[int] = mapped_column(Integer)
    relevance: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    raw_relevance: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    coverage: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    confidence: Mapped[str] = mapped_column(String(10))
    components: Mapped[dict[str, Any]] = mapped_column(default=dict)
    computed_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "company_id",
            "scoring_version",
            "prefs_revision",
            name="uq_employer_score_user_scope",  # the generated name passes 63 characters
        ),
    )


class CompanyDecision(Base):
    __tablename__ = "employer_decision"
    user_id: Mapped[uuid.UUID | None] = _optional_owner()  # v2: 0012, 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id", ondelete="CASCADE"))
    at: Mapped[datetime] = _ts(server_default=func.now())
    from_status: Mapped[str] = mapped_column(String(20))
    to_status: Mapped[str] = mapped_column(String(20))
    actor_kind: Mapped[str] = mapped_column(String(20))
    actor_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    relevance_at_decision: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200), unique=True)
    __table_args__ = (Index("ix_employer_decision_company_at", "company_id", "at"),)


class CompanyMergeCandidate(Base):
    __tablename__ = "employer_merge_candidate"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_a: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id", ondelete="CASCADE"))
    company_b: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id", ondelete="CASCADE"))
    similarity: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    signals: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    resolved_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint("company_a < company_b", name="ordered_pair"),
        UniqueConstraint("company_a", "company_b"),
        CheckConstraint("status IN ('pending','merged','kept_separate')", name="status"),
    )


class CompanyBoard(Base):
    __tablename__ = "employer_source"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id", ondelete="CASCADE"))
    ats: Mapped[str] = mapped_column(String(40))
    board_token: Mapped[str] = mapped_column(String(200))
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")
    verified_at: Mapped[datetime | None] = _ts(nullable=True)
    last_job_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    # Phase 2B
    detected_via: Mapped[str | None] = mapped_column(String(40), nullable=True)
    last_probe_at: Mapped[datetime | None] = _ts(nullable=True)
    last_probe_http: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Source governance (0015). Until the collection rewrite (M2.3) owns ``status``, a
    # database trigger derives it from v1 ``verification_status`` (migration 0015).
    status: Mapped[str] = mapped_column(Text, default="proposed", server_default="proposed")
    permission_status: Mapped[str] = mapped_column(
        Text, default="unknown", server_default="unknown"
    )
    refresh_minutes: Mapped[int] = mapped_column(Integer, default=360, server_default="360")
    next_due_at: Mapped[datetime | None] = _ts(nullable=True)
    # Collection health (0016d), written by each collection of the board.
    parser_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    last_attempt_at: Mapped[datetime | None] = _ts(nullable=True)
    last_success_at: Mapped[datetime | None] = _ts(nullable=True)
    last_complete_success_at: Mapped[datetime | None] = _ts(nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    health: Mapped[str] = mapped_column(Text, default="unknown", server_default="unknown")
    last_good_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source_run.id", ondelete="SET NULL", use_alter=True), nullable=True
    )
    __table_args__ = (
        UniqueConstraint("ats", "board_token"),
        CheckConstraint(f"health IN {BOARD_HEALTH_SQL}", name="health"),
        CheckConstraint(
            "verification_status IN ('unverified','verified','failed','unsupported')",
            name="verification_status",
        ),
        CheckConstraint(f"status IN {SOURCE_STATUSES_SQL}", name="status"),
        CheckConstraint(f"permission_status IN {PERMISSIONS_SQL}", name="permission_status"),
        CheckConstraint("refresh_minutes >= 15", name="refresh_minutes"),
        Index(
            "ix_employer_source_due",
            "next_due_at",
            postgresql_where=text("status IN ('approved','active','degraded')"),
        ),
    )


class OwnFeed(Base):
    """A public job feed the owner added (0036). Part of the installation, like
    ``employer_source``: the jobs it brings are shared rows."""

    __tablename__ = "own_feed"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(Text)
    url_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # How its items name the company, once known (domain/feeds.py); None: read each time.
    style: Mapped[str | None] = mapped_column(String(30), nullable=True)
    company_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    last_checked_at: Mapped[datetime | None] = _ts(nullable=True)
    last_job_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())


class PermissionReview(Base):
    """One permission decision for a provider or an employer source (compliance evidence)."""

    __tablename__ = "source_permission_review"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    scope: Mapped[str] = mapped_column(Text)
    provider_key: Mapped[str] = mapped_column(ForeignKey("source_provider.key"))
    employer_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("employer_source.id", ondelete="SET NULL"), nullable=True
    )
    decision: Mapped[str] = mapped_column(Text)
    evidence_urls: Mapped[list[str]] = mapped_column(default=list, server_default="{}")
    terms_snapshot_sha256: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime] = _ts()
    expires_at: Mapped[datetime] = _ts()
    __table_args__ = (
        CheckConstraint("scope IN ('provider','employer_source')", name="scope"),
        CheckConstraint(f"decision IN {PERMISSIONS_SQL}", name="decision"),
        CheckConstraint("(scope = 'provider') = (employer_source_id IS NULL)", name="scope_target"),
        Index("ix_source_permission_review_expires_at", "expires_at"),
        Index("ix_source_permission_review_provider", "provider_key", "reviewed_at"),
    )


class Run(Base):
    __tablename__ = "run"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(20), default="pipeline")
    trigger: Mapped[str] = mapped_column(String(30))
    actor_kind: Mapped[str] = mapped_column(String(20))
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    started_at: Mapped[datetime | None] = _ts(nullable=True)
    finished_at: Mapped[datetime | None] = _ts(nullable=True)
    heartbeat_at: Mapped[datetime | None] = _ts(nullable=True)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    totals: Mapped[dict[str, Any]] = mapped_column(default=dict)
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','running','succeeded','partial','failed',"
            "'cancelling','cancelled')",
            name="status",
        ),
        CheckConstraint(
            "trigger IN ('manual_web','manual_telegram','cli','schedule','recheck','probe')",
            name="trigger",
        ),
        Index(
            "ux_single_active_pipeline",
            text("(1)"),
            unique=True,
            postgresql_where=text(f"status IN {ACTIVE_RUN_STATES} AND kind = 'pipeline'"),
        ),
        Index(
            "ux_single_active_company_discovery",
            text("(1)"),
            unique=True,
            postgresql_where=text(f"status IN {ACTIVE_RUN_STATES} AND kind = 'company_discovery'"),
        ),
        Index(
            "ux_runs_active_per_schedule",
            "schedule_id",
            unique=True,
            postgresql_where=text(f"status IN {ACTIVE_RUN_STATES} AND schedule_id IS NOT NULL"),
        ),
        Index("ix_run_created_at", "created_at"),
    )


class RunStage(Base):
    __tablename__ = "run_stage"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run.id", ondelete="CASCADE"), primary_key=True
    )
    stage: Mapped[str] = mapped_column(String(30), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    started_at: Mapped[datetime | None] = _ts(nullable=True)
    finished_at: Mapped[datetime | None] = _ts(nullable=True)
    counts: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','running','succeeded','failed','skipped')", name="status"
        ),
    )


class RunSource(Base):
    __tablename__ = "run_source"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run.id", ondelete="CASCADE"), primary_key=True
    )
    source_key: Mapped[str] = mapped_column(ForeignKey("source_provider.key"), primary_key=True)
    adapter_version: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    normalized: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    deduplicated: Mapped[int] = mapped_column(Integer, default=0)
    retained: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    requests: Mapped[int] = mapped_column(Integer, default=0)
    rate_limited: Mapped[bool] = mapped_column(Boolean, default=False)
    error_kind: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    skip_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejection_reasons: Mapped[dict[str, Any]] = mapped_column(default=dict)
    started_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "status IN ('attempted','succeeded','empty','failed','skipped')", name="status"
        ),
        Index("ix_run_source_source_key_started_at", "source_key", "started_at"),
    )


class RawPayloadRow(Base):
    __tablename__ = "raw_payload"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    source_key: Mapped[str] = mapped_column(ForeignKey("source_provider.key"))
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("run.id", ondelete="SET NULL"), nullable=True
    )
    url: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[datetime] = _ts()
    sha256: Mapped[str] = mapped_column(String(64))
    content_type: Mapped[str] = mapped_column(String(100))
    body_gzip: Mapped[bytes] = mapped_column(LargeBinary)
    size: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = _ts()
    __table_args__ = (
        UniqueConstraint("source_key", "sha256"),
        Index("ix_raw_payload_expires_at", "expires_at"),
    )


class Job(Base):
    __tablename__ = "job"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employer.id"))
    title: Mapped[str] = mapped_column(Text)
    normalized_title: Mapped[str] = mapped_column(Text)
    canonical_url: Mapped[str] = mapped_column(Text)
    canonical_url_hash: Mapped[str] = mapped_column(String(64))
    apply_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    remote_type: Mapped[str] = mapped_column(String(10), default="unknown")
    allowed_regions: Mapped[list[str]] = mapped_column(default=list)
    eligibility_evidence: Mapped[dict[str, Any]] = mapped_column(default=dict)
    locations: Mapped[list[str]] = mapped_column(default=list)
    posted_at: Mapped[datetime | None] = _ts(nullable=True)
    posted_at_kind: Mapped[str] = mapped_column(String(20), default="unknown")
    first_seen_at: Mapped[datetime] = _ts(server_default=func.now())
    last_seen_at: Mapped[datetime] = _ts(server_default=func.now())
    closed_at: Mapped[datetime | None] = _ts(nullable=True)
    salary: Mapped[dict[str, Any]] = mapped_column(default=dict)
    employment_type: Mapped[str | None] = mapped_column(String(60), nullable=True)
    department: Mapped[str | None] = mapped_column(String(200), nullable=True)
    tags: Mapped[list[str]] = mapped_column(default=list)
    description_text: Mapped[str] = mapped_column(Text, default="")
    description_sha256: Mapped[str] = mapped_column(String(64))
    sources: Mapped[list[str]] = mapped_column(default=list)
    verification_state: Mapped[str] = mapped_column(String(30), default="unverified")
    review_state: Mapped[str] = mapped_column(String(20), default="unreviewed")
    is_fixture: Mapped[bool] = mapped_column(Boolean, default=False)
    # Phase 2: evaluation results (recomputed on every run / preference change).
    last_listed_at: Mapped[datetime | None] = _ts(nullable=True)
    seniority: Mapped[str] = mapped_column(String(10), default="unknown", server_default="unknown")
    experience_min: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    experience_max: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    experience_evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    india_eligibility: Mapped[str] = mapped_column(
        String(10), default="unknown", server_default="unknown"
    )
    location_tier: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eligibility: Mapped[str] = mapped_column(
        String(12), default="unevaluated", server_default="unevaluated"
    )
    eligibility_reasons: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    verification_checked_at: Mapped[datetime | None] = _ts(nullable=True)
    current_score_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    priority: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    # v2 0016b (CANONICAL §3): set by the job_lifecycle_sync trigger from
    # verification_state until collection writes it itself (M2.3).
    lifecycle_status: Mapped[str] = mapped_column(String(20), server_default=FetchedValue())
    lifecycle_changed_at: Mapped[datetime] = _ts(server_default=FetchedValue())
    closure_evidence: Mapped[dict[str, Any] | None] = mapped_column(nullable=True)
    # Location and remote scope (0017b), written by collection (domain/geo.py).
    work_arrangement: Mapped[str] = mapped_column(Text, server_default="unknown", default="unknown")
    remote_scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    visa_sponsorship: Mapped[str] = mapped_column(Text, server_default="unknown", default="unknown")
    relocation: Mapped[str] = mapped_column(Text, server_default="unknown", default="unknown")
    processing_version: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    # Role families and skills (0017c), written by collection (domain/taxonomy.py).
    taxonomy_version: Mapped[int] = mapped_column(Integer, server_default="0", default=0)
    reopened_count: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    # Reviewed duplicate merge (0024): this job was merged into another one; lists hide it.
    merged_into_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job.id", ondelete="SET NULL"), nullable=True
    )
    merged_at: Mapped[datetime | None] = _ts(nullable=True)
    # Full-text search (0019, ADR-V2-005); generated by the database, never written.
    search_tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed(JOB_SEARCH_TSV, persisted=True), deferred=True
    )
    __table_args__ = (
        Index("ix_job_search_tsv", "search_tsv", postgresql_using="gin"),
        Index(
            "ix_job_merged_into_id",
            "merged_into_id",
            postgresql_where=text("merged_into_id IS NOT NULL"),
        ),
        Index(
            "ix_job_normalized_title_trgm",
            "normalized_title",
            postgresql_using="gin",
            postgresql_ops={"normalized_title": "gin_trgm_ops"},
        ),
        CheckConstraint(
            "remote_type IN ('onsite','hybrid','remote','unknown')", name="remote_type"
        ),
        CheckConstraint(f"lifecycle_status IN {LIFECYCLE_SQL}", name="lifecycle_status"),
        CheckConstraint(
            "work_arrangement IN ('remote','hybrid','onsite','unknown')", name="work_arrangement"
        ),
        CheckConstraint(
            "remote_scope IS NULL OR remote_scope IN "
            "('worldwide','countries','region','timezone_band','unknown')",
            name="remote_scope",
        ),
        CheckConstraint(
            "visa_sponsorship IN ('offered','not_offered','unknown')", name="visa_sponsorship"
        ),
        CheckConstraint("relocation IN ('offered','not_offered','unknown')", name="relocation"),
        CheckConstraint(
            "(work_arrangement = 'remote') = (remote_scope IS NOT NULL)",
            name="remote_scope_only_remote",
        ),
        Index("ix_job_lifecycle_first_seen", "lifecycle_status", text("first_seen_at DESC")),
        CheckConstraint(
            "eligibility IN ('unevaluated','eligible','rejected','uncertain')", name="eligibility"
        ),
        CheckConstraint(
            "india_eligibility IN ('confirmed','likely','unknown','excluded')",
            name="india_eligibility",
        ),
        CheckConstraint(
            "verification_state IN ('verified_open','likely_open','unverified',"
            "'temporarily_unavailable','restricted','closed')",
            name="verification_state",
        ),
        CheckConstraint("location_tier BETWEEN 1 AND 7", name="location_tier"),
        Index("ix_job_eligibility_priority", "eligibility", text("priority DESC NULLS LAST")),
        CheckConstraint(
            "posted_at_kind IN ('original','last_published','last_updated','unknown')",
            name="posted_at_kind",
        ),
        Index("ux_job_canonical_url_hash", "canonical_url_hash", unique=True),
        Index("ix_job_company_id", "company_id"),
        Index("ix_job_first_seen_at", text("first_seen_at DESC")),
    )


class SourceJobIdentity(Base):
    """The deterministic dedupe anchor: one (source, source_job_id) maps to one job."""

    __tablename__ = "job_source_identity"
    source_key: Mapped[str] = mapped_column(ForeignKey("source_provider.key"), primary_key=True)
    source_job_id: Mapped[str] = mapped_column(String(300), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    first_seen_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (Index("ix_job_source_identity_job_id", "job_id"),)


class SourceObservation(Base):
    """One row per distinct version of a posting seen by a source (tracks changes)."""

    __tablename__ = "job_source_record"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    source_key: Mapped[str] = mapped_column(ForeignKey("source_provider.key"))
    source_job_id: Mapped[str] = mapped_column(String(300))
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("run.id", ondelete="SET NULL"), nullable=True
    )
    observed_at: Mapped[datetime] = _ts(server_default=func.now())
    last_seen_at: Mapped[datetime] = _ts(server_default=func.now())
    url: Mapped[str] = mapped_column(Text)
    payload_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    fields: Mapped[dict[str, Any]] = mapped_column(default=dict)
    __table_args__ = (
        UniqueConstraint("source_key", "source_job_id", "content_hash"),
        Index("ix_job_source_record_job_id_observed_at", "job_id", "observed_at"),
    )


class DedupeCandidate(Base):
    __tablename__ = "dedupe_candidate"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_a: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    job_b: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    similarity: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    signals: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("job_a < job_b", name="ordered_pair"),
        UniqueConstraint("job_a", "job_b"),
        CheckConstraint("status IN ('pending','merged','distinct')", name="status"),
    )


class RunJob(Base):
    __tablename__ = "run_job"
    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("run.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.id", ondelete="CASCADE"), primary_key=True
    )
    is_new: Mapped[bool] = mapped_column(Boolean)
    changed: Mapped[bool] = mapped_column(Boolean, default=False)


class DiscoverySignal(Base):
    """Company signals captured by job runs; processed by company discovery (Phase 2B)."""

    __tablename__ = "discovery_signal"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    signal_hash: Mapped[str] = mapped_column(String(64), unique=True)
    source_key: Mapped[str] = mapped_column(String(40))
    company_name_raw: Mapped[str] = mapped_column(Text)
    apply_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    careers_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    detected_ats: Mapped[str | None] = mapped_column(String(40), nullable=True)
    detected_board_token: Mapped[str | None] = mapped_column(String(200), nullable=True)
    job_title: Mapped[str] = mapped_column(Text)
    locations: Mapped[list[str]] = mapped_column(default=list)
    observed_at: Mapped[datetime] = _ts(server_default=func.now())
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("run.id", ondelete="SET NULL"), nullable=True
    )
    processed_at: Mapped[datetime | None] = _ts(nullable=True)
    resolved_company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # Phase 2B
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job.id", ondelete="SET NULL"), nullable=True
    )
    company_domain: Mapped[str | None] = mapped_column(String(253), nullable=True)
    __table_args__ = (
        Index(
            "ix_discovery_signal_unprocessed",
            "observed_at",
            postgresql_where=text("processed_at IS NULL"),
        ),
    )


class AuditEvent(Base):
    __tablename__ = "audit_event"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = _ts(server_default=func.now())
    actor_kind: Mapped[str] = mapped_column(String(20))
    actor_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(default=dict)
    # v2 (0012): subject user, acting user, client IP prefix, request id.
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    ip_prefix: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    __table_args__ = (
        Index("ix_audit_event_at", "at"),
        Index("ix_audit_event_target", "target_type", "target_id"),
    )


class PreferenceRevision(Base):
    __tablename__ = "preference_revision"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    revision: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    created_by: Mapped[str] = mapped_column(String(40))
    body: Mapped[dict[str, Any]] = mapped_column()
    is_current: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        UniqueConstraint("user_id", "revision"),
        Index(
            "ux_preference_revision_current",
            "user_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )


class JobScore(Base):
    __tablename__ = "job_score"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    prefs_revision: Mapped[int] = mapped_column(Integer)
    scoring_version: Mapped[str] = mapped_column(String(20))
    fitness: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    fitness_coverage: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    low_evidence: Mapped[bool] = mapped_column(Boolean)
    priority: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    confidence: Mapped[str] = mapped_column(String(10))
    confidence_value: Mapped[Decimal] = mapped_column(Numeric(3, 2))
    components: Mapped[dict[str, Any]] = mapped_column(default=dict)
    gaps: Mapped[list[str]] = mapped_column(default=list)
    computed_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (UniqueConstraint("job_id", "prefs_revision", "scoring_version"),)


class JobEvent(Base):
    """A change in a job's life (DATA_MODEL §8). Global; written by triggers (0016b)."""

    __tablename__ = "job_event"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    at: Mapped[datetime] = _ts(server_default=func.now())
    kind: Mapped[str] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    __table_args__ = (
        CheckConstraint(
            "kind IN ('created','lifecycle_changed','reopened','content_changed','merged',"
            "'split','apply_url_changed')",
            name="kind",
        ),
        Index("ix_job_event_job_id_at", "job_id", "at"),
    )


class JobMatch(Base):
    """One user's evaluation of one job (DATA_MODEL §9, CANONICAL §5; 0016b)."""

    __tablename__ = "job_match"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.id", ondelete="CASCADE"), primary_key=True
    )
    eligibility: Mapped[str] = mapped_column(String(20), server_default="unknown")
    eligibility_reasons: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    geo_eligibility: Mapped[str] = mapped_column(String(20), server_default="unknown")
    relevance: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    coverage: Mapped[Decimal] = mapped_column(Numeric(4, 3), server_default="0")
    preference_fit: Mapped[Decimal] = mapped_column(Numeric(5, 1), server_default="0")
    rank_score: Mapped[Decimal] = mapped_column(Numeric(5, 1), server_default="0")
    band: Mapped[str] = mapped_column(String(10), server_default="weak")
    confidence: Mapped[str] = mapped_column(String(10), server_default="low")
    role_family_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), default=list, server_default=text("'{}'::uuid[]")
    )
    primary_role_family_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    salary_status: Mapped[str | None] = mapped_column(String(20), nullable=True)  # M2.4
    scoring_version: Mapped[str] = mapped_column(String(20), server_default="none")
    profile_version: Mapped[int] = mapped_column(Integer, server_default="0")
    prefs_revision: Mapped[int] = mapped_column(Integer, server_default="0")
    computed_at: Mapped[datetime] = _ts(server_default=func.now())
    first_matched_at: Mapped[datetime] = _ts(server_default=func.now())
    user_state: Mapped[str] = mapped_column(String(10), server_default="new")
    seen_at: Mapped[datetime | None] = _ts(nullable=True)
    dismissed_at: Mapped[datetime | None] = _ts(nullable=True)
    notified_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint(
            "eligibility IN ('eligible','likely_eligible','unknown','ineligible')",
            name="eligibility",
        ),
        CheckConstraint(
            "geo_eligibility IN ('eligible','likely_eligible','unknown','ineligible')",
            name="geo_eligibility",
        ),
        CheckConstraint("band IN ('strong','good','partial','weak')", name="band"),
        CheckConstraint("confidence IN ('high','medium','low')", name="confidence"),
        CheckConstraint("user_state IN ('new','seen','dismissed','saved')", name="user_state"),
        CheckConstraint(
            "salary_status IN ('meets_target','meets_floor','near_floor','below_floor',"
            "'not_disclosed','not_comparable')",
            name="salary_status",
        ),
        Index("ix_job_match_feed", "user_id", "eligibility", text("rank_score DESC")),
        Index("ix_job_match_new", "user_id", text("first_matched_at DESC")),
        Index("ix_job_match_job_id", "job_id"),
    )


class JobEligibilityOverride(Base):
    """A person's own verdict on a job: wins over the matching (JR-P1-01; 0028)."""

    __tablename__ = "job_eligibility_override"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.id", ondelete="CASCADE"), primary_key=True
    )
    verdict: Mapped[str] = mapped_column(String(12))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("verdict IN ('eligible','ineligible')", name="verdict"),
        CheckConstraint("note IS NULL OR length(note) <= 500", name="note_length"),
        Index("ix_job_eligibility_override_job_id", "job_id"),
    )


class VerificationCheck(Base):
    __tablename__ = "verification_check"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    at: Mapped[datetime] = _ts(server_default=func.now())
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("run.id", ondelete="SET NULL"), nullable=True
    )
    method: Mapped[str] = mapped_column(String(20))
    signal: Mapped[str] = mapped_column(String(20))  # listed / absent / http
    http_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    result_state: Mapped[str] = mapped_column(String(30))
    evidence: Mapped[str] = mapped_column(Text)
    __table_args__ = (Index("ix_verification_check_job_at", "job_id", text("at DESC")),)


class Application(Base):
    __tablename__ = "application"
    # v2 0016a: one row per (user, job); the surrogate id is the key (KI-10)
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=_uuid,
        server_default=text("gen_random_uuid()"),
    )
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(20))
    status_changed_at: Mapped[datetime] = _ts(server_default=func.now())
    applied_at: Mapped[datetime | None] = _ts(nullable=True)
    follow_up_at: Mapped[datetime | None] = _ts(nullable=True)
    # How the user sent it and the confirmation number, both typed by them (0033)
    applied_via: Mapped[str | None] = mapped_column(String(20), nullable=True)
    applied_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    __table_args__ = (
        CheckConstraint(
            "applied_via IN ('form','email','company_site','job_board','referral','other')",
            name="applied_via",
        ),
        CheckConstraint(
            "status IN ('new','shortlisted','applied','assessment','interview','offer','rejected',"
            "'skipped','withdrawn','closed','follow_up_due','no_response')",
            name="status",
        ),
        UniqueConstraint("user_id", "job_id"),
        Index("ix_application_job_id", "job_id"),
        Index("ix_application_status", "status"),
        Index("ix_application_follow_up_at", "follow_up_at"),
    )


class ApplicationEvent(Base):
    __tablename__ = "application_event"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str] = mapped_column(String(20))
    at: Mapped[datetime] = _ts(server_default=func.now())
    actor_kind: Mapped[str] = mapped_column(String(20))
    actor_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(200))  # unique per user (0016a)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key"),
        Index("ix_application_event_job_at", "job_id", "at"),
    )


class ExportRecord(Base):
    __tablename__ = "export"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("run.id", ondelete="SET NULL"), nullable=True
    )
    format: Mapped[str] = mapped_column(String(10))
    rel_path: Mapped[str] = mapped_column(Text, unique=True)
    rows: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    filters: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _ts(server_default=func.now())


# ---------------------------------------------------------------- Phase 3: materials


class ProfileRevision(Base):
    """One imported version of the owner's claim profile. Only an approved one is used."""

    __tablename__ = "profile_revision"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    source_sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    approved_at: Mapped[datetime | None] = _ts(nullable=True)
    actor_kind: Mapped[str] = mapped_column(String(20))
    __table_args__ = (
        CheckConstraint("status IN ('draft','approved','superseded')", name="status"),
        UniqueConstraint("user_id", "revision"),
        Index(
            "ux_profile_revision_single_approved",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'approved'"),
        ),
    )


class ClaimRow(Base):
    __tablename__ = "claim"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    profile_revision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profile_revision.id", ondelete="CASCADE"), primary_key=True
    )
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    section: Mapped[str | None] = mapped_column(String(80), nullable=True)
    employer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    client: Mapped[str | None] = mapped_column(String(200), nullable=True)
    heading: Mapped[str | None] = mapped_column(String(200), nullable=True)
    text_canonical: Mapped[str] = mapped_column(Text)
    approved_wording: Mapped[list[str]] = mapped_column(default=list)
    tags: Mapped[list[str]] = mapped_column(default=list)
    position: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint(
            "kind IN ('summary','experience','project','cover','skills','cert','education')",
            name="kind",
        ),
    )


class Artifact(Base):
    __tablename__ = "artifact"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(10))
    rel_path: Mapped[str] = mapped_column(Text, unique=True)  # server-generated, never user input
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    expires_at: Mapped[datetime | None] = _ts(nullable=True)
    deleted_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (CheckConstraint("kind IN ('docx','pdf','xlsx','csv')", name="kind"),)


class Material(Base):
    __tablename__ = "material"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    profile_revision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("profile_revision.id", ondelete="RESTRICT")
    )
    template_version: Mapped[str] = mapped_column(String(20))
    mode: Mapped[str] = mapped_column(String(20))
    prompt_version: Mapped[str | None] = mapped_column(String(40), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cache_key: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(20))
    content: Mapped[dict[str, Any]] = mapped_column(default=dict)
    validation_report: Mapped[dict[str, Any]] = mapped_column(default=dict)
    keyword_coverage: Mapped[dict[str, Any]] = mapped_column(default=dict)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    render_checked: Mapped[bool] = mapped_column(Boolean, default=False)
    artifact_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("artifact.id", ondelete="SET NULL"), nullable=True
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    # Set when the owner marks the document as reviewed; apply assist uses only these.
    reviewed_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint("kind IN ('resume_in','resume_us','cover_letter')", name="kind"),
        CheckConstraint("mode IN ('approved','tailored')", name="mode"),
        CheckConstraint("status IN ('valid','invalid','failed')", name="status"),
        Index("ix_material_job_id", "job_id"),
    )


class MaterialClaimRef(Base):
    __tablename__ = "material_claim_ref"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    material_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("material.id", ondelete="CASCADE"), primary_key=True
    )
    claim_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    span_ref: Mapped[str] = mapped_column(String(40), primary_key=True)
    profile_revision_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))


class LlmCall(Base):
    __tablename__ = "llm_call"
    user_id: Mapped[uuid.UUID | None] = _optional_owner()  # v2: 0012, 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    task: Mapped[str] = mapped_column(String(40))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(40))
    input_hash: Mapped[str] = mapped_column(String(64))
    cache_hit: Mapped[bool] = mapped_column(Boolean, default=False)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(10, 4), default=Decimal(0))
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('ok','invalid','timeout','error','budget_blocked')", name="outcome"
        ),
        Index("ix_llm_call_at", "at"),
        Index("ix_llm_call_provider_at", "provider", "at"),
    )


class AiProvider(Base):
    """An outside AI provider the user set up (0035). The key is stored only encrypted and
    is never returned. At most one is active; with none, the local model is used."""

    __tablename__ = "ai_provider"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(20), primary_key=True)
    base_url: Mapped[str | None] = mapped_column(String(300), nullable=True)  # custom only
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    key_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    key_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    key_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    monthly_token_limit: Mapped[int] = mapped_column(
        Integer, default=200_000, server_default=text("200000")
    )
    active: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    consented_at: Mapped[datetime | None] = _ts(nullable=True)
    tested_at: Mapped[datetime | None] = _ts(nullable=True)  # last successful test
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "provider IN ('claude','openai','gemini','kimi','custom')", name="provider"
        ),
        CheckConstraint(
            "monthly_token_limit BETWEEN 1000 AND 100000000", name="monthly_token_limit"
        ),
        CheckConstraint(
            "NOT active OR (consented_at IS NOT NULL AND model IS NOT NULL)",
            name="active_needs_consent",
        ),
        Index("ux_ai_provider_active", "user_id", unique=True, postgresql_where=text("active")),
    )


class LlmCache(Base):
    __tablename__ = "llm_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    task: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(40))
    output: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    expires_at: Mapped[datetime] = _ts()


# ------------------------------------------------------------------ Phase 4: web access


class OwnerAccount(Base):
    """The single owner's web login. Exactly one row (id = 1); set from the host CLI."""

    __tablename__ = "owner_account"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(Text)  # scrypt, salted; never the password
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (CheckConstraint("id = 1", name="single_owner"),)


class WebSession(Base):
    """A browser session. Only the SHA-256 of the cookie value is stored."""

    __tablename__ = "user_session"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    token_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    last_seen_at: Mapped[datetime] = _ts(server_default=func.now())
    expires_at: Mapped[datetime] = _ts()
    revoked_at: Mapped[datetime | None] = _ts(nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(200), nullable=True)
    # v2 (0011): the signed-in user, required since 0013.
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    ip_prefix: Mapped[str | None] = mapped_column(String(64), nullable=True)
    __table_args__ = (Index("ix_user_session_user_id_expires_at", "user_id", "expires_at"),)


# ------------------------------------------------------------------ v2: identity (0011)


class AuthFailure(Base):
    """One failed sign-in, keyed by IP prefix (+ account hash); kept one hour (F-4)."""

    __tablename__ = "auth_failure"
    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    key: Mapped[str] = mapped_column(String(120))
    at: Mapped[datetime] = _ts()
    __table_args__ = (
        Index("ix_auth_failure_key_at", "key", "at"),
        Index("ix_auth_failure_at", "at"),
    )


class AppUser(Base):
    """A person with an account. Self-hosted has exactly one: the owner (role admin)."""

    __tablename__ = "app_user"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(CITEXT())
    email_verified_at: Mapped[datetime | None] = _ts(nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(30), server_default="active")
    role: Mapped[str] = mapped_column(String(20), server_default="user")
    locale: Mapped[str] = mapped_column(String(10), server_default="en")
    timezone: Mapped[str] = mapped_column(String(64), server_default="UTC")
    country_code: Mapped[str | None] = mapped_column(CHAR(2), nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    last_login_at: Mapped[datetime | None] = _ts(nullable=True)
    deleted_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint(
            "status IN ('active','pending_verification','suspended','deletion_requested',"
            "'deleted')",
            name="status",
        ),
        CheckConstraint("role IN ('user','support','admin')", name="role"),
        Index("ux_app_user_email", "email", unique=True),
        Index("ix_app_user_status", "status"),
    )


class UserIdentity(Base):
    """How a user signs in: a password (scrypt hash) or, later, an outside provider."""

    __tablename__ = "user_identity"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    provider: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    totp_secret_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    last_used_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint("provider IN ('password','google')", name="provider"),
        UniqueConstraint("provider", "subject"),
    )


class EmailToken(Base):
    """Single-use email link (verify, reset, change). Only the SHA-256 is stored."""

    __tablename__ = "email_token"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    expires_at: Mapped[datetime] = _ts()
    used_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('verify_email','reset_password','change_email')", name="purpose"
        ),
    )


class UserConsent(Base):
    """Append-only consent log; the current state is the latest row per (user, kind)."""

    __tablename__ = "user_consent"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))
    version: Mapped[str] = mapped_column(String(20))
    granted: Mapped[bool] = mapped_column(Boolean)
    at: Mapped[datetime] = _ts(server_default=func.now())
    ip_prefix: Mapped[str | None] = mapped_column(String(64), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(200), nullable=True)
    __table_args__ = (
        CheckConstraint(
            "kind IN ('terms','privacy','ai_processing','telegram_alerts','email_alerts',"
            "'marketing')",
            name="kind",
        ),
        Index("ix_user_consent_latest", "user_id", "kind", "at"),
    )


class ApiIdempotency(Base):
    """Stored response for an ``Idempotency-Key`` (API_CONVENTIONS §6); purged after 24 h."""

    __tablename__ = "api_idempotency"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    method: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(200))
    body_sha256: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int] = mapped_column(SmallInteger)
    response: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _ts(server_default=func.now(), index=True)


# ------------------------------------------------------------------ Phase 4: scheduling


class Schedule(Base):
    """A recurring run (ADR-003). ``next_run_at`` is UTC; ``cron`` is read in ``timezone``."""

    __tablename__ = "schedule"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), default="pipeline")
    cron: Mapped[str] = mapped_column(String(100))
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    params: Mapped[dict[str, Any]] = mapped_column(default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    next_run_at: Mapped[datetime | None] = _ts(nullable=True)
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "kind IN ('pipeline','company_discovery','gmail_sync','backup')", name="kind"
        ),
        Index("ix_schedule_due", "enabled", "next_run_at"),
    )


class ScheduleEvent(Base):
    __tablename__ = "schedule_event"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    schedule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schedule.id", ondelete="CASCADE")
    )
    at: Mapped[datetime] = _ts(server_default=func.now())
    kind: Mapped[str] = mapped_column(String(20))
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(300), nullable=True)
    __table_args__ = (
        CheckConstraint(
            "kind IN ('fired','skipped_overlap','missed','paused','resumed','failed')",
            name="kind",
        ),
        Index("ix_schedule_event_schedule_at", "schedule_id", "at"),
    )


# ------------------------------------------------------------------ Phase 4: Telegram


class TelegramBot(Base):
    """The owner's single BotFather bot (id = 1). The token is stored only encrypted."""

    __tablename__ = "telegram_bot"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    bot_username: Mapped[str | None] = mapped_column(String(64), nullable=True)
    token_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    token_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    key_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    fingerprint: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="not_configured")
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    config_version: Mapped[int] = mapped_column(Integer, default=0)
    connected_at: Mapped[datetime | None] = _ts(nullable=True)
    heartbeat_at: Mapped[datetime | None] = _ts(nullable=True)
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("id = 1", name="single_bot"),
        CheckConstraint(
            "status IN ('not_configured','connecting','connected','invalid_token',"
            "'unreachable','conflict','disconnected')",
            name="status",
        ),
    )


class TelegramPairing(Base):
    """A single-use pairing code (only its SHA-256 is stored)."""

    __tablename__ = "telegram_link_token"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    code_sha256: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="issued")
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    expires_at: Mapped[datetime] = _ts()
    claimed_user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    claimed_chat_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    claimed_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    check_phrase: Mapped[str | None] = mapped_column(String(60), nullable=True)
    claimed_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint(
            "status IN ('issued','claimed','confirmed','rejected','revoked','expired')",
            name="status",
        ),
    )


class TelegramLink(Base):
    """The one authorized Telegram account (numeric user id; usernames are never trusted)."""

    __tablename__ = "telegram_account"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0014 (the account's owner)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger)  # was user_id until 0014
    chat_id: Mapped[int] = mapped_column(BigInteger)
    bot_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    linked_at: Mapped[datetime] = _ts(server_default=func.now())
    unlinked_at: Mapped[datetime | None] = _ts(nullable=True)
    last_seen_at: Mapped[datetime | None] = _ts(nullable=True)
    delivery: Mapped[str] = mapped_column(String(20), default="ok")
    __table_args__ = (
        Index(  # one linked Telegram account per user
            "ux_telegram_account_active",
            "user_id",
            unique=True,
            postgresql_where=text("unlinked_at IS NULL"),
        ),
        Index(  # and a Telegram account links to one user at a time
            "ux_telegram_account_telegram_user_active",
            "telegram_user_id",
            unique=True,
            postgresql_where=text("unlinked_at IS NULL"),
        ),
    )


class TelegramUpdate(Base):
    """An update the official bot's webhook accepted (redelivery is processed once)."""

    __tablename__ = "telegram_update"
    update_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    received_at: Mapped[datetime] = _ts(server_default=func.now())
    processed_at: Mapped[datetime | None] = _ts(nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(40), nullable=True)
    __table_args__ = (Index("ix_telegram_update_received_at", "received_at"),)


class Notification(Base):
    """Outbox for messages to the owner. ``dedupe_key`` makes every alert send once."""

    __tablename__ = "notification"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    kind: Mapped[str] = mapped_column(String(30))
    dedupe_key: Mapped[str] = mapped_column(String(200))  # unique per user (0021)
    payload: Mapped[dict[str, Any]] = mapped_column(default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    channel: Mapped[str] = mapped_column(String(12), server_default="telegram", default="telegram")
    read_at: Mapped[datetime | None] = _ts(nullable=True)  # seen in the in-app inbox
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    not_before: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    sent_at: Mapped[datetime | None] = _ts(nullable=True)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','sent','failed','expired','suppressed')", name="status"
        ),
        CheckConstraint("channel IN ('telegram','email','web')", name="channel"),
        UniqueConstraint("user_id", "dedupe_key"),
        Index("ix_notification_pending", "status", "created_at"),
        Index("ix_notification_user_id_created_at", "user_id", "created_at"),
    )


class NotificationItem(Base):
    """A job a message carried, so it is never announced twice (M5.2/5.3, AT-21)."""

    __tablename__ = "notification_item"
    notification_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notification.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(SmallInteger)
    # Announced, or a one-time reminder of a job announced before (0032, JR-P2-06)
    reason: Mapped[str] = mapped_column(String(10), default="new", server_default=text("'new'"))
    __table_args__ = (
        Index("ix_notification_item_user_id_job_id", "user_id", "job_id"),
        CheckConstraint("reason IN ('new','reminder')", name="reason"),
    )


class RoundUpSetting(Base):
    """How one person gets the regular round-up of matching jobs (0032, JR-P2-06). No row
    means the defaults: on, every six hours, 70 or more, quiet from 22:00 to 08:00."""

    __tablename__ = "round_up_setting"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)
    every_hours: Mapped[int] = mapped_column(SmallInteger, server_default=text("6"), default=6)
    min_score: Mapped[int] = mapped_column(SmallInteger, server_default=text("70"), default=70)
    quiet_start: Mapped[time | None] = mapped_column(
        Time, nullable=True, server_default=text("'22:00'")
    )
    quiet_end: Mapped[time | None] = mapped_column(
        Time, nullable=True, server_default=text("'08:00'")
    )
    reminders: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)
    last_run_at: Mapped[datetime | None] = _ts(nullable=True)
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("every_hours BETWEEN 1 AND 24", name="every"),
        CheckConstraint("min_score BETWEEN 0 AND 100", name="min_score"),
        CheckConstraint("(quiet_start IS NULL) = (quiet_end IS NULL)", name="quiet_pair"),
    )


class NotificationPreference(Base):
    """Per channel and kind: on/off, a daily cap and quiet hours (M5.2, DATA_MODEL §10).

    No row means on, no cap and no quiet hours.
    """

    __tablename__ = "notification_preference"
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    channel: Mapped[str] = mapped_column(String(12), primary_key=True)
    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)
    max_per_day: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    quiet_start: Mapped[time | None] = mapped_column(Time, nullable=True)
    quiet_end: Mapped[time | None] = mapped_column(Time, nullable=True)
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("channel IN ('telegram','email','web')", name="channel"),
        CheckConstraint(
            "kind IN ('instant_alert','daily_digest','weekly_digest','application_reminder',"
            "'source_issue','account')",
            name="kind",
        ),
        CheckConstraint("max_per_day IS NULL OR max_per_day BETWEEN 1 AND 200", name="cap"),
        CheckConstraint("(quiet_start IS NULL) = (quiet_end IS NULL)", name="quiet_pair"),
    )


# ---------------------------------------------------------------- Phase 6: Gmail


class GmailAccount(Base):
    """One of the owner's Gmail connections: reading, plus drafts when they allowed it.

    The OAuth client (id + secret) and the refresh token are stored only encrypted.
    """

    __tablename__ = "gmail_account"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True, unique=True)
    client_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    client_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    token_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    token_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    key_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    fingerprint: Mapped[str | None] = mapped_column(String(16), nullable=True)
    scopes: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="not_configured")
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    filters: Mapped[dict[str, Any]] = mapped_column(default=dict)
    connected_at: Mapped[datetime | None] = _ts(nullable=True)
    last_sync_at: Mapped[datetime | None] = _ts(nullable=True)
    last_sync_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "status IN ('not_configured','connected','invalid_grant','unreachable','disconnected')",
            name="status",
        ),
    )


class EmailMessage(Base):
    """One job-related email. Only a redacted excerpt is kept, and it is purged after 30 days."""

    __tablename__ = "email_message"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    account_id: Mapped[int | None] = mapped_column(  # 0034: which mailbox
        ForeignKey("gmail_account.id", ondelete="SET NULL"), nullable=True
    )
    provider_id: Mapped[str] = mapped_column(String(64))
    thread_id: Mapped[str] = mapped_column(String(64))
    received_at: Mapped[datetime] = _ts()
    sender_address: Mapped[str] = mapped_column(String(320), default="")
    sender_name: Mapped[str] = mapped_column(String(200), default="")
    sender_domain: Mapped[str] = mapped_column(String(253), default="")
    subject: Mapped[str] = mapped_column(String(500), default="")
    kind: Mapped[str] = mapped_column(String(30))
    confidence: Mapped[str] = mapped_column(String(10))
    evidence: Mapped[list[str]] = mapped_column(default=list)
    platform: Mapped[str | None] = mapped_column(String(60), nullable=True)
    company_hint: Mapped[str | None] = mapped_column(String(200), nullable=True)
    role_hint: Mapped[str | None] = mapped_column(String(200), nullable=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("employer.id", ondelete="SET NULL"), nullable=True
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job.id", ondelete="SET NULL"), nullable=True
    )
    match_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    suggested_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    review_state: Mapped[str] = mapped_column(String(20), default="none")
    leads: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    excerpt: Mapped[str | None] = mapped_column(Text, nullable=True)
    excerpt_purged_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    reviewed_at: Mapped[datetime | None] = _ts(nullable=True)
    # JR-P1-02 (0029): routing, undo and your corrections
    needs_action: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    action_done_at: Mapped[datetime | None] = _ts(nullable=True)
    auto_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    previous_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    kind_source: Mapped[str] = mapped_column(String(10), server_default="rules")
    __table_args__ = (
        CheckConstraint(
            "review_state IN ('none','pending','accepted','dismissed','auto')",
            name="review_state",
        ),
        CheckConstraint("kind_source IN ('rules','you')", name="kind_source"),
        UniqueConstraint("account_id", "provider_id", name="uq_email_message_account_message"),
        Index("ix_email_message_needs_action", "needs_action"),
        Index("ix_email_message_received_at", "received_at"),
        Index("ix_email_message_thread_id", "thread_id"),
        Index("ix_email_message_review_state", "review_state"),
        Index("ix_email_message_job_id", "job_id"),
    )


class ApplyAssistRun(Base):
    """One apply-assist session (Phase 8): a form opened and filled, never submitted."""

    __tablename__ = "apply_assist_run"
    user_id: Mapped[uuid.UUID] = _owner()  # v2: 0012, enforced by 0013
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    resume_material_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("material.id", ondelete="SET NULL"), nullable=True
    )
    cover_letter_material_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("material.id", ondelete="SET NULL"), nullable=True
    )
    ats: Mapped[str] = mapped_column(String(20))
    form_url: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    actor_kind: Mapped[str] = mapped_column(String(20))
    filled: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    left_for_you: Mapped[list[Any]] = mapped_column(JSONB, default=list)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    final_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    screenshot_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    ready_at: Mapped[datetime | None] = _ts(nullable=True)
    finished_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint(
            "status IN ('queued','running','ready','needs_you','closed','failed')",
            name="status",
        ),
        CheckConstraint("ats IN ('greenhouse','lever','ashby')", name="ats"),
        Index("ix_apply_assist_run_job_id", "job_id"),
    )


class ApplicationAnswer(Base):
    """One answer to a common application question, in the user's own words (0033)."""

    __tablename__ = "application_answer"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = _owner()
    topic: Mapped[str | None] = mapped_column(String(40), nullable=True)  # domain/answers.TOPICS
    question: Mapped[str] = mapped_column(String(500))
    question_key: Mapped[str] = mapped_column(String(500))  # topic:<key>, or the plain wording
    answer: Mapped[str] = mapped_column(Text)
    country_code: Mapped[str | None] = mapped_column(CHAR(2), nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    updated_at: Mapped[datetime] = _ts(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        Index("ux_application_answer_question", "user_id", "question_key",
              text("coalesce(country_code, '')"), unique=True),
    )  # fmt: skip


class ApplicationPrep(Base):
    """The application being prepared for one job (0033). ``approved_fingerprint`` names the
    exact values the user approved: any later change makes the approval stale."""

    __tablename__ = "application_prep"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.id", ondelete="CASCADE"), primary_key=True
    )
    resume_material_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("material.id", ondelete="SET NULL"), nullable=True
    )
    cover_letter_material_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("material.id", ondelete="SET NULL"), nullable=True
    )
    no_cover_letter: Mapped[bool] = mapped_column(
        Boolean, server_default=text("false"), default=False
    )
    answers: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    questions: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB, nullable=True)
    questions_at: Mapped[datetime | None] = _ts(nullable=True)
    # 0034: your wording of the application email ({to, subject, body}), and the Gmail
    # draft it was saved as ({id, account_id, email, fingerprint, saved_at})
    email: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    draft: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    approved_fingerprint: Mapped[str | None] = mapped_column(String(32), nullable=True)
    approved_at: Mapped[datetime | None] = _ts(nullable=True)
    updated_at: Mapped[datetime] = _ts(server_default=func.now(), onupdate=func.now())
    __table_args__ = (Index("ix_application_prep_job_id", "job_id"),)


# ---------------------------------------------------------------- v2: task queue (0016c)

TASK_QUEUES = ("collect", "process", "match", "notify", "user", "maintenance")
TASK_STATUSES = ("queued", "running", "succeeded", "failed", "retrying", "dead", "cancelled")
TASK_OPEN = ("queued", "running", "retrying")
# Partial-index predicates as SQL literals. ON CONFLICT must name them literally: with
# bound parameters a generic (prepared) plan cannot match the partial unique index, and
# PostgreSQL answers "no unique or exclusion constraint matching" (8 Dec 2026 incident).
TASK_OPEN_PREDICATE = "status IN ('queued','running','retrying')"
SOURCE_RUN_ACTIVE_PREDICATE = "status IN ('queued','running')"


class Task(Base):
    """Durable background work (ADR-V2-004, DATA_MODEL §13). Platform table."""

    __tablename__ = "task"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    queue: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(60))
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), nullable=True
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(12), default="queued", server_default="queued")
    priority: Mapped[int] = mapped_column(SmallInteger, default=100, server_default="100")
    attempts: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    max_attempts: Mapped[int] = mapped_column(SmallInteger, default=3, server_default="3")
    run_after: Mapped[datetime] = _ts(server_default=func.now())
    locked_by: Mapped[str | None] = mapped_column(String(100), nullable=True)
    locked_until: Mapped[datetime | None] = _ts(nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    result: Mapped[dict[str, Any] | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    started_at: Mapped[datetime | None] = _ts(nullable=True)
    finished_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint(
            "queue IN ('collect','process','match','notify','user','maintenance')", name="queue"
        ),
        CheckConstraint(
            "status IN ('queued','running','succeeded','failed','retrying','dead','cancelled')",
            name="status",
        ),
        CheckConstraint("attempts >= 0 AND max_attempts >= 1", name="attempts"),
        Index(
            "ix_task_claim",
            "queue",
            "priority",
            "run_after",
            postgresql_where=text("status IN ('queued','retrying')"),
        ),
        Index("ix_task_lease", "locked_until", postgresql_where=text("status = 'running'")),
        Index(
            "ux_task_idem",
            "idempotency_key",
            unique=True,
            postgresql_where=text(TASK_OPEN_PREDICATE),
        ),
        Index("ix_task_user_created", "user_id", text("created_at DESC")),
    )


class HostRate(Base):
    """Last request time per host, shared by every process (TDD §18)."""

    __tablename__ = "host_rate"
    host: Mapped[str] = mapped_column(String(255), primary_key=True)
    last_request_at: Mapped[datetime] = _ts()


class SourceRun(Base):
    """One collection of one employer source (DATA_MODEL `source_run`). Platform table."""

    __tablename__ = "source_run"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=_uuid,
        server_default=text("gen_random_uuid()"),
    )
    employer_source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employer_source.id", ondelete="CASCADE")
    )
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("run.id", ondelete="SET NULL"), nullable=True
    )
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("task.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), default="queued", server_default="queued")
    started_at: Mapped[datetime] = _ts(server_default=func.now())
    finished_at: Mapped[datetime | None] = _ts(nullable=True)
    pages_fetched: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    requests: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    fetched: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    valid: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    rejected: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    new_jobs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_jobs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    unchanged_jobs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    absent_jobs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    previous_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    http_status_last: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    error_kind: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    adapter_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    __table_args__ = (
        CheckConstraint(
            "status IN (" + ",".join(f"'{v}'" for v in SOURCE_RUN_STATUSES) + ")", name="status"
        ),
        Index(
            "ux_source_run_active",
            "employer_source_id",
            unique=True,
            postgresql_where=text(SOURCE_RUN_ACTIVE_PREDICATE),
        ),
        Index("ix_source_run_source_started", "employer_source_id", text("started_at DESC")),
        Index("ix_source_run_run_id", "run_id"),
    )


class SourceHealthEvent(Base):
    """Something an operator should know about a source (DATA_MODEL). Platform table."""

    __tablename__ = "source_health_event"
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    employer_source_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("employer_source.id", ondelete="CASCADE"), nullable=True
    )
    provider_key: Mapped[str] = mapped_column(String(40))
    at: Mapped[datetime] = _ts(server_default=func.now())
    kind: Mapped[str] = mapped_column(String(30))
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    source_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("source_run.id", ondelete="SET NULL"), nullable=True
    )
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    acknowledged_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint(
            "kind IN (" + ",".join(f"'{v}'" for v in HEALTH_EVENT_KINDS) + ")", name="kind"
        ),
        Index("ix_source_health_event_at", text("at DESC")),
        Index("ix_source_health_event_source_at", "employer_source_id", text("at DESC")),
    )


def _in(values: tuple[str, ...]) -> str:
    return "(" + ",".join(f"'{v}'" for v in values) + ")"


class FxRate(Base):
    """Units of ``quote`` per 1 USD on ``as_of`` (DATA_MODEL `fx_rate`). Global."""

    __tablename__ = "fx_rate"
    base: Mapped[str] = mapped_column(CHAR(3), primary_key=True, server_default="USD")
    quote: Mapped[str] = mapped_column(CHAR(3), primary_key=True)
    as_of: Mapped[date] = mapped_column(Date, primary_key=True)
    source: Mapped[str] = mapped_column(String(10), primary_key=True)
    rate: Mapped[Decimal] = mapped_column(Numeric(18, 8))
    fetched_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("rate > 0", name="rate"),
        CheckConstraint("source IN ('ecb','peg','admin','owner')", name="source"),
        Index("ix_fx_rate_quote_as_of", "quote", text("as_of DESC")),
    )


class JobCompensation(Base):
    """What a posting says about pay (DATA_MODEL `job_compensation`, CANONICAL §6). Global."""

    __tablename__ = "job_compensation"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=_uuid,
        server_default=text("gen_random_uuid()"),
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    component: Mapped[str] = mapped_column(String(16))
    disclosure_type: Mapped[str] = mapped_column(String(24))
    amount_min: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    amount_max: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    currency_basis: Mapped[str | None] = mapped_column(String(8), nullable=True)
    period: Mapped[str] = mapped_column(String(8), server_default="unknown")
    amount_kind: Mapped[str] = mapped_column(String(12))
    annual_min: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    annual_max: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    usd_annual_min: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    usd_annual_max: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    fx_quote: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    fx_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    fx_as_of: Mapped[date | None] = mapped_column(Date, nullable=True)
    fx_source: Mapped[str | None] = mapped_column(String(10), nullable=True)
    fx_converted_at: Mapped[datetime | None] = _ts(nullable=True)
    country_code: Mapped[str | None] = mapped_column(CHAR(2), nullable=True)
    confidence: Mapped[str] = mapped_column(String(8))
    source_text: Mapped[str | None] = mapped_column(String(300), nullable=True)
    source_record_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("job_source_record.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "component IN "
            + _in(
                (
                    "base",
                    "total_cash",
                    "total_comp",
                    "equity",
                    "hourly",
                    "contract_rate",
                    "commission",
                )
            ),
            name="component",
        ),
        CheckConstraint(
            "disclosure_type IN "
            + _in(("employer_disclosed", "third_party_estimated", "inferred", "not_disclosed")),
            name="disclosure_type",
        ),
        CheckConstraint(
            "period IN " + _in(("year", "month", "week", "day", "hour", "unknown")), name="period"
        ),
        CheckConstraint(
            "amount_kind IN "
            + _in(("range", "fixed", "min_only", "max_only", "negotiable", "unspecified")),
            name="amount_kind",
        ),
        CheckConstraint("confidence IN ('high','medium','low')", name="confidence"),
        CheckConstraint(
            "currency_basis IS NULL OR currency_basis IN ('code','symbol')", name="currency_basis"
        ),
        CheckConstraint("(currency IS NULL) = (currency_basis IS NULL)", name="currency_has_basis"),
        CheckConstraint(
            "period <> 'unknown' OR (annual_min IS NULL AND annual_max IS NULL)",
            name="no_annual_without_period",
        ),
        Index("ix_job_compensation_job_id", "job_id"),
        Index(
            "ix_job_compensation_usd_annual_max",
            "usd_annual_max",
            postgresql_where=text("usd_annual_max IS NOT NULL"),
        ),
    )


class Country(Base):
    """ISO 3166-1 country (reference data, 0017b)."""

    __tablename__ = "country"
    code: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    region_codes: Mapped[list[str]] = mapped_column(server_default=text("'{}'::text[]"))
    default_priority: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    currency: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    is_supported: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    __table_args__ = (
        CheckConstraint(
            "default_priority IS NULL OR default_priority IN (1, 2)", name="default_priority"
        ),
    )


class GeoRegion(Base):
    __tablename__ = "geo_region"
    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))


class GeoRegionCountry(Base):
    __tablename__ = "geo_region_country"
    region_code: Mapped[str] = mapped_column(
        ForeignKey("geo_region.code", ondelete="CASCADE"), primary_key=True
    )
    country_code: Mapped[str] = mapped_column(
        ForeignKey("country.code", ondelete="CASCADE"), primary_key=True
    )


class JobLocation(Base):
    """A place a posting names (DATA_MODEL `job_location`). Global."""

    __tablename__ = "job_location"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=_uuid,
        server_default=text("gen_random_uuid()"),
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    raw: Mapped[str] = mapped_column(String(300))
    country_code: Mapped[str | None] = mapped_column(ForeignKey("country.code"), nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    geo_region_code: Mapped[str | None] = mapped_column(
        ForeignKey("geo_region.code"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), server_default="0")
    __table_args__ = (
        CheckConstraint("kind IN ('office','remote_eligibility','hiring_region')", name="kind"),
        Index("ix_job_location_country_job", "country_code", "job_id"),
        Index("ix_job_location_job_id", "job_id"),
    )


class JobRemoteEligibility(Base):
    """Evidence for a remote job's scope (DATA_MODEL `job_remote_eligibility`). Global."""

    __tablename__ = "job_remote_eligibility"
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    value: Mapped[str] = mapped_column(String(40), primary_key=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), server_default="0")
    __table_args__ = (
        CheckConstraint("kind IN ('country','region','timezone_band','worldwide')", name="kind"),
    )


# --------------------------------------------------------------------------- taxonomy (0017c)


class RoleCategory(Base):
    """A group of role families (DATA_MODEL §5). Global reference data."""

    __tablename__ = "role_category"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    position: Mapped[int] = mapped_column(SmallInteger, server_default="0")


class RoleFamily(Base):
    __tablename__ = "role_family"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("role_category.id"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("role_family.id"), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    leadership_expected: Mapped[str] = mapped_column(Text, server_default="none")
    status: Mapped[str] = mapped_column(Text, server_default="active")
    taxonomy_version: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        CheckConstraint(
            "leadership_expected IN ('none','optional','required')", name="leadership_expected"
        ),
        CheckConstraint("status IN ('active','deprecated')", name="status"),
    )


class RoleTitle(Base):
    __tablename__ = "role_title"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    role_family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("role_family.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(160))
    normalized: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(Text)
    seniority_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str] = mapped_column(CHAR(2), server_default="en")
    __table_args__ = (
        CheckConstraint("kind IN ('canonical','synonym','excluded')", name="kind"),
        UniqueConstraint("normalized", "role_family_id"),
    )


class Skill(Base):
    __tablename__ = "skill"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(Text)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("skill.id"), nullable=True)
    status: Mapped[str] = mapped_column(Text, server_default="active")
    __table_args__ = (CheckConstraint("status IN ('active','deprecated')", name="status"),)


class SkillAlias(Base):
    __tablename__ = "skill_alias"
    alias_normalized: Mapped[str] = mapped_column(String(100), primary_key=True)
    skill_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("skill.id", ondelete="CASCADE"))


class SkillEquivalence(Base):
    __tablename__ = "skill_equivalence"
    skill_a: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skill.id", ondelete="CASCADE"), primary_key=True
    )
    skill_b: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skill.id", ondelete="CASCADE"), primary_key=True
    )
    strength: Mapped[Decimal] = mapped_column(Numeric(3, 2))
    __table_args__ = (CheckConstraint("skill_a < skill_b", name="ordered"),)


class RoleFamilySkill(Base):
    __tablename__ = "role_family_skill"
    role_family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("role_family.id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skill.id", ondelete="CASCADE"), primary_key=True
    )
    importance: Mapped[str] = mapped_column(Text)
    weight: Mapped[Decimal] = mapped_column(Numeric(3, 2), server_default="1")
    __table_args__ = (
        CheckConstraint("importance IN ('required','common','optional')", name="importance"),
    )


class RoleFamilyExclusion(Base):
    __tablename__ = "role_family_exclusion"
    role_family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("role_family.id", ondelete="CASCADE"), primary_key=True
    )
    pattern: Mapped[str] = mapped_column(String(160), primary_key=True)
    kind: Mapped[str] = mapped_column(Text)
    __table_args__ = (CheckConstraint("kind IN ('title_phrase','skill')", name="kind"),)


class JobSkill(Base):
    """A skill a posting names (DATA_MODEL `job_skill`). Global."""

    __tablename__ = "job_skill"
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.id", ondelete="CASCADE"), primary_key=True
    )
    skill_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("skill.id", ondelete="CASCADE"), primary_key=True
    )
    importance: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str | None] = mapped_column(String(300), nullable=True)
    extractor_version: Mapped[int] = mapped_column(SmallInteger)
    __table_args__ = (
        CheckConstraint("importance IN ('required','preferred','mentioned')", name="importance"),
        Index("ix_job_skill_skill_id", "skill_id"),
    )


class JobRoleMapping(Base):
    """A role family a posting belongs to (DATA_MODEL `job_role_mapping`). Global."""

    __tablename__ = "job_role_mapping"
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("job.id", ondelete="CASCADE"), primary_key=True
    )
    role_family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("role_family.id", ondelete="CASCADE"), primary_key=True
    )
    role_title_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("role_title.id", ondelete="SET NULL"), nullable=True
    )
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2))
    method: Mapped[str] = mapped_column(Text)
    classifier_version: Mapped[int] = mapped_column(SmallInteger)
    __table_args__ = (
        CheckConstraint(
            "method IN ('title_exact','title_synonym','skills','llm_assist','admin')",
            name="method",
        ),
        Index("ix_job_role_mapping_family_job", "role_family_id", "job_id"),
    )


# ------------------------------------------------------------------ resumes (0018a)


class Resume(Base):
    """An uploaded resume; the original is encrypted on disk (DATA_MODEL §3)."""

    __tablename__ = "resume"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("app_user.id", ondelete="CASCADE")
    )
    label: Mapped[str] = mapped_column(String(80))
    file_name: Mapped[str] = mapped_column(String(200))
    mime_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(CHAR(64))
    storage_key: Mapped[str | None] = mapped_column(Text, nullable=True)  # server-generated
    nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    key_id: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(Text, server_default="uploaded")
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    page_count: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    updated_at: Mapped[datetime] = _ts(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        CheckConstraint("size_bytes > 0 AND size_bytes <= 5242880", name="size_bytes"),
        CheckConstraint("page_count IS NULL OR page_count BETWEEN 1 AND 10", name="page_count"),
        CheckConstraint(
            "status IN ('uploaded','scanning','rejected','extracting','extracted','failed',"
            "'archived')",
            name="status",
        ),
        CheckConstraint(
            "rejection_reason IS NULL OR rejection_reason IN ('too_large','bad_type','malware',"
            "'encrypted_pdf','no_text','too_many_pages','unsafe_document','parse_timeout')",
            name="rejection_reason",
        ),
        Index("ux_resume_primary", "user_id", unique=True, postgresql_where=text("is_primary")),
        Index("ux_resume_user_sha", "user_id", "sha256", unique=True),
    )


class ResumeExtraction(Base):
    """What one extractor version found in a resume (``ResumeExtractionV1``)."""

    __tablename__ = "resume_extraction"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = _owner()
    resume_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("resume.id", ondelete="CASCADE"))
    extractor_version: Mapped[str] = mapped_column(String(20))
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    text_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    text_nonce: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    key_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    sections: Mapped[list[Any]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    result: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    field_confidence: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    warnings: Mapped[list[str]] = mapped_column(default=list, server_default=text("'{}'::text[]"))
    status: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("status IN ('succeeded','partial','failed')", name="status"),
        UniqueConstraint("resume_id", "extractor_version"),
    )


# ------------------------------------------------------------ career profile (0018b)

PROVENANCE_SQL = "'resume_extracted','ai_inferred','user_confirmed','user_entered','unknown'"


class _Fact:
    """Provenance and confidence of an extracted or entered fact (CANONICAL §11)."""

    provenance: Mapped[str] = mapped_column(Text)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    removed_by_user: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    source_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resume.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    updated_at: Mapped[datetime] = _ts(server_default=func.now(), onupdate=func.now())


def _fact_checks() -> tuple[CheckConstraint, ...]:
    return (
        CheckConstraint(f"provenance IN ({PROVENANCE_SQL})", name="provenance"),
        CheckConstraint("confidence IS NULL OR confidence BETWEEN 0 AND 1", name="confidence"),
    )


class CandidateProfile(Base):
    """One user's career profile (DATA_MODEL §3, PRD-PROFILE-001)."""

    __tablename__ = "candidate_profile"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, server_default="0")
    headline: Mapped[str | None] = mapped_column(String(200), nullable=True)
    total_experience_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    relevant_experience_months: Mapped[int | None] = mapped_column(Integer, nullable=True)
    seniority_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    leadership_level: Mapped[str | None] = mapped_column(Text, nullable=True)
    team_size_managed_max: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    field_provenance: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    source_resume_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("resume.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    confirmed_at: Mapped[datetime | None] = _ts(nullable=True)
    updated_at: Mapped[datetime] = _ts(server_default=func.now(), onupdate=func.now())
    # Portfolio, GitHub, LinkedIn … as [{"label", "url"}], at most 10 (0019a, M4.6b).
    links: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    # Personal and application details (0027, JR-P1-05). Private: owner-only API, never
    # sent to an AI model, never filled into forms by Apply Assist (CTC and notice).
    phone: Mapped[str | None] = mapped_column(String(40), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    country_code: Mapped[str | None] = mapped_column(CHAR(2), nullable=True)
    current_ctc_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    current_ctc_currency: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    current_ctc_period: Mapped[str | None] = mapped_column(Text, nullable=True)
    notice_period_days: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    notice_negotiable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cover_letter_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_letter_updated_at: Mapped[datetime | None] = _ts(nullable=True)
    # Set once the contact details were copied from the approved profile file.
    details_imported_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint(
            "jsonb_typeof(links) = 'array' AND jsonb_array_length(links) <= 10",
            name="links_array",
        ),
        CheckConstraint(
            "current_ctc_period IS NULL OR current_ctc_period IN ('year','month')",
            name="ctc_period",
        ),
        CheckConstraint(
            "notice_period_days IS NULL OR notice_period_days BETWEEN 0 AND 365",
            name="notice_period",
        ),
        CheckConstraint(
            "cover_letter_text IS NULL OR length(cover_letter_text) <= 20000",
            name="cover_letter_length",
        ),
    )


class CandidateProfileVersion(Base):
    """A snapshot of each confirmed profile version (PRD-PROFILE-007)."""

    __tablename__ = "candidate_profile_version"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot: Mapped[dict[str, Any]] = mapped_column()
    note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())


class CandidateSkill(_Fact, Base):
    __tablename__ = "candidate_skill"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    skill_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("skill.id", ondelete="SET NULL"), nullable=True
    )
    raw_name: Mapped[str] = mapped_column(String(100))
    category: Mapped[str | None] = mapped_column(Text, nullable=True)
    tier: Mapped[str] = mapped_column(Text, server_default="secondary")
    years: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), nullable=True)
    last_used_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    evidence: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        *_fact_checks(),
        CheckConstraint("tier IN ('primary','secondary')", name="tier"),
        CheckConstraint("years IS NULL OR years BETWEEN 0 AND 60", name="years"),
        Index("ux_candidate_skill_user_skill", "user_id", "skill_id", unique=True,
              postgresql_where=text("skill_id IS NOT NULL")),
        Index("ux_candidate_skill_user_raw", "user_id", text("lower(raw_name)"), unique=True,
              postgresql_where=text("skill_id IS NULL")),
        Index("ix_candidate_skill_skill_id", "skill_id"),
    )  # fmt: skip


class CandidateExperience(_Fact, Base):
    __tablename__ = "candidate_experience"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    employer_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    role_title_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("role_title.id", ondelete="SET NULL"), nullable=True
    )
    start_month: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_month: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    date_precision: Mapped[str] = mapped_column(Text, server_default="unknown")
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    achievements: Mapped[list[Any]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    skills: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), default=list, server_default=text("'{}'::uuid[]")
    )
    team_size: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    is_internship: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    position: Mapped[int] = mapped_column(SmallInteger, server_default="0")
    __table_args__ = (
        *_fact_checks(),
        CheckConstraint("date_precision IN ('month','year','unknown')", name="date_precision"),
        CheckConstraint("end_month IS NULL OR start_month IS NULL OR end_month >= start_month",
                        name="dates"),
        Index("ix_candidate_experience_user_id_position", "user_id", "position"),
    )  # fmt: skip


class CandidateEducation(_Fact, Base):
    __tablename__ = "candidate_education"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = _owner()
    institution: Mapped[str | None] = mapped_column(String(200), nullable=True)
    degree: Mapped[str | None] = mapped_column(String(120), nullable=True)
    field: Mapped[str | None] = mapped_column(String(120), nullable=True)
    start_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    end_year: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    grade: Mapped[str | None] = mapped_column(String(40), nullable=True)
    __table_args__ = _fact_checks()


class CandidateCertification(_Fact, Base):
    __tablename__ = "candidate_certification"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = _owner()
    name: Mapped[str] = mapped_column(String(200))
    issuer: Mapped[str | None] = mapped_column(String(120), nullable=True)
    issued_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    expires_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    credential_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        *_fact_checks(),
        CheckConstraint("credential_url IS NULL OR credential_url LIKE 'https://%'",
                        name="credential_url"),
    )  # fmt: skip


class CandidateProject(_Fact, Base):
    __tablename__ = "candidate_project"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = _owner()
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    skills: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), default=list, server_default=text("'{}'::uuid[]")
    )
    metrics: Mapped[list[Any]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    __table_args__ = (
        *_fact_checks(),
        CheckConstraint("url IS NULL OR url LIKE 'https://%'", name="url"),
    )


class CandidateRole(Base):
    """A role family suggested to, approved or rejected by a user (filled in M3.3b)."""

    __tablename__ = "candidate_role"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    role_family_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("role_family.id", ondelete="CASCADE")
    )
    state: Mapped[str] = mapped_column(Text, server_default="suggested")
    seniority_min: Mapped[str | None] = mapped_column(Text, nullable=True)
    seniority_max: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    suggestion_score: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    suggestion_reasons: Mapped[list[Any]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    custom_titles: Mapped[list[str]] = mapped_column(
        default=list, server_default=text("'{}'::text[]")
    )
    excluded_titles: Mapped[list[str]] = mapped_column(
        default=list, server_default=text("'{}'::text[]")
    )
    decided_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("state IN ('suggested','approved','rejected')", name="state"),
        UniqueConstraint("user_id", "role_family_id"),
        Index("ix_candidate_role_approved", "role_family_id",
              postgresql_where=text("state = 'approved'")),
    )  # fmt: skip


# --------------------------------------------------------- user preferences (0018c)


class UserLocationPreference(Base):
    """A country (or city) the user wants work in (DATA_MODEL §4, PRD-PREF-001)."""

    __tablename__ = "user_location_preference"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    country_code: Mapped[str] = mapped_column(CHAR(2), ForeignKey("country.code"))
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)
    priority: Mapped[int] = mapped_column(SmallInteger, server_default="1")
    enabled: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    arrangements: Mapped[list[str]] = mapped_column(
        server_default=text("'{remote,hybrid,onsite}'::text[]")
    )
    willing_to_relocate: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    needs_sponsorship: Mapped[str] = mapped_column(Text, server_default="unknown")
    work_authorized: Mapped[str] = mapped_column(Text, server_default="unknown")
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("priority BETWEEN 1 AND 3", name="priority"),
        CheckConstraint("arrangements <@ ARRAY['remote','hybrid','onsite']::text[] "
                        "AND cardinality(arrangements) > 0", name="arrangements"),
        CheckConstraint("needs_sponsorship IN ('yes','no','unknown')", name="needs_sponsorship"),
        CheckConstraint("work_authorized IN ('yes','no','unknown')", name="work_authorized"),
        Index("ux_user_location_preference_place", "user_id", "country_code",
              text("lower(coalesce(city, ''))"), unique=True),
        Index("ix_user_location_preference_country", "country_code",
              postgresql_where=text("enabled")),
    )  # fmt: skip


class UserSearchPreference(Base):
    """How the user searches: remote mode, salary floor, job types (PRD-PREF-002..004)."""

    __tablename__ = "user_search_preference"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    remote_mode: Mapped[str] = mapped_column(Text, server_default="any")
    excluded_locations: Mapped[list[str]] = mapped_column(server_default=text("'{}'::text[]"))
    timezone_window: Mapped[dict[str, Any] | None] = mapped_column(nullable=True)
    salary_floor_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    salary_floor_currency: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    salary_floor_period: Mapped[str | None] = mapped_column(Text, nullable=True)
    salary_floor_component: Mapped[str] = mapped_column(Text, server_default="base")
    include_undisclosed_salary: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    employment_types: Mapped[list[str]] = mapped_column(
        server_default=text("'{full_time}'::text[]")
    )
    min_relevance: Mapped[int] = mapped_column(SmallInteger, server_default="50")
    freshness_max_days: Mapped[int] = mapped_column(SmallInteger, server_default="30")
    # Expected salary (0027, JR-P1-06): a preferred amount in the floor's currency and
    # period, and how far below the floor a job may sit before it counts as "below".
    salary_target_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    salary_flex_pct: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    salary_negotiable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # "Worth a look" (0031, JR-P2-03): how far below the minimum (0: off), and from which score
    worth_look_pct: Mapped[int] = mapped_column(SmallInteger, server_default=text("30"))
    worth_look_min_score: Mapped[int] = mapped_column(SmallInteger, server_default=text("80"))
    updated_at: Mapped[datetime] = _ts(server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        CheckConstraint(
            "salary_flex_pct IS NULL OR salary_flex_pct BETWEEN 0 AND 50", name="salary_flex_pct"
        ),
        CheckConstraint(
            "worth_look_pct BETWEEN 0 AND 50 AND worth_look_min_score BETWEEN 0 AND 100",
            name="worth_look",
        ),
    )


class UserEmployerPreference(Base):
    """Follow or exclude an employer (PRD-PREF-005)."""

    __tablename__ = "user_employer_preference"
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_user.id", ondelete="CASCADE"), primary_key=True
    )
    employer_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employer.id", ondelete="CASCADE"), primary_key=True
    )
    preference: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (CheckConstraint("preference IN ('follow','exclude')", name="preference"),)


class JobMatchScore(Base):
    """One user's match of one job under a set of versions (M3.4b, 0018d; PRD-MATCH-005)."""

    __tablename__ = "job_match_score"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    scoring_version: Mapped[str] = mapped_column(String(20))
    profile_version: Mapped[int] = mapped_column(Integer)
    prefs_revision: Mapped[int] = mapped_column(Integer)
    eligibility: Mapped[str] = mapped_column(String(20))
    rules: Mapped[dict[str, Any]] = mapped_column(default=dict, server_default=text("'{}'::jsonb"))
    relevance: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    coverage: Mapped[Decimal] = mapped_column(Numeric(4, 3))
    components: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    preference_fit: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    rank_score: Mapped[Decimal] = mapped_column(Numeric(5, 1))
    band: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[str] = mapped_column(String(10))
    low_evidence: Mapped[bool] = mapped_column(Boolean)
    salary_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    role_families: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'::text[]")
    )
    explanation: Mapped[list[Any]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    gaps: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'::text[]")
    )
    computed_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        UniqueConstraint(
            "user_id", "job_id", "scoring_version", "profile_version", "prefs_revision",
            name="uq_job_match_score_versions",
        ),
        CheckConstraint(
            "eligibility IN ('eligible','likely_eligible','unknown','ineligible')",
            name="eligibility",
        ),
        CheckConstraint("band IN ('strong','good','partial','weak')", name="band"),
        CheckConstraint("confidence IN ('high','medium','low')", name="confidence"),
        Index("ix_job_match_score_user_job", "user_id", "job_id", text("computed_at DESC")),
    )  # fmt: skip


class ScoringConfig(Base):
    """Weights and thresholds of a scoring version; exactly one active (PRD-MATCH-010)."""

    __tablename__ = "scoring_config"
    version: Mapped[str] = mapped_column(String(20), primary_key=True)
    weights: Mapped[dict[str, Any]] = mapped_column()
    thresholds: Mapped[dict[str, Any]] = mapped_column()
    status: Mapped[str] = mapped_column(Text, server_default="draft")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("status IN ('draft','active','retired')", name="status"),
        Index("ux_scoring_config_active", "status", unique=True,
              postgresql_where=text("status = 'active'")),
    )  # fmt: skip


class SavedSearch(Base):
    """A named JobFilterV1 with grouping and alert settings (DATA_MODEL; 0019)."""

    __tablename__ = "saved_search"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    filters: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    grouping: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    alert_mode: Mapped[str] = mapped_column(Text, default="none", server_default="none")
    min_band: Mapped[str | None] = mapped_column(Text, nullable=True)
    channels: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'::text[]")
    )
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    updated_at: Mapped[datetime] = _ts(server_default=func.now())
    last_alert_at: Mapped[datetime | None] = _ts(nullable=True)  # 0022
    # Search profiles (0031, JR-P2-01; domain/search_lens.py)
    paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))
    role_focus: Mapped[list[str]] = mapped_column(
        ARRAY(Text), default=list, server_default=text("'{}'::text[]")
    )
    weights: Mapped[dict[str, Any]] = mapped_column(
        default=dict, server_default=text("'{}'::jsonb")
    )
    min_score: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    last_run_at: Mapped[datetime | None] = _ts(nullable=True)
    __table_args__ = (
        CheckConstraint("alert_mode IN ('none','instant','daily','weekly')", name="alert_mode"),
        CheckConstraint(
            "min_band IS NULL OR min_band IN ('strong','good','partial','weak')", name="min_band"
        ),
        CheckConstraint("channels <@ ARRAY['web','telegram','email']::text[]", name="channels"),
        CheckConstraint("min_score IS NULL OR min_score BETWEEN 0 AND 100", name="min_score"),
        UniqueConstraint("user_id", "name"),
        Index(
            "ux_saved_search_default", "user_id", unique=True, postgresql_where=text("is_default")
        ),
    )


class DataExport(Base):
    """A personal data export (API-AUTH-17..19; 0020): built on request, downloaded
    once within 7 days, then its file is removed."""

    __tablename__ = "data_export"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(12), default="ready", server_default="ready")
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    expires_at: Mapped[datetime] = _ts()
    downloaded_at: Mapped[datetime | None] = _ts(nullable=True)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    tables: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    __table_args__ = (
        CheckConstraint("status IN ('ready','downloaded','expired','failed')", name="status"),
        Index("ix_data_export_user_id_created_at", "user_id", "created_at"),
    )


class EmployerSuggestion(Base):
    """An employer or careers URL a person asks to add (API-EMP-05/06, API-ADM-01/02; 0023).
    User-contributed global: scoped in code, not by row-level security."""

    __tablename__ = "employer_suggestion"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    employer_name: Mapped[str] = mapped_column(String(200))
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    employer_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("employer.id", ondelete="SET NULL"), nullable=True
    )
    review_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint("status IN ('pending','accepted','duplicate','rejected')", name="status"),
        Index("ix_employer_suggestion_status_created_at", "status", "created_at"),
        Index("ix_employer_suggestion_user_id_created_at", "user_id", "created_at"),
    )


class JobReport(Base):
    """A person's report of wrong or outdated job information (API-JOB-12,
    API-OPS-11/12; 0023). User-contributed global, like ``employer_suggestion``."""

    __tablename__ = "job_report"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open", server_default="open")
    resolution_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_user.id", ondelete="SET NULL"), nullable=True
    )
    resolved_at: Mapped[datetime | None] = _ts(nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "kind IN ('closed','wrong_location','wrong_salary','wrong_employer','duplicate',"
            "'spam','other')",
            name="kind",
        ),
        CheckConstraint("status IN ('open','confirmed','rejected')", name="status"),
        Index("ix_job_report_status_created_at", "status", "created_at"),
        Index("ix_job_report_user_id_created_at", "user_id", "created_at"),
        Index(
            "ux_job_report_open",
            "user_id",
            "job_id",
            "kind",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
    )
