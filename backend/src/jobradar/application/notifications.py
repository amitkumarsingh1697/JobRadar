"""Outbox of messages for the owner (TELEGRAM_INTERFACE.md §2 rows 1.4, 5.1-5.4).

Producers (the worker after a run, background generation) add rows; only the Telegram
bot loop reads and sends them. ``dedupe_key`` is unique per user, so the same alert is
never queued twice, and a restart delivers what is still pending exactly once.

M5.2: every message also appears in the in-app inbox (API-NOTIF-01..02). Delivery
settings per channel and kind (API-PREF-04..05) decide whether Telegram sends it now,
after quiet hours, or not at all (``suppressed``: turned off or over the daily cap).
With no settings saved, everything is sent at once, as before.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.exports import ExportFilters, ExportService
from jobradar.application.preferences import PreferenceService
from jobradar.application.runs import RunService
from jobradar.infrastructure.db.models import (
    AppUser,
    Company,
    EmailMessage,
    Job,
    Notification,
    NotificationItem,
    NotificationPreference,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

MAX_ATTEMPTS = 3
EMAIL_LABELS = {
    "application_received": "Application received",
    "rejection": "Rejection",
    "assessment": "Assessment",
    "interview": "Interview",
    "offer": "Offer",
    "info_request": "Request for details",
    "position_closed": "Position closed",
    "recruiter": "Recruiter message",
}
EXPIRE_AFTER = timedelta(hours=24)
CHANNELS = ("telegram",)  # email waits for an approved provider (EB-045); web is the inbox
KINDS = ("instant_alert", "daily_digest", "weekly_digest", "application_reminder",
         "source_issue", "account")  # fmt: skip
KIND_LABELS = {
    "instant_alert": "New matching jobs",
    "daily_digest": "Daily digest",
    "weekly_digest": "Weekly digest",
    "application_reminder": "Application updates",
    "source_issue": "Search runs and source problems",
    "account": "Account and connection notices",
}
INBOX_LIMIT = 100


def category(kind: str, key: str) -> str:
    """The settings kind a queued message belongs to."""
    if kind == "job_alert" or key.startswith(("digest:instant:", "roundup:")):
        return "instant_alert"
    if key.startswith("digest:daily:"):
        return "daily_digest"
    if key.startswith("digest:weekly:"):
        return "weekly_digest"
    if key.startswith(("email:", "reminder:")):
        return "application_reminder"
    if key.startswith("run:"):
        return "source_issue"
    return "account"


def _category_clause(cat: str) -> ColumnElement[bool]:
    key = Notification.dedupe_key
    other = ~key.like("email:%") & ~key.like("reminder:%") & ~key.like("run:%")
    other &= ~key.like("digest:%") & ~key.like("roundup:%") & (Notification.kind != "job_alert")
    return {
        "instant_alert": (Notification.kind == "job_alert")
        | key.like("digest:instant:%")
        | key.like("roundup:%"),
        "daily_digest": key.like("digest:daily:%"),
        "weekly_digest": key.like("digest:weekly:%"),
        "application_reminder": key.like("email:%") | key.like("reminder:%"),
        "source_issue": key.like("run:%"),
    }.get(cat, other)


def in_quiet_hours(local: time, start: time, end: time) -> bool:
    """[start, end) in local time; a window may cross midnight (22:00-07:00)."""
    if start == end:
        return False
    if start < end:
        return start <= local < end
    return local >= start or local < end


def quiet_until(now: datetime, tz: str, start: time, end: time) -> datetime | None:
    """When the quiet window ends (UTC), or None when ``now`` is outside it."""
    try:
        zone = ZoneInfo(tz)
    except (ZoneInfoNotFoundError, ValueError):
        zone = ZoneInfo("UTC")
    local = now.astimezone(zone)
    if not in_quiet_hours(local.time(), start, end):
        return None
    end_at = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if end_at <= local:
        end_at += timedelta(days=1)
    return end_at.astimezone(UTC)


@dataclass(frozen=True, slots=True)
class InboxItem:
    id: str
    category: str
    title: str
    body: str | None
    job_id: str | None
    created_at: datetime
    read_at: datetime | None
    channel: str
    delivery: str  # pending, sent, failed, expired, suppressed


@dataclass(frozen=True, slots=True)
class DeliverySetting:
    channel: str
    kind: str
    label: str
    enabled: bool
    max_per_day: int | None
    quiet_start: time | None
    quiet_end: time | None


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
        caps: Mapping[str, int] | None = None,
    ) -> None:
        """``caps``: plan limits per settings kind and day (the beta plan's fair use)."""
        self._sessions = sessions
        self._caps = dict(caps or {})
        self._runs = runs
        self._exports = exports
        self._preferences = preferences
        self._now = clock
        self._round_up: Callable[[], bool] = lambda: False

    def use_round_up(self, active: Callable[[], bool]) -> None:
        """While the round-up is on, new matches wait for it instead of one message each."""
        self._round_up = active

    # --------------------------------------------------------------- producers

    def enqueue(
        self,
        kind: str,
        key: str,
        payload: dict[str, Any],
        *,
        channel: str = "telegram",
        job_ids: Sequence[uuid.UUID] = (),
        reminded_ids: Sequence[uuid.UUID] = (),
    ) -> bool:
        """Queue one message. Returns False when this key was queued before.

        ``channel="web"`` puts it in the in-app inbox only. ``job_ids`` records which jobs
        it carried (``notification_item``), so they are not announced again;
        ``reminded_ids`` are jobs announced before that it reminded of.
        """
        now = self._now()
        with transaction(self._sessions) as session:
            uid = scoped_user_id(session)
            if channel == "web":
                status, not_before = "sent", None
            else:
                status, not_before = self._delivery(session, uid, category(kind, key), now)
            created = session.scalar(
                pg_insert(Notification)
                .values(
                    id=uuid.uuid4(),
                    user_id=uid,
                    kind=kind[:30],
                    dedupe_key=key[:200],
                    payload=payload,
                    status=status,
                    attempts=0,
                    not_before=not_before,
                    channel=channel,
                    created_at=now,
                    sent_at=now if channel == "web" else None,
                )
                .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
                .returning(Notification.id)
            )
            carried = [*((j, "new") for j in job_ids), *((j, "reminder") for j in reminded_ids)]
            if created is not None and carried and uid is not None:
                ids = [j for j, _ in carried]
                known = set(session.scalars(select(Job.id).where(Job.id.in_(ids))))
                rows = [
                    {"notification_id": created, "job_id": j, "user_id": uid, "position": i,
                     "reason": reason}
                    for i, (j, reason) in enumerate(carried)
                    if j in known
                ]  # fmt: skip
                if rows:
                    session.execute(
                        pg_insert(NotificationItem).values(rows).on_conflict_do_nothing()
                    )
            return created is not None

    def announced(self, job_ids: Sequence[uuid.UUID]) -> set[uuid.UUID]:
        """Which of ``job_ids`` an earlier message already carried to this user."""
        if not job_ids:
            return set()
        with self._sessions() as session:
            return set(
                session.scalars(
                    select(NotificationItem.job_id).where(
                        mine(session, NotificationItem.user_id),
                        NotificationItem.job_id.in_(list(job_ids)),
                    )
                )
            )

    def text(self, key: str, text: str, buttons: list[list[dict[str, str]]] | None = None) -> bool:
        return self.enqueue("text", key, {"text": text, "buttons": buttons})

    def ask_submitted(self, view: Any) -> bool:
        """After a form window closed: did you send it? Only a yes marks it as applied."""
        ref = uuid.UUID(view.job_id).hex
        return self.text(
            f"apply_assist:{view.id}:asked",
            f"Did you submit the application for {view.job_title} at {view.company}?",
            [[{"text": "Yes, I submitted it", "callback_data": f"sb:{ref}:y"},
              {"text": "Not yet", "callback_data": f"sb:{ref}:n"}]],
        )  # fmt: skip

    def document(self, key: str, rel_path: str, filename: str, mime: str, caption: str) -> bool:
        return self.enqueue(
            "document",
            key,
            {"path": rel_path, "filename": filename, "mime": mime, "caption": caption},
        )

    def run_finished(self, run_id: str) -> int:
        """A run summary plus alerts for new, well-matching jobs. Returns messages queued."""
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
                    f"New matches scoring {alerts.min_priority:g} or more: {len(fresh)}",
                ]
            if failed:
                lines.append("Sources with errors: " + ", ".join(failed[:8]))
            queued += self.text(f"run:{run_id}:summary", "\n".join(lines))
        for r in () if self._round_up() else fresh:
            queued += self.enqueue("job_alert", f"alert:{r['job_id']}", {"job_id": r["job_id"]},
                                   job_ids=[uuid.UUID(str(r["job_id"]))])  # fmt: skip
        return queued

    def mail_synced(self, _result: object = None, limit: int = 10) -> int:
        """Ask the owner about each new email that suggests a tracker change (once each)."""
        if not self._preferences.current().prefs.alerts.enabled:
            return 0
        with self._sessions() as session:
            rows = session.scalars(
                select(EmailMessage)
                .where(EmailMessage.review_state == "pending")
                .order_by(EmailMessage.received_at.desc())
                .limit(limit)
            ).all()
            items = []
            for row in rows:
                company = session.get(Company, row.company_id) if row.company_id else None
                job = session.get(Job, row.job_id) if row.job_id else None
                items.append((row, company.name if company else None, job.title if job else None))
        queued = 0
        for row, company_name, title in items:
            ref = row.id.hex
            who = company_name or row.company_hint or row.sender_domain or "unknown sender"
            label = EMAIL_LABELS.get(row.kind, row.kind)
            lines = [f"{label} from {who}", f'"{row.subject[:200]}"']
            if title:
                lines.append(f"Job: {title}")
            lines.append(f"Mark it as {row.suggested_status}?")
            buttons: list[list[dict[str, str]]] = [[
                {"text": f"Yes, {row.suggested_status}", "callback_data": f"em:{ref}:a"},
                {"text": "No", "callback_data": f"em:{ref}:d"},
            ]] if title else [[{"text": "Dismiss", "callback_data": f"em:{ref}:d"}]]  # fmt: skip
            if not title:
                lines[-1] = "No tracked job matched. Use /email to choose one."
            queued += self.text(f"email:{row.id}", "\n".join(lines), buttons)
        return queued + self._auto_applied(limit)

    def _auto_applied(self, limit: int) -> int:
        """Tell the owner about each automatic tracker update, with an Undo (JR-P1-02)."""
        with self._sessions() as session:
            rows = session.execute(
                select(EmailMessage.id, EmailMessage.auto_status, EmailMessage.previous_status,
                       Job.title, EmailMessage.subject)
                .join(Job, Job.id == EmailMessage.job_id)
                .where(EmailMessage.review_state == "auto")
                .order_by(EmailMessage.received_at.desc())
                .limit(limit)
            ).all()  # fmt: skip
        queued = 0
        for email_id, status, previous, title, subject in rows:
            was = f" (was {previous})" if previous else ""
            text = f'{title}: now {status}{was}, from the email "{subject[:150]}".'
            buttons = [[{"text": "Undo", "callback_data": f"em:{email_id.hex}:u"}]]
            queued += self.text(f"email:{email_id}:auto", text, buttons)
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
                    mine(session, Notification.user_id),
                    Notification.status == "pending",
                    Notification.channel == "telegram",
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

    # ------------------------------------------------------- delivery settings

    def _delivery(
        self, session: Session, uid: uuid.UUID | None, cat: str, now: datetime
    ) -> tuple[str, datetime | None]:
        """("pending", None) unless a saved setting holds or suppresses Telegram delivery."""
        if uid is None:
            return "pending", None
        pref = session.get(NotificationPreference, (uid, "telegram", cat))
        if pref is not None and not pref.enabled:
            return "suppressed", None
        caps = [c for c in (pref.max_per_day if pref else None, self._caps.get(cat)) if c]
        if caps:
            sent = session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.user_id == uid,
                    Notification.channel == "telegram",
                    Notification.status.in_(("pending", "sent")),
                    Notification.created_at > now - timedelta(days=1),
                    _category_clause(cat),
                )
            )
            if (sent or 0) >= min(caps):
                return "suppressed", None
        if pref is not None and pref.quiet_start is not None and pref.quiet_end is not None:
            tz = session.scalar(select(AppUser.timezone).where(AppUser.id == uid)) or "UTC"
            return "pending", quiet_until(now, tz, pref.quiet_start, pref.quiet_end)
        return "pending", None

    def settings(self) -> list[DeliverySetting]:
        """Every channel and kind, with defaults where nothing is saved (API-PREF-04)."""
        with self._sessions() as session:
            saved = {
                (p.channel, p.kind): p
                for p in session.scalars(
                    select(NotificationPreference).where(
                        mine(session, NotificationPreference.user_id)
                    )
                )
            }
        out: list[DeliverySetting] = []
        for ch in CHANNELS:
            for k in KINDS:
                p = saved.get((ch, k))
                out.append(DeliverySetting(
                    ch, k, KIND_LABELS[k], p.enabled if p else True,
                    p.max_per_day if p else None, p.quiet_start if p else None,
                    p.quiet_end if p else None,
                ))  # fmt: skip
        return out

    def update_settings(self, items: Sequence[dict[str, Any]]) -> list[DeliverySetting]:
        """Save some settings (API-PREF-05). Quiet hours are one window per channel."""
        problems: list[dict[str, str]] = []
        for i, item in enumerate(items):
            if item.get("channel") not in CHANNELS:
                problems.append({"field": f"items.{i}.channel", "message": "Unknown channel."})
            if item.get("kind") not in KINDS:
                problems.append({"field": f"items.{i}.kind", "message": "Unknown kind."})
            cap = item.get("max_per_day")
            if cap is not None and not 1 <= int(cap) <= 200:
                problems.append({"field": f"items.{i}.max_per_day", "message": "Use 1 to 200."})
            if (item.get("quiet_start") is None) != (item.get("quiet_end") is None):
                problems.append({"field": f"items.{i}.quiet_start", "message": "Give both ends."})
        if problems:
            raise ValidationFailedError(" ".join(f"{p['field']}: {p['message']}" for p in problems))
        now = self._now()
        with transaction(self._sessions) as session:
            uid = scoped_user_id(session)
            if uid is None:
                raise NotFoundError("Sign in first.")
            for item in items:
                values = {
                    "enabled": bool(item.get("enabled", True)),
                    "max_per_day": item.get("max_per_day"),
                    "quiet_start": item.get("quiet_start"),
                    "quiet_end": item.get("quiet_end"),
                    "updated_at": now,
                }
                session.execute(
                    pg_insert(NotificationPreference)
                    .values(user_id=uid, channel=item["channel"], kind=item["kind"], **values)
                    .on_conflict_do_update(
                        index_elements=["user_id", "channel", "kind"], set_=values
                    )
                )
        return self.settings()

    # ------------------------------------------------------------------- inbox

    def inbox(self, *, unread_only: bool = False, limit: int = 50) -> tuple[list[InboxItem], int]:
        """Newest first, with the number still unread (API-NOTIF-01)."""
        limit = max(1, min(limit, INBOX_LIMIT))
        with self._sessions() as session:
            own = mine(session, Notification.user_id)
            unread = session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(own, Notification.read_at.is_(None))
            )
            q = select(Notification).where(own)
            if unread_only:
                q = q.where(Notification.read_at.is_(None))
            rows = session.scalars(q.order_by(Notification.created_at.desc()).limit(limit)).all()
            job_ids = {
                uuid.UUID(str(r.payload["job_id"]))
                for r in rows
                if r.kind == "job_alert" and _is_uuid(r.payload.get("job_id"))
            }
            jobs = {
                j.id: (j.title, name)
                for j, name in session.execute(
                    select(Job, Company.name)
                    .outerjoin(Company, Company.id == Job.company_id)
                    .where(Job.id.in_(job_ids))
                )
            } if job_ids else {}  # fmt: skip
            items = [_inbox_item(r, jobs) for r in rows]
        return items, int(unread or 0)

    def mark_read(self, notification_id: str) -> None:
        if not _is_uuid(notification_id):
            raise NotFoundError("No such notification.")
        with transaction(self._sessions) as session:
            row = session.scalar(
                select(Notification).where(
                    Notification.id == uuid.UUID(notification_id),
                    mine(session, Notification.user_id),
                )
            )
            if row is None:
                raise NotFoundError("No such notification.")
            if row.read_at is None:
                row.read_at = self._now()

    def mark_all_read(self) -> int:
        with transaction(self._sessions) as session:
            res = session.execute(
                update(Notification)
                .where(mine(session, Notification.user_id), Notification.read_at.is_(None))
                .values(read_at=self._now())
            )
            return int(res.rowcount or 0)  # type: ignore[attr-defined]


def _is_uuid(value: object) -> bool:
    try:
        uuid.UUID(str(value))
    except ValueError:
        return False
    return True


def _inbox_item(r: Notification, jobs: Mapping[uuid.UUID, tuple[str, str | None]]) -> InboxItem:
    p = r.payload or {}
    job_id: str | None = None
    if r.kind == "job_alert" and _is_uuid(p.get("job_id")):
        job_id = str(p["job_id"])
        title, company = jobs.get(uuid.UUID(job_id), ("A job that is no longer listed", None))
        head, body = f"New match: {title}", company
    elif r.kind == "document":
        head, body = str(p.get("caption") or p.get("filename") or "A document"), None
    else:
        text = str(p.get("text") or "").strip()
        head, _, rest = text.partition("\n")
        body = rest.strip() or None
        head = head or "Notice"
    return InboxItem(
        str(r.id), category(r.kind, r.dedupe_key), head[:200], body[:1000] if body else None,
        job_id, r.created_at, r.read_at, r.channel, r.status,
    )  # fmt: skip
