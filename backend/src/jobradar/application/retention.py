"""Data retention: delete what JobRadar only needed for a while.

Runs before each nightly backup and on demand (`jobradar purge`). It only touches data
that is transient by design; the owner's own records (jobs, applications, materials,
profile, preferences, exports, the audit trail) are kept until the owner deletes them.

| Data                              | Kept for                        |
|-----------------------------------|---------------------------------|
| Raw source payloads               | 30 days (purged after each run) |
| Email excerpts                    | 30 days (then only metadata)    |
| Cached LLM answers                | until they expire (30 days)     |
| Sent / failed / expired Telegram  | 30 days                         |
| Telegram pairing codes            | 7 days                          |
| Schedule events                   | 90 days                         |
| Expired web sessions              | removed once expired            |
| Finished background tasks         | 7 days; failed ones 30 days     |
| Encrypted backups                 | 7 daily, 4 weekly, 6 monthly    |
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import Executable, and_, delete, or_, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.infrastructure.db.models import (
    EmailMessage,
    LlmCache,
    Notification,
    RawPayloadRow,
    ScheduleEvent,
    Task,
    TelegramPairing,
    WebSession,
)
from jobradar.infrastructure.db.session import transaction

NOTIFICATIONS = timedelta(days=30)
PAIRINGS = timedelta(days=7)
SCHEDULE_EVENTS = timedelta(days=90)
EXCERPTS = timedelta(days=30)
DONE = ("sent", "failed", "expired")
TASKS_DONE = timedelta(days=7)
TASKS_FAILED = timedelta(days=30)


class RetentionService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._now = clock

    def purge(self) -> dict[str, int]:
        """Delete expired transient data. Returns rows removed (or emptied) per kind."""
        now = self._now()
        steps: list[tuple[str, Executable]] = [
            ("raw payloads", delete(RawPayloadRow).where(RawPayloadRow.expires_at < now)),
            (
                "email excerpts",
                update(EmailMessage)
                .where(EmailMessage.received_at < now - EXCERPTS, EmailMessage.excerpt.is_not(None))
                .values(excerpt=None, excerpt_purged_at=now),
            ),
            ("LLM cache", delete(LlmCache).where(LlmCache.expires_at < now)),
            (
                "notifications",
                delete(Notification).where(
                    Notification.status.in_(DONE), Notification.created_at < now - NOTIFICATIONS
                ),
            ),
            (
                "pairing codes",
                delete(TelegramPairing).where(TelegramPairing.created_at < now - PAIRINGS),
            ),
            (
                "schedule events",
                delete(ScheduleEvent).where(ScheduleEvent.at < now - SCHEDULE_EVENTS),
            ),
            ("web sessions", delete(WebSession).where(WebSession.expires_at < now)),
            (
                "background tasks",
                delete(Task).where(
                    or_(
                        and_(Task.status == "succeeded", Task.finished_at < now - TASKS_DONE),
                        and_(
                            Task.status.in_(("failed", "dead", "cancelled")),
                            Task.finished_at < now - TASKS_FAILED,
                        ),
                    )
                ),
            ),
        ]
        out: dict[str, int] = {}
        with transaction(self._sessions) as session:
            for name, statement in steps:
                out[name] = _count(session.execute(statement))
        return out


def _count(result: object) -> int:
    return int(getattr(result, "rowcount", 0) or 0)
