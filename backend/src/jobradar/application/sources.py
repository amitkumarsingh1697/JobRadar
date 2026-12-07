"""Source configuration and health (spec §4 'Source status reporting')."""

from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.dto import PermissionReviewView, SourceView
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.domain.source_policy import provider_verdict
from jobradar.infrastructure.db.models import PERMISSIONS, PermissionReview, Source
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.sources.base import Feasibility, SourceAdapter


class SourceService:
    def __init__(self, sessions: sessionmaker[Session], adapters: dict[str, SourceAdapter]) -> None:
        self._sessions = sessions
        self._adapters = adapters

    def sync_registry(self) -> None:
        """Make the source table match the code. New GO sources start enabled;
        GO-VERIFY sources start disabled until a live probe passes."""
        with transaction(self._sessions) as session:
            new: list[SourceAdapter] = []
            for adapter in self._adapters.values():
                row = session.get(Source, adapter.key)
                if row is None:
                    row = Source(
                        key=adapter.key,
                        enabled=adapter.feasibility == Feasibility.GO,
                        health="unknown",
                    )
                    session.add(row)
                    new.append(adapter)
                row.display_name = adapter.display_name
                row.feasibility = adapter.feasibility.value
                row.adapter_version = adapter.version
                row.capability = asdict(adapter.capability)
                row.rate_policy = asdict(adapter.rate_policy)
                row.attribution_text = adapter.attribution
                if adapter.feasibility == Feasibility.GO_VERIFY and not _probe_ok(row):
                    row.enabled = False
            session.flush()
            for adapter in new:  # a new provider starts flagged for review, with a record
                _review(
                    session,
                    adapter.key,
                    "needs_legal_review",
                    f"New provider (v1 feasibility {adapter.feasibility.value}, personal use). "
                    "SaaS use needs counsel (DEC-11.3).",
                )

    def list_sources(self) -> list[SourceView]:
        with self._sessions() as session:
            rows = session.scalars(select(Source).order_by(Source.key))
            return [_view(r) for r in rows]

    def set_enabled(self, actor: Actor, key: str, enabled: bool) -> SourceView:
        with transaction(self._sessions) as session:
            row = session.get(Source, key)
            if row is None:
                raise NotFoundError(f"unknown source {key!r}")
            if enabled and row.feasibility == Feasibility.GO_VERIFY.value and not _probe_ok(row):
                raise ValidationFailedError(
                    f"{row.display_name} needs a passing live probe first: "
                    f"run `jobradar probe --source {key} --board {key}:<company>`"
                )
            row.enabled = enabled
            row.health = row.health if enabled else "disabled"
            audit.record(
                session, actor, "source.enabled" if enabled else "source.disabled", "source", key
            )
            return _view(row)

    def record_review(
        self,
        actor: Actor,
        key: str,
        decision: str,
        notes: str,
        evidence_urls: list[str] | None = None,
    ) -> SourceView:
        """Record a provider permission decision and apply it (SOURCE_GOVERNANCE §3)."""
        if decision not in PERMISSIONS:
            raise ValidationFailedError(f"decision must be one of: {', '.join(PERMISSIONS)}")
        notes = notes.strip()
        if not notes:
            raise ValidationFailedError("say why: the note is the compliance record")
        urls = [u.strip() for u in evidence_urls or [] if u.strip()]
        if any(not u.startswith("https://") for u in urls):
            raise ValidationFailedError("evidence links must be https:// URLs")
        with transaction(self._sessions) as session:
            row = session.get(Source, key)
            if row is None:
                raise NotFoundError(f"unknown source {key!r}")
            _review(session, key, decision, notes[:2000], urls[:10])
            row.permission_status = decision
            row.terms_reviewed_at = datetime.now(UTC)
            audit.record(
                session, actor, "source.permission_reviewed", "source", key, decision=decision
            )
            return _view(row)

    def reviews(self, key: str) -> list[PermissionReviewView]:
        with self._sessions() as session:
            rows = session.scalars(
                select(PermissionReview)
                .where(PermissionReview.provider_key == key)
                .order_by(PermissionReview.reviewed_at.desc())
            )
            return [
                PermissionReviewView(
                    r.provider_key,
                    r.decision,
                    r.notes,
                    list(r.evidence_urls),
                    r.reviewed_at,
                    r.expires_at,
                )
                for r in rows
            ]


def _review(
    session: Session, key: str, decision: str, notes: str, urls: list[str] | None = None
) -> None:
    now = datetime.now(UTC)
    session.add(
        PermissionReview(
            scope="provider",
            provider_key=key,
            decision=decision,
            notes=notes,
            evidence_urls=urls or [],
            reviewed_at=now,
            expires_at=now + timedelta(days=365),
        )
    )


def _probe_ok(row: Source) -> bool:
    return bool(row.last_probe_result and row.last_probe_result.get("ok"))


def _view(row: Source) -> SourceView:
    return SourceView(
        key=row.key,
        display_name=row.display_name,
        enabled=row.enabled,
        feasibility=row.feasibility,
        adapter_version=row.adapter_version,
        health=row.health,
        last_success_at=row.last_success_at,
        last_probe_at=row.last_probe_at,
        last_probe_ok=None if row.last_probe_result is None else _probe_ok(row),
        attribution=row.attribution_text,
        capability=dict(row.capability),
        permission_status=row.permission_status,
        saas_collectable=provider_verdict(row.permission_status, saas=True).allowed,
    )
