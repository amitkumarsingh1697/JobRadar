"""The regular round-up of matching jobs (JR-P2-06).

Every few hours (six unless changed), outside quiet hours, one message carries the best new
matches the person has not been told about, then up to three reminders of jobs announced at
least three days ago that are still open and untouched. Each job is announced once and
reminded of once. With nothing to say, nothing is sent. Listings of the same title at the
same company count as one job, and a new listing of a job already announced is not news.

While the round-up is on, a finished search no longer sends one message per job
(``NotificationService.run_finished``).
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, aliased, sessionmaker

from jobradar.application.dto import JobView
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.notifications import NotificationService, in_quiet_hours
from jobradar.application.search import SearchService
from jobradar.domain import job_filter as jf
from jobradar.domain import salary_display
from jobradar.infrastructure.db.models import (
    AppUser,
    Job,
    JobCompensation,
    Notification,
    NotificationItem,
    RoundUpSetting,
    TelegramLink,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id, user_scope
from jobradar.infrastructure.db.session import transaction

SLACK = timedelta(minutes=30)  # the hourly tick drifts
NEW_WINDOW = timedelta(days=3)  # older finds are browsing, not news
REMIND_AFTER = timedelta(days=3)
REMIND_UNTIL = timedelta(days=14)  # after two weeks of silence, leave it be
MAX_NEW = 5
MAX_REMINDERS = 3
MAX_TEXT = 4000  # Telegram takes 4096
ACTIVE = ("active", "pending_verification")
FIELDS = ("enabled", "every_hours", "min_score", "quiet_start", "quiet_end", "reminders")
PLACES = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}


@dataclass(frozen=True, slots=True)
class RoundUpSettings:
    enabled: bool = True
    every_hours: int = 6
    min_score: int = 70
    quiet_start: time | None = time(22)
    quiet_end: time | None = time(8)
    reminders: bool = True
    last_run_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class RoundUp:
    text: str
    entities: list[dict[str, Any]]
    buttons: list[list[dict[str, str]]]
    new: list[uuid.UUID]
    reminded: list[uuid.UUID]


@dataclass(frozen=True, slots=True)
class RoundUpResult:
    messages: int = 0
    jobs: int = 0
    reminders: int = 0


@dataclass(frozen=True, slots=True)
class _Pick:
    job: JobView
    listings: list[uuid.UUID]  # this job's own id first, then repeat listings


class RoundUpService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        search: SearchService,
        notifications: NotificationService,
        *,
        explain: Callable[[uuid.UUID], dict[str, Any] | None] = lambda _id: None,
        allowed: Callable[[], bool] = lambda: True,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._search = search
        self._notes = notifications
        self._explain = explain
        self._allowed = allowed  # the master switch for job alerts
        self._now = clock

    # ---------------------------------------------------------------- settings

    def settings(self) -> RoundUpSettings:
        with self._sessions() as session:
            uid = scoped_user_id(session)
            row = session.get(RoundUpSetting, uid) if uid else None
            if row is None:
                return RoundUpSettings()
            return RoundUpSettings(**{f: getattr(row, f) for f in (*FIELDS, "last_run_at")})

    def update(self, changes: dict[str, Any]) -> RoundUpSettings:
        if unknown := set(changes) - set(FIELDS):
            raise ValidationFailedError(f"unknown fields: {', '.join(sorted(unknown))}")
        after = dataclasses.replace(self.settings(), **changes)
        for name, low, high in (("every_hours", 1, 24), ("min_score", 0, 100)):
            value = getattr(after, name)
            if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                raise ValidationFailedError(f"{name} must be a whole number {low}–{high}.")
        for name in ("enabled", "reminders"):
            if not isinstance(getattr(after, name), bool):
                raise ValidationFailedError(f"{name} must be true or false.")
        if (after.quiet_start is None) != (after.quiet_end is None):
            raise ValidationFailedError("Give quiet hours both a start and an end, or neither.")
        values = {f: getattr(after, f) for f in FIELDS}
        self._store({**values, "updated_at": self._now()})
        return self.settings()

    def _store(self, values: dict[str, Any]) -> None:
        with transaction(self._sessions) as session:
            uid = scoped_user_id(session)
            if uid is None:
                raise NotFoundError("Sign in first.")
            session.execute(
                pg_insert(RoundUpSetting)
                .values(user_id=uid, **values)
                .on_conflict_do_update(index_elements=["user_id"], set_=values)
            )

    # ------------------------------------------------------------------ sending

    def run(self) -> RoundUpResult:
        """Every person's round-up that is due (worker, hourly)."""
        now = self._now()
        with self._sessions() as session:
            users = list(session.execute(
                select(AppUser.id, AppUser.timezone).where(AppUser.status.in_(ACTIVE))
            ))  # fmt: skip
        messages = jobs = reminders = 0
        for uid, tz in users:
            with user_scope(uid):
                if not self._allowed() or not is_due(self.settings(), now, tz or "UTC"):
                    continue
                sent = self.send()
                if sent is not None:
                    messages += 1
                    jobs += len(sent.new)
                    reminders += len(sent.reminded)
        return RoundUpResult(messages, jobs, reminders)

    def send(self) -> RoundUp | None:
        """Queue the scope's person's round-up now. None when there is nothing to say."""
        now = self._now()
        found = self.preview()
        self._store({"last_run_at": now})
        if found is None:
            return None
        self._notes.enqueue(
            "text",
            f"roundup:{now:%Y%m%dT%H%M}",
            {"text": found.text, "entities": found.entities, "buttons": found.buttons},
            channel="telegram" if self._linked() else "web",
            job_ids=found.new,
            reminded_ids=found.reminded,
        )
        return found

    def preview(self) -> RoundUp | None:
        s = self.settings()
        fresh, more = self._new_jobs(s)
        old = self._to_remind(s) if s.reminders else []
        if not fresh and not old:
            return None
        while True:
            found = self._compose(fresh, more, old)
            if len(found.text) <= MAX_TEXT or len(fresh) + len(old) <= 1:
                return found
            if old:  # too long for one message: the rest waits for the next round-up
                old = old[:-1]
            else:
                fresh, more = fresh[:-1], more + 1

    def _linked(self) -> bool:
        with self._sessions() as session:
            return bool(
                session.scalar(
                    select(
                        exists().where(
                            mine(session, TelegramLink.user_id), TelegramLink.unlinked_at.is_(None)
                        )
                    )
                )
            )

    # ------------------------------------------------------------------ choosing

    def _filter(self, s: RoundUpSettings, **more: Any) -> jf.JobFilter:
        return jf.JobFilter(
            eligibility=("eligible",),
            application_status=("untracked",),
            score_min=s.min_score,
            **more,
        )

    def _new_jobs(self, s: RoundUpSettings) -> tuple[list[_Pick], int]:
        told = aliased(Job)
        with self._sessions() as session:
            announced = exists().where(
                mine(session, NotificationItem.user_id),
                NotificationItem.job_id == told.id,
                told.company_id == Job.company_id,
                told.normalized_title == Job.normalized_title,
            )
        rows = self._search.listing(
            self._filter(s, first_seen_after=self._now() - NEW_WINDOW),
            limit=200,
            where=(~announced,),
        ).items
        picks = _merge(rows)
        return picks[:MAX_NEW], max(0, len(picks) - MAX_NEW)

    def _to_remind(self, s: RoundUpSettings) -> list[_Pick]:
        now = self._now()
        again = aliased(NotificationItem)
        with self._sessions() as session:
            due = (
                select(NotificationItem.job_id)
                .join(Notification, Notification.id == NotificationItem.notification_id)
                .where(
                    mine(session, NotificationItem.user_id),
                    Notification.created_at <= now - REMIND_AFTER,
                    Notification.created_at >= now - REMIND_UNTIL,
                )
            )
            reminded = exists().where(
                mine(session, again.user_id), again.job_id == Job.id, again.reason == "reminder"
            )
        rows = self._search.listing(
            self._filter(s), limit=20, where=(Job.id.in_(due), ~reminded)
        ).items
        return _merge(rows)[:MAX_REMINDERS]

    # ----------------------------------------------------------------- wording

    def _compose(self, fresh: list[_Pick], more: int, old: list[_Pick]) -> RoundUp:
        pay = self._pay([p.job for p in (*fresh, *old)])
        text = _Text()
        buttons: list[list[dict[str, str]]] = []
        if fresh:
            n = len(fresh) + more
            text.add(f"{n} new {'match' if n == 1 else 'matches'} for you\n")
        n = 0
        for group, heading in ((fresh, None), (old, "Still open and waiting for you")):
            if group and heading:
                text.add(f"{heading}\n")
            for pick in group:
                n += 1
                self._describe(text, n, pick, pay.get(uuid.UUID(pick.job.id)))
                buttons.append(_buttons(n, pick.job))
            if group is fresh and more:
                text.add(f"\nAnd {more} more in JobRadar. The next round-up brings the best.\n")
            if group:
                text.add("\n")
        return RoundUp(text.value.rstrip(), text.entities, buttons,
                       [i for p in fresh for i in p.listings],
                       [i for p in old for i in p.listings])  # fmt: skip

    def _describe(self, text: _Text, n: int, pick: _Pick, pay: str | None) -> None:
        j = pick.job
        text.add(f"\n{n}. ")
        text.link(j.title[:120], j.url)
        place = " / ".join(j.locations[:2]) or PLACES.get(j.remote_type, "Place not stated")
        if j.remote_type in PLACES and PLACES[j.remote_type].lower() not in place.lower():
            place += f" ({PLACES[j.remote_type].lower()})"
        text.add(f"\n{j.company[:80]} · {place[:100]}")
        score = "" if j.priority is None else f"Match {j.priority:.0f} · "
        text.add(f"\n{score}{pay or 'Pay not stated'} · {_age(j, self._now())}")
        if len(pick.listings) > 1:
            text.add(f" · {len(pick.listings)} listings")
        if why := self._why(j):
            text.add(f"\nWhy: {why}")
        text.add("\n")

    def _why(self, job: JobView) -> str | None:
        match = self._explain(uuid.UUID(job.id))
        good = [r["text"] for r in (match or {}).get("reasons", []) if r["tone"] == "good"]
        good.sort(key=lambda t: t.endswith("one of your locations"))  # the place is shown above
        return "; ".join(t[:120] for t in good[:2]) or None

    def _pay(self, jobs: Sequence[JobView]) -> dict[uuid.UUID, str]:
        with self._sessions() as session:
            rows = session.scalars(
                select(JobCompensation)
                .where(JobCompensation.job_id.in_([uuid.UUID(j.id) for j in jobs]))
                .order_by(JobCompensation.job_id, JobCompensation.component != "base")
            ).all()
            out: dict[uuid.UUID, str] = {}
            for c in rows:
                said = salary_display.describe(salary_display.pay_of(c))
                if said["status"] != "not_disclosed" and c.job_id not in out:
                    out[c.job_id] = str(said["text"])
            return out


class _Text:
    """Message text with links. Telegram counts link positions in UTF-16 units."""

    def __init__(self) -> None:
        self.value = ""
        self.entities: list[dict[str, Any]] = []

    def add(self, piece: str) -> None:
        self.value += piece

    def link(self, label: str, url: str | None) -> None:
        if url and url.startswith(("https://", "http://")):
            self.entities.append(
                {"type": "text_link", "offset": _utf16(self.value), "length": _utf16(label),
                 "url": url[:2000]}
            )  # fmt: skip
        self.value += label


def _utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _merge(rows: Sequence[JobView]) -> list[_Pick]:
    """One entry per title and company, best first."""
    out: dict[tuple[str, str], _Pick] = {}
    for j in rows:
        key = (j.company.casefold(), " ".join(j.title.casefold().split()))
        if key in out:
            out[key].listings.append(uuid.UUID(j.id))
        else:
            out[key] = _Pick(j, [uuid.UUID(j.id)])
    return list(out.values())


def _buttons(n: int, job: JobView) -> list[dict[str, str]]:
    ref = job.id.replace("-", "")
    row = [
        {"text": f"{n} Save", "callback_data": f"st:{ref}:shortlisted"},
        {"text": "Applied", "callback_data": f"st:{ref}:applied"},
        {"text": "Dismiss", "callback_data": f"st:{ref}:skipped"},
    ]
    link = job.apply_url or job.url
    if link and link.startswith(("https://", "http://")):
        row.insert(0, {"text": f"{n} Apply", "url": link})
        row[1]["text"] = "Save"
    return row


def _age(job: JobView, now: datetime) -> str:
    when, verb = (job.posted_at, "posted") if job.posted_at else (job.first_seen_at, "found")
    days = (now - when).days
    if days <= 0:
        return f"{verb} today"
    return f"{verb} yesterday" if days == 1 else f"{verb} {days} days ago"


def is_due(s: RoundUpSettings, now: datetime, tz: str) -> bool:
    if not s.enabled:
        return False
    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    local = now.astimezone(zone).time()
    if s.quiet_start and s.quiet_end and in_quiet_hours(local, s.quiet_start, s.quiet_end):
        return False
    return s.last_run_at is None or now - s.last_run_at >= timedelta(hours=s.every_hours) - SLACK
