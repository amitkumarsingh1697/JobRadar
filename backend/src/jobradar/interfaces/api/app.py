"""The JobRadar web API (`/api/v1`) and the owner's web page (API_CONVENTIONS.md).

Every route except health and sign-in needs a session cookie. Every state-changing
request needs the CSRF header and a same-origin `Origin`. Responses carry strict
security headers. All business logic lives in the application services, so the web,
the CLI and (later) Telegram behave the same.
"""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import structlog
from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.auth import (
    AuthService,
    NotAuthenticatedError,
    RateLimitedError,
    SessionView,
)
from jobradar.application.errors import AppError, ConflictError, NotFoundError
from jobradar.bootstrap import Services

API = "/api/v1"
SESSION_COOKIE = "jr_session"
CSRF_COOKIE = "jr_csrf"
CSRF_HEADER = "x-csrf-token"
STATIC_DIR = Path(__file__).parent / "static"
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
    "not_found": 404,
    "conflict": 409,
    "run_already_active": 409,
    "validation_failed": 422,
    "rate_limited": 429,
}
log = structlog.get_logger(__name__)


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginIn(_Body):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class StatusIn(_Body):
    status: str = Field(min_length=1, max_length=20, pattern=r"^[a-z_]+$")
    note: str | None = Field(default=None, max_length=2000)
    follow_up_at: datetime | None = None


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def current_session(request: Request) -> SessionView:
    auth: AuthService = request.app.state.auth
    try:
        return auth.authenticate(request.cookies.get(SESSION_COOKIE))
    except NotAuthenticatedError as exc:
        raise ApiError(401, "not_authenticated", str(exc)) from exc


Owner = Annotated[SessionView, Depends(current_session)]


def create_app(services: Services) -> FastAPI:
    auth = services.auth
    settings = services.settings
    port = settings.api_port
    origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"}
    if settings.api_public_origin:
        origins.add(settings.api_public_origin.rstrip("/"))
    secure_cookie = (
        settings.cookie_secure
        if settings.cookie_secure is not None
        else settings.api_host not in ("127.0.0.1", "localhost", "::1")
    )

    app = FastAPI(
        title="JobRadar",
        version="0.4.0",
        docs_url=None,  # Swagger UI needs a CDN script, which the CSP forbids
        redoc_url=None,
        openapi_url=f"{API}/openapi.json",
    )
    app.state.auth = auth

    # ------------------------------------------------------------ middleware

    @app.middleware("http")
    async def guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = uuid.uuid4().hex[:16]
        request.state.request_id = request_id
        if request.method not in SAFE_METHODS and request.url.path.startswith(API):
            origin = request.headers.get("origin")
            cookie = request.cookies.get(CSRF_COOKIE, "")
            header = request.headers.get(CSRF_HEADER, "")
            if origin not in origins:
                response: Response = _error(403, "csrf_failed", "Origin not allowed.", request_id)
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

    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        status = _STATUS_FOR.get(exc.code)
        if status is None:
            status = 409 if isinstance(exc, ConflictError) else 400
        return _error(status, exc.code, str(exc) or exc.code, _rid(request))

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
    def readyz() -> JSONResponse:
        if not auth.ping():
            return _error(503, "dependency_unavailable", "Database unavailable.", "")
        return JSONResponse({"status": "ready"})

    # ------------------------------------------------------------------- auth

    @app.get(f"{API}/auth/csrf")
    def csrf(request: Request) -> JSONResponse:
        token = request.cookies.get(CSRF_COOKIE) or secrets.token_urlsafe(32)
        response = JSONResponse({"csrf_token": token, "owner_configured": auth.has_owner()})
        response.set_cookie(
            CSRF_COOKIE, token, httponly=False, secure=secure_cookie, samesite="strict", path="/"
        )
        return response

    @app.post(f"{API}/auth/session")
    def login(body: LoginIn, request: Request) -> JSONResponse:
        client = request.client.host if request.client else "unknown"
        result = auth.login(
            body.username,
            body.password,
            client_key=client,
            user_agent=request.headers.get("user-agent"),
        )
        response = JSONResponse({"session": jsonable_encoder(result.session)})
        response.set_cookie(
            SESSION_COOKIE,
            result.token,
            httponly=True,
            secure=secure_cookie,
            samesite="strict",
            path="/",
            max_age=30 * 24 * 3600,
        )
        # A new CSRF token for the new session.
        response.set_cookie(
            CSRF_COOKIE,
            secrets.token_urlsafe(32),
            httponly=False,
            secure=secure_cookie,
            samesite="strict",
            path="/",
        )
        return response

    @app.delete(f"{API}/auth/session")
    def logout(request: Request) -> JSONResponse:
        auth.logout(request.cookies.get(SESSION_COOKIE))
        response = JSONResponse({"signed_out": True})
        response.delete_cookie(SESSION_COOKIE, path="/")
        return response

    @app.get(f"{API}/auth/me")
    def me(session: Owner) -> dict[str, Any]:
        return {"session": jsonable_encoder(session)}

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
    ) -> dict[str, Any]:
        rows = services.runs.list_jobs(
            200 if q else limit, eligibility=eligibility or ["eligible", "uncertain"], sort=sort
        )
        if q:
            needle = q.casefold()
            rows = [j for j in rows if needle in f"{j.title} {j.company}".casefold()][:limit]
        return {"items": jsonable_encoder(rows), "next_cursor": None}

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
                "explanation": services.evaluation.explain(str(job_id)),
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

    @app.get(f"{API}/companies")
    def companies(
        session: Owner,
        status: Annotated[
            str | None,
            Query(
                pattern="^(approved|priority|watch|suggested|discovered_low|dormant|rejected|blocked)$"
            ),
        ] = "approved",
        limit: Annotated[int, Query(ge=1, le=500)] = 100,
    ) -> dict[str, Any]:
        items = services.discovery.list_companies(status, limit=limit)
        return {"items": jsonable_encoder(items)}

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

    # ------------------------------------------------------------------ page

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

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


def _rid(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def _safe(text: str) -> str:
    keep = "".join(ch if ch.isalnum() else "-" for ch in text)[:40]
    return "-".join(part for part in keep.split("-") if part) or "file"


def _enc(value: dict[str, Any]) -> dict[str, Any]:
    encoded: dict[str, Any] = jsonable_encoder(value)
    return encoded
