"""SQLAlchemy models for Phase 1 (DATA_MODEL.md). Later phases add tables by migration.

PostgreSQL is the single source of truth. All writes go through repositories/services.
Queries use bound parameters only (SQLAlchemy Core/ORM); no SQL is built from strings.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

ACTIVE_RUN_STATES = "('queued','running','cancelling')"


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {dict[str, Any]: JSONB, list[str]: ARRAY(Text)}  # noqa: RUF012


def _uuid() -> uuid.UUID:
    return uuid.uuid4()


def _ts(**kw: Any) -> Any:
    return mapped_column(DateTime(timezone=True), **kw)


class Source(Base):
    __tablename__ = "source"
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
    __table_args__ = (
        CheckConstraint(
            "health IN ('unknown','ok','degraded','failing','disabled')", name="health"
        ),
    )


class Company(Base):
    __tablename__ = "company"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    name: Mapped[str] = mapped_column(String(200))
    normalized_name: Mapped[str] = mapped_column(String(200), unique=True)
    domain: Mapped[str | None] = mapped_column(String(253), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="approved")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        CheckConstraint(
            "status IN ('approved','watch','blocked','priority','suggested')", name="status"
        ),
    )


class CompanyBoard(Base):
    __tablename__ = "company_board"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id", ondelete="CASCADE"))
    ats: Mapped[str] = mapped_column(String(40))
    board_token: Mapped[str] = mapped_column(String(200))
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")
    verified_at: Mapped[datetime | None] = _ts(nullable=True)
    last_job_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (
        UniqueConstraint("ats", "board_token"),
        CheckConstraint(
            "verification_status IN ('unverified','verified','failed','unsupported')",
            name="verification_status",
        ),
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
    source_key: Mapped[str] = mapped_column(ForeignKey("source.key"), primary_key=True)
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
    source_key: Mapped[str] = mapped_column(ForeignKey("source.key"))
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
    company_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("company.id"))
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
    __table_args__ = (
        CheckConstraint(
            "remote_type IN ('onsite','hybrid','remote','unknown')", name="remote_type"
        ),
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

    __tablename__ = "source_job_identity"
    source_key: Mapped[str] = mapped_column(ForeignKey("source.key"), primary_key=True)
    source_job_id: Mapped[str] = mapped_column(String(300), primary_key=True)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    first_seen_at: Mapped[datetime] = _ts(server_default=func.now())
    __table_args__ = (Index("ix_source_job_identity_job_id", "job_id"),)


class SourceObservation(Base):
    """One row per distinct version of a posting seen by a source (tracks changes)."""

    __tablename__ = "source_observation"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=_uuid)
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"))
    source_key: Mapped[str] = mapped_column(ForeignKey("source.key"))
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
        Index("ix_source_observation_job_id_observed_at", "job_id", "observed_at"),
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
    __table_args__ = (
        Index("ix_audit_event_at", "at"),
        Index("ix_audit_event_target", "target_type", "target_id"),
    )
