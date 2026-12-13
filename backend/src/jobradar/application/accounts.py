"""SaaS accounts: registration, email verification, sign-in, reset, sessions, profile.

PRD-AUTH-001..008, SECURITY_ARCHITECTURE §3.1–3.2, API-AUTH-02..14. Used only in
``JR_MODE=saas``; the self-hosted owner keeps ``AuthService``'s single-owner sign-in.

* No account enumeration: registration and "forgot password" answer the same whether or
  not the address is known, and do the same slow work (a password hash) either way.
* Email tokens are 256-bit, stored as SHA-256, single use, 24 h (verify) or 1 h (reset);
  issuing a new one invalidates older ones of the same purpose.
* A reset or password change revokes sessions and sends a security notice.
* Sign-in failures go through the shared limiter (AUTH review F-4); sign-up and resends
  have their own limits (RL-SIGNUP).
"""

from __future__ import annotations

import hashlib
import re
import secrets
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.audit import record as audit
from jobradar.application.auth import (
    MAX_SAAS_PASSWORD,
    Limiter,
    LoginResult,
    NotAuthenticatedError,
    RateLimitedError,
    _dummy_hash,
    hash_password,
    issue_session,
    needs_rehash,
    new_password_problem,
    verify_password,
)
from jobradar.application.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from jobradar.application.mail import Mail, Mailer
from jobradar.infrastructure.db.models import (
    AppUser,
    AuthFailure,
    EmailToken,
    UserConsent,
    UserIdentity,
    WebSession,
)
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.security.client import ip_prefix

# Legal texts arrive with counsel (V2-3); until then the versions are drafts.
TERMS_VERSION = "draft-2026-12"
PRIVACY_VERSION = "draft-2026-12"
OPTIONAL_CONSENTS = ("ai_processing", "marketing")
VERIFY_TTL = timedelta(hours=24)
RESET_TTL = timedelta(hours=1)
SIGNUPS_PER_HOUR = 5  # per IP prefix (RL-SIGNUP)
RESENDS_PER_HOUR = 3  # per account
RESETS_PER_HOUR = 5  # per IP prefix
# A user who asked for deletion can still sign in during the grace period, to cancel it.
SIGN_IN_STATUSES = ("active", "pending_verification", "deletion_requested")
DELETION_GRACE = timedelta(days=14)  # API-AUTH-20/21: cancel any time before this ends
_EMAIL = re.compile(
    r"^[^@\s]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9-]{1,63})+$"
)


class TokenGoneError(AppError):
    """The link expired, was used, or was replaced by a newer one (410)."""

    code = "token_expired"


@dataclass(frozen=True, slots=True)
class Consents:
    terms: str
    privacy: str
    ai_processing: bool = False
    marketing: bool = False


@dataclass(frozen=True, slots=True)
class ConsentState:
    kind: str
    granted: bool
    version: str | None
    at: datetime | None


@dataclass(frozen=True, slots=True)
class Profile:
    display_name: str | None = None
    timezone: str | None = None
    country_code: str | None = None
    locale: str | None = None


@dataclass(frozen=True, slots=True)
class SessionItem:
    id: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    user_agent: str | None
    current: bool


def normalize_email(email: str) -> str:
    value = (email or "").strip()
    if len(value) > 254 or not _EMAIL.fullmatch(value):
        raise ValidationFailedError("enter a valid email address")
    local, _, domain = value.rpartition("@")
    return f"{local}@{domain.lower()}"


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AccountService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        mailer: Mailer,
        limiter: Limiter,
        *,
        public_origin: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._mail = mailer
        self._limiter = limiter
        self._origin = public_origin.rstrip("/")
        self._now = clock

    # ------------------------------------------------------------- registration

    def register(
        self,
        *,
        email: str,
        password: str,
        consents: Consents,
        client: str,
        display_name: str | None = None,
        timezone: str | None = None,
        country_code: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        """Create an account and send a verification link (API-AUTH-02).

        Returns nothing either way: an address that already has an account gets a
        "someone tried to register" notice instead, so the answer reveals nothing.
        """
        address = normalize_email(email)
        problem = new_password_problem(password, saas=True)
        if problem:
            raise ValidationFailedError(problem)
        if password.strip().lower() == address.lower():
            raise ValidationFailedError("password must differ from the email address")
        if consents.terms != TERMS_VERSION or consents.privacy != PRIVACY_VERSION:
            raise ValidationFailedError("accept the current Terms and Privacy notice")
        profile = _clean_profile(Profile(display_name, timezone, country_code))
        prefix = ip_prefix(client)
        self._throttle(f"su:{prefix}", SIGNUPS_PER_HOUR)
        hashed = hash_password(password)  # always: the slow step happens in both branches
        now = self._now()
        with transaction(self._sessions) as session:
            self._count(session, f"su:{prefix}", now)
            existing = session.scalar(select(AppUser).where(AppUser.email == address))
            if existing is not None:
                audit(
                    session,
                    Actor(ActorKind.WEB, prefix),
                    "account.register_existing",
                    "user",
                    str(existing.id),
                )
                mail = Mail(
                    address,
                    "Someone tried to create an account with your email",
                    _text_existing(self._origin),
                    "register_existing",
                )
            else:
                user = AppUser(
                    email=address,
                    status="pending_verification",
                    role="user",
                    display_name=profile.display_name,
                    timezone=profile.timezone or "UTC",
                    country_code=profile.country_code,
                )
                session.add(user)
                session.flush()
                session.add(
                    UserIdentity(
                        user_id=user.id, provider="password", subject=address, password_hash=hashed
                    )
                )
                for kind, version, granted in (
                    ("terms", consents.terms, True),
                    ("privacy", consents.privacy, True),
                    ("ai_processing", PRIVACY_VERSION, consents.ai_processing),
                    ("marketing", PRIVACY_VERSION, consents.marketing),
                ):
                    session.add(
                        UserConsent(
                            user_id=user.id,
                            kind=kind,
                            version=version,
                            granted=granted,
                            at=now,
                            ip_prefix=prefix,
                            user_agent=(user_agent or "")[:200] or None,
                        )
                    )
                token = self._token(session, user.id, "verify_email", VERIFY_TTL, now)
                audit(
                    session,
                    Actor(ActorKind.WEB, str(user.id)),
                    "account.registered",
                    "user",
                    str(user.id),
                )
                mail = Mail(
                    address, "Confirm your email", _text_verify(self._origin, token), "verify_email"
                )
        self._mail.send(mail)

    def verify_email(self, token: str) -> str:
        """Mark the address verified (API-AUTH-03); returns the user id."""
        now = self._now()
        with transaction(self._sessions) as session:
            row = self._use(session, token, "verify_email", now)
            user = session.get(AppUser, row.user_id)
            if user is None:
                raise TokenGoneError("This link is no longer valid.")
            if user.email_verified_at is None:
                user.email_verified_at = now
            if user.status == "pending_verification":
                user.status = "active"
            user.updated_at = now
            audit(
                session,
                Actor(ActorKind.WEB, str(user.id)),
                "account.email_verified",
                "user",
                str(user.id),
            )
            return str(user.id)

    def resend_verification(self, user_id: str) -> None:
        """A fresh verification link for a signed-in, unverified user (API-AUTH-04)."""
        uid = uuid.UUID(user_id)
        self._throttle(f"rv:{uid}", RESENDS_PER_HOUR)
        now = self._now()
        with transaction(self._sessions) as session:
            user = session.get(AppUser, uid)
            if user is None or user.email_verified_at is not None:
                return  # nothing to do; no error, no hint
            self._count(session, f"rv:{uid}", now)
            token = self._token(session, uid, "verify_email", VERIFY_TTL, now)
            mail = Mail(
                user.email, "Confirm your email", _text_verify(self._origin, token), "verify_email"
            )
        self._mail.send(mail)

    # ------------------------------------------------------------------ sign-in

    def sign_in(
        self,
        email: str,
        password: str,
        *,
        client: str,
        user_agent: str | None = None,
        previous_token: str | None = None,
    ) -> LoginResult:
        """Email and password sign-in (API-AUTH-05). One message for every failure."""
        address = (email or "").strip()[:254]
        self._limiter.check(client, address)
        with self._sessions() as session:
            row = session.execute(
                select(UserIdentity.password_hash, AppUser.id, AppUser.status)
                .join(AppUser, AppUser.id == UserIdentity.user_id)
                .where(UserIdentity.provider == "password", AppUser.email == address)
            ).first()
        stored = row.password_hash if row and row.password_hash else _dummy_hash()
        ok = verify_password(password[:MAX_SAAS_PASSWORD], stored)  # always, for timing
        if not (row and ok and row.status in SIGN_IN_STATUSES):
            self._limiter.fail(client, address)
            raise NotAuthenticatedError("Sign-in failed. Check the email and password.")
        self._limiter.reset(client, address)
        now = self._now()
        with transaction(self._sessions) as session:
            if needs_rehash(stored):
                session.execute(
                    update(UserIdentity)
                    .where(UserIdentity.user_id == row.id, UserIdentity.provider == "password")
                    .values(password_hash=hash_password(password[:MAX_SAAS_PASSWORD]))
                )
            session.execute(update(AppUser).where(AppUser.id == row.id).values(last_login_at=now))
            return issue_session(
                session,
                row.id,
                now,
                user_agent=user_agent,
                previous_token=previous_token,
                ip_prefix=ip_prefix(client),
            )

    # ---------------------------------------------------------------- passwords

    def forgot_password(self, email: str, *, client: str) -> None:
        """Send a reset link if the address has an account (API-AUTH-08). Always quiet."""
        prefix = ip_prefix(client)
        self._throttle(f"fp:{prefix}", RESETS_PER_HOUR)
        try:
            address = normalize_email(email)
        except ValidationFailedError:
            return
        now = self._now()
        mail: Mail | None = None
        with transaction(self._sessions) as session:
            self._count(session, f"fp:{prefix}", now)
            user = session.scalar(select(AppUser).where(AppUser.email == address))
            if user is not None and user.status in SIGN_IN_STATUSES:
                token = self._token(session, user.id, "reset_password", RESET_TTL, now)
                audit(
                    session,
                    Actor(ActorKind.WEB, prefix),
                    "account.reset_requested",
                    "user",
                    str(user.id),
                )
                mail = Mail(
                    address,
                    "Reset your password",
                    _text_reset(self._origin, token),
                    "reset_password",
                )
        if mail is not None:
            self._mail.send(mail)

    def reset_password(self, token: str, password: str) -> None:
        """Set a new password with a reset link; ends every session (API-AUTH-09)."""
        now = self._now()
        with transaction(self._sessions) as session:
            row = self._use(session, token, "reset_password", now)
            user = session.get(AppUser, row.user_id)
            if user is None:
                raise TokenGoneError("This link is no longer valid.")
            self._set_password(session, user, password, now)
            _revoke(session, user.id, now)
            if user.email_verified_at is None:  # the link proved the mailbox
                user.email_verified_at = now
                user.status = "active" if user.status == "pending_verification" else user.status
            audit(
                session,
                Actor(ActorKind.WEB, str(user.id)),
                "account.password_reset",
                "user",
                str(user.id),
            )
            mail = Mail(
                user.email,
                "Your password was changed",
                _text_changed(self._origin),
                "password_changed",
            )
        self._mail.send(mail)

    def change_password(
        self, user_id: str, current: str, new: str, *, keep_session: str, client: str
    ) -> None:
        """Change the password (API-AUTH-10); other sessions end, this one stays."""
        uid = uuid.UUID(user_id)
        self._limiter.check(client, f"change:{uid}")
        with self._sessions() as session:
            stored = session.scalar(
                select(UserIdentity.password_hash).where(
                    UserIdentity.user_id == uid, UserIdentity.provider == "password"
                )
            )
        if not verify_password(current[:MAX_SAAS_PASSWORD], stored or _dummy_hash()):
            self._limiter.fail(client, f"change:{uid}")
            raise NotAuthenticatedError("The current password is not correct.")
        self._limiter.reset(client, f"change:{uid}")
        now = self._now()
        with transaction(self._sessions) as session:
            user = session.get(AppUser, uid)
            if user is None:
                raise NotAuthenticatedError("Sign in first.")
            self._set_password(session, user, new, now)
            _revoke(session, uid, now, keep=uuid.UUID(keep_session))
            audit(
                session,
                Actor(ActorKind.WEB, str(uid)),
                "account.password_changed",
                "user",
                str(uid),
            )
            mail = Mail(
                user.email,
                "Your password was changed",
                _text_changed(self._origin),
                "password_changed",
            )
        self._mail.send(mail)

    # ----------------------------------------------------------------- deletion

    def request_deletion(
        self, user_id: str, password: str, *, keep_session: str, client: str
    ) -> datetime:
        """API-AUTH-20: re-enter the password; the account is deleted after the grace
        period unless cancelled. Other sessions end. Returns when deletion happens."""
        uid = uuid.UUID(user_id)
        self._limiter.check(client, f"delete:{uid}")
        with self._sessions() as session:
            stored = session.scalar(
                select(UserIdentity.password_hash).where(
                    UserIdentity.user_id == uid, UserIdentity.provider == "password"
                )
            )
        if not verify_password(password[:MAX_SAAS_PASSWORD], stored or _dummy_hash()):
            self._limiter.fail(client, f"delete:{uid}")
            raise ReauthRequiredError("The password is not correct.")
        self._limiter.reset(client, f"delete:{uid}")
        now = self._now()
        with transaction(self._sessions) as session:
            user = session.get(AppUser, uid, with_for_update=True)
            if user is None:
                raise NotAuthenticatedError("Sign in first.")
            if user.role == "admin":
                raise DeletionRefusedError(
                    "An administrator account can't be deleted here. Hand over the role first."
                )
            if user.status != "deletion_requested":
                user.status, user.deleted_at = "deletion_requested", now
            when = (user.deleted_at or now) + DELETION_GRACE
            _revoke(session, uid, now, keep=uuid.UUID(keep_session))
            audit(session, Actor(ActorKind.WEB, str(uid)), "account.deletion_requested",
                  "user", str(uid), purge_after=when.isoformat())  # fmt: skip
            mail = Mail(user.email, "Your account will be deleted",
                        _text_deletion(self._origin, when), "deletion_requested")  # fmt: skip
        self._mail.send(mail)
        return when

    def cancel_deletion(self, user_id: str) -> None:
        """API-AUTH-21: keep the account (only during the grace period)."""
        uid = uuid.UUID(user_id)
        with transaction(self._sessions) as session:
            user = session.get(AppUser, uid, with_for_update=True)
            if user is None or user.status != "deletion_requested":
                raise ConflictError("No deletion is pending for this account.")
            user.status = "active" if user.email_verified_at else "pending_verification"
            user.deleted_at = None
            audit(session, Actor(ActorKind.WEB, str(uid)), "account.deletion_cancelled",
                  "user", str(uid))  # fmt: skip

    def purge_due(self, purge: Callable[[uuid.UUID], int]) -> list[str]:
        """Delete accounts whose grace period has ended; ``purge`` removes one user's
        data and returns the rows removed. Returns the purged user ids."""
        cutoff = self._now() - DELETION_GRACE
        with self._sessions() as session:
            due = list(session.scalars(
                select(AppUser.id).where(
                    AppUser.status == "deletion_requested", AppUser.deleted_at <= cutoff
                )
            ))  # fmt: skip
        done: list[str] = []
        for uid in due:
            purge(uid)
            done.append(str(uid))
        return done

    # ----------------------------------------------------------------- sessions

    def sessions(self, user_id: str, current: str) -> list[SessionItem]:
        """Live sessions of the user, newest first (API-AUTH-13)."""
        now = self._now()
        with self._sessions() as session:
            rows = session.scalars(
                select(WebSession)
                .where(
                    WebSession.user_id == uuid.UUID(user_id),
                    WebSession.revoked_at.is_(None),
                    WebSession.expires_at > now,
                )
                .order_by(WebSession.last_seen_at.desc())
            ).all()
        return [
            SessionItem(
                str(r.id),
                r.created_at,
                r.last_seen_at,
                r.expires_at,
                r.user_agent,
                str(r.id) == current,
            )
            for r in rows
        ]

    def revoke_session(self, user_id: str, session_id: str) -> None:
        """End one of the user's own sessions (API-AUTH-14); another user's is 404."""
        try:
            sid = uuid.UUID(session_id)
        except ValueError:
            raise NotFoundError("No such session.") from None
        uid = uuid.UUID(user_id)
        with transaction(self._sessions) as session:
            row = session.get(WebSession, sid)
            if row is None or row.user_id != uid or row.revoked_at is not None:
                raise NotFoundError("No such session.")
            row.revoked_at = self._now()
            audit(
                session,
                Actor(ActorKind.WEB, str(uid)),
                "account.session_revoked",
                "session",
                str(sid),
            )

    def can_sign_in(self, user_id: str) -> bool:
        """True while the account is active or awaiting verification (not suspended)."""
        with self._sessions() as session:
            status = session.scalar(select(AppUser.status).where(AppUser.id == uuid.UUID(user_id)))
        return status in SIGN_IN_STATUSES

    # ----------------------------------------------------------------- consents

    def consents(self, user_id: str) -> list[ConsentState]:
        """The latest choice per consent kind (PRIVACY_AND_CONSENT §3). A kind never
        recorded counts as not granted."""
        with self._sessions() as session:
            rows = session.scalars(
                select(UserConsent)
                .where(UserConsent.user_id == uuid.UUID(user_id))
                .order_by(UserConsent.kind, UserConsent.at.desc())
            ).all()
        latest: dict[str, UserConsent] = {}
        for r in rows:
            latest.setdefault(r.kind, r)
        out = []
        for kind in ("terms", "privacy", *OPTIONAL_CONSENTS):
            row = latest.get(kind)
            if row is None:
                out.append(ConsentState(kind, False, None, None))
            else:
                out.append(ConsentState(kind, row.granted, row.version, row.at))
        return out

    def has_consent(self, user_id: str, kind: str) -> bool:
        return any(c.kind == kind and c.granted for c in self.consents(user_id))

    def set_consent(
        self,
        user_id: str,
        kind: str,
        granted: bool,
        *,
        client: str | None = None,
        user_agent: str | None = None,
    ) -> ConsentState:
        """Grant or withdraw an optional consent (EB-034). Appends a row; the log is
        never edited. Terms and privacy change only through the legal flow."""
        if kind not in OPTIONAL_CONSENTS:
            raise ValidationFailedError("this consent cannot be changed here")
        now = self._now()
        uid = uuid.UUID(user_id)
        with transaction(self._sessions) as session:
            session.add(
                UserConsent(
                    user_id=uid,
                    kind=kind,
                    version=PRIVACY_VERSION,
                    granted=granted,
                    at=now,
                    ip_prefix=ip_prefix(client) if client else None,
                    user_agent=(user_agent or "")[:200] or None,
                )
            )
            audit(
                session,
                Actor(ActorKind.WEB, user_id),
                "account.consent_granted" if granted else "account.consent_withdrawn",
                "consent",
                kind,
            )
        return ConsentState(kind, granted, PRIVACY_VERSION, now)

    # ------------------------------------------------------------------ profile

    def me(self, user_id: str) -> AppUser:
        with self._sessions() as session:
            user = session.get(AppUser, uuid.UUID(user_id))
            if user is None:
                raise NotAuthenticatedError("Sign in first.")
            session.expunge(user)
            return user

    def update_profile(self, user_id: str, profile: Profile) -> AppUser:
        """Display name, timezone, country and locale (API-AUTH-12)."""
        clean = _clean_profile(profile)
        with transaction(self._sessions) as session:
            user = session.get(AppUser, uuid.UUID(user_id))
            if user is None:
                raise NotAuthenticatedError("Sign in first.")
            for field in ("display_name", "timezone", "country_code", "locale"):
                value = getattr(clean, field)
                if value is not None:
                    setattr(user, field, value)
            user.updated_at = self._now()
            audit(
                session, Actor(ActorKind.WEB, user_id), "account.profile_updated", "user", user_id
            )
            session.flush()
            session.expunge(user)
            return user

    # ------------------------------------------------------------------ helpers

    def _token(
        self, session: Session, user_id: uuid.UUID, purpose: str, ttl: timedelta, now: datetime
    ) -> str:
        """A new single-use token; older unused ones of the same purpose stop working."""
        session.execute(
            update(EmailToken)
            .where(
                EmailToken.user_id == user_id,
                EmailToken.purpose == purpose,
                EmailToken.used_at.is_(None),
            )
            .values(used_at=now)
        )
        token = secrets.token_urlsafe(32)
        session.add(
            EmailToken(
                user_id=user_id,
                purpose=purpose,
                token_hash=_sha(token),
                created_at=now,
                expires_at=now + ttl,
            )
        )
        return token

    def _use(self, session: Session, token: str, purpose: str, now: datetime) -> EmailToken:
        row = None
        if token and len(token) <= 100:
            row = session.scalar(
                select(EmailToken)
                .where(EmailToken.token_hash == _sha(token), EmailToken.purpose == purpose)
                .with_for_update()
            )
        if row is None or row.used_at is not None or row.expires_at <= now:
            raise TokenGoneError("This link has expired or was already used. Ask for a new one.")
        row.used_at = now
        return row

    def _set_password(self, session: Session, user: AppUser, password: str, now: datetime) -> None:
        problem = new_password_problem(password, saas=True)
        if problem:
            raise ValidationFailedError(problem)
        if password.strip().lower() == user.email.lower():
            raise ValidationFailedError("password must differ from the email address")
        hashed = hash_password(password)
        identity = session.scalar(
            select(UserIdentity).where(
                UserIdentity.user_id == user.id, UserIdentity.provider == "password"
            )
        )
        if identity is None:
            session.add(
                UserIdentity(
                    user_id=user.id, provider="password", subject=user.email, password_hash=hashed
                )
            )
        else:
            identity.password_hash = hashed
        user.updated_at = now

    def _throttle(self, key: str, limit: int) -> None:
        with self._sessions() as session:
            hits = session.scalar(
                select(func.count()).where(
                    AuthFailure.key == key, AuthFailure.at > self._now() - timedelta(hours=1)
                )
            )
        if (hits or 0) >= limit:
            raise RateLimitedError(3600)

    @staticmethod
    def _count(session: Session, key: str, now: datetime) -> None:
        """Count one attempt; rows older than an hour are no longer needed by anyone."""
        session.add(AuthFailure(key=key, at=now))
        session.execute(delete(AuthFailure).where(AuthFailure.at < now - timedelta(hours=1)))


def _revoke(
    session: Session, user_id: uuid.UUID, now: datetime, keep: uuid.UUID | None = None
) -> None:
    query = update(WebSession).where(WebSession.user_id == user_id, WebSession.revoked_at.is_(None))
    if keep is not None:
        query = query.where(WebSession.id != keep)
    session.execute(query.values(revoked_at=now))


def _clean_profile(profile: Profile) -> Profile:
    name = profile.display_name.strip()[:120] if profile.display_name else None
    if name is not None and not name.isprintable():
        raise ValidationFailedError("display name must be printable text")
    tz = profile.timezone
    if tz is not None:
        try:
            ZoneInfo(tz)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValidationFailedError("unknown timezone") from None
    country = profile.country_code.upper() if profile.country_code else None
    if country is not None and not re.fullmatch(r"[A-Z]{2}", country):
        raise ValidationFailedError("country must be a two-letter ISO code")
    locale = profile.locale
    if locale is not None and not re.fullmatch(r"[a-z]{2}(?:-[A-Z]{2})?", locale):
        raise ValidationFailedError("locale must look like en or en-IN")
    return Profile(name or None, tz, country, locale)


def _text_verify(origin: str, token: str) -> str:
    return (
        f"Confirm your email address to finish setting up your account:\n\n"
        f"{origin}/verify-email#token={token}\n\nThe link works once, for 24 hours. "
        "If you did not sign up, ignore this email."
    )


def _text_existing(origin: str) -> str:
    return (
        "Someone tried to create an account with this email address, which already has "
        f"one. If it was you, sign in or reset your password at {origin}/login. "
        "Otherwise you can ignore this email; nothing was changed."
    )


def _text_reset(origin: str, token: str) -> str:
    return (
        f"Reset your password with this link:\n\n{origin}/reset-password#token={token}\n\n"
        "The link works once, for one hour. If you did not ask for it, ignore this email: "
        "your password stays the same."
    )


def _text_changed(origin: str) -> str:
    return (
        "Your password was just changed and your other sessions were signed out. If this "
        f"was not you, reset your password now at {origin}/forgot-password."
    )


class ReauthRequiredError(AppError):
    """The action needs the password again (API-AUTH-20: 403 reauth_required)."""

    code = "reauth_required"


class DeletionRefusedError(ConflictError):
    code = "deletion_refused"


def _text_deletion(origin: str, when: datetime) -> str:
    return (
        f"You asked to delete your account. It will be deleted on {when:%d %b %Y}, with your "
        "profile, resumes, saved jobs and applications. To keep it, sign in before then at "
        f"{origin}/settings/account and choose Keep my account."
    )
