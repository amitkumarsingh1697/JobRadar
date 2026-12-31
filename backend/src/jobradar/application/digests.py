"""Alerts and digests from saved searches (M5.3; PRD-NOTIF, AT-21).

Once an hour the worker looks at every saved search with an alert mode. A search is due
when its period has passed since its last alert (instant: an hour; daily: a day; weekly:
seven days) and, for digests, it is past 08:00 in the person's time zone. Due searches
run with "first seen after the last alert", the band floor applied, and jobs already
announced to that person left out (``notification_item``). One message per search:
Telegram when the search lists it, otherwise the in-app inbox only. Email waits for an
approved provider (EB-045). The high-water mark moves on even when nothing was new.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.dto import JobView
from jobradar.application.notifications import NotificationService
from jobradar.application.search import SearchService, lens_of
from jobradar.domain import job_filter as jf
from jobradar.infrastructure.db.models import AppUser, SavedSearch
from jobradar.infrastructure.db.scope import mine, user_scope
from jobradar.infrastructure.db.session import transaction

PERIOD = {"instant": timedelta(hours=1), "daily": timedelta(days=1), "weekly": timedelta(days=7)}
SLACK = timedelta(minutes=30)  # the hourly tick drifts; don't skip a day for a few minutes
# Look back a little before the last alert, so a job still being written then is not
# missed; jobs already announced are left out anyway.
OVERLAP = timedelta(minutes=15)
DIGEST_HOUR = 8  # local time
MAX_JOBS = 10
BAND_ORDER = ("strong", "good", "partial", "weak")
ACTIVE = ("active", "pending_verification")


def bands_at_least(floor: str | None) -> tuple[str, ...]:
    if floor not in BAND_ORDER:
        return ()
    return BAND_ORDER[: BAND_ORDER.index(floor) + 1]


def is_due(mode: str, last: datetime | None, now: datetime, tz: str) -> bool:
    period = PERIOD.get(mode)
    if period is None:
        return False
    if mode != "instant":
        try:
            zone = ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            zone = ZoneInfo("UTC")
        if now.astimezone(zone).hour < DIGEST_HOUR:
            return False
    return last is None or now - last >= period - SLACK


@dataclass(frozen=True, slots=True)
class DigestResult:
    searches: int
    messages: int
    jobs: int


def _line(job: JobView) -> str:
    score = f" (match {round(job.priority)})" if job.priority is not None else ""
    return f"• {job.title} — {job.company}{score}"


class DigestService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        search: SearchService,
        notifications: NotificationService,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._search = search
        self._notes = notifications
        self._now = clock

    def run(self) -> DigestResult:
        """Every person's due saved searches (worker, hourly)."""
        now = self._now()
        with self._sessions() as session:
            users = list(session.execute(
                select(AppUser.id, AppUser.timezone).where(AppUser.status.in_(ACTIVE))
            ))  # fmt: skip
        searches = messages = jobs = 0
        for uid, tz in users:
            with user_scope(uid):
                for row in self._due(now, tz or "UTC"):
                    searches += 1
                    sent = self._deliver(row, now)
                    messages += 1 if sent else 0
                    jobs += sent
        return DigestResult(searches, messages, jobs)

    def _due(self, now: datetime, tz: str) -> list[SavedSearch]:
        with self._sessions() as session:
            rows = session.scalars(
                select(SavedSearch).where(
                    mine(session, SavedSearch.user_id),
                    SavedSearch.alert_mode != "none",
                    SavedSearch.paused.is_(False),
                )
            ).all()
            due = [r for r in rows if is_due(r.alert_mode, r.last_alert_at, now, tz)]
            for r in due:
                session.expunge(r)
            return list(due)

    def _deliver(self, row: SavedSearch, now: datetime) -> int:
        """Send one search's new jobs. Returns how many jobs the message carried."""
        since = (row.last_alert_at or row.created_at) - OVERLAP
        try:
            f = jf.parse(row.filters or {})
        except jf.FilterError:
            f = jf.parse({})
        f = dataclasses.replace(
            f,
            first_seen_after=since,
            band=f.band or bands_at_least(row.min_band),
            score_min=max(f.score_min or 0, row.min_score or 0) or None,
        )
        jobs = self._search.listing(f, limit=MAX_JOBS * 3, lens=lens_of(row)).items
        seen = self._notes.announced([uuid.UUID(j.id) for j in jobs])
        fresh = [j for j in jobs if uuid.UUID(j.id) not in seen][:MAX_JOBS]
        with transaction(self._sessions) as session:
            session.execute(
                update(SavedSearch).where(SavedSearch.id == row.id).values(last_alert_at=now)
            )
        if not fresh:
            return 0
        heading = {"instant": "New jobs", "daily": "Today's jobs", "weekly": "This week's jobs"}
        n = len(fresh)
        text = "\n".join([
            f"{heading[row.alert_mode]} for “{row.name}”: {n} new job{'s' if n != 1 else ''}",
            *(_line(j) for j in fresh),
        ])  # fmt: skip
        channel = "telegram" if "telegram" in (row.channels or []) else "web"
        self._notes.enqueue(
            "text",
            f"digest:{row.alert_mode}:{row.id}:{now:%Y%m%dT%H}",
            {"text": text, "search_id": str(row.id), "job_ids": [j.id for j in fresh]},
            channel=channel,
            job_ids=[uuid.UUID(j.id) for j in fresh],
        )
        return n
