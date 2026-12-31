"""The JobRadar web API (`/api/v1`) and the owner's web page (API_CONVENTIONS.md).

Every route except health and sign-in needs a session cookie. Every state-changing
request needs the CSRF header and a same-origin `Origin`. Responses carry strict
security headers. All business logic lives in the application services, so the web,
the CLI and (later) Telegram behave the same.
"""

from __future__ import annotations

import json
import re
import secrets
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from datetime import time as dt_time
from decimal import Decimal
from html import escape
from pathlib import Path as FsPath
from typing import Annotated, Any, Literal

import structlog
from fastapi import (
    Body,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    Path,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from jobradar.application import capabilities, resume_assist
from jobradar.application.accounts import PRIVACY_VERSION, TERMS_VERSION, Consents, Profile
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.auth import (
    LoginResult,
    NotAuthenticatedError,
    RateLimitedError,
    SessionView,
)
from jobradar.application.errors import (
    AppError,
    ConflictError,
    NotFoundError,
    ValidationFailedError,
)
from jobradar.application.feed import grouping as feed_grouping
from jobradar.application.identity import IdentityProvider
from jobradar.application.notifications import CHANNELS as NOTIFY_CHANNELS
from jobradar.application.resumes import ResumeRejectedError
from jobradar.application.runs import JobFilters
from jobradar.application.schedules import PRESETS
from jobradar.bootstrap import Services
from jobradar.config.brand import brand_from
from jobradar.config.settings import Mode
from jobradar.domain import job_filter
from jobradar.infrastructure.crypto import DataKeyError
from jobradar.infrastructure.db.scope import set_request_scope
from jobradar.infrastructure.security.client import client_ip, parse_networks
from jobradar.infrastructure.telegram.client import TelegramError
from jobradar.interfaces.telegram.handlers import Action
from jobradar.interfaces.telegram.official import OfficialDispatcher

API = "/api/v1"
API2 = "/api/v2"
WEBHOOK_PREFIX = f"{API2}/telegram/webhook/"
WEBHOOK_MAX_BYTES = 1024 * 1024  # Telegram updates are far smaller
SESSION_COOKIE = "jr_session"
CSRF_COOKIE = "jr_csrf"
DEFAULT_PORT = 8765

# SaaS prefixes both with __Host- (AUTH review F-7): the browser then accepts them only
# Secure, for this host, on path "/", so a sibling subdomain cannot plant one.
HOST_PREFIX = "__Host-"


def cookie_names(saas: bool, port: int) -> tuple[str, str]:
    """Session and CSRF cookie names. Browsers share cookies across ports, so a second
    self-hosted instance on the same host (another port) gets its own names; otherwise
    signing in to one signs you out of the other. The default port keeps the plain names."""
    if saas:
        return f"{HOST_PREFIX}{SESSION_COOKIE}", f"{HOST_PREFIX}{CSRF_COOKIE}"
    suffix = "" if port == DEFAULT_PORT else f"_{port}"
    return f"{SESSION_COOKIE}{suffix}", f"{CSRF_COOKIE}{suffix}"


CSRF_HEADER = "x-csrf-token"
STATIC_DIR = FsPath(__file__).parent / "static"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
}
_STATUS_FOR = {
    "not_authenticated": 401,
    "forbidden": 403,
    "csrf_failed": 403,
    "reauth_required": 403,
    "not_found": 404,
    "not_available_in_mode": 404,
    "conflict": 409,
    "run_already_active": 409,
    "validation_failed": 422,
    "rate_limited": 429,
    "token_expired": 410,
    "telegram_setup_failed": 422,
    "gmail_setup_failed": 422,
    "quota_exceeded": 429,
    "stale_revision": 409,
}
log = structlog.get_logger(__name__)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginIn(_Body):
    """Self-hosted signs in with ``username``; SaaS with ``email`` (either is accepted)."""

    username: str | None = Field(default=None, min_length=1, max_length=64)
    email: str | None = Field(default=None, min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class SeenIn(_Body):
    job_ids: list[str] = Field(max_length=200)


class SavedSearchIn(_Body):
    name: str | None = Field(default=None, max_length=80)
    filters: dict[str, Any] | None = None
    grouping: dict[str, Any] | None = None
    alert_mode: str | None = Field(default=None, max_length=10)
    min_band: str | None = Field(default=None, max_length=10)
    channels: list[str] | None = Field(default=None, max_length=3)
    is_default: bool | None = None
    paused: bool | None = None
    role_focus: list[str] | None = Field(default=None, max_length=12)
    weights: dict[str, str] | None = None
    min_score: int | None = Field(default=None, ge=0, le=100)


class DeliverySettingIn(_Body):
    channel: Literal["telegram"]
    kind: Literal["instant_alert", "daily_digest", "weekly_digest", "application_reminder",
                  "source_issue", "account"]  # fmt: skip
    enabled: bool = True
    max_per_day: int | None = Field(default=None, ge=1, le=200)
    quiet_start: dt_time | None = None
    quiet_end: dt_time | None = None

    @model_validator(mode="after")
    def _quiet_pair(self) -> DeliverySettingIn:
        if (self.quiet_start is None) != (self.quiet_end is None):
            raise ValueError("give both a quiet-hours start and end, or neither")
        return self


class DeliverySettingsIn(_Body):
    items: list[DeliverySettingIn] = Field(min_length=1, max_length=20)


class RoundUpIn(_Body):
    enabled: bool | None = None
    every_hours: int | None = Field(default=None, ge=1, le=24)
    min_score: int | None = Field(default=None, ge=0, le=100)
    quiet_start: dt_time | None = None
    quiet_end: dt_time | None = None
    reminders: bool | None = None


class AiProviderIn(_Body):
    api_key: SecretStr | None = Field(default=None, max_length=500)
    model: str | None = Field(default=None, max_length=100)
    base_url: str | None = Field(default=None, max_length=300)
    monthly_token_limit: int | None = Field(default=None, ge=1_000, le=100_000_000)


class AiActiveIn(_Body):
    provider: str = Field(max_length=20)
    agreed: bool = False


class SourceIn(_Body):
    url: str = Field(min_length=1, max_length=1000)
    company: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=100)


class FeedIn(_Body):
    paused: bool


class OwnJobIn(_Body):
    """One job, by link or by its pasted text (then title and company are needed)."""

    url: str | None = Field(default=None, max_length=2000)
    company: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, max_length=300)
    location: str | None = Field(default=None, max_length=200)
    text: str | None = Field(default=None, max_length=60_000)


class ConsentIn(_Body):
    kind: str = Field(max_length=30)
    granted: bool


class ConsentsIn(_Body):
    terms: str = Field(min_length=1, max_length=40)
    privacy: str = Field(min_length=1, max_length=40)
    ai_processing: bool = False
    marketing: bool = False


class RegisterIn(_Body):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)
    consents: ConsentsIn
    display_name: str | None = Field(default=None, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)


class EmailIn(_Body):
    email: str = Field(min_length=1, max_length=254)


class EmailTokenIn(_Body):
    token: str = Field(min_length=1, max_length=100)


class ResetIn(_Body):
    token: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)


class DeleteAccountIn(_Body):
    password: str = Field(min_length=1, max_length=256)


class ChangePasswordIn(_Body):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ProfileIn(_Body):
    display_name: str | None = Field(default=None, max_length=120)
    timezone: str | None = Field(default=None, max_length=64)
    country_code: str | None = Field(default=None, min_length=2, max_length=2)
    locale: str | None = Field(default=None, max_length=10)


class StatusIn(_Body):
    status: str = Field(min_length=1, max_length=20, pattern=r"^[a-z_]+$")
    note: str | None = Field(default=None, max_length=2000)
    follow_up_at: datetime | None = None


class ProfilePatchIn(_Body):
    headline: str | None = Field(default=None, max_length=200)
    total_experience_months: int | None = Field(default=None, ge=0, le=720)
    relevant_experience_months: int | None = Field(default=None, ge=0, le=720)
    seniority_level: str | None = Field(default=None, max_length=20)
    leadership_level: str | None = Field(default=None, max_length=30)
    team_size_managed_max: int | None = Field(default=None, ge=0, le=10000)
    summary: str | None = Field(default=None, max_length=5000)


class EmailKindIn(_Body):
    kind: str = Field(max_length=30, pattern=r"^[a-z_]{2,30}$")


class VerdictIn(_Body):
    """Your own eligibility verdict on a job (JR-P1-01)."""

    verdict: str = Field(max_length=12)
    note: str | None = Field(default=None, max_length=500)


class DetailsIn(_Body):
    """Personal and application details (JR-P1-05). Types are checked by the service."""

    full_name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=120)
    country_code: str | None = Field(default=None, max_length=2)
    current_ctc_amount: Decimal | None = Field(default=None, gt=0, lt=Decimal("1e12"))
    current_ctc_currency: str | None = Field(default=None, max_length=3)
    current_ctc_period: str | None = Field(default=None, pattern=r"^(year|month)$")
    notice_period_days: int | None = Field(default=None, ge=0, le=365)
    notice_negotiable: bool | None = None
    cover_letter_text: str | None = Field(default=None, max_length=20000)


class LinkIn(_Body):
    label: str | None = Field(default=None, max_length=40)
    url: str = Field(min_length=1, max_length=300)


class LinksIn(_Body):
    links: list[LinkIn] = Field(max_length=10)


class FromResumeIn(_Body):
    resume_id: uuid.UUID | None = None


class SkillIn(_Body):
    name: str = Field(min_length=1, max_length=100)
    tier: Literal["primary", "secondary"] = "secondary"
    years: float | None = Field(default=None, ge=0, le=60)


class SkillPatchIn(_Body):
    tier: Literal["primary", "secondary"] | None = None
    years: float | None = Field(default=None, ge=0, le=60)


class SkillReviewIn(_Body):
    confirm: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    reject: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    confirm_high_confidence: bool = False


SECTION = r"^(experience|education|certifications|projects)$"
LEVEL = Literal["intern", "junior", "mid", "senior", "staff", "principal", "lead", "manager",
                "senior_manager", "director", "executive"]  # fmt: skip


class RoleAddIn(_Body):
    family: str = Field(pattern=r"^[a-z0-9_]{2,80}$")


class RolePatchIn(_Body):
    state: Literal["suggested", "approved", "rejected"] | None = None
    priority: int | None = Field(default=None, ge=1, le=20)
    seniority_min: LEVEL | None = None
    seniority_max: LEVEL | None = None
    custom_titles: list[Annotated[str, Field(max_length=120)]] | None = Field(
        default=None, max_length=20
    )
    excluded_titles: list[Annotated[str, Field(max_length=120)]] | None = Field(
        default=None, max_length=20
    )


class SourcePatchIn(_Body):
    refresh_minutes: int | None = Field(default=None, ge=30, le=7 * 24 * 60)
    status: Literal["paused", "retired", "active"] | None = None


class RunIn(_Body):
    sources: list[Annotated[str, Field(pattern=r"^[a-z0-9_]{1,40}$")]] | None = Field(
        default=None, max_length=50
    )


class GenerateIn(_Body):
    kind: str = Field(pattern=r"^(resume_in|resume_us|cover_letter)$")
    force: bool = False


class AssistIn(_Body):
    resume_id: uuid.UUID | None = None
    cover_letter_id: uuid.UUID | None = None


class AnswerIn(_Body):
    topic: str | None = Field(default=None, max_length=40)
    question: str | None = Field(default=None, max_length=500)
    answer: str = Field(min_length=1, max_length=5000)
    country_code: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")


class ApplicationEmailIn(_Body):
    to: str | None = Field(default=None, max_length=320)
    subject: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=10_000)


class PrepIn(_Body):
    resume_id: uuid.UUID | None = None
    cover_letter_id: uuid.UUID | None = None
    answers: dict[Annotated[str, Field(max_length=80)],
                  Annotated[str, Field(max_length=5000)] | None] | None = None  # fmt: skip
    email: ApplicationEmailIn | None = None


class ApproveIn(_Body):
    fingerprint: str = Field(pattern=r"^[0-9a-f]{16}$")


class SubmissionIn(_Body):
    applied_at: datetime | None = None
    via: str | None = Field(default=None, max_length=20)
    reference: str | None = Field(default=None, max_length=200)


class ReviewIn(_Body):
    reviewed: bool = True


class ScheduleIn(_Body):
    name: str = Field(min_length=1, max_length=80)
    kind: str = Field(pattern=r"^(pipeline|company_discovery)$")
    cron: str = Field(min_length=1, max_length=100)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    enabled: bool = True
    params: dict[str, Any] | None = None


class SchedulePatch(_Body):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    cron: str | None = Field(default=None, min_length=1, max_length=100)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    params: dict[str, Any] | None = None


class PreviewIn(_Body):
    cron: str = Field(min_length=1, max_length=100)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)


class PreferenceIn(_Body):
    path: str = Field(min_length=1, max_length=100, pattern=r"^[a-z0-9_]+(\.[a-z0-9_]+)*$")
    value: str = Field(max_length=2000)


class EmployerPrefIn(_Body):
    preference: str = Field(pattern="^(follow|exclude)$")
    reason: str | None = Field(default=None, max_length=200)


COMPANY_STATUS_RE = "(approved|priority|watch|suggested|discovered_low|dormant|rejected|blocked)"


class DecisionIn(_Body):
    status: str = Field(pattern=r"^(approved|priority|watch|rejected|blocked)$")
    reason: str | None = Field(default=None, max_length=40)
    note: str | None = Field(default=None, max_length=1000)


class BulkDecisionIn(DecisionIn):
    ids: list[str] = Field(min_length=1, max_length=200)


class TrackIn(_Body):
    status: str = Field(default="watch", pattern=r"^(approved|priority|watch)$")


class CompanyIn(_Body):
    url: str = Field(min_length=4, max_length=2000)
    name: str | None = Field(default=None, max_length=200)


class SuggestionIn(_Body):
    name: str = Field(min_length=1, max_length=200)
    url: str | None = Field(default=None, max_length=2000)
    note: str | None = Field(default=None, max_length=500)


class SuggestionDecisionIn(_Body):
    decision: Literal["accepted", "duplicate", "rejected"]
    employer_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class JobReportIn(_Body):
    kind: Literal["closed", "wrong_location", "wrong_salary", "wrong_employer", "duplicate",
                  "spam", "other"]  # fmt: skip
    note: str | None = Field(default=None, max_length=1000)


class DuplicateDecisionIn(_Body):
    decision: Literal["merge", "distinct"]
    keep: uuid.UUID | None = None


class EmployerMergeIn(_Body):
    decision: Literal["merge", "keep_separate"]
    keep: uuid.UUID | None = None


class ReportResolveIn(_Body):
    decision: Literal["confirmed", "rejected"]
    note: str | None = Field(default=None, max_length=500)


class TokenIn(_Body):
    token: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=256)
    rotate: bool = False


class PasswordIn(_Body):
    password: str = Field(min_length=1, max_length=256)


class GmailFiltersIn(_Body):
    senders: list[Annotated[str, Field(min_length=3, max_length=253)]] | None = Field(
        default=None, max_length=50
    )
    label: str | None = Field(default=None, max_length=100)
    clear_label: bool = False
    lookback_days: int | None = Field(default=None, ge=1, le=365)


class EmailAcceptIn(_Body):
    job_id: str | None = Field(default=None, min_length=6, max_length=36)
    status: str | None = Field(default=None, min_length=2, max_length=20)


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


async def current_session(request: Request) -> SessionView:
    """The signed-in session; the rest of the request runs as its user.

    Async on purpose: the user scope is a context variable, and only a value set in the
    request's own task reaches the endpoint (sync endpoints run in a copy of it).
    """
    identity: IdentityProvider = request.app.state.identity
    try:
        view = await run_in_threadpool(
            identity.authenticate, request.cookies.get(request.app.state.session_cookie)
        )
    except NotAuthenticatedError as exc:
        raise ApiError(401, "not_authenticated", str(exc)) from exc
    set_request_scope(view.user_id)
    cap = capabilities.for_api_path(request.url.path)
    if cap is not None and capabilities.needs_admin(cap, request.app.state.mode):
        role = await run_in_threadpool(request.app.state.role_of, view.user_id)
        if role != "admin":  # SaaS operations belong to the operator (DEC-10.5)
            raise ApiError(403, "forbidden", "Only an administrator can do this.")
    return view


Owner = Annotated[SessionView, Depends(current_session)]


def _uid(session: SessionView) -> str:
    if session.user_id is None:  # only before migration 0011 ran
        raise ApiError(409, "conflict", "Upgrade the database to use accounts.")
    return session.user_id


def _user(user: Any) -> dict[str, Any]:
    """The signed-in user's own account fields (never the password or internal flags)."""
    return {
        "id": str(user.id),
        "email": user.email,
        "email_verified": user.email_verified_at is not None,
        "status": user.status,
        # set while a deletion is pending (API-AUTH-21: it can still be cancelled)
        "deletion_requested_at": user.deleted_at if user.status == "deletion_requested" else None,
        "display_name": user.display_name,
        "timezone": user.timezone,
        "country_code": user.country_code,
        "locale": user.locale,
        "created_at": user.created_at,
    }


def create_app(services: Services) -> FastAPI:
    auth = services.auth
    settings = services.settings
    mode = settings.mode
    port = settings.api_port
    origins = {
        f"{scheme}://{host}:{port}"
        for scheme in ("http", "https")
        for host in ("127.0.0.1", "localhost", "[::1]")
    }
    if settings.api_public_origin:
        origins.add(settings.api_public_origin.rstrip("/"))
    saas = mode is Mode.SAAS
    secure_cookie = saas or (
        settings.cookie_secure
        if settings.cookie_secure is not None
        else settings.api_host not in ("127.0.0.1", "localhost", "::1")
    )
    session_cookie, csrf_cookie = cookie_names(saas, settings.api_port)
    # SaaS: Lax, so a link in an email opens signed in; CSRF tokens still guard writes.
    session_samesite: Literal["lax", "strict"] = "lax" if saas else "strict"
    trusted_proxies = parse_networks(settings.trusted_proxies)

    def client_of(request: Request) -> str:
        """The client's IP; X-Forwarded-For counts only from trusted proxies (F-5)."""
        return client_ip(
            request.client.host if request.client else None,
            request.headers.get("x-forwarded-for"),
            trusted_proxies,
        )

    brand = brand_from(settings)
    app = FastAPI(
        title=brand.name,
        version="0.4.0",
        docs_url=None,  # Swagger UI needs a CDN script, which the CSP forbids
        redoc_url=None,
        openapi_url=f"{API}/openapi.json",
    )
    app.state.auth = auth
    app.state.identity = services.identity
    app.state.session_cookie = session_cookie
    app.state.mode = mode

    def role_of(user_id: str | None) -> str | None:
        return services.accounts.me(user_id).role if user_id else None

    app.state.role_of = role_of

    # ------------------------------------------------------------ middleware

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        cap = capabilities.for_api_path(request.url.path)
        if cap is not None and not cap.offered_in(mode):
            # The edition boundary (EDITIONS.md): answered before anything else runs.
            response: Response = _error(
                404, "not_available_in_mode", f"{cap.title} is not available here.", request_id
            )
        elif (
            request.method == "POST"
            and request.url.path == f"{API}/resumes"
            and (problem := _upload_too_big(request.headers.get("content-length")))
        ):
            # Refused before the body is read: a resume is at most 5 MiB (API-RES-01).
            response = _error(problem[0], problem[1], problem[2], request_id)
        elif request.method == "POST" and request.url.path.startswith(WEBHOOK_PREFIX):
            # Telegram proves itself with the path secret and its secret header, not with
            # a browser's CSRF token (checked in the route).
            response = await call_next(request)
        elif request.method not in SAFE_METHODS and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            cookie = request.cookies.get(csrf_cookie, "")
            header = request.headers.get(CSRF_HEADER, "")
            if origin not in origins:
                response = _error(403, "csrf_failed", "Origin not allowed.", request_id)
            elif not cookie or not secrets.compare_digest(cookie, header):
                response = _error(403, "csrf_failed", "Missing or wrong CSRF token.", request_id)
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)
        if secure_cookie:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        response.headers["X-Request-Id"] = request_id
        return response

    # -------------------------------------------------------------- errors

    @app.exception_handler(ApiError)
    async def _api_error(request: Request, exc: ApiError) -> JSONResponse:
        return _error(exc.status, exc.code, exc.message, _rid(request))

    @app.exception_handler(RateLimitedError)
    async def _rate_limited(request: Request, exc: RateLimitedError) -> JSONResponse:
        response = _error(429, "rate_limited", str(exc), _rid(request))
        response.headers["Retry-After"] = str(exc.retry_after_s)
        return response

    @app.exception_handler(ResumeRejectedError)
    async def _resume_rejected(request: Request, exc: ResumeRejectedError) -> JSONResponse:
        if exc.reason == "too_large":
            return _error(413, "file_too_large", str(exc), _rid(request))
        if exc.reason == "bad_type":
            return _error(415, "unsupported_media_type", str(exc), _rid(request))
        return _error(422, "resume_rejected", str(exc), _rid(request), [{"reason": exc.reason}])

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        status = _STATUS_FOR.get(exc.code)
        if status is None:
            status = 409 if isinstance(exc, ConflictError) else 400
        return _error(status, exc.code, str(exc) or exc.code, _rid(request))

    @app.exception_handler(DataKeyError)
    async def _no_key(request: Request, exc: DataKeyError) -> JSONResponse:
        # Encrypted storage (resumes, tokens) needs the server's data key; say so plainly.
        log.error("api.data_key", request_id=_rid(request))
        return _error(
            503,
            "data_key_unavailable",
            "Encrypted storage isn't set up on this server. "
            "Run `jobradar secrets init` once, then try again.",
            _rid(request),
        )

    @app.exception_handler(RequestValidationError)
    async def _invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "loc": [str(p) for p in e.get("loc", ())],
                "code": e.get("type", "invalid"),
                "message": e.get("msg", "invalid"),
            }
            for e in exc.errors()[:20]
        ]
        return _error(
            422, "validation_failed", "One or more fields are invalid.", _rid(request), details
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "bad_request")
        return _error(exc.status_code, code, str(exc.detail), _rid(request))

    @app.exception_handler(Exception)
    async def _crash(request: Request, exc: Exception) -> JSONResponse:
        log.error("api.unhandled", error_type=type(exc).__name__, request_id=_rid(request))
        return _error(500, "internal_error", "Something went wrong.", _rid(request))

    # ------------------------------------------------------------ auth deps

    def actor(session: SessionView) -> Actor:
        return Actor(ActorKind.WEB, session.id)

    # ----------------------------------------------------------------- health

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    def readyz(request: Request) -> JSONResponse:
        """Ready = the database answers and its schema matches this code (no details)."""
        if not auth.ping():
            return _error(503, "dependency_unavailable", "Database unavailable.", _rid(request))
        schema = services.doctor.schema_state()
        if schema != "current":
            return _error(
                503, "dependency_unavailable", "Database schema is not current.", _rid(request)
            )
        return JSONResponse({"status": "ready", "checks": {"database": "ok", "schema": "current"}})

    # ------------------------------------------------------------------- auth

    @app.get(f"{API}/auth/csrf")
    def csrf(request: Request) -> JSONResponse:
        token = request.cookies.get(csrf_cookie) or secrets.token_urlsafe(32)
        # Public: the sign-in page needs the edition (username or email, sign-up links)
        # and, in SaaS, the Terms and Privacy versions a new account must accept.
        body: dict[str, Any] = {"csrf_token": token, "mode": mode.value}
        if saas:
            body["terms_version"], body["privacy_version"] = TERMS_VERSION, PRIVACY_VERSION
        else:  # first-run hint for the owner; SaaS does not reveal it (F-8)
            body["owner_configured"] = auth.has_owner()
        response = JSONResponse(body)
        response.set_cookie(
            csrf_cookie, token, httponly=False, secure=secure_cookie, samesite="strict", path="/"
        )
        return response

    def signed_in(result: LoginResult, status: int = 200) -> JSONResponse:
        response = JSONResponse({"session": jsonable_encoder(result.session)}, status)
        response.set_cookie(
            session_cookie,
            result.token,
            httponly=True,
            secure=secure_cookie,
            samesite=session_samesite,
            path="/",
            max_age=30 * 24 * 3600,
        )
        # A new CSRF token for the new session.
        response.set_cookie(
            csrf_cookie,
            secrets.token_urlsafe(32),
            httponly=False,
            secure=secure_cookie,
            samesite="strict",
            path="/",
        )
        return response

    @app.post(f"{API}/auth/session")
    def login(body: LoginIn, request: Request) -> JSONResponse:
        client = client_of(request)
        name = body.email or body.username
        if not name:
            raise ApiError(422, "validation_failed", "Enter your email address.")
        if saas:
            result = services.accounts.sign_in(
                name,
                body.password,
                client=client,
                user_agent=request.headers.get("user-agent"),
                previous_token=request.cookies.get(session_cookie),
            )
        else:
            result = auth.login(
                name,
                body.password,
                client_key=client,
                user_agent=request.headers.get("user-agent"),
                previous_token=request.cookies.get(session_cookie),
            )
        return signed_in(result)

    @app.delete(f"{API}/auth/session")
    def logout(request: Request) -> JSONResponse:
        auth.logout(request.cookies.get(session_cookie))
        response = JSONResponse({"signed_out": True})
        response.delete_cookie(session_cookie, path="/", secure=secure_cookie)
        # A fresh CSRF token, so the signed-out page shares nothing with the old session.
        response.set_cookie(
            csrf_cookie,
            secrets.token_urlsafe(32),
            httponly=False,
            secure=secure_cookie,
            samesite="strict",
            path="/",
        )
        return response

    # --------------------------------------------------------------- accounts
    # SaaS only (capability "accounts"); the guard answers 404 in the personal edition.
    accounts = services.accounts
    check_email = {
        "status": "verification_sent",
        "message": "If this email can be used, we have sent a verification link.",
    }

    @app.post(f"{API}/auth/register", status_code=202)
    def register(body: RegisterIn, request: Request) -> dict[str, str]:
        accounts.register(
            email=body.email,
            password=body.password,
            consents=Consents(**body.consents.model_dump()),
            client=client_of(request),
            display_name=body.display_name,
            timezone=body.timezone,
            country_code=body.country_code,
            user_agent=request.headers.get("user-agent"),
        )
        return check_email

    @app.post(f"{API}/auth/verify-email")
    def verify_email(body: EmailTokenIn) -> dict[str, Any]:
        accounts.verify_email(body.token)
        return {"verified": True}

    @app.post(f"{API}/auth/verify-email/resend", status_code=202)
    def resend_verification(session: Owner) -> dict[str, str]:
        accounts.resend_verification(_uid(session))
        return check_email

    @app.post(f"{API}/auth/password/forgot", status_code=202)
    def forgot_password(body: EmailIn, request: Request) -> dict[str, str]:
        accounts.forgot_password(body.email, client=client_of(request))
        return {
            "status": "reset_sent",
            "message": "If this email has an account, we have sent a reset link.",
        }

    @app.post(f"{API}/auth/password/reset")
    def reset_password(body: ResetIn) -> JSONResponse:
        accounts.reset_password(body.token, body.password)
        response = JSONResponse({"reset": True})
        response.delete_cookie(session_cookie, path="/", secure=secure_cookie)
        return response

    @app.post(f"{API}/auth/password/change")
    def change_password(body: ChangePasswordIn, request: Request, session: Owner) -> dict[str, Any]:
        accounts.change_password(
            _uid(session),
            body.current_password,
            body.new_password,
            keep_session=session.id,
            client=client_of(request),
        )
        return {"changed": True}

    @app.get(f"{API}/me")
    def me_account(session: Owner) -> dict[str, Any]:
        return {"user": _user(accounts.me(_uid(session)))}

    @app.patch(f"{API}/me")
    def update_me(body: ProfileIn, session: Owner) -> dict[str, Any]:
        user = accounts.update_profile(_uid(session), Profile(**body.model_dump()))
        return {"user": _user(user)}

    @app.get(f"{API}/me/sessions")
    def my_sessions(session: Owner) -> dict[str, Any]:
        return {"sessions": jsonable_encoder(accounts.sessions(_uid(session), session.id))}

    @app.get(f"{API}/me/consents")
    def my_consents(session: Owner) -> dict[str, Any]:
        chosen = None if saas else next((p for p in ai.view().providers if p.active), None)
        info = resume_assist.notice(
            mode,
            llm_enabled=settings.llm_enabled,
            llm_model=settings.llm_model,
            outside=(f"{chosen.name} ({chosen.model})", chosen.company) if chosen else None,
        )
        return {
            "consents": jsonable_encoder(accounts.consents(_uid(session))),
            "ai": jsonable_encoder(info),
        }

    @app.post(f"{API}/me/consents")
    def set_my_consent(body: ConsentIn, request: Request, session: Owner) -> dict[str, Any]:
        """API-AUTH-16: grant or withdraw an optional consent."""
        state = accounts.set_consent(
            _uid(session),
            body.kind,
            body.granted,
            client=client_of(request),
            user_agent=request.headers.get("user-agent"),
        )
        return {"consent": jsonable_encoder(state)}

    # ------------------------------------------------- your data (M5.1)

    @app.get(f"{API}/me/exports")
    def my_exports(session: Owner) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.account_data.list_exports())}

    @app.post(f"{API}/me/export", status_code=201)
    def request_export(session: Owner) -> dict[str, Any]:
        """API-AUTH-17: build an archive of everything you own (one an hour)."""
        view = services.account_data.request_export(actor(session))
        return {"export": jsonable_encoder(view)}

    @app.get(f"{API}/me/export/{{export_id}}/download")
    def download_export(session: Owner, export_id: Annotated[str, Path(max_length=36)]) -> Response:
        """API-AUTH-19: the archive, once, within 7 days (410 afterwards)."""
        name, data = services.account_data.download(actor(session), export_id)
        return Response(
            data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
            },
        )

    @app.delete(f"{API}/me", status_code=202)
    def delete_me(body: DeleteAccountIn, request: Request, session: Owner) -> dict[str, Any]:
        """API-AUTH-20: SaaS only; the account goes after a 14-day grace period."""
        if not saas:
            raise ApiError(
                404,
                "not_available_in_mode",
                "A personal install has no account to delete. Use `jobradar purge` instead.",
            )
        when = accounts.request_deletion(
            _uid(session), body.password, keep_session=session.id, client=client_of(request)
        )
        return {"deletion_requested": True, "purge_after": when}

    @app.post(f"{API}/me/deletion/cancel")
    def cancel_delete_me(session: Owner) -> dict[str, Any]:
        """API-AUTH-21: keep the account during the grace period."""
        if not saas:
            raise ApiError(404, "not_available_in_mode", "Not available in this edition.")
        accounts.cancel_deletion(_uid(session))
        return {"deletion_requested": False}

    # ---------------------------------------------- notifications (M5.2)

    @app.get(f"{API}/notifications")
    def notification_inbox(
        session: Owner,
        unread: bool = False,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
    ) -> dict[str, Any]:
        """API-NOTIF-01: newest first, with the unread count."""
        items, count = services.notifications.inbox(unread_only=unread, limit=limit)
        return {"items": jsonable_encoder(items), "unread": count}

    @app.post(f"{API}/notifications/read-all")
    def notifications_read_all(session: Owner) -> dict[str, Any]:
        return {"marked": services.notifications.mark_all_read()}

    @app.post(f"{API}/notifications/{{notification_id}}/read")
    def notification_read(
        session: Owner, notification_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """API-NOTIF-02."""
        services.notifications.mark_read(notification_id)
        return {"read": True}

    @app.get(f"{API}/preferences/notifications")
    def delivery_settings(session: Owner) -> dict[str, Any]:
        """API-PREF-04: per channel and kind, with quiet hours and a daily cap."""
        return {
            "items": jsonable_encoder(services.notifications.settings()),
            "channels": list(NOTIFY_CHANNELS),
        }

    @app.patch(f"{API}/preferences/notifications")
    def update_delivery_settings(body: DeliverySettingsIn, session: Owner) -> dict[str, Any]:
        """API-PREF-05."""
        saved = services.notifications.update_settings([i.model_dump() for i in body.items])
        return {"items": jsonable_encoder(saved), "channels": list(NOTIFY_CHANNELS)}

    @app.delete(f"{API}/me/sessions/{{session_id}}")
    def revoke_my_session(
        session: Owner, session_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        accounts.revoke_session(_uid(session), session_id)
        return {"revoked": True}

    # ------------------------------------------------- v2: search (M4.1)

    search = services.search
    ai = services.ai

    def _filters(request: Request, more: tuple[str, ...] = ()) -> job_filter.JobFilter:
        params: dict[str, list[str]] = {}
        for k, v in request.query_params.multi_items():
            params.setdefault(k, []).append(v)
        try:
            return job_filter.parse(params, ignore=("limit", "cursor", *more))
        except job_filter.FilterError as exc:
            raise ApiError(400, "invalid_filter", str(exc)) from exc

    def _page(page: Any) -> dict[str, Any]:
        return {
            "items": jsonable_encoder(page.items),
            "next_cursor": page.next_cursor,
            "applied_filters": jsonable_encoder(page.applied_filters),
        }

    @app.get(f"{API2}/jobs/search")
    def search_jobs(
        request: Request,
        session: Owner,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: Annotated[str | None, Query(max_length=200)] = None,
    ) -> dict[str, Any]:
        """API-JOB-04: open jobs with the user's match laid over them."""
        return _page(search.search(_filters(request), limit=limit, cursor=cursor))

    @app.get(f"{API2}/jobs/list")
    def list_jobs_v2(
        request: Request,
        session: Owner,
        sort: Annotated[str, Query(pattern="^(score|recent)$")] = "score",
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        cursor: Annotated[str | None, Query(max_length=200)] = None,
        search_id: Annotated[str | None, Query(max_length=36)] = None,
    ) -> dict[str, Any]:
        """The Jobs screen: every filter on the server, with the total (JR-P2-04).
        ``search_id``: score with that saved search's role focus and weights (JR-P2-01)."""
        found = search.listing(
            _filters(request, ("sort", "search_id")), sort=sort, limit=limit, cursor=cursor,
            lens=search.lens(search_id) if search_id else None,
        )  # fmt: skip
        return {**_page(found), "total": found.total}

    @app.get(f"{API2}/jobs/options")
    def job_filter_options(session: Owner) -> dict[str, Any]:
        """Countries, cities, skills and more that open jobs have, for the filter menus."""
        return {"options": search.options()}

    @app.get(f"{API2}/feed/sections")
    def feed_sections(session: Owner) -> dict[str, Any]:
        """API-JOB-01: "all" and the user's approved role families, with counts."""
        return {"sections": services.feed.sections()}

    @app.get(f"{API2}/feed")
    def feed(
        request: Request,
        session: Owner,
        group_by: Annotated[str | None, Query(max_length=20)] = None,
        then_by: Annotated[str | None, Query(max_length=20)] = None,
        group: Annotated[str | None, Query(max_length=120)] = None,
        subgroup: Annotated[str | None, Query(max_length=120)] = None,
        limit: Annotated[int, Query(ge=1, le=50)] = 5,
        cursor: Annotated[str | None, Query(max_length=200)] = None,
    ) -> dict[str, Any]:
        """API-JOB-02: the scored jobs, grouped on up to two dimensions."""
        f = _filters(request, ("group_by", "then_by", "group", "subgroup"))
        g = feed_grouping(group_by, then_by)
        result = services.feed.feed(
            f, g, group=group, subgroup=subgroup, limit=limit, cursor=cursor
        )
        return dict(jsonable_encoder(result))

    @app.get(f"{API2}/feed/facets")
    def feed_facets(request: Request, session: Owner) -> dict[str, Any]:
        """API-JOB-03: counts per facet value for the current filters."""
        return {"facets": services.feed.facets(_filters(request))}

    @app.get(f"{API2}/review")
    def review_queue(session: Owner) -> dict[str, Any]:
        """API-NOTIF-01 (PRD-UX-014): only what needs a human, in four categories."""
        return dict(jsonable_encoder(services.review.queue()))

    @app.get(f"{API2}/jobs/{{job_id}}")
    def job_detail_v2(
        session: Owner, job_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """API-JOB-05: header card, description, pay, skills, application and the
        match explanation (Match and Eligibility stay separate, DEC-10.9)."""
        view = search.detail(job_id)
        view["match_detail"] = services.matching.show(uuid.UUID(view["job_id"]))
        return dict(jsonable_encoder(view))

    @app.get(f"{API2}/jobs/{{job_id}}/postings")
    def job_postings(session: Owner, job_id: Annotated[str, Path(max_length=36)]) -> dict[str, Any]:
        """EB-074: every posting of this job, and possible duplicates with the reason."""
        return dict(jsonable_encoder(search.postings(job_id)))

    @app.get(f"{API2}/jobs/{{job_id}}/eligibility")
    def job_eligibility(
        session: Owner, job_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """JR-P1-01: why a job needs review: rules, missing facts, evidence, next step."""
        return dict(jsonable_encoder(services.eligibility_review.explain(job_id)))

    @app.put(f"{API2}/jobs/{{job_id}}/eligibility")
    def job_eligibility_set(
        body: VerdictIn, session: Owner, job_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        out = services.eligibility_review.decide(actor(session), job_id, body.verdict, body.note)
        return dict(jsonable_encoder(out))

    @app.delete(f"{API2}/jobs/{{job_id}}/eligibility")
    def job_eligibility_clear(
        session: Owner, job_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        return dict(jsonable_encoder(services.eligibility_review.undo(actor(session), job_id)))

    @app.post(f"{API2}/jobs/{{job_id}}/save")
    def save_job(session: Owner, job_id: Annotated[str, Path(max_length=36)]) -> dict[str, Any]:
        return search.set_state(job_id, "saved")

    @app.delete(f"{API2}/jobs/{{job_id}}/save")
    def unsave_job(session: Owner, job_id: Annotated[str, Path(max_length=36)]) -> dict[str, Any]:
        return search.clear_state(job_id, "saved")

    @app.post(f"{API2}/jobs/{{job_id}}/dismiss")
    def dismiss_job(session: Owner, job_id: Annotated[str, Path(max_length=36)]) -> dict[str, Any]:
        return search.set_state(job_id, "dismissed")

    @app.delete(f"{API2}/jobs/{{job_id}}/dismiss")
    def undismiss_job(
        session: Owner, job_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        return search.clear_state(job_id, "dismissed")

    @app.post(f"{API2}/feed/seen")
    def mark_seen(body: SeenIn, session: Owner) -> dict[str, Any]:
        return {"marked": search.mark_seen(body.job_ids)}

    @app.get(f"{API2}/saved-jobs")
    def saved_jobs(
        session: Owner,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        cursor: Annotated[str | None, Query(max_length=200)] = None,
    ) -> dict[str, Any]:
        return _page(search.saved_jobs(limit=limit, cursor=cursor))

    @app.get(f"{API2}/round-up")
    def round_up(session: Owner) -> dict[str, Any]:
        return {"round_up": jsonable_encoder(services.round_up.settings())}

    @app.patch(f"{API2}/round-up")
    def update_round_up(body: RoundUpIn, session: Owner) -> dict[str, Any]:
        sent = body.model_dump(exclude_unset=True)
        changes = {k: v for k, v in sent.items() if v is not None or k.startswith("quiet_")}
        return {"round_up": jsonable_encoder(services.round_up.update(changes))}

    @app.get(f"{API2}/round-up/preview")
    def round_up_preview(session: Owner) -> dict[str, Any]:
        """What the next round-up would say now. Sends nothing."""
        found = services.round_up.preview()
        return {"text": found.text if found else None}

    # ------------------------------------------------- which AI writes (JR-P2-05)

    @app.get(f"{API2}/ai")
    def ai_view(session: Owner) -> dict[str, Any]:
        return {"ai": jsonable_encoder(ai.view())}

    @app.post(f"{API2}/ai/active")
    def ai_use(body: AiActiveIn, session: Owner) -> dict[str, Any]:
        """Switch to a provider ("local" for the model on this computer)."""
        return {"ai": jsonable_encoder(ai.use(actor(session), body.provider, agreed=body.agreed))}

    @app.post(f"{API2}/sources/check")
    def source_check(body: SourceIn, session: Owner) -> dict[str, Any]:
        return {
            "check": jsonable_encoder(services.own_sources.check(body.url, company=body.company))
        }

    @app.post(f"{API2}/sources", status_code=201)
    def source_add(body: SourceIn, session: Owner) -> dict[str, Any]:
        found = services.own_sources.add(
            actor(session), body.url, name=body.name, company=body.company
        )
        return {"added": jsonable_encoder(found)}

    @app.get(f"{API2}/sources/feeds")
    def own_feeds(session: Owner) -> dict[str, Any]:
        return {"feeds": jsonable_encoder(services.own_sources.list_feeds())}

    @app.patch(f"{API2}/sources/feeds/{{feed_id}}")
    def own_feed_pause(
        body: FeedIn, session: Owner, feed_id: Annotated[str, Path(max_length=40)]
    ) -> dict[str, Any]:
        view = services.own_sources.set_paused(actor(session), feed_id, body.paused)
        return {"feed": jsonable_encoder(view)}

    @app.delete(f"{API2}/sources/feeds/{{feed_id}}")
    def own_feed_remove(
        session: Owner, feed_id: Annotated[str, Path(max_length=40)]
    ) -> dict[str, Any]:
        return {"removed": services.own_sources.remove(actor(session), feed_id)}

    @app.post(f"{API2}/sources/jobs", status_code=201)
    def own_job(body: OwnJobIn, session: Owner) -> dict[str, Any]:
        if body.text and body.text.strip():
            if not (body.title and body.title.strip() and body.company and body.company.strip()):
                raise ValidationFailedError("a pasted job needs its title and company")
            added = services.intake.from_text(
                actor(session), title=body.title, company=body.company, text=body.text,
                url=body.url or None, location=body.location or None,
            )  # fmt: skip
        elif body.url and body.url.strip():
            added = services.intake.from_url(
                actor(session), body.url, company=(body.company or "").strip() or None
            )
        else:
            raise ValidationFailedError("give a link or paste the job's text")
        return {"job": jsonable_encoder(added)}

    @app.put(f"{API2}/ai/providers/{{provider}}")
    def ai_save(
        body: AiProviderIn, session: Owner, provider: Annotated[str, Path(max_length=20)]
    ) -> dict[str, Any]:
        view = ai.save(
            actor(session),
            provider,
            api_key=body.api_key.get_secret_value() if body.api_key else None,
            model=body.model,
            base_url=body.base_url,
            monthly_token_limit=body.monthly_token_limit,
        )
        return {"provider": jsonable_encoder(view)}

    @app.delete(f"{API2}/ai/providers/{{provider}}")
    def ai_remove(session: Owner, provider: Annotated[str, Path(max_length=20)]) -> dict[str, Any]:
        return {"ai": jsonable_encoder(ai.remove(actor(session), provider))}

    @app.get(f"{API2}/ai/providers/{{provider}}/models")
    def ai_models(session: Owner, provider: Annotated[str, Path(max_length=20)]) -> dict[str, Any]:
        return {"models": ai.models(provider)}

    @app.post(f"{API2}/ai/providers/{{provider}}/test")
    def ai_test(session: Owner, provider: Annotated[str, Path(max_length=20)]) -> dict[str, Any]:
        """One tiny request with a fixed sentence; nothing about the owner is sent."""
        return {"result": jsonable_encoder(ai.test(actor(session), provider))}

    @app.get(f"{API2}/saved-searches")
    def list_saved_searches(session: Owner) -> dict[str, Any]:
        return {"saved_searches": jsonable_encoder(search.saved_searches())}

    @app.post(f"{API2}/saved-searches", status_code=201)
    def create_saved_search(body: SavedSearchIn, session: Owner) -> dict[str, Any]:
        data = body.model_dump(exclude_none=True)
        return {"saved_search": jsonable_encoder(search.create_saved_search(data))}

    @app.get(f"{API2}/saved-searches/{{search_id}}")
    def get_saved_search(
        session: Owner, search_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        return {"saved_search": jsonable_encoder(search.saved_search(search_id))}

    @app.patch(f"{API2}/saved-searches/{{search_id}}")
    def update_saved_search(
        body: SavedSearchIn, session: Owner, search_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        data = body.model_dump(exclude_unset=True)
        return {"saved_search": jsonable_encoder(search.update_saved_search(search_id, data))}

    @app.post(f"{API2}/saved-searches/{{search_id}}/duplicate", status_code=201)
    def duplicate_saved_search(
        session: Owner, search_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        return {"saved_search": jsonable_encoder(search.duplicate_saved_search(search_id))}

    @app.post(f"{API2}/saved-searches/{{search_id}}/run")
    def run_saved_search(
        session: Owner, search_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """How many jobs fit now, how many are new since the last run, and the best few."""
        return dict(jsonable_encoder(search.run_saved_search(search_id)))

    @app.delete(f"{API2}/saved-searches/{{search_id}}", status_code=204)
    def delete_saved_search(
        session: Owner, search_id: Annotated[str, Path(max_length=36)]
    ) -> Response:
        search.delete_saved_search(search_id)
        return Response(status_code=204)

    # ----------------------------------------------------------------- brand

    @app.get(f"{API}/brand")
    def brand_info() -> dict[str, Any]:
        """Public: the sign-in page shows the product name before anyone signs in."""
        return {"brand": brand.public()}

    @app.get(f"{API}/brand/logo")
    def brand_logo() -> Response:
        if brand.logo_path is None or brand.logo_type is None:
            raise ApiError(404, "not_found", "No custom logo is configured.")
        try:
            data = brand.logo_path.read_bytes()
        except OSError as exc:
            raise ApiError(404, "not_found", "The logo file cannot be read.") from exc
        return Response(data, media_type=brand.logo_type)

    @app.get(f"{API}/auth/me")
    def me(session: Owner) -> dict[str, Any]:
        return {
            "session": jsonable_encoder(session),
            "mode": mode.value,
            "brand": brand.public(),
            "match_source": services.settings.match_source,
            "capabilities": [
                {"key": c.key, "layer": c.layer.value}
                for c in capabilities.offered(
                    mode, admin=not saas or role_of(session.user_id) == "admin"
                )
            ],
        }

    # -------------------------------------------------------------- dashboard

    @app.get(f"{API}/dashboard/summary")
    def dashboard(session: Owner) -> dict[str, Any]:
        runs = services.runs.list_runs(1)
        top = services.runs.list_jobs(10, eligibility=["eligible"], sort="priority")
        apps = services.tracker.list(None, limit=500)
        by_status: dict[str, int] = {}
        for a in apps:
            by_status[a.status] = by_status.get(a.status, 0) + 1
        return _enc(
            {
                "last_run": runs[0] if runs else None,
                "top_jobs": top,
                "applications_by_status": by_status,
                "companies_by_status": services.discovery.counts_by_status(),
            }
        )

    # ------------------------------------------------------------------- jobs

    @app.get(f"{API}/jobs")
    def jobs(
        session: Owner,
        eligibility: Annotated[list[str] | None, Query()] = None,
        sort: Annotated[str, Query(pattern="^(priority|recent)$")] = "priority",
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        q: Annotated[str | None, Query(max_length=100)] = None,
        remote_type: Annotated[list[str] | None, Query(max_length=4)] = None,
        location: Annotated[list[str] | None, Query(max_length=6)] = None,
        posted_within_days: Annotated[int | None, Query(ge=1, le=365)] = None,
        first_seen_after: datetime | None = None,
        min_priority: Annotated[float | None, Query(ge=0, le=100)] = None,
        source: Annotated[
            list[Annotated[str, Query(pattern=r"^[a-z0-9_]{1,40}$")]] | None,
            Query(max_length=50),
        ] = None,
        status: Annotated[list[str] | None, Query(max_length=13)] = None,
        exclude_status: Annotated[list[str] | None, Query(max_length=13)] = None,
        company_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        filters = JobFilters(
            remote_types=tuple(remote_type or ()),
            locations=tuple(location or ()),
            posted_within_days=posted_within_days,
            first_seen_after=first_seen_after,
            min_priority=min_priority,
            sources=tuple(source or ()),
            statuses=tuple(status or ()),
            exclude_statuses=tuple(exclude_status or ()),
            company_id=str(company_id) if company_id else None,
        )
        rows = services.runs.list_jobs(
            500 if q else limit,
            eligibility=eligibility or ["eligible", "uncertain"],
            sort=sort,
            filters=filters,
        )
        if q:
            needle = q.casefold()
            rows = [j for j in rows if needle in f"{j.title} {j.company}".casefold()][:limit]
        return {"items": jsonable_encoder(rows), "next_cursor": None}

    @app.get(f"{API}/jobs/counts")
    def job_counts(session: Owner, since: datetime | None = None) -> dict[str, Any]:
        if since is not None and since.tzinfo is None:
            raise ApiError(422, "validation_failed", "since must include a timezone.")
        counts = jsonable_encoder(services.runs.job_counts(since))
        return {"counts": {**counts, "worth": search.worth_count()}}

    @app.get(f"{API}/jobs/{{job_id}}")
    def job(job_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        view = services.runs.get_job(str(job_id))
        try:
            application = services.tracker.get(str(job_id))
        except NotFoundError:
            application = None
        return _enc(
            {
                "job": view,
                "posting": services.runs.get_posting(str(job_id)),
                "explanation": services.evaluation.explain(str(job_id)),
                # What the match score means (None with JR_MATCH_SOURCE=v1 or not scored).
                "match": services.matching.explain(job_id),
                "application": application,
                "materials": services.materials.list_materials(str(job_id)),
            }
        )

    @app.post(f"{API}/jobs/{{job_id}}/status")
    def job_status(
        job_id: uuid.UUID,
        body: StatusIn,
        session: Owner,
        idempotency_key: Annotated[str | None, Query(max_length=64)] = None,
    ) -> dict[str, Any]:
        change = services.tracker.set_status(
            actor(session),
            str(job_id),
            body.status,
            note=body.note,
            follow_up_at=body.follow_up_at,
            idempotency_key=idempotency_key,
        )
        return _enc({"application": change.application, "changed": change.changed})

    @app.get(f"{API}/applications")
    def applications(
        session: Owner, status: Annotated[str | None, Query(max_length=20)] = None
    ) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.tracker.list(status))}

    # ------------------------------------------------------------- runs, etc.

    @app.get(f"{API}/runs")
    def runs(session: Owner, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.runs.list_runs(limit))}

    @app.get(f"{API}/runs/{{run_id}}")
    def run(run_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return {"run": jsonable_encoder(services.runs.get_run(str(run_id)))}

    @app.post(f"{API}/runs", status_code=202)
    def run_start(session: Owner, body: RunIn | None = None) -> dict[str, Any]:
        sources = body.sources if body else None
        run_id = services.worker.run_now(actor(session), "manual_web", sources)
        return {"run_id": run_id, "status": "queued"}

    @app.post(f"{API}/runs/{{run_id}}/cancel")
    def run_cancel(run_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        services.runs.request_cancel(actor(session), str(run_id))
        return {"run": jsonable_encoder(services.runs.get_run(str(run_id)))}

    @app.post(f"{API}/discovery/runs", status_code=202)
    def discovery_start(session: Owner) -> dict[str, Any]:
        return {"task": jsonable_encoder(services.worker.discover_now(actor(session)))}

    @app.get(f"{API}/tasks/{{task_id}}")
    def task(
        task_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")], session: Owner
    ) -> dict[str, Any]:
        return {"task": jsonable_encoder(services.worker.task(task_id))}

    @app.post(f"{API}/jobs/{{job_id}}/materials", status_code=202)
    def materials_generate(job_id: uuid.UUID, body: GenerateIn, session: Owner) -> dict[str, Any]:
        view = services.worker.generate(actor(session), str(job_id), body.kind, force=body.force)
        return {"task": jsonable_encoder(view)}

    @app.post(f"{API}/materials/{{material_id}}/review")
    def material_review(material_id: uuid.UUID, body: ReviewIn, session: Owner) -> dict[str, Any]:
        view = services.materials.mark_reviewed(actor(session), str(material_id), body.reviewed)
        return {"material": jsonable_encoder(view)}

    # --------------------------------------- saved answers, review and submission

    @app.get(f"{API2}/answers")
    def saved_answers(session: Owner) -> dict[str, Any]:
        return _enc(services.answers.overview())

    @app.post(f"{API2}/answers", status_code=201)
    def save_answer(body: AnswerIn, session: Owner) -> dict[str, Any]:
        return _enc({"answer": services.answers.save(actor(session), **body.model_dump())})

    @app.delete(f"{API2}/answers/{{answer_id}}", status_code=204)
    def remove_answer(answer_id: uuid.UUID, session: Owner) -> Response:
        services.answers.remove(actor(session), str(answer_id))
        return Response(status_code=204)

    @app.get(f"{API2}/jobs/{{job_id}}/application")
    def application_review(
        job_id: uuid.UUID, session: Owner, refresh: bool = False
    ) -> dict[str, Any]:
        return _enc({"review": services.apply_prep.review(str(job_id), refresh=refresh)})

    @app.patch(f"{API2}/jobs/{{job_id}}/application")
    def application_change(job_id: uuid.UUID, body: PrepIn, session: Owner) -> dict[str, Any]:
        changes = body.model_dump(mode="json", exclude_unset=True)
        return _enc({"review": services.apply_prep.update(actor(session), str(job_id), changes)})

    @app.post(f"{API2}/jobs/{{job_id}}/application/approve")
    def application_approve(job_id: uuid.UUID, body: ApproveIn, session: Owner) -> dict[str, Any]:
        view = services.apply_prep.approve(actor(session), str(job_id), body.fingerprint)
        return _enc({"review": view})

    @app.post(f"{API2}/jobs/{{job_id}}/application/draft")
    def application_draft(job_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return _enc({"review": services.apply_prep.save_draft(actor(session), str(job_id))})

    @app.post(f"{API2}/jobs/{{job_id}}/submission")
    def record_submission(job_id: uuid.UUID, body: SubmissionIn, session: Owner) -> dict[str, Any]:
        view = services.tracker.record_submission(
            actor(session), str(job_id), **body.model_dump(exclude_unset=True)
        )
        return _enc({"application": view})

    # ----------------------------------------------------------- apply assist

    @app.get(f"{API}/jobs/{{job_id}}/apply-assist")
    def assist_readiness(job_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return {"readiness": jsonable_encoder(services.apply_assist.readiness(str(job_id)))}

    @app.post(f"{API}/jobs/{{job_id}}/apply-assist", status_code=202)
    def assist_start(job_id: uuid.UUID, body: AssistIn, session: Owner) -> dict[str, Any]:
        view = services.apply_assist.start(
            actor(session),
            str(job_id),
            str(body.resume_id) if body.resume_id else None,
            str(body.cover_letter_id) if body.cover_letter_id else None,
        )
        return {"assist": jsonable_encoder(view)}

    @app.get(f"{API}/apply-assist")
    def assist_recent(
        session: Owner, limit: Annotated[int, Query(ge=1, le=100)] = 20
    ) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.apply_assist.recent(limit))}

    @app.get(f"{API}/apply-assist/{{assist_id}}")
    def assist_get(assist_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return {"assist": jsonable_encoder(services.apply_assist.get(str(assist_id)))}

    @app.post(f"{API}/apply-assist/{{assist_id}}/stop")
    def assist_stop(assist_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        view = services.apply_assist.stop(actor(session), str(assist_id))
        return {"assist": jsonable_encoder(view)}

    @app.get(f"{API}/apply-assist/{{assist_id}}/screenshot")
    def assist_screenshot(assist_id: uuid.UUID, session: Owner) -> FileResponse:
        return FileResponse(
            services.apply_assist.screenshot_path(str(assist_id)), media_type="image/png"
        )

    # -------------------------------------------------------------- schedules

    @app.get(f"{API}/schedules")
    def schedules(session: Owner) -> dict[str, Any]:
        return {
            "items": jsonable_encoder(services.schedules.all()),
            "presets": PRESETS,
            "scheduler_active": services.worker.is_leader,
        }

    @app.post(f"{API}/schedules", status_code=201)
    def schedule_create(body: ScheduleIn, session: Owner) -> dict[str, Any]:
        view = services.schedules.create(
            actor(session),
            body.name,
            body.kind,
            body.cron,
            timezone=body.timezone,
            enabled=body.enabled,
            params=body.params,
        )
        return {"schedule": jsonable_encoder(view)}

    @app.post(f"{API}/schedules/preview")
    def schedule_preview(body: PreviewIn, session: Owner) -> dict[str, Any]:
        fires = services.schedules.preview(body.cron, body.timezone)
        return {"next": jsonable_encoder(fires)}

    @app.get(f"{API}/schedules/{{schedule_id}}")
    def schedule(schedule_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        sid = str(schedule_id)
        return _enc(
            {
                "schedule": services.schedules.get(sid),
                "events": services.schedules.events(sid),
            }
        )

    @app.patch(f"{API}/schedules/{{schedule_id}}")
    def schedule_update(
        schedule_id: uuid.UUID, body: SchedulePatch, session: Owner
    ) -> dict[str, Any]:
        view = services.schedules.update(
            actor(session),
            str(schedule_id),
            name=body.name,
            cron=body.cron,
            timezone=body.timezone,
            params=body.params,
        )
        return {"schedule": jsonable_encoder(view)}

    @app.post(f"{API}/schedules/{{schedule_id}}/pause")
    def schedule_pause(schedule_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        view = services.schedules.set_enabled(actor(session), str(schedule_id), False)
        return {"schedule": jsonable_encoder(view)}

    @app.post(f"{API}/schedules/{{schedule_id}}/resume")
    def schedule_resume(schedule_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        view = services.schedules.set_enabled(actor(session), str(schedule_id), True)
        return {"schedule": jsonable_encoder(view)}

    @app.delete(f"{API}/schedules/{{schedule_id}}")
    def schedule_delete(schedule_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        services.schedules.delete(actor(session), str(schedule_id))
        return {"deleted": True}

    # ------------------------------------------------------------ preferences

    @app.get(f"{API}/preferences")
    def preferences(session: Owner) -> dict[str, Any]:
        view = services.preferences.current()
        return {
            "revision": view.revision,
            "created_at": jsonable_encoder(view.created_at),
            "preferences": view.prefs.model_dump(mode="json"),
            **services.search_prefs.all(),  # locations, search, employers (API-PREF-01)
        }

    @app.put(f"{API}/preferences/locations")
    def preference_locations(
        body: Annotated[list[dict[str, Any]], Body(max_length=30)], session: Owner
    ) -> dict[str, Any]:
        return {"items": services.search_prefs.put_locations(actor(session), body)}

    @app.patch(f"{API}/preferences/search")
    def preference_search(
        body: Annotated[dict[str, Any], Body(max_length=20)], session: Owner
    ) -> dict[str, Any]:
        return {"search": services.search_prefs.patch_search(actor(session), body)}

    @app.get(f"{API}/preferences/employers")
    def preference_employers(session: Owner) -> dict[str, Any]:
        return {"items": services.search_prefs.all()["employers"]}

    @app.put(f"{API}/preferences/employers/{{employer_id}}")
    def preference_employer_set(
        employer_id: uuid.UUID, body: EmployerPrefIn, session: Owner
    ) -> dict[str, Any]:
        row = services.search_prefs.set_employer(
            actor(session), str(employer_id), body.preference, body.reason
        )
        return {"employer": row}

    @app.delete(f"{API}/preferences/employers/{{employer_id}}", status_code=204)
    def preference_employer_clear(employer_id: uuid.UUID, session: Owner) -> Response:
        services.search_prefs.clear_employer(actor(session), str(employer_id))
        return Response(status_code=204)

    @app.get(f"{API}/countries")
    def countries(session: Owner) -> dict[str, Any]:
        return {"items": services.search_prefs.countries()}

    @app.patch(f"{API}/preferences")
    def preference_set(body: PreferenceIn, session: Owner) -> dict[str, Any]:
        view = services.preferences.set_value(actor(session), body.path, body.value)
        return {"revision": view.revision, "preferences": view.prefs.model_dump(mode="json")}

    # -------------------------------------------------------------- companies

    @app.get(f"{API}/companies")
    def companies(
        session: Owner,
        status: Annotated[
            str | None,
            Query(pattern=f"^{COMPANY_STATUS_RE}(,{COMPANY_STATUS_RE})*$", max_length=200),
        ] = "approved",
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
        q: Annotated[str | None, Query(max_length=100)] = None,
        tier: Annotated[int | None, Query(ge=1, le=3)] = None,
    ) -> dict[str, Any]:
        statuses = [s for s in (status or "").split(",") if s]
        page = services.discovery.page_companies(
            statuses, q=q, tier=tier, offset=offset, limit=limit
        )
        return {
            "items": jsonable_encoder(page.items),
            "total": page.total,
            "offset": page.offset,
            "limit": page.limit,
        }

    @app.post(f"{API}/companies/decisions")
    def company_decide_many(
        body: BulkDecisionIn,
        session: Owner,
        idempotency_key: Annotated[str | None, Query(max_length=64)] = None,
    ) -> dict[str, Any]:
        result = services.discovery.decide_many(
            actor(session),
            body.ids,
            body.status,
            reason=body.reason,
            note=body.note,
            idempotency_key=f"web:{idempotency_key}" if idempotency_key else None,
        )
        return {"result": jsonable_encoder(result)}

    @app.get(f"{API}/companies/directory")
    def company_directory(
        session: Owner,
        q: Annotated[str | None, Query(max_length=100)] = None,
        tier: Annotated[int | None, Query(ge=1, le=3)] = None,
        country: Annotated[str | None, Query(max_length=100)] = None,
        tracked: bool | None = None,
        offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        page = services.directory.directory(
            q=q, tier=tier, country=country, tracked=tracked, offset=offset, limit=limit
        )
        return {
            "items": jsonable_encoder(page.items),
            "total": page.total,
            "offset": page.offset,
            "limit": page.limit,
            "stats": jsonable_encoder(services.directory.stats()),
        }

    @app.post(f"{API}/companies/directory/{{qid}}/track")
    def company_track(
        qid: Annotated[str, Path(pattern=r"^Q[0-9]{1,18}$")], body: TrackIn, session: Owner
    ) -> dict[str, Any]:
        item = services.directory.track(actor(session), qid, body.status)
        return {"item": jsonable_encoder(item)}

    @app.post(f"{API}/companies", status_code=201)
    def company_add(body: CompanyIn, session: Owner) -> dict[str, Any]:
        item = services.discovery.add_seed(actor(session), body.url, name=body.name)
        return {"company": jsonable_encoder(item)}

    @app.get(f"{API}/companies/{{company_id}}")
    def company(company_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return {"company": jsonable_encoder(services.discovery.show(str(company_id)))}

    @app.post(f"{API}/companies/{{company_id}}/decision")
    def company_decide(
        company_id: uuid.UUID,
        body: DecisionIn,
        session: Owner,
        idempotency_key: Annotated[str | None, Query(max_length=64)] = None,
    ) -> dict[str, Any]:
        result = services.discovery.decide(
            actor(session),
            str(company_id),
            body.status,
            reason=body.reason,
            note=body.note,
            idempotency_key=f"web:{idempotency_key}" if idempotency_key else None,
        )
        return {"result": jsonable_encoder(result)}

    # --------------------------------------------------- Telegram integration

    def recheck(request: Request, password: str) -> None:
        client = client_of(request)
        try:
            auth.verify_owner_password(password, client_key=f"recheck:{client}")
        except NotAuthenticatedError as exc:
            raise ApiError(403, "password_incorrect", "The password is not correct.") from exc

    @app.get(f"{API}/integrations/telegram")
    def telegram_status(session: Owner) -> dict[str, Any]:
        return _enc(
            {
                "telegram": services.telegram.status(),
                "pending_claims": services.telegram.pending_claims(),
            }
        )

    @app.post(f"{API}/integrations/telegram/token")
    def telegram_token(body: TokenIn, request: Request, session: Owner) -> dict[str, Any]:
        recheck(request, body.password)
        view = services.telegram.set_token(actor(session), body.token, rotate=body.rotate)
        return {"telegram": jsonable_encoder(view)}

    @app.delete(f"{API}/integrations/telegram")
    def telegram_disconnect(session: Owner) -> dict[str, Any]:
        return {"telegram": jsonable_encoder(services.telegram.disconnect(actor(session)))}

    @app.post(f"{API}/integrations/telegram/pairing")
    def telegram_pairing(body: PasswordIn, request: Request, session: Owner) -> dict[str, Any]:
        recheck(request, body.password)
        return {"pairing": jsonable_encoder(services.telegram.issue_pairing(actor(session)))}

    @app.post(f"{API}/integrations/telegram/pairing/{{pairing_id}}/confirm")
    def telegram_confirm(pairing_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        link = services.telegram.confirm(actor(session), str(pairing_id))
        services.notifications.text(
            f"linked:{pairing_id}", f"✅ Linked to {brand.name}. Send /help to see what I can do."
        )
        return {"linked": jsonable_encoder(link)}

    @app.post(f"{API}/integrations/telegram/pairing/{{pairing_id}}/reject")
    def telegram_reject(pairing_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        services.telegram.reject(actor(session), str(pairing_id))
        return {"rejected": True}

    @app.post(f"{API}/integrations/telegram/unlink")
    def telegram_unlink(session: Owner) -> dict[str, Any]:
        return {"unlinked": services.telegram.unlink(actor(session))}

    @app.post(f"{API}/integrations/telegram/test")
    def telegram_test(session: Owner) -> dict[str, Any]:
        if services.telegram.linked() is None:
            raise ApiError(409, "conflict", "No Telegram account is linked yet.")
        services.notifications.text(
            f"test:{uuid.uuid4().hex[:8]}", f"🔔 Test message from {brand.name}."
        )
        return {"queued": True}

    # ------------------------------------------------------ Gmail (reading, and drafts)

    @app.get(f"{API}/integrations/gmail")
    def gmail_status(session: Owner) -> dict[str, Any]:
        return _enc({"gmail": services.gmail.status(), "accounts": services.gmail.accounts()})

    @app.put(f"{API}/integrations/gmail/filters")
    def gmail_filters(
        body: GmailFiltersIn, session: Owner, account_id: Annotated[int | None, Query(ge=1)] = None
    ) -> dict[str, Any]:
        view = services.gmail.set_filters(
            actor(session), account_id=account_id, senders=body.senders, label=body.label,
            clear_label=body.clear_label, lookback_days=body.lookback_days,
        )  # fmt: skip
        return _enc({"gmail": view})

    @app.delete(f"{API}/integrations/gmail")
    def gmail_disconnect(
        session: Owner, account_id: Annotated[int | None, Query(ge=1)] = None
    ) -> dict[str, Any]:
        return _enc({"gmail": services.gmail.disconnect(actor(session), account_id=account_id)})

    @app.post(f"{API}/integrations/gmail/sync", status_code=202)
    def gmail_sync(session: Owner) -> dict[str, Any]:
        if not services.gmail.is_connected():
            raise ApiError(409, "conflict", "Gmail is not connected.")
        return {"task": jsonable_encoder(services.worker.sync_mail_now(actor(session)))}

    @app.get(f"{API}/emails")
    def emails(
        session: Owner,
        kind: Annotated[str | None, Query(pattern=r"^[a-z_]{2,30}$")] = None,
        review: Annotated[str | None, Query(pattern=r"^(none|pending|accepted|dismissed)$")] = None,
        job_id: Annotated[str | None, Query(pattern=r"^[0-9a-f-]{6,36}$")] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        view: Annotated[str | None, Query(pattern=r"^(action|review|processed)$")] = None,
    ) -> dict[str, Any]:
        items = services.gmail.messages(
            kind=kind, review=review, job_id=job_id, limit=limit, view=view
        )
        return _enc({"emails": items})

    @app.get(f"{API}/emails/{{email_id}}")
    def email_one(email_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return _enc({"email": services.gmail.get(str(email_id))})

    @app.post(f"{API}/emails/{{email_id}}/accept")
    def email_accept(email_id: uuid.UUID, body: EmailAcceptIn, session: Owner) -> dict[str, Any]:
        view = services.gmail.accept(
            actor(session), str(email_id), job_ref=body.job_id, status=body.status
        )
        return _enc({"email": view})

    @app.post(f"{API}/emails/{{email_id}}/undo")
    def email_undo(email_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        """JR-P1-02: put the tracker back after an automatic update."""
        return _enc({"email": services.gmail.undo(actor(session), str(email_id))})

    @app.post(f"{API}/emails/{{email_id}}/kind")
    def email_kind(email_id: uuid.UUID, body: EmailKindIn, session: Owner) -> dict[str, Any]:
        return _enc({"email": services.gmail.set_kind(actor(session), str(email_id), body.kind)})

    @app.post(f"{API}/emails/{{email_id}}/done")
    def email_done(email_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return _enc({"email": services.gmail.mark_done(actor(session), str(email_id))})

    @app.delete(f"{API}/emails/{{email_id}}/done")
    def email_reopen(email_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        view = services.gmail.mark_done(actor(session), str(email_id), done=False)
        return _enc({"email": view})

    @app.post(f"{API}/emails/{{email_id}}/dismiss")
    def email_dismiss(email_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return _enc({"email": services.gmail.dismiss(actor(session), str(email_id))})

    @app.get(f"{API}/materials/{{material_id}}/download")
    def download(material_id: uuid.UUID, session: Owner) -> FileResponse:
        view = services.materials.show(str(material_id))
        if not view.path:
            raise ApiError(404, "not_found", "This material has no file.")
        root = (settings.data_dir / "materials").resolve()
        path = (settings.data_dir / view.path).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ApiError(404, "not_found", "File not found.")
        name = f"{_safe(view.company)}-{_safe(view.job_title)}-{view.kind}.docx"
        return FileResponse(
            path,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            filename=name,
        )

    # ------------------------------------------------- read-only catalogues

    @app.get(f"{API}/materials")
    def materials(
        session: Owner, limit: Annotated[int, Query(ge=1, le=500)] = 200
    ) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.materials.list_materials(None, limit=limit))}

    @app.get(f"{API}/profile")
    def profile(session: Owner) -> dict[str, Any]:
        return {"revisions": jsonable_encoder(services.materials.profiles())}

    # --------------------------------------------------------- source admin

    @app.get(f"{API}/admin/employer-sources")
    def admin_sources(
        session: Owner,
        status: Annotated[str | None, Query(pattern=r"^[a-z_]{2,20}$")] = None,
        health: Annotated[str | None, Query(pattern=r"^[a-z_]{2,20}$")] = None,
        provider: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,40}$")] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
        offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    ) -> dict[str, Any]:
        items, total = services.source_admin.list_sources(
            status=status, health=health, provider=provider, limit=limit, offset=offset
        )
        return {"items": jsonable_encoder(items), "total": total}

    @app.get(f"{API}/admin/employer-sources/{{source_id}}")
    def admin_source(source_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return _enc(services.source_admin.get_source(str(source_id)))

    @app.patch(f"{API}/admin/employer-sources/{{source_id}}")
    def admin_source_update(
        source_id: uuid.UUID, body: SourcePatchIn, session: Owner
    ) -> dict[str, Any]:
        row = services.source_admin.update(
            actor(session), str(source_id),
            refresh_minutes=body.refresh_minutes, status=body.status,
        )  # fmt: skip
        return {"source": jsonable_encoder(row)}

    @app.post(f"{API}/admin/employer-sources/{{source_id}}/refresh", status_code=202)
    def admin_source_refresh(source_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        task_id = services.source_admin.refresh(actor(session), str(source_id))
        services.worker.dispatch_collect()
        return {"task": jsonable_encoder(services.worker.task(task_id))}

    @app.get(f"{API}/admin/source-runs")
    def admin_source_runs(
        session: Owner,
        status: Annotated[str | None, Query(pattern=r"^[a-z_]{2,20}$")] = None,
        provider: Annotated[str | None, Query(pattern=r"^[a-z0-9_]{1,40}$")] = None,
        source_id: uuid.UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        items = services.source_admin.list_runs(
            status=status, provider=provider,
            source_id=str(source_id) if source_id else None, limit=limit,
        )  # fmt: skip
        return {"items": jsonable_encoder(items)}

    @app.get(f"{API}/admin/source-runs/{{run_id}}")
    def admin_source_run(run_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return {"run": jsonable_encoder(services.source_admin.get_run(str(run_id)))}

    @app.get(f"{API}/admin/source-health")
    def admin_source_health(session: Owner) -> dict[str, Any]:
        return _enc(services.source_admin.health())

    # ------------------------------------------------- operator screens (M5.4)

    @app.get(f"{API}/admin/overview")
    def admin_overview(session: Owner) -> dict[str, Any]:
        """SCR-25: users, the task queue and the daily maintenance jobs."""
        return jsonable_encoder(services.admin_ops.overview())  # type: ignore[no-any-return]

    @app.get(f"{API}/admin/tasks")
    def admin_tasks(
        session: Owner,
        status: Annotated[str | None, Query(pattern=r"^[a-z_]{2,12}$")] = None,
        kind: Annotated[str | None, Query(pattern=r"^[a-z0-9_.]{2,60}$")] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        """API-OPS-06: failed and dead tasks unless a status is given."""
        rows = services.admin_ops.tasks(status=status, kind=kind, limit=limit)
        return {"items": jsonable_encoder(rows)}

    @app.post(f"{API}/admin/tasks/{{task_id}}/retry")
    def admin_task_retry(
        session: Owner, task_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """API-OPS-07. The worker picks it up on its next tick."""
        row = services.admin_ops.retry(actor(session), task_id)
        return {"task": jsonable_encoder(row)}

    @app.post(f"{API}/admin/tasks/{{task_id}}/cancel")
    def admin_task_cancel(
        session: Owner, task_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """API-OPS-08."""
        return {"task": jsonable_encoder(services.admin_ops.cancel(actor(session), task_id))}

    @app.get(f"{API}/admin/audit-events")
    def admin_audit(
        session: Owner,
        action: Annotated[str | None, Query(pattern=r"^[a-z_.]{1,80}$")] = None,
        target_id: Annotated[str | None, Query(max_length=100)] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> dict[str, Any]:
        """API-OPS-09: newest first; reading is logged."""
        rows = services.admin_ops.audit_events(
            actor(session), action=action, target_id=target_id, limit=limit
        )
        return {"items": jsonable_encoder(rows)}

    @app.get(f"{API}/admin/users")
    def admin_users(
        session: Owner,
        status: Annotated[str | None, Query(pattern=r"^[a-z_]{2,30}$")] = None,
        email: Annotated[str | None, Query(max_length=120)] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> dict[str, Any]:
        rows = services.admin_ops.users(status=status, email=email, limit=limit)
        return {"items": jsonable_encoder(rows)}

    @app.get(f"{API}/admin/users/{{user_id}}/usage")
    def admin_user_usage(
        session: Owner, user_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """API-OPS-10: counters and plan only, no profile data."""
        return {"usage": jsonable_encoder(services.plans.usage(user_id))}

    @app.get(f"{API}/me/usage")
    def my_usage(session: Owner) -> dict[str, Any]:
        """API-AUTH-22 (SCR-23)."""
        return {"usage": jsonable_encoder(services.plans.usage())}

    @app.get(f"{API}/plans")
    def plans() -> dict[str, Any]:
        """API-AUTH-23: the plan every account is on, with its limits (public)."""
        return {"plans": [jsonable_encoder(services.plans.plan)]}

    @app.post(f"{API}/admin/users/{{user_id}}/suspend")
    def admin_user_suspend(
        session: Owner, user_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """API-OPS-15."""
        row = services.admin_ops.set_suspended(actor(session), user_id, True)
        return {"user": jsonable_encoder(row)}

    @app.post(f"{API}/admin/users/{{user_id}}/reinstate")
    def admin_user_reinstate(
        session: Owner, user_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        row = services.admin_ops.set_suspended(actor(session), user_id, False)
        return {"user": jsonable_encoder(row)}

    @app.get(f"{API}/admin/employer-suggestions")
    def admin_suggestions(
        session: Owner,
        status: Annotated[
            str, Query(pattern="^(pending|accepted|duplicate|rejected)$")
        ] = "pending",
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
    ) -> dict[str, Any]:
        """API-ADM-01: who sent a suggestion is never shown."""
        rows = services.contributions.suggestion_queue(status, limit)
        return {"items": jsonable_encoder(rows)}

    @app.post(f"{API}/admin/employer-suggestions/{{suggestion_id}}/decision")
    def admin_suggestion_decide(
        body: SuggestionDecisionIn,
        session: Owner,
        suggestion_id: Annotated[str, Path(max_length=36)],
    ) -> dict[str, Any]:
        """API-ADM-02."""
        row = services.contributions.decide_suggestion(
            actor(session), suggestion_id, body.decision,
            employer_id=str(body.employer_id) if body.employer_id else None, note=body.note,
        )  # fmt: skip
        return {"suggestion": jsonable_encoder(row)}

    @app.get(f"{API}/admin/job-reports")
    def admin_reports(
        session: Owner,
        status: Annotated[str, Query(pattern="^(open|confirmed|rejected)$")] = "open",
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
    ) -> dict[str, Any]:
        """API-OPS-11."""
        return {"items": jsonable_encoder(services.contributions.report_queue(status, limit))}

    @app.post(f"{API}/admin/job-reports/{{report_id}}/resolve")
    def admin_report_resolve(
        body: ReportResolveIn,
        session: Owner,
        report_id: Annotated[str, Path(max_length=36)],
    ) -> dict[str, Any]:
        """API-OPS-12."""
        row = services.contributions.resolve_report(
            actor(session), report_id, body.decision, note=body.note
        )
        return {"report": jsonable_encoder(row)}

    @app.get(f"{API}/admin/dedupe-candidates")
    def admin_duplicates(
        session: Owner,
        status: Annotated[str, Query(pattern="^(pending|merged|distinct)$")] = "pending",
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
    ) -> dict[str, Any]:
        """API-OPS-13: possible duplicate jobs, most similar first."""
        return {"items": jsonable_encoder(services.duplicates.queue(status, limit))}

    @app.post(f"{API}/admin/dedupe-candidates/{{candidate_id}}/decision")
    def admin_duplicate_decide(
        body: DuplicateDecisionIn,
        session: Owner,
        candidate_id: Annotated[str, Path(max_length=36)],
    ) -> dict[str, Any]:
        """API-OPS-14: merge (saves and applications follow the survivor) or distinct."""
        keep = str(body.keep) if body.keep else None
        row = services.duplicates.decide(actor(session), candidate_id, body.decision, keep=keep)
        return {"candidate": jsonable_encoder(row)}

    @app.post(f"{API}/admin/dedupe-candidates/{{candidate_id}}/split")
    def admin_duplicate_split(
        session: Owner, candidate_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """Undo a merge (PRD-JOB-007)."""
        return {
            "candidate": jsonable_encoder(services.duplicates.split(actor(session), candidate_id))
        }

    @app.get(f"{API}/admin/employer-merge-candidates")
    def admin_employer_merges(
        session: Owner,
        status: Annotated[str, Query(pattern="^(pending|merged|kept_separate)$")] = "pending",
    ) -> dict[str, Any]:
        """API-ADM-05 queue: employers that may be the same company."""
        return {"items": jsonable_encoder(services.discovery.merge_candidates(status))}

    @app.post(f"{API}/admin/employer-merge-candidates/{{candidate_id}}/decision")
    def admin_employer_merge(
        body: EmployerMergeIn,
        session: Owner,
        candidate_id: Annotated[str, Path(max_length=36)],
    ) -> dict[str, Any]:
        """API-ADM-05: merge two employers, or keep them apart."""
        keep = str(body.keep) if body.keep else None
        row = services.discovery.resolve_merge(
            actor(session), candidate_id, body.decision, keep=keep
        )
        return {"candidate": jsonable_encoder(row)}

    # ----------------------------------------------------- contributions (v2)

    # ------------------------------------------------- official bot (SaaS, EB-050)

    links = services.telegram_links
    official = OfficialDispatcher(links, brand.name, services.search)

    def perform(actions: list[Action]) -> None:
        factory = services.official_bot
        if factory is None or not actions:
            return
        api = factory()
        try:
            for action in actions:
                try:
                    if action.kind == "answer" and action.callback_id:
                        api.answer_callback(action.callback_id, action.text or None)
                    elif action.kind == "send":
                        api.send_message(action.chat_id, action.text, buttons=action.buttons)
                    elif action.kind == "edit" and action.message_id:
                        api.edit_message(
                            action.chat_id, action.message_id, action.text, buttons=action.buttons
                        )
                    elif action.kind == "leave":
                        api.leave_chat(action.chat_id)
                except TelegramError as exc:
                    log.warning("telegram.official_action_failed", kind=action.kind, code=exc.code)
        finally:
            api.close()

    @app.get(f"{API2}/me/telegram")
    def my_telegram(session: Owner) -> dict[str, Any]:
        """Settings → Telegram: is a chat connected (no Telegram ids)."""
        return {"telegram": jsonable_encoder(links.status())}

    @app.post(f"{API2}/me/telegram/link-token", status_code=201)
    def telegram_link_token(session: Owner) -> dict[str, Any]:
        """A single-use deep link, valid 10 minutes (DEC-05.3)."""
        token = links.issue(actor(session))
        return {"link": jsonable_encoder(token)}

    @app.delete(f"{API2}/me/telegram")
    def official_disconnect(session: Owner) -> dict[str, Any]:
        chat_id = links.unlink(actor(session))
        if chat_id is not None:
            perform(
                [
                    Action(
                        "send",
                        chat_id,
                        f"Disconnected from {brand.name}. This chat gets nothing more.",
                    )
                ]
            )
        return {"telegram": jsonable_encoder(links.status())}

    @app.post(f"{API2}/telegram/webhook/{{path_secret}}", include_in_schema=False)
    async def telegram_webhook(
        request: Request, path_secret: Annotated[str, Path(max_length=200)]
    ) -> Response:
        """Telegram calls this for every update (TELEGRAM_BOT_SPECIFICATION §3)."""
        expected_path = settings.telegram_webhook_path
        expected_secret = settings.telegram_webhook_secret
        if not links.available or expected_path is None or expected_secret is None:
            return _error(404, "not_found", "Not found.", _rid(request))
        header = request.headers.get("x-telegram-bot-api-secret-token", "")
        path_ok = secrets.compare_digest(
            path_secret.encode(), expected_path.get_secret_value().encode()
        )
        secret_ok = secrets.compare_digest(
            header.encode(), expected_secret.get_secret_value().encode()
        )
        if not (path_ok and secret_ok):
            return Response(status_code=401)
        if _too_long(request.headers.get("content-length"), WEBHOOK_MAX_BYTES):
            return Response(status_code=413)
        body = await request.body()
        if len(body) > WEBHOOK_MAX_BYTES:
            return Response(status_code=413)
        try:
            update = json.loads(body)
        except ValueError:
            return _error(400, "bad_request", "Not JSON.", _rid(request))
        update_id = update.get("update_id") if isinstance(update, dict) else None
        if not isinstance(update_id, int) or isinstance(update_id, bool):
            return _error(400, "bad_request", "Not a Telegram update.", _rid(request))

        def work() -> None:
            if not links.first_delivery(update_id):
                return  # Telegram retried an update we already handled
            actions, outcome = official.handle(update)
            perform(actions)
            links.processed(update_id, outcome)

        await run_in_threadpool(work)
        return JSONResponse({})

    @app.get(f"{API2}/employer-suggestions")
    def my_suggestions(session: Owner) -> dict[str, Any]:
        """API-EMP-06."""
        return {"items": jsonable_encoder(services.contributions.my_suggestions())}

    @app.post(f"{API2}/employer-suggestions", status_code=201)
    def suggest_employer(body: SuggestionIn, session: Owner) -> dict[str, Any]:
        """API-EMP-05."""
        row = services.contributions.suggest(body.name, body.url, body.note)
        return {"suggestion": jsonable_encoder(row)}

    @app.post(f"{API2}/jobs/{{job_id}}/reports", status_code=201)
    def report_job(
        body: JobReportIn, session: Owner, job_id: Annotated[str, Path(max_length=36)]
    ) -> dict[str, Any]:
        """API-JOB-12."""
        row = services.contributions.report_job(job_id, body.kind, body.note)
        return {"report": jsonable_encoder(row)}

    @app.get(f"{API2}/job-reports")
    def my_reports(session: Owner) -> dict[str, Any]:
        """The reports this person sent, with their outcome."""
        return {"items": jsonable_encoder(services.contributions.my_reports())}

    # --------------------------------------------------------- career profile

    @app.get(f"{API}/career/profile")
    def career_profile(session: Owner) -> dict[str, Any]:
        return {"profile": jsonable_encoder(services.career.profile())}

    @app.patch(f"{API}/career/profile")
    def career_update(
        body: ProfilePatchIn,
        session: Owner,
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^W?/?"?\d{1,9}"?$')],
    ) -> dict[str, Any]:
        expected = int(if_match.strip('W/"'))
        changes = body.model_dump(exclude_unset=True)
        if not changes:
            raise ApiError(422, "validation_failed", "Nothing to change.")
        profile = services.career.update(actor(session), expected, changes)
        return {"profile": jsonable_encoder(profile)}

    @app.get(f"{API}/career/details")
    def career_details(session: Owner) -> dict[str, Any]:
        return {"details": jsonable_encoder(services.profile_details.get())}

    @app.patch(f"{API}/career/details")
    def career_details_update(body: DetailsIn, session: Owner) -> dict[str, Any]:
        changes = body.model_dump(exclude_unset=True)
        if not changes:
            raise ApiError(422, "validation_failed", "Nothing to change.")
        details = services.profile_details.update(actor(session), changes)
        return {"details": jsonable_encoder(details)}

    @app.post(f"{API}/career/details/cover-letter")
    def career_cover_letter(session: Owner, file: Annotated[UploadFile, File()]) -> dict[str, Any]:
        data = file.file.read(UPLOAD_MAX + 1)
        if len(data) > UPLOAD_MAX:
            raise ApiError(413, "file_too_large", "The file is larger than 5 MB.")
        details = services.profile_details.cover_letter_from_file(actor(session), data)
        return {"details": jsonable_encoder(details)}

    @app.put(f"{API}/career/profile/links")
    def career_links(
        body: LinksIn,
        session: Owner,
        if_match: Annotated[str, Header(alias="If-Match", pattern=r'^W?/?"?\d{1,9}"?$')],
    ) -> dict[str, Any]:
        expected = int(if_match.strip('W/"'))
        links = [link.model_dump() for link in body.links]
        profile = services.career.set_links(actor(session), expected, links)
        return {"profile": jsonable_encoder(profile)}

    @app.post(f"{API}/career/profile/confirm")
    def career_confirm(session: Owner) -> dict[str, Any]:
        return {"profile": jsonable_encoder(services.career.confirm(actor(session)))}

    @app.post(f"{API}/career/profile/from-resume")
    def career_from_resume(body: FromResumeIn, session: Owner) -> dict[str, Any]:
        rid = str(body.resume_id) if body.resume_id else None
        result = services.career.apply_resume(actor(session), rid)
        return {"result": jsonable_encoder(result), "profile": jsonable_encoder(
            services.career.profile())}  # fmt: skip

    @app.get(f"{API}/career/profile/history")
    def career_history(session: Owner) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.career.history())}

    @app.get(f"{API}/career/profile/history/{{version}}")
    def career_version(
        version: Annotated[int, Path(ge=1, le=1_000_000)], session: Owner
    ) -> dict[str, Any]:
        return {"profile": jsonable_encoder(services.career.version_snapshot(version))}

    @app.get(f"{API}/career/skills")
    def career_skills(session: Owner) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.career.skills())}

    @app.post(f"{API}/career/skills", status_code=201)
    def career_skill_add(body: SkillIn, session: Owner) -> dict[str, Any]:
        row = services.career.add_skill(actor(session), body.name, tier=body.tier, years=body.years)
        return {"skill": jsonable_encoder(row)}

    @app.post(f"{API}/career/skills/review")
    def career_skills_review(body: SkillReviewIn, session: Owner) -> dict[str, Any]:
        done = services.career.review_skills(
            actor(session), confirm=[str(i) for i in body.confirm],
            reject=[str(i) for i in body.reject],
            confirm_high_confidence=body.confirm_high_confidence,
        )  # fmt: skip
        return {"result": done}

    @app.patch(f"{API}/career/skills/{{skill_row_id}}")
    def career_skill_edit(
        skill_row_id: uuid.UUID, body: SkillPatchIn, session: Owner
    ) -> dict[str, Any]:
        sent = body.model_dump(exclude_unset=True)
        row = services.career.edit_skill(
            actor(session), str(skill_row_id), tier=body.tier, years=body.years,
            clear_years="years" in sent and body.years is None,
        )  # fmt: skip
        return {"skill": jsonable_encoder(row)}

    @app.delete(f"{API}/career/skills/{{skill_row_id}}", status_code=204)
    def career_skill_remove(skill_row_id: uuid.UUID, session: Owner) -> Response:
        services.career.remove(actor(session), "skills", str(skill_row_id))
        return Response(status_code=204)

    @app.get(f"{API}/role-families")
    def role_families(session: Owner) -> dict[str, Any]:
        return {"items": services.roles.families()}

    @app.get(f"{API}/career/roles")
    def career_roles(session: Owner) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.roles.list_roles())}

    @app.post(f"{API}/career/roles/suggest")
    def career_roles_suggest(session: Owner) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.roles.suggest(actor(session)))}

    @app.post(f"{API}/career/roles", status_code=201)
    def career_role_add(body: RoleAddIn, session: Owner) -> dict[str, Any]:
        return {"role": jsonable_encoder(services.roles.add(actor(session), body.family))}

    @app.patch(f"{API}/career/roles/{{candidate_role_id}}")
    def career_role_update(
        candidate_role_id: uuid.UUID, body: RolePatchIn, session: Owner
    ) -> dict[str, Any]:
        sent = body.model_dump(exclude_unset=True)
        clear = frozenset(k for k in ("priority", "seniority_min", "seniority_max")
                          if k in sent and sent[k] is None)  # fmt: skip
        row = services.roles.update(
            actor(session), str(candidate_role_id), state=body.state, priority=body.priority,
            seniority_min=body.seniority_min, seniority_max=body.seniority_max,
            custom_titles=body.custom_titles, excluded_titles=body.excluded_titles, clear=clear,
        )  # fmt: skip
        return {"role": jsonable_encoder(row)}

    @app.get(f"{API}/career/search-strategy")
    def career_strategy(session: Owner) -> dict[str, Any]:
        return {"items": services.roles.strategies()}

    @app.post(f"{API}/career/{{section}}", status_code=201)
    def career_entry_add(
        section: Annotated[str, Path(pattern=SECTION)],
        body: Annotated[dict[str, Any], Body(max_length=20)],
        session: Owner,
    ) -> dict[str, Any]:
        row = services.career.add_entry(actor(session), section, body)
        return {"entry": jsonable_encoder(row)}

    @app.patch(f"{API}/career/{{section}}/{{entry_id}}")
    def career_entry_edit(
        section: Annotated[str, Path(pattern=SECTION)],
        entry_id: uuid.UUID,
        body: Annotated[dict[str, Any], Body(max_length=20)],
        session: Owner,
    ) -> dict[str, Any]:
        row = services.career.edit_entry(actor(session), section, str(entry_id), body)
        return {"entry": jsonable_encoder(row)}

    @app.delete(f"{API}/career/{{section}}/{{entry_id}}", status_code=204)
    def career_entry_remove(
        section: Annotated[str, Path(pattern=SECTION)], entry_id: uuid.UUID, session: Owner
    ) -> Response:
        services.career.remove(actor(session), section, str(entry_id))
        return Response(status_code=204)

    # ---------------------------------------------------------------- resumes

    @app.post(f"{API}/resumes", status_code=201)
    def resume_upload(
        session: Owner,
        file: Annotated[UploadFile, File()],
        label: Annotated[str | None, Form(max_length=80)] = None,
        make_primary: Annotated[bool | None, Form()] = None,
    ) -> dict[str, Any]:
        data = file.file.read(UPLOAD_MAX + 1)
        if len(data) > UPLOAD_MAX:
            raise ApiError(413, "file_too_large", "The file is larger than 5 MB.")
        result = services.resumes.upload(
            actor(session), data, file_name=file.filename, label=label,
            make_primary=make_primary,
        )  # fmt: skip
        return {"resume": jsonable_encoder(result.resume), "duplicate": result.duplicate}

    @app.get(f"{API}/resumes")
    def resumes(session: Owner) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.resumes.list_resumes())}

    @app.get(f"{API}/resumes/{{resume_id}}")
    def resume_get(resume_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return {"resume": jsonable_encoder(services.resumes.get(str(resume_id)))}

    @app.delete(f"{API}/resumes/{{resume_id}}", status_code=204)
    def resume_delete(resume_id: uuid.UUID, session: Owner) -> Response:
        services.resumes.delete(actor(session), str(resume_id))
        return Response(status_code=204)

    @app.post(f"{API}/resumes/{{resume_id}}/primary")
    def resume_primary(resume_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        view = services.resumes.set_primary(actor(session), str(resume_id))
        return {"resume": jsonable_encoder(view)}

    @app.post(f"{API}/resumes/{{resume_id}}/extract")
    def resume_extract(resume_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        view = services.resumes.extract_again(actor(session), str(resume_id))
        return {"resume": jsonable_encoder(view)}

    @app.get(f"{API}/resumes/{{resume_id}}/extraction")
    def resume_extraction(resume_id: uuid.UUID, session: Owner) -> dict[str, Any]:
        return _enc(services.resumes.extraction(str(resume_id)))

    @app.get(f"{API}/resumes/{{resume_id}}/file")
    def resume_file(resume_id: uuid.UUID, session: Owner) -> Response:
        view, data = services.resumes.original(str(resume_id))
        ext = {"application/pdf": "pdf", "text/plain": "txt"}.get(view.mime_type, "docx")
        name = f"{_safe(view.label)}.{ext}"
        return Response(
            data,
            media_type=view.mime_type,
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
            },
        )

    @app.get(f"{API}/sources")
    def sources(session: Owner) -> dict[str, Any]:
        return {"items": jsonable_encoder(services.sources.list_sources())}

    # ------------------------------------------------------------------ page

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    def page() -> HTMLResponse:
        # The one server-side substitution: the tab title carries the brand (escaped).
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        title = f"<title>{escape(brand.name)}</title>"
        return HTMLResponse(re.sub(r"<title>[^<]*</title>", lambda _: title, html, count=1))

    @app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
    def index() -> HTMLResponse:
        return page()

    # The web app routes in the browser (/jobs/<id>, /applications, ...): any other
    # page path gets the same page. API and static paths keep their own 404s.
    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def spa(path: str) -> HTMLResponse:
        first = path.split("/", 1)[0]
        if first in ("api", "static") or "." in path.rsplit("/", 1)[-1]:
            raise ApiError(404, "not_found", "Not found.")
        return page()

    return app


def _error(
    status: int,
    code: str,
    message: str,
    request_id: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    body: dict[str, Any] = {"code": code, "message": message, "request_id": request_id}
    if details:
        body["details"] = details
    return JSONResponse({"error": body}, status_code=status)


UPLOAD_MAX = 5 * 1024 * 1024
UPLOAD_BODY_MAX = UPLOAD_MAX + 64 * 1024  # the file plus multipart framing and the label


def _upload_too_big(content_length: str | None) -> tuple[int, str, str] | None:
    """Why an upload is refused before its body is read, or None."""
    if content_length is None or not content_length.isdigit():
        return 411, "length_required", "Send the upload with a Content-Length."
    if int(content_length) > UPLOAD_BODY_MAX:
        return 413, "file_too_large", "The file is larger than 5 MB."
    return None


def _rid(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def _safe(text: str) -> str:
    keep = "".join(ch if ch.isalnum() else "-" for ch in text)[:40]
    return "-".join(part for part in keep.split("-") if part) or "file"


def _enc(value: dict[str, Any]) -> dict[str, Any]:
    encoded: dict[str, Any] = jsonable_encoder(value)
    return encoded


def _too_long(content_length: str | None, limit: int) -> bool:
    return content_length is not None and content_length.isdigit() and int(content_length) > limit
