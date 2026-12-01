"""Outbox of messages for the owner (TELEGRAM_INTERFACE.md §2 rows 1.4, 5.1-5.4).

Producers (the worker after a run, background generation) add rows; only the Telegram
bot loop reads and sends them. ``dedupe_key`` is unique, so the same alert is never
queued twice, and a restart delivers what is still pending exactly once.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.exports import ExportFilters, ExportService
from jobradar.application.preferences import PreferenceService
from jobradar.application.runs import RunService
from jobradar.infrastructure.db.models import Notification
from jobradar.infrastructure.db.session import transaction

MAX_ATTEMPTS = 3
EXPIRE_AFTER = timedelta(hours=24)


@dataclass(frozen=True, slots=True)
class NotificationView:
    id: str
    kind: str
    payload: dict[str, Any]
    attempts: int
    created_at: datetime


class NotificationService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        runs: RunService,
        exports: ExportService,
        preferences: PreferenceService,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._runs = runs
        self._exports = exports
        self._preferences = preferences
        self._now = clock

    # --------------------------------------------------------------- producers

    def enqueue(self, kind: str, key: str, payload: dict[str, Any]) -> bool:
        """Queue one message. Returns False when this key was queued before."""
        with transaction(self._sessions) as session:
            created = session.scalar(
                pg_insert(Notification)
                .values(
                    id=uuid.uuid4(),
                    kind=kind[:30],
                    dedupe_key=key[:200],
                    payload=payload,
                    status="pending",
                    attempts=0,
                    created_at=self._now(),
                )
                .on_conflict_do_nothing(index_elements=["dedupe_key"])
                .returning(Notification.id)
            )
            return created is not None

    def text(self, key: str, text: str, buttons: list[list[dict[str, str]]] | None = None) -> bool:
        return self.enqueue("text", key, {"text": text, "buttons": buttons})

    def document(self, key: str, rel_path: str, filename: str, mime: str, caption: str) -> bool:
        return self.enqueue(
            "document",
            key,
            {"path": rel_path, "filename": filename, "mime": mime, "caption": caption},
        )

    def run_finished(self, run_id: str) -> int:
        """A run summary plus alerts for new high-priority jobs. Returns messages queued."""
        alerts = self._preferences.current().prefs.alerts
        if not alerts.enabled:
            return 0
        view = self._runs.get_run(run_id)
        if view.is_fixture:
            return 0
        fresh: list[dict[str, Any]] = []
        if view.kind == "pipeline" and alerts.max_per_run > 0:
            rows = self._exports.rows(
                ExportFilters(
                    eligibility=("eligible",),
                    run_id=run_id,
                    min_priority=alerts.min_priority,
                    limit=200,
                )
            )
            fresh = [r for r in rows if r["status"] == "new"][: alerts.max_per_run]
        queued = 0
        if alerts.run_summaries:
            totals = view.totals or {}
            failed = [s.source_key for s in view.sources if s.status == "failed"]
            if view.kind == "company_discovery":
                lines = [f"Company discovery finished: {view.status}"]
            else:
                lines = [
                    f"Job search finished: {view.status}",
                    f"Jobs seen: {totals.get('normalized', 0)} · kept: {totals.get('retained', 0)}",
                    f"Matches at priority {alerts.min_priority:g}+: {len(fresh)}",
                ]
            if failed:
                lines.append("Sources with errors: " + ", ".join(failed[:8]))
            queued += self.text(f"run:{run_id}:summary", "\n".join(lines))
        for r in fresh:
            queued += self.enqueue("job_alert", f"alert:{r['job_id']}", {"job_id": r["job_id"]})
        return queued

    # ----------------------------------------------------------------- sender

    def pending(self, limit: int = 20) -> list[NotificationView]:
        now = self._now()
        with transaction(self._sessions) as session:
            session.execute(
                update(Notification)
                .where(
                    Notification.status == "pending", Notification.created_at < now - EXPIRE_AFTER
                )
                .values(status="expired")
            )
            rows = session.scalars(
                select(Notification)
                .where(
                    Notification.status == "pending",
                    (Notification.not_before.is_(None)) | (Notification.not_before <= now),
                )
                .order_by(Notification.created_at)
                .limit(limit)
            )
            return [
                NotificationView(str(r.id), r.kind, dict(r.payload), r.attempts, r.created_at)
                for r in rows
            ]

    def mark_sent(self, notification_id: str) -> None:
        with transaction(self._sessions) as session:
            session.execute(
                update(Notification)
                .where(Notification.id == uuid.UUID(notification_id))
                .values(status="sent", sent_at=self._now(), error=None)
            )

    def mark_failed(
        self, notification_id: str, error: str, retry_after_s: int = 30, *, final: bool = False
    ) -> None:
        with transaction(self._sessions) as session:
            row = session.get(Notification, uuid.UUID(notification_id), with_for_update=True)
            if row is None:
                return
            row.attempts += 1
            row.error = error[:300]
            if final or row.attempts >= MAX_ATTEMPTS:
                row.status = "failed"
            else:
                row.not_before = self._now() + timedelta(seconds=max(1, retry_after_s))

    def defer(self, notification_id: str, retry_after_s: int) -> None:
        """Telegram said 429: wait without counting an attempt."""
        with transaction(self._sessions) as session:
            session.execute(
                update(Notification)
                .where(Notification.id == uuid.UUID(notification_id))
                .values(not_before=self._now() + timedelta(seconds=max(1, retry_after_s)))
            )
