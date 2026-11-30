"""Source configuration and health (spec §4 'Source status reporting')."""

from __future__ import annotations

from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.dto import SourceView
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.infrastructure.db.models import Source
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
            for adapter in self._adapters.values():
                row = session.get(Source, adapter.key)
                if row is None:
                    row = Source(
                        key=adapter.key,
                        enabled=adapter.feasibility == Feasibility.GO,
                        health="unknown",
                    )
                    session.add(row)
                row.display_name = adapter.display_name
                row.feasibility = adapter.feasibility.value
                row.adapter_version = adapter.version
                row.capability = asdict(adapter.capability)
                row.rate_policy = asdict(adapter.rate_policy)
                row.attribution_text = adapter.attribution
                if adapter.feasibility == Feasibility.GO_VERIFY and not _probe_ok(row):
                    row.enabled = False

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
    )
