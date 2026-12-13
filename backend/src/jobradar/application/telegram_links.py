"""Linking Telegram chats to accounts through the official bot (SaaS; EB-050).

DEC-05.2: SaaS has one official bot, run by the operator; nobody creates a bot.
DEC-05.3: a signed-in user creates a short-lived, single-use token; the bot receives it as
``/start lnk_<token>`` (a ``t.me`` deep link) and asks that Telegram user to press
Confirm. The web session already proved who owns the account, so, unlike the personal
edition's pairing (ADR-008), no second confirmation in the web app is needed.

Rules (TELEGRAM_BOT_SPECIFICATION §2, AT-22/AT-23):

* only the token's SHA-256 is stored; a token lives 10 minutes, and a new one revokes
  the older unused ones;
* the same Telegram user who opened the link must press Confirm;
* an expired, unknown or used token gets a generic answer; a used one is audited
  (``telegram.link_reuse_attempt``); after 5 failures in an hour one Telegram user is
  refused for a while;
* a Telegram user is linked to at most one account; confirming on an account that was
  linked to another chat replaces that link and tells the old chat.

The webhook has no signed-in user, so :meth:`owner_of` asks the database function of
migration 0025 which account a token or Telegram user belongs to; everything after that
runs inside that account's scope, so row-level security still applies.
"""

from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.auth import FailureLimiter, RateLimitedError
from jobradar.application.errors import NotFoundError
from jobradar.application.notifications import NotificationService
from jobradar.infrastructure.db.models import (
    AppUser,
    TelegramLink,
    TelegramPairing,
    TelegramUpdate,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id, user_scope
from jobradar.infrastructure.db.session import transaction

LINK_TTL = timedelta(minutes=10)
LINK_PREFIX = "lnk_"
ISSUE_PER_HOUR = 5
LINK_RE = re.compile(r"^lnk_[A-Za-z0-9_-]{16,60}$")
UPDATES_KEPT = timedelta(days=7)

ClaimOutcome = Literal["confirm", "expired", "invalid", "linked_elsewhere", "already_linked"]
ConfirmOutcome = Literal["linked", "expired", "invalid", "linked_elsewhere"]


@dataclass(frozen=True, slots=True)
class LinkToken:
    token_id: str
    deep_link: str  # shown once; the token itself is never stored
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class ClaimResult:
    outcome: ClaimOutcome
    token_id: str | None = None
    account_hint: str | None = None  # masked email of the account being linked


@dataclass(frozen=True, slots=True)
class ConfirmResult:
    outcome: ConfirmOutcome
    replaced_chat_id: int | None = None  # the account's previous chat, to tell it


@dataclass(frozen=True, slots=True)
class TelegramConnection:
    """What Settings → Telegram shows (no Telegram ids)."""

    bot_username: str
    available: bool  # the official bot is configured on this server
    connected: bool
    name: str | None
    linked_at: datetime | None
    delivery: str | None


class TelegramLinkService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        bot_username: str,
        available: bool,
        notifications: NotificationService | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        limiter: FailureLimiter | None = None,
    ) -> None:
        self._sessions = sessions
        self._bot = bot_username.removeprefix("@")
        self._available = available and bool(self._bot)
        self._notifications = notifications
        self._now = clock
        # One webhook process per deployment, so memory is enough (as for the bot's
        # personal-edition pairing); a restart only clears counters.
        self._limiter = limiter or FailureLimiter(
            per_key=5, per_key_window_s=3600, global_max=1000, global_window_s=3600
        )

    @property
    def available(self) -> bool:
        return self._available

    # ------------------------------------------------------------------- web

    def status(self) -> TelegramConnection:
        with self._sessions() as session:
            link = _active(session)
            return TelegramConnection(
                self._bot,
                self._available,
                link is not None,
                link.name if link else None,
                link.linked_at if link else None,
                link.delivery if link else None,
            )

    def issue(self, actor: Actor) -> LinkToken:
        """API: a fresh deep link for the signed-in user (older unused ones stop working)."""
        if not self._available:
            raise NotFoundError("Telegram isn't set up on this server yet.")
        now = self._now()
        code = LINK_PREFIX + secrets.token_urlsafe(24)
        with transaction(self._sessions) as session:
            uid = scoped_user_id(session)
            if uid is None:
                raise NotFoundError("Sign in first.")
            recent = session.scalar(
                select(func.count())
                .select_from(TelegramPairing)
                .where(
                    mine(session, TelegramPairing.user_id),
                    TelegramPairing.created_at > now - timedelta(hours=1),
                )
            )
            if (recent or 0) >= ISSUE_PER_HOUR:
                raise RateLimitedError(3600)
            session.execute(
                update(TelegramPairing)
                .where(
                    mine(session, TelegramPairing.user_id),
                    TelegramPairing.status.in_(("issued", "claimed")),
                )
                .values(status="revoked")
            )
            row = TelegramPairing(
                user_id=uid, code_sha256=_sha(code), created_at=now, expires_at=now + LINK_TTL
            )
            session.add(row)
            session.flush()
            audit.record(session, actor, "telegram.link_token_issued", "telegram_link_token",
                         str(row.id))  # fmt: skip
            return LinkToken(str(row.id), f"https://t.me/{self._bot}?start={code}", row.expires_at)

    def unlink(self, actor: Actor) -> int | None:
        """API: disconnect the signed-in user's chat. Returns its chat id, if one was linked."""
        with transaction(self._sessions) as session:
            link = _active(session)
            if link is None:
                return None
            link.unlinked_at = self._now()
            audit.record(session, actor, "telegram.unlinked", "telegram_account", str(link.id))
            return link.chat_id

    # ------------------------------------------------------------------- bot

    def owner_of(
        self,
        *,
        code: str | None = None,
        token_id: str | None = None,
        telegram_user: int | None = None,
    ) -> uuid.UUID | None:
        """Which account a token or a linked Telegram user belongs to (migration 0025)."""
        tid = _uuid_or_none(token_id)
        if code is None and tid is None and telegram_user is None:
            return None
        with self._sessions() as session:
            value = session.scalar(
                text("SELECT jobradar_telegram_owner(:h, :t, :u)"),
                {"h": _sha(code) if code is not None else None, "t": tid, "u": telegram_user},
            )
        return uuid.UUID(str(value)) if value else None

    def claim(self, code: str, telegram_user: int, chat_id: int, name: str) -> ClaimResult:
        """``/start lnk_…``: remember who opened the link and ask them to confirm."""
        key = f"tg:{telegram_user}"
        self._limiter.check(key)
        code = (code or "").strip()
        owner = self.owner_of(code=code) if LINK_RE.fullmatch(code) else None
        if owner is None:
            self._limiter.fail(key)
            return ClaimResult("invalid")
        actor = Actor(ActorKind.TELEGRAM, str(telegram_user))
        elsewhere = self.owner_of(telegram_user=telegram_user)
        now = self._now()
        with user_scope(owner), transaction(self._sessions) as session:
            row = session.scalar(
                select(TelegramPairing)
                .where(
                    mine(session, TelegramPairing.user_id),
                    TelegramPairing.code_sha256 == _sha(code),
                )
                .with_for_update()
            )
            if row is None:
                self._limiter.fail(key)
                return ClaimResult("invalid")
            fresh = row.expires_at > now
            if row.status == "issued" and not fresh:
                row.status = "expired"
                return ClaimResult("expired")
            reclaim = row.status == "claimed" and row.claimed_user_id == telegram_user
            if not fresh and reclaim:
                return ClaimResult("expired")
            if row.status != "issued" and not reclaim:
                audit.record(session, actor, "telegram.link_reuse_attempt",
                             "telegram_link_token", str(row.id))  # fmt: skip
                self._limiter.fail(key)
                return ClaimResult("invalid")
            if elsewhere is not None and elsewhere != owner:
                return ClaimResult("linked_elsewhere")
            link = _active(session)
            if link is not None and link.telegram_user_id == telegram_user:
                row.status = "revoked"
                return ClaimResult("already_linked")
            row.status = "claimed"
            row.claimed_user_id, row.claimed_chat_id = telegram_user, chat_id
            row.claimed_name = (name or "")[:200] or None
            row.claimed_at = now
            audit.record(session, actor, "telegram.link_claimed", "telegram_link_token",
                         str(row.id))  # fmt: skip
            user = session.get(AppUser, owner)
            return ClaimResult("confirm", str(row.id), mask_email(user.email if user else ""))

    def confirm(self, token_id: str, telegram_user: int) -> ConfirmResult:
        """The Confirm button: only the Telegram user who opened the link may press it."""
        owner = self.owner_of(token_id=token_id)
        if owner is None or _uuid_or_none(token_id) is None:
            return ConfirmResult("invalid")
        elsewhere = self.owner_of(telegram_user=telegram_user)
        now = self._now()
        actor = Actor(ActorKind.TELEGRAM, str(telegram_user))
        with user_scope(owner), transaction(self._sessions) as session:
            row = session.scalar(
                select(TelegramPairing)
                .where(
                    mine(session, TelegramPairing.user_id),
                    TelegramPairing.id == uuid.UUID(token_id),
                )
                .with_for_update()
            )
            if row is None or row.status != "claimed" or row.claimed_user_id != telegram_user:
                return ConfirmResult("invalid")
            if row.expires_at <= now:
                row.status = "expired"
                return ConfirmResult("expired")
            if elsewhere is not None and elsewhere != owner:
                return ConfirmResult("linked_elsewhere")
            replaced: int | None = None
            old = _active(session)
            if old is not None:
                old.unlinked_at = now
                if old.telegram_user_id != telegram_user:
                    replaced = old.chat_id
                session.flush()
            link = TelegramLink(
                user_id=owner,
                telegram_user_id=telegram_user,
                chat_id=int(row.claimed_chat_id or telegram_user),
                name=row.claimed_name,
                linked_at=now,
                last_seen_at=now,
            )
            session.add(link)
            row.status = "confirmed"
            session.flush()
            audit.record(session, actor, "telegram.linked", "telegram_account", str(link.id))
        if self._notifications is not None:
            with user_scope(owner):
                self._notifications.enqueue(
                    "text",
                    f"telegram.linked:{token_id}",
                    {"text": "Telegram is connected. Alerts can now reach you there."},
                    channel="web",
                )
        return ConfirmResult("linked", replaced)

    def cancel(self, token_id: str, telegram_user: int) -> bool:
        owner = self.owner_of(token_id=token_id)
        if owner is None or _uuid_or_none(token_id) is None:
            return False
        with user_scope(owner), transaction(self._sessions) as session:
            row = session.scalar(
                select(TelegramPairing)
                .where(
                    mine(session, TelegramPairing.user_id),
                    TelegramPairing.id == uuid.UUID(token_id),
                )
                .with_for_update()
            )
            if row is None or row.status != "claimed" or row.claimed_user_id != telegram_user:
                return False
            row.status = "rejected"
            return True

    def disconnect(self, telegram_user: int) -> bool:
        """``/disconnect`` from the bot."""
        owner = self.owner_of(telegram_user=telegram_user)
        if owner is None:
            return False
        with user_scope(owner):
            return self.unlink(Actor(ActorKind.TELEGRAM, str(telegram_user))) is not None

    def touch(self, telegram_user: int) -> uuid.UUID | None:
        """A message from a linked chat: note it and return its account."""
        owner = self.owner_of(telegram_user=telegram_user)
        if owner is None:
            return None
        with user_scope(owner), transaction(self._sessions) as session:
            link = _active(session)
            if link is not None and link.telegram_user_id == telegram_user:
                link.last_seen_at = self._now()
                link.delivery = "ok"
        return owner

    def outbox(self) -> list[tuple[uuid.UUID, int]]:
        """Accounts with a linked chat and Telegram messages due (migration 0026)."""
        with self._sessions() as session:
            rows = session.execute(
                text("SELECT user_id, chat_id FROM jobradar_telegram_outbox(:now)"),
                {"now": self._now()},
            ).all()
        return [(uuid.UUID(str(u)), int(c)) for u, c in rows]

    def set_delivery(self, user_id: uuid.UUID, delivery: str) -> None:
        """``blocked`` or ``chat_not_found`` after Telegram refuses a message."""
        with user_scope(user_id), transaction(self._sessions) as session:
            link = _active(session)
            if link is not None:
                link.delivery = delivery

    # -------------------------------------------------------------- updates

    def first_delivery(self, update_id: int) -> bool:
        """Record an update; False when Telegram already delivered it (webhook retry)."""
        with transaction(self._sessions) as session:
            inserted = session.execute(
                insert(TelegramUpdate)
                .values(update_id=update_id, received_at=self._now())
                .on_conflict_do_nothing(index_elements=["update_id"])
                .returning(TelegramUpdate.update_id)
            ).first()
        return inserted is not None

    def processed(self, update_id: int, outcome: str) -> None:
        with transaction(self._sessions) as session:
            row = session.get(TelegramUpdate, update_id)
            if row is not None:
                row.processed_at = self._now()
                row.outcome = outcome[:40]


def mask_email(email: str) -> str:
    """``dana@example.com`` → ``d***@example.com`` (enough to recognise, not to read)."""
    local, sep, domain = (email or "").partition("@")
    if not sep or not local:
        return "your account"
    return f"{local[0]}***@{domain}"


def _active(session: Session) -> TelegramLink | None:
    return session.scalar(
        select(TelegramLink).where(
            mine(session, TelegramLink.user_id), TelegramLink.unlinked_at.is_(None)
        )
    )


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _uuid_or_none(value: str | None) -> uuid.UUID | None:
    try:
        return uuid.UUID(value) if value else None
    except ValueError:
        return None
