"""Plan and usage (M5.6; API-AUTH-22/23, API-OPS-10, PRD-BILL-002/006, SCR-23).

Usage is counted from the records themselves (resumes, saved searches, queued
Telegram alerts) rather than a separate meter, so it can't drift.
"Per day" means the last 24 hours. Over a limit, an action gets 429 ``quota_exceeded``
with the time the oldest counted use drops out.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import AppError, NotFoundError
from jobradar.application.notifications import _category_clause
from jobradar.domain.plans import Plan
from jobradar.infrastructure.db.models import (
    AppUser,
    Notification,
    Resume,
    SavedSearch,
)
from jobradar.infrastructure.db.scope import scoped_user_id, user_scope

DAY = timedelta(days=1)


class PlanLimitError(AppError):
    code = "quota_exceeded"


@dataclass(frozen=True, slots=True)
class UsageRow:
    metric: str
    label: str
    used: int
    limit: int | None
    period: str
    resets_at: datetime | None


@dataclass(frozen=True, slots=True)
class UsageView:
    plan: str
    plan_name: str
    items: list[UsageRow]
    included: list[str]


class PlanService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        plan: Plan,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._sessions = sessions
        self._plan = plan
        self._now = clock or (lambda: datetime.now(UTC))

    @property
    def plan(self) -> Plan:
        return self._plan

    def usage(self, user_id: str | None = None) -> UsageView:
        """API-AUTH-22 for the signed-in person; API-OPS-10 with ``user_id``."""
        if user_id is None:
            return self._usage(None)
        try:
            uid = uuid.UUID(str(user_id))
        except ValueError:
            raise NotFoundError("No such account.") from None
        with self._sessions() as session:
            if session.get(AppUser, uid) is None:
                raise NotFoundError("No such account.")
        with user_scope(uid):  # counts only; nothing else of the account is read
            return self._usage(uid)

    def check(self, metric: str) -> None:
        """Raise ``PlanLimitError`` when the signed-in person has used up ``metric``."""
        if self._plan.limit(metric) is None:
            return
        row = next(i for i in self._usage(None).items if i.metric == metric)
        if row.limit is not None and row.used >= row.limit:
            when = f" You can again after {row.resets_at:%H:%M} UTC." if row.resets_at else ""
            raise PlanLimitError(f"The free beta allows {row.limit} {row.label.lower()}"
                                 f"{' a day' if row.period == 'day' else ''}.{when}")  # fmt: skip

    def _usage(self, uid: uuid.UUID | None) -> UsageView:
        now = self._now()
        since = now - DAY
        with self._sessions() as session:
            me = uid or scoped_user_id(session)
            if me is None:
                raise NotFoundError("Sign in first.")
            counted: dict[str, tuple[int, datetime | None]] = {
                "resumes": (_count(session, Resume, Resume.user_id == me), None),
                "saved_searches": (_count(session, SavedSearch, SavedSearch.user_id == me), None),
                "instant_alerts": _window(
                    session,
                    Notification.created_at,
                    since,
                    [
                        Notification.user_id == me,
                        Notification.channel == "telegram",
                        Notification.status.in_(("pending", "sent")),
                        _category_clause("instant_alert"),
                    ],
                ),
            }
        items = []
        for lim in self._plan.limits:
            used, oldest = counted[lim.metric]
            resets = oldest + DAY if lim.period == "day" and oldest else None
            items.append(UsageRow(lim.metric, lim.label, used, lim.limit, lim.period, resets))
        return UsageView(self._plan.key, self._plan.name, items, list(self._plan.included))


def _count(session: Session, model: type, *where: object) -> int:
    return int(session.scalar(select(func.count()).select_from(model).where(*where)) or 0)  # type: ignore[arg-type]


def _window(
    session: Session, at: object, since: datetime, where: list[object]
) -> tuple[int, datetime | None]:
    n, oldest = session.execute(
        select(func.count(), func.min(at)).where(at > since, *where)  # type: ignore[operator,arg-type]
    ).one()
    return int(n or 0), oldest if isinstance(oldest, datetime) else None
