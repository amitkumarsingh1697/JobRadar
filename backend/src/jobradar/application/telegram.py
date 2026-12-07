"""Telegram integration with the owner's own bot (TELEGRAM_SETUP.md).

JobRadar never creates or registers bots. The owner creates exactly one bot with
@BotFather and gives JobRadar its token here (host CLI, or the signed-in web page with a
password re-check). The token is checked with ``getMe``, stored only AES-256-GCM
encrypted, never returned, never logged.

Only one numeric Telegram user id is ever authorized. A link needs both a fresh
single-use pairing code (shown only to the signed-in owner) presented to the bot, and the
owner's confirmation of that exact account in the CLI or web page.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.auth import FailureLimiter, RateLimitedError
from jobradar.application.errors import AppError, NotFoundError, ValidationFailedError
from jobradar.infrastructure.crypto import DataKey, DataKeyError, Sealed
from jobradar.infrastructure.db.models import TelegramBot, TelegramLink, TelegramPairing
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.telegram.client import TOKEN_RE, BotIdentity, TelegramError

PAIRING_TTL = timedelta(minutes=10)
PAIRING_PER_HOUR = 5
_AAD = "telegram_bot_token"
# Token management and pairing are never available from Telegram itself.
SETUP_ACTORS = (ActorKind.CLI, ActorKind.WEB)
_WORDS = (
    "amber", "falcon", "cedar", "harbor", "quartz", "willow", "copper", "meadow", "orbit",
    "saffron", "lotus", "monsoon", "granite", "comet", "delta", "ember", "fjord", "glacier",
    "indigo", "jasmine", "kestrel", "lagoon", "maple", "nectar", "onyx", "pepper", "river",
    "summit", "tiger", "umber", "violet", "zephyr",
)  # fmt: skip


class TelegramSetupError(AppError):
    code = "telegram_setup_failed"


class BotPort(Protocol):
    def get_me(self) -> BotIdentity: ...
    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class TelegramStatus:
    status: str
    bot_id: int | None
    bot_username: str | None
    fingerprint: str | None
    connected_at: datetime | None
    heartbeat_at: datetime | None
    last_error: str | None
    config_version: int
    linked_user_id: int | None
    linked_name: str | None
    linked_at: datetime | None
    delivery: str | None


@dataclass(frozen=True, slots=True)
class PairingCode:
    id: str
    code: str  # shown once to the owner; never stored or logged
    link: str | None
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class PairingClaim:
    id: str
    user_id: int
    name: str
    check_phrase: str
    claimed_at: datetime


@dataclass(frozen=True, slots=True)
class LinkedAccount:
    user_id: int
    chat_id: int
    name: str | None


@dataclass(frozen=True, slots=True)
class RuntimeToken:
    token: str
    version: int
    bot_id: int


class TelegramService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        data_key: Callable[[], DataKey],
        bot_factory: Callable[[str], BotPort],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._data_key = data_key
        self._bot_factory = bot_factory
        self._now = clock
        self._token_limiter = FailureLimiter(per_key=5, per_key_window_s=3600, global_max=10)
        self._claim_limiter = FailureLimiter(per_key=5, per_key_window_s=900, global_max=20)

    # ------------------------------------------------------------------ token

    def set_token(self, actor: Actor, token: str, *, rotate: bool = False) -> TelegramStatus:
        """Validate a token with getMe and store it encrypted. Never echoes the token."""
        _require_setup_actor(actor)
        self._token_limiter.check("set_token")
        token = (token or "").strip()
        if not TOKEN_RE.match(token):
            self._token_limiter.fail("set_token")
            self._audit(actor, "telegram.token_rejected", outcome="bad_format")
            raise ValidationFailedError(
                "That doesn't look like a bot token. Copy it again from @BotFather."
            )
        try:
            key = self._data_key()
        except DataKeyError as exc:
            raise TelegramSetupError(str(exc)) from exc
        bot = self._bot_factory(token)
        try:
            identity = bot.get_me()
        except TelegramError as exc:
            self._token_limiter.fail("set_token")
            outcome = "network_error" if exc.code == 0 else "invalid_token"
            self._audit(actor, "telegram.token_rejected", outcome=outcome)
            if exc.code == 0:
                raise TelegramSetupError("Could not reach Telegram. Try again.") from None
            raise TelegramSetupError(
                "Telegram rejected this token. Copy it again from @BotFather."
            ) from None
        finally:
            bot.close()
        sealed = key.seal(token, _AAD)
        with transaction(self._sessions) as session:
            row = session.get(TelegramBot, 1, with_for_update=True)
            if rotate and (row is None or row.bot_id is None):
                raise ValidationFailedError("No bot is connected yet. Connect one first.")
            if rotate and row is not None and row.bot_id != identity.id:
                raise ValidationFailedError(
                    f"This token belongs to a different bot (@{identity.username}). To switch "
                    "bots, disconnect and connect the new one."
                )
            if row is None:
                row = TelegramBot(id=1, config_version=0)
                session.add(row)
            link = _active_link(session)
            if link is not None and link.bot_id not in (None, identity.id):
                link.unlinked_at = self._now()  # a new bot cannot message the old link
            row.bot_id, row.bot_username = identity.id, identity.username
            row.token_ciphertext, row.token_nonce = sealed.ciphertext, sealed.nonce
            row.key_id, row.fingerprint = sealed.key_id, key.fingerprint(token)
            row.status, row.last_error = "connecting", None
            row.config_version = (row.config_version or 0) + 1
            row.updated_at = self._now()
            audit.record(
                session,
                actor,
                "telegram.token_rotated" if rotate else "telegram.token_saved",
                "telegram_bot",
                "1",
                bot_username=identity.username,
                fingerprint=row.fingerprint,
            )
        self._token_limiter.reset("set_token")
        return self.status()

    def disconnect(self, actor: Actor) -> TelegramStatus:
        _require_setup_actor(actor)
        with transaction(self._sessions) as session:
            row = session.get(TelegramBot, 1, with_for_update=True)
            if row is not None:
                row.token_ciphertext = row.token_nonce = None
                row.key_id = None
                row.status, row.last_error = "disconnected", None
                row.config_version += 1
                row.updated_at = self._now()
                audit.record(session, actor, "telegram.disconnected", "telegram_bot", "1")
        return self.status()

    def status(self) -> TelegramStatus:
        with self._sessions() as session:
            row = session.get(TelegramBot, 1)
            link = _active_link(session)
            return TelegramStatus(
                status=row.status if row else "not_configured",
                bot_id=row.bot_id if row else None,
                bot_username=row.bot_username if row else None,
                fingerprint=row.fingerprint if row and row.token_ciphertext else None,
                connected_at=row.connected_at if row else None,
                heartbeat_at=row.heartbeat_at if row else None,
                last_error=row.last_error if row else None,
                config_version=row.config_version if row else 0,
                linked_user_id=link.telegram_user_id if link else None,
                linked_name=link.name if link else None,
                linked_at=link.linked_at if link else None,
                delivery=link.delivery if link else None,
            )

    # ------------------------------------------------- runtime (bot process only)

    def config_version(self) -> int:
        with self._sessions() as session:
            row = session.get(TelegramBot, 1)
            return row.config_version if row else 0

    def runtime_token(self) -> RuntimeToken | None:
        """Decrypt the token for the polling loop. None when there is nothing to run."""
        with self._sessions() as session:
            row = session.get(TelegramBot, 1)
            if row is None or row.token_ciphertext is None or row.token_nonce is None:
                return None
            sealed = Sealed(row.token_ciphertext, row.token_nonce, row.key_id or "")
            version, bot_id = row.config_version, row.bot_id or 0
        try:
            token = self._data_key().open(sealed, _AAD)
        except DataKeyError:
            self.set_runtime_status("invalid_token", "The stored token could not be decrypted.")
            return None
        return RuntimeToken(token, version, bot_id)

    def set_runtime_status(self, status: str, error: str | None = None) -> None:
        with transaction(self._sessions) as session:
            row = session.get(TelegramBot, 1)
            if row is None or row.token_ciphertext is None:
                return
            now = self._now()
            if status == "connected" and row.status != "connected":
                row.connected_at = now
            row.status = status
            row.last_error = error[:300] if error else None
            row.heartbeat_at = now

    # ---------------------------------------------------------------- pairing

    def issue_pairing(self, actor: Actor) -> PairingCode:
        _require_setup_actor(actor)
        now = self._now()
        code = secrets.token_urlsafe(16)  # 128 bits, 22 chars of A-Z a-z 0-9 _ -
        with transaction(self._sessions) as session:
            recent = session.scalar(
                select(func.count())
                .select_from(TelegramPairing)
                .where(TelegramPairing.created_at > now - timedelta(hours=1))
            )
            if (recent or 0) >= PAIRING_PER_HOUR:
                raise RateLimitedError(3600)
            session.execute(
                update(TelegramPairing)
                .where(TelegramPairing.status.in_(("issued", "claimed")))
                .values(status="revoked")
            )
            row = TelegramPairing(
                code_sha256=_sha(code), created_at=now, expires_at=now + PAIRING_TTL
            )
            session.add(row)
            session.flush()
            bot = session.get(TelegramBot, 1)
            username = bot.bot_username if bot else None
            audit.record(session, actor, "telegram.pairing_issued", "telegram_pairing", str(row.id))
            return PairingCode(
                str(row.id),
                code,
                f"https://t.me/{username}?start={code}" if username else None,
                row.expires_at,
            )

    def claim(self, code: str, user_id: int, chat_id: int, name: str) -> str | None:
        """Called by the bot for `/start <code>`. Returns the check phrase, or None.

        A valid claim authorizes nothing: the owner still has to confirm it.
        """
        key = f"user:{user_id}"
        self._claim_limiter.check(key)
        now = self._now()
        with transaction(self._sessions) as session:
            row = session.scalar(
                select(TelegramPairing)
                .where(TelegramPairing.code_sha256 == _sha(code or ""))
                .with_for_update()
            )
            if row is None or row.status != "issued" or row.expires_at <= now:
                if row is not None and row.status == "issued":
                    row.status = "expired"
                self._claim_limiter.fail(key)
                return None
            phrase = (
                "-".join(secrets.choice(_WORDS) for _ in range(2))
                + f"-{secrets.randbelow(90) + 10}"
            )
            row.status = "claimed"
            row.claimed_user_id, row.claimed_chat_id = user_id, chat_id
            row.claimed_name = (name or "")[:200]
            row.check_phrase, row.claimed_at = phrase, now
            audit.record(
                session,
                Actor(ActorKind.TELEGRAM, str(user_id)),
                "telegram.pairing_claimed",
                "telegram_pairing",
                str(row.id),
            )
            return phrase

    def pending_claims(self) -> list[PairingClaim]:
        now = self._now()
        with self._sessions() as session:
            rows = session.scalars(
                select(TelegramPairing).where(
                    TelegramPairing.status == "claimed", TelegramPairing.expires_at > now
                )
            )
            return [
                PairingClaim(
                    str(r.id),
                    int(r.claimed_user_id or 0),
                    r.claimed_name or "",
                    r.check_phrase or "",
                    r.claimed_at or now,
                )
                for r in rows
            ]

    def confirm(self, actor: Actor, pairing_id: str) -> LinkedAccount:
        _require_setup_actor(actor)
        now = self._now()
        with transaction(self._sessions) as session:
            row = session.get(TelegramPairing, _uuid(pairing_id), with_for_update=True)
            if row is None or row.status != "claimed" or row.expires_at <= now:
                raise NotFoundError("no pairing request waiting (it may have expired)")
            old = _active_link(session)
            if old is not None:
                old.unlinked_at = now
                session.flush()
            bot = session.get(TelegramBot, 1)
            link = TelegramLink(
                telegram_user_id=int(row.claimed_user_id or 0),
                chat_id=int(row.claimed_chat_id or 0),
                bot_id=bot.bot_id if bot else None,
                name=row.claimed_name,
                linked_at=now,
            )
            session.add(link)
            row.status = "confirmed"
            audit.record(session, actor, "telegram.linked", "telegram_link", str(row.id))
            return LinkedAccount(link.telegram_user_id, link.chat_id, link.name)

    def reject(self, actor: Actor, pairing_id: str) -> None:
        _require_setup_actor(actor)
        with transaction(self._sessions) as session:
            row = session.get(TelegramPairing, _uuid(pairing_id), with_for_update=True)
            if row is None or row.status != "claimed":
                raise NotFoundError("no pairing request waiting")
            row.status = "rejected"
            audit.record(
                session, actor, "telegram.pairing_rejected", "telegram_pairing", pairing_id
            )

    def unlink(self, actor: Actor) -> bool:
        """The owner may unlink from the CLI, the web page, or Telegram (`/unlink`)."""
        with transaction(self._sessions) as session:
            link = _active_link(session)
            if link is None:
                return False
            link.unlinked_at = self._now()
            audit.record(session, actor, "telegram.unlinked", "telegram_link", str(link.id))
            return True

    def linked(self) -> LinkedAccount | None:
        with self._sessions() as session:
            link = _active_link(session)
            return LinkedAccount(link.telegram_user_id, link.chat_id, link.name) if link else None

    def touch(self, user_id: int, *, delivery: str | None = None) -> None:
        with transaction(self._sessions) as session:
            link = _active_link(session)
            if link is None or link.telegram_user_id != user_id:
                return
            link.last_seen_at = self._now()
            if delivery:
                link.delivery = delivery

    def set_delivery(self, delivery: str) -> None:
        with transaction(self._sessions) as session:
            link = _active_link(session)
            if link is not None:
                link.delivery = delivery

    def _audit(self, actor: Actor, action: str, **details: str) -> None:
        with transaction(self._sessions) as session:
            audit.record(session, actor, action, "telegram_bot", "1", **details)


def _active_link(session: Session) -> TelegramLink | None:
    return session.scalar(select(TelegramLink).where(TelegramLink.unlinked_at.is_(None)))


def _require_setup_actor(actor: Actor) -> None:
    if actor.kind not in SETUP_ACTORS:
        raise ValidationFailedError(
            "Bot tokens and pairing are managed only from the web page or the host shell."
        )


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise NotFoundError("no pairing request waiting") from exc
