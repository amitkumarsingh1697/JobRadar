"""Owner login for the web interface (API_CONVENTIONS.md §2, SECURITY.md §5).

JobRadar has exactly one user. The password is set from the host shell (`jobradar auth
set-password`), never over the network. A login returns an opaque 256-bit session token;
only its SHA-256 is stored. Failed logins are rate limited.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.audit import record as audit
from jobradar.application.errors import AppError, ValidationFailedError
from jobradar.infrastructure.db.models import (
    AppUser,
    AuthFailure,
    OwnerAccount,
    Schedule,
    UserIdentity,
    WebSession,
)
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.security.client import ip_prefix
from jobradar.infrastructure.security.passwords import is_breached

MIN_PASSWORD = 12
MAX_PASSWORD = 256
IDLE_TIMEOUT = timedelta(days=7)
ABSOLUTE_TIMEOUT = timedelta(days=30)
TOUCH_EVERY = timedelta(minutes=5)
# scrypt cost: N=2^17, r=8, p=1 (~128 MiB, the OWASP minimum). The stored format records
# the parameters, so older hashes still verify and are upgraded at the next sign-in.
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**17, 8, 1
_SCRYPT_MAXMEM = 2**28
_DUMMY_HASH: str | None = None


class NotAuthenticatedError(AppError):
    code = "not_authenticated"


class RateLimitedError(AppError):
    code = "rate_limited"

    def __init__(self, retry_after_s: int) -> None:
        super().__init__("Too many failed sign-ins. Try again later.")
        self.retry_after_s = retry_after_s


@dataclass(frozen=True, slots=True)
class SessionView:
    id: str
    created_at: datetime
    expires_at: datetime
    user_id: str | None = None  # the signed-in app_user (v2); None only before 0011 ran


@dataclass(frozen=True, slots=True)
class LoginResult:
    token: str  # goes into the cookie only; never logged
    session: SessionView


class FailureLimiter:
    """Failed-login limiter: per client key and global, in a sliding window (in memory).

    One process serves the API on the owner's machine, so memory is enough; a restart
    clears the counters, which only helps the owner.
    """

    def __init__(
        self,
        per_key: int = 5,
        per_key_window_s: int = 15 * 60,
        global_max: int = 20,
        global_window_s: int = 60 * 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._per_key, self._key_window = per_key, per_key_window_s
        self._global_max, self._global_window = global_max, global_window_s
        self._clock = clock
        self._by_key: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    def check(self, key: str, account: str = "") -> None:
        """``account`` is ignored here: one owner, one process (see :class:`DbFailureLimiter`)."""
        with self._lock:
            now = self._clock()
            self._prune(now)
            hits = self._by_key.get(key, deque())
            if len(hits) >= self._per_key:
                raise RateLimitedError(int(hits[0] + self._key_window - now) + 1)
            if len(self._all) >= self._global_max:
                raise RateLimitedError(int(self._all[0] + self._global_window - now) + 1)

    def fail(self, key: str, account: str = "") -> None:
        with self._lock:
            now = self._clock()
            self._by_key.setdefault(key, deque()).append(now)
            self._all.append(now)

    def reset(self, key: str, account: str = "") -> None:
        with self._lock:
            self._by_key.pop(key, None)

    def _prune(self, now: float) -> None:
        for key in list(self._by_key):
            hits = self._by_key[key]
            while hits and hits[0] <= now - self._key_window:
                hits.popleft()
            if not hits:
                del self._by_key[key]
        while self._all and self._all[0] <= now - self._global_window:
            self._all.popleft()


MAX_SAAS_PASSWORD = 128


def new_password_problem(password: str, *, saas: bool) -> str | None:
    """Why a new password is refused, or None (SECURITY_ARCHITECTURE §3.1).

    Self-hosted keeps today's rule (12-256 characters). SaaS: 12-128 characters and not on
    the bundled breached-password list (AUTH review F-6). No composition rules.
    """
    top = MAX_SAAS_PASSWORD if saas else MAX_PASSWORD
    if not (MIN_PASSWORD <= len(password) <= top):
        return f"password must be {MIN_PASSWORD}-{top} characters"
    if saas and is_breached(password):
        return "this password appears in known data breaches; choose another"
    return None


class Limiter(Protocol):
    def check(self, key: str, account: str = "") -> None: ...
    def fail(self, key: str, account: str = "") -> None: ...
    def reset(self, key: str, account: str = "") -> None: ...


class DbFailureLimiter:
    """Failed sign-ins counted in PostgreSQL, shared by every process (AUTH review F-4).

    RL-AUTH (API_CONVENTIONS §7): 5 failures in 15 minutes for one account from one IP
    prefix (/24 or /56), and 20 failures in an hour from one IP prefix. There is no
    global bucket and no lock on an account by itself, so nobody can lock other people
    out of signing in. Accounts are keyed by a hash, never stored in clear.
    """

    PAIR_MAX, PAIR_WINDOW = 5, timedelta(minutes=15)
    PREFIX_MAX, PREFIX_WINDOW = 20, timedelta(hours=1)

    def __init__(
        self,
        sessions: sessionmaker[Session],
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._now = clock

    @staticmethod
    def _keys(client: str, account: str) -> tuple[str, str]:
        prefix = ip_prefix(client.removeprefix("recheck:"))
        who = hashlib.sha256(account.strip().lower().encode()).hexdigest()[:32]
        return f"pa:{prefix}|{who}", f"p:{prefix}"

    def check(self, key: str, account: str = "") -> None:
        pair, prefix = self._keys(key, account)
        now = self._now()
        with self._sessions() as session:
            for name, limit, window in (
                (pair, self.PAIR_MAX, self.PAIR_WINDOW),
                (prefix, self.PREFIX_MAX, self.PREFIX_WINDOW),
            ):
                hits = session.execute(
                    select(func.count(), func.min(AuthFailure.at)).where(
                        AuthFailure.key == name, AuthFailure.at > now - window
                    )
                ).one()
                if hits[0] >= limit:
                    raise RateLimitedError(int((hits[1] + window - now).total_seconds()) + 1)

    def fail(self, key: str, account: str = "") -> None:
        now = self._now()
        with transaction(self._sessions) as session:
            for name in self._keys(key, account):
                session.add(AuthFailure(key=name, at=now))
            session.execute(delete(AuthFailure).where(AuthFailure.at < now - self.PREFIX_WINDOW))

    def reset(self, key: str, account: str = "") -> None:
        pair, _ = self._keys(key, account)
        with transaction(self._sessions) as session:
            session.execute(delete(AuthFailure).where(AuthFailure.key == pair))


class AuthService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        limiter: Limiter | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        *,
        saas: bool = False,
    ) -> None:
        self._sessions = sessions
        self._limiter: Limiter = limiter or FailureLimiter()
        self._now = now
        self._saas = saas

    @property
    def limiter(self) -> Limiter:
        """The sign-in failure limiter, shared with SaaS account sign-in."""
        return self._limiter

    def ping(self) -> bool:
        """True when the database answers (readiness check)."""
        try:
            with self._sessions() as session:
                session.execute(select(1))
        except Exception:
            return False
        return True

    # ------------------------------------------------------------- owner account

    def has_owner(self) -> bool:
        with self._sessions() as session:
            return session.get(OwnerAccount, 1) is not None

    def set_password(self, actor: Actor, username: str, password: str) -> None:
        """Create or change the owner's login. Host shell only; ends every web session."""
        if actor.kind is not ActorKind.CLI:
            raise ValidationFailedError("the password can only be set from the host shell")
        username = username.strip()
        if not (1 <= len(username) <= 64) or not username.isprintable():
            raise ValidationFailedError("username must be 1-64 printable characters")
        problem = new_password_problem(password, saas=self._saas)
        if problem:
            raise ValidationFailedError(problem)
        if password.lower() == username.lower():
            raise ValidationFailedError("password must differ from the username")
        hashed = hash_password(password)
        with transaction(self._sessions) as session:
            row = session.get(OwnerAccount, 1)
            if row is None:
                session.add(OwnerAccount(id=1, username=username, password_hash=hashed))
            else:
                row.username, row.password_hash = username, hashed
                row.updated_at = self._now()
            owner = _sync_owner_user(session, username, hashed, self._now())
            # Only the owner's sessions end: in SaaS other people stay signed in.
            session.execute(
                update(WebSession)
                .where(WebSession.revoked_at.is_(None), WebSession.user_id == owner.id)
                .values(revoked_at=self._now())
            )
            audit(session, actor, "auth.password_set", "owner", "1")

    def verify_owner_password(self, password: str, *, client_key: str) -> None:
        """Re-check the password before a sensitive change (rate limited like sign-in)."""
        self._limiter.check(client_key, "recheck")
        with self._sessions() as session:
            owner = session.get(OwnerAccount, 1)
            stored = owner.password_hash if owner else _dummy_hash()
            ok = verify_password((password or "")[:MAX_PASSWORD], stored)
        if not (owner and ok):
            self._limiter.fail(client_key, "recheck")
            raise NotAuthenticatedError("The password is not correct.")
        self._limiter.reset(client_key, "recheck")

    # ------------------------------------------------------------------ sessions

    def login(
        self,
        username: str,
        password: str,
        *,
        client_key: str,
        user_agent: str | None = None,
        previous_token: str | None = None,
    ) -> LoginResult:
        """Check the credentials; on success return a new session token.

        The error never says whether the username or the password was wrong. A session
        the browser still held (``previous_token``) is revoked, so a sign-in always
        leaves exactly one live session for that browser.
        """
        self._limiter.check(client_key, username)
        with self._sessions() as session:
            owner = session.get(OwnerAccount, 1)
            stored = owner.password_hash if owner else _dummy_hash()
            owner_name = owner.username if owner else ""
            name_ok = owner is not None and hmac.compare_digest(
                owner.username.encode(), username.strip().encode()
            )
            # Always verify (even for a wrong name) so timing does not reveal the username.
            password_ok = verify_password(password[:MAX_PASSWORD], stored)
        if not (owner and name_ok and password_ok):
            self._limiter.fail(client_key, username)
            raise NotAuthenticatedError("Sign-in failed. Check the username and password.")
        self._limiter.reset(client_key, username)
        now = self._now()
        with transaction(self._sessions) as session:
            if needs_rehash(stored):
                stored = hash_password(password[:MAX_PASSWORD])
                session.execute(
                    update(OwnerAccount).where(OwnerAccount.id == 1).values(password_hash=stored)
                )
            user = _sync_owner_user(session, owner_name, stored, now)
            user.last_login_at = now
            return issue_session(
                session, user.id, now, user_agent=user_agent, previous_token=previous_token
            )

    def authenticate(self, token: str | None) -> SessionView:
        """The live session for a cookie value, or NotAuthenticatedError."""
        if not token or len(token) > 100:
            raise NotAuthenticatedError("Sign in first.")
        now = self._now()
        with transaction(self._sessions) as session:
            row = session.scalar(select(WebSession).where(WebSession.token_sha256 == _sha(token)))
            if (
                row is None
                or row.revoked_at is not None
                or row.expires_at <= now
                or row.last_seen_at + IDLE_TIMEOUT <= now
            ):
                raise NotAuthenticatedError("Your session has ended. Sign in again.")
            if now - row.last_seen_at >= TOUCH_EVERY:
                row.last_seen_at = now
            user_id = str(row.user_id) if row.user_id else None
            return SessionView(str(row.id), row.created_at, row.expires_at, user_id)

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with transaction(self._sessions) as session:
            row = session.scalar(select(WebSession).where(WebSession.token_sha256 == _sha(token)))
            if row is not None and row.revoked_at is None:
                row.revoked_at = self._now()
                ref = str(row.id)
                audit(session, Actor(ActorKind.WEB, ref), "auth.logout", "session", ref)

    def revoke_all(self, actor: Actor) -> int:
        with transaction(self._sessions) as session:
            result = session.execute(
                update(WebSession)
                .where(WebSession.revoked_at.is_(None))
                .values(revoked_at=self._now())
            )
            audit(session, actor, "auth.sessions_revoked", "session", "*")
            return int(getattr(result, "rowcount", 0) or 0)


# ------------------------------------------------------------- owner user (v2)


def owner_user_id(session: Session) -> uuid.UUID | None:
    """The self-hosted owner's ``app_user`` id: the first admin (migration 0011)."""
    return session.scalar(
        select(AppUser.id).where(AppUser.role == "admin").order_by(AppUser.created_at).limit(1)
    )


def issue_session(
    session: Session,
    user_id: uuid.UUID,
    now: datetime,
    *,
    user_agent: str | None = None,
    previous_token: str | None = None,
    ip_prefix: str | None = None,
) -> LoginResult:
    """A new session for a user who just proved who they are (sign-in, reset).

    The session the browser still held (``previous_token``) is revoked, so a sign-in
    always leaves exactly one live session for that browser (AUTH review F-2).
    """
    token = secrets.token_urlsafe(32)
    if previous_token and len(previous_token) <= 100:
        session.execute(
            update(WebSession)
            .where(WebSession.token_sha256 == _sha(previous_token), WebSession.revoked_at.is_(None))
            .values(revoked_at=now)
        )
    row = WebSession(
        token_sha256=_sha(token),
        created_at=now,
        last_seen_at=now,
        expires_at=now + ABSOLUTE_TIMEOUT,
        user_agent=(user_agent or "")[:200] or None,
        user_id=user_id,
        ip_prefix=ip_prefix,
    )
    session.add(row)
    session.flush()
    audit(session, Actor(ActorKind.WEB, str(row.id)), "auth.login", "session", str(row.id))
    # Old sessions are kept 30 days after they end, then removed.
    session.execute(delete(WebSession).where(WebSession.expires_at < now - ABSOLUTE_TIMEOUT))
    return LoginResult(token, SessionView(str(row.id), now, row.expires_at, str(user_id)))


PLACEHOLDER_OWNER_EMAIL = "owner@localhost"


def ensure_owner(sessions: sessionmaker[Session]) -> uuid.UUID | None:
    """Self-hosted: make sure the owner's ``app_user`` exists, so every user-owned row
    has someone to belong to even before a web password is set. Setting the password
    later adopts this placeholder (``_sync_owner_user``). Does nothing on a schema that
    predates ``app_user`` (0011) or when an owner exists."""
    with transaction(sessions) as session:
        if session.scalar(text("SELECT to_regclass('public.app_user')")) is None:
            return None
        uid = owner_user_id(session)
        if uid is not None:
            return uid
        owner = session.get(OwnerAccount, 1)
        now = datetime.now(UTC)
        if owner is not None:
            return _sync_owner_user(session, owner.username, owner.password_hash, now).id
        user = AppUser(
            email=PLACEHOLDER_OWNER_EMAIL,
            display_name="Owner",
            status="active",
            role="admin",
            timezone=session.scalar(
                select(Schedule.timezone).order_by(Schedule.created_at).limit(1)
            )
            or "UTC",
        )
        session.add(user)
        session.flush()
        return user.id


def _sync_owner_user(session: Session, username: str, hashed: str, now: datetime) -> AppUser:
    """Keep the owner's ``app_user`` and password identity equal to ``owner_account``.

    Until sign-in reads ``user_identity`` (M1.5), ``owner_account`` stays the source of
    truth and this mirror is written in the same transaction, so a release rollback to
    code that only knows ``owner_account`` loses nothing (DATABASE_MIGRATIONS §7).
    """
    email = f"{username}@localhost"
    uid = owner_user_id(session)
    user = session.get(AppUser, uid) if uid else None
    if user is None:
        tz = session.scalar(select(Schedule.timezone).order_by(Schedule.created_at).limit(1))
        user = AppUser(
            email=email,
            display_name=username[:120],
            status="active",
            role="admin",
            timezone=tz or "UTC",
            email_verified_at=now,
        )
        session.add(user)
        session.flush()
    else:
        user.email, user.display_name, user.updated_at = email, username[:120], now
    identity = session.scalar(
        select(UserIdentity).where(
            UserIdentity.user_id == user.id, UserIdentity.provider == "password"
        )
    )
    if identity is None:
        session.add(
            UserIdentity(user_id=user.id, provider="password", subject=email, password_hash=hashed)
        )
    else:
        identity.subject, identity.password_hash, identity.last_used_at = email, hashed, now
    return user


# ------------------------------------------------------------------ hashing


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, maxmem=_SCRYPT_MAXMEM
    )
    b64 = base64.urlsafe_b64encode
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64)
        expected = base64.urlsafe_b64decode(digest_b64)
        actual = hashlib.scrypt(
            password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), maxmem=_SCRYPT_MAXMEM
        )
    except (ValueError, TypeError, MemoryError):
        return False
    return hmac.compare_digest(actual, expected)


def needs_rehash(stored: str) -> bool:
    """True for a hash made with weaker parameters than today's (upgraded at sign-in)."""
    try:
        scheme, n, r, p, *_ = stored.split("$")
        return scheme != "scrypt" or (int(n), int(r), int(p)) < (_SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
    except ValueError:
        return True


def _dummy_hash() -> str:
    global _DUMMY_HASH  # noqa: PLW0603
    if _DUMMY_HASH is None:
        _DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
    return _DUMMY_HASH


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
