"""Web API: sign-in, sessions, CSRF/origin checks, security headers, reads and status writes."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.auth import (
    AuthService,
    FailureLimiter,
    hash_password,
    needs_rehash,
    verify_password,
)
from jobradar.application.errors import ValidationFailedError
from jobradar.bootstrap import Services, build_services
from jobradar.config.settings import Mode, Settings
from jobradar.infrastructure.db.models import AuditEvent, OwnerAccount, WebSession
from jobradar.interfaces.api.app import create_app
from tests.integration.people import wants_jobs_in

pytestmark = pytest.mark.integration
# SaaS cookies are Secure (and __Host- prefixed), so the SaaS leg talks https.
_SAAS = os.environ.get("JR_MODE") == "saas"
ORIGIN = f"{'https' if _SAAS else 'http'}://127.0.0.1:8765"
SESSION = f"{'__Host-' if _SAAS else ''}jr_session"
CSRF = f"{'__Host-' if _SAAS else ''}jr_csrf"
# SaaS signs in by email; the owner's account mirrors the username as <name>@localhost.
OWNER_LOGIN = "owner@localhost" if _SAAS else "owner"
SIGN_IN_FAILED = f"Sign-in failed. Check the {'email' if _SAAS else 'username'} and password."
CLI = Actor.cli()
PASSWORD = "correct horse battery"


@pytest.fixture
def svc(sessions: sessionmaker[Session], migrated: str, tmp_path: Path) -> Services:
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data", llm_enabled=False)  # type: ignore[arg-type]
    services = build_services(settings)
    services.sources.sync_registry()
    return services


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        yield c


def _csrf(client: TestClient) -> str:
    return str(client.get("/api/v1/auth/csrf").json()["csrf_token"])


def _headers(client: TestClient) -> dict[str, str]:
    token = client.cookies.get(CSRF)
    return {"Origin": str(client.base_url).rstrip("/"), "X-CSRF-Token": token or _csrf(client)}


def _login(client: TestClient, svc: Services) -> None:
    """Sign in as the owner. A SaaS app signs in by email (the owner is owner@localhost)."""
    svc.auth.set_password(CLI, "owner", PASSWORD)
    _csrf(client)
    name = "owner@localhost" if client.app.state.mode is Mode.SAAS else "owner"
    r = client.post(
        "/api/v1/auth/session",
        json={"username": name, "password": PASSWORD},
        headers=_headers(client),
    )
    assert r.status_code == 200, r.text


def _job(svc: Services) -> str:
    result = svc.intake.from_text(
        CLI,
        title="Senior Java Engineer",
        company="Acme",
        text="Hybrid role in Noida. 7+ years of experience with Java and Spring Boot.",
        location="Noida",
    )
    return str(result.job_id)


# ------------------------------------------------------------------ health, headers


def test_health_and_security_headers(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.json() == {"status": "ok"}
    assert client.get("/readyz").json() == {
        "status": "ready",
        "checks": {"database": "ok", "schema": "current"},
    }
    h = r.headers
    assert "default-src 'self'" in h["content-security-policy"]
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer"
    assert h["x-frame-options"] == "DENY"
    assert len(h["x-request-id"]) == 16
    assert ("strict-transport-security" in h) is _SAAS  # self-hosted: plain http here


def test_readiness_fails_when_schema_is_behind(
    client: TestClient, svc: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(svc.doctor, "_head", lambda: "9999_not_applied")
    r = client.get("/readyz")
    assert r.status_code == 503
    body = r.json()["error"]
    assert body["code"] == "dependency_unavailable" and "9999" not in body["message"]
    assert body["request_id"] == r.headers["x-request-id"]


def test_owner_page_and_assets_are_served(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200 and "<title>JobRadar</title>" in page.text
    assert "<script>" not in page.text  # no inline script (CSP)
    # The web app is the Vite build: hashed assets under /static/assets/, loaded from 'self'.
    assets = re.findall(r'(?:src|href)="(/static/[^"]+)"', page.text)
    assert any(a.startswith("/static/assets/") and a.endswith(".js") for a in assets)
    assert not re.search(r'(?:src|href)="(?:https?:)?//', page.text)  # nothing from a CDN
    for asset in assets:
        r = client.get(asset)
        assert r.status_code == 200, asset
    assert client.get("/static/../app.py").status_code == 404


# ------------------------------------------------------------------ sign-in


def test_everything_private_needs_a_session(client: TestClient) -> None:
    for path in ("/api/v1/jobs", "/api/v1/dashboard/summary", "/api/v1/runs", "/api/v1/auth/me"):
        r = client.get(path)
        assert r.status_code == 401, path
        assert r.json()["error"]["code"] == "not_authenticated"


def test_sign_in_sets_a_strict_http_only_cookie(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    cookie = next(c for c in client.cookies.jar if c.name == SESSION)
    assert cookie.has_nonstandard_attr("HttpOnly")
    assert len(cookie.value or "") >= 40
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    with svc.auth._sessions() as s:
        stored = s.scalars(select(WebSession.token_sha256)).all()
        assert cookie.value not in stored and len(stored) == 1  # only the hash is stored
        owner = s.get(OwnerAccount, 1)
        assert owner is not None and PASSWORD not in owner.password_hash


@pytest.mark.parametrize(
    ("username", "password"),
    [(OWNER_LOGIN, "wrong password!"), ("someone", PASSWORD), ("", "x"), (OWNER_LOGIN, "")],
)
def test_wrong_credentials_get_one_generic_answer(
    client: TestClient, svc: Services, username: str, password: str
) -> None:
    svc.auth.set_password(CLI, "owner", PASSWORD)
    r = client.post(
        "/api/v1/auth/session",
        json={"username": username, "password": password},
        headers=_headers(client),
    )
    assert r.status_code in (401, 422)
    if r.status_code == 401:
        assert r.json()["error"]["message"] == SIGN_IN_FAILED
    assert SESSION not in client.cookies


def test_sign_in_is_rate_limited(client: TestClient, svc: Services) -> None:
    svc.auth.set_password(CLI, "owner", PASSWORD)
    headers = _headers(client)
    for _ in range(5):
        client.post(
            "/api/v1/auth/session",
            json={"username": OWNER_LOGIN, "password": "nope nope nope"},
            headers=headers,
        )
    r = client.post(
        "/api/v1/auth/session",
        json={"username": OWNER_LOGIN, "password": PASSWORD},
        headers=headers,
    )
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0


def test_unknown_login_fields_are_refused(client: TestClient) -> None:
    r = client.post(
        "/api/v1/auth/session",
        json={"username": OWNER_LOGIN, "password": "x", "admin": True},
        headers=_headers(client),
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_failed"


def test_sign_out_ends_the_session(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    token = client.cookies.get(SESSION)
    assert client.delete("/api/v1/auth/session", headers=_headers(client)).status_code == 200
    client.cookies.set(SESSION, token or "")
    assert client.get("/api/v1/auth/me").status_code == 401


def test_sign_out_issues_a_fresh_csrf_token(client: TestClient, svc: Services) -> None:
    """Auth review F-3: nothing from the old session's CSRF token survives sign-out."""
    _login(client, svc)
    before = client.cookies.get(CSRF)
    r = client.delete("/api/v1/auth/session", headers=_headers(client))
    assert r.status_code == 200
    after = client.cookies.get(CSRF)
    assert after and after != before


def test_signing_in_again_revokes_the_session_the_browser_held(
    client: TestClient, svc: Services
) -> None:
    """Auth review F-2: a new sign-in leaves one live session per browser."""
    _login(client, svc)
    first = client.cookies.get(SESSION) or ""
    r = client.post(
        "/api/v1/auth/session",
        json={"username": OWNER_LOGIN, "password": PASSWORD},
        headers=_headers(client),
    )
    assert r.status_code == 200
    assert client.cookies.get(SESSION) != first
    with svc.auth._sessions() as s:
        live = s.scalars(select(WebSession).where(WebSession.revoked_at.is_(None))).all()
    assert len(live) == 1
    with pytest.raises(Exception, match="ended"):
        svc.auth.authenticate(first)


def test_old_password_hashes_are_upgraded_at_sign_in(svc: Services) -> None:
    """Auth review F-1: hashes made with the former scrypt cost still work and get upgraded."""
    import base64
    import hashlib

    salt = b"0123456789abcdef"
    digest = hashlib.scrypt(PASSWORD.encode(), salt=salt, n=2**16, r=8, p=1, maxmem=2**27)
    b64 = base64.urlsafe_b64encode
    old = f"scrypt$65536$8$1${b64(salt).decode()}${b64(digest).decode()}"
    assert needs_rehash(old) and not needs_rehash(hash_password("x" * 12))
    with svc.auth._sessions.begin() as s:
        s.add(OwnerAccount(id=1, username="owner", password_hash=old))
    svc.auth.login("owner", PASSWORD, client_key="t")
    with svc.auth._sessions() as s:
        stored = s.get(OwnerAccount, 1)
        assert stored is not None and stored.password_hash.startswith("scrypt$131072$8$1$")
    assert verify_password(PASSWORD, stored.password_hash)
    svc.auth.login("owner", PASSWORD, client_key="t")  # the upgraded hash signs in


@pytest.mark.parametrize("stored", ["", "bcrypt$x", "scrypt$abc$8$1$a$b", "scrypt$2$8$1$!!$!!"])
def test_malformed_stored_hashes_never_verify(stored: str) -> None:
    assert verify_password(PASSWORD, stored) is False
    assert needs_rehash(stored)


def test_changing_the_password_signs_everyone_out(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    svc.auth.set_password(CLI, "owner", "another long password")
    assert client.get("/api/v1/auth/me").status_code == 401


# ------------------------------------------------------------------ CSRF / origin


def test_writes_need_the_csrf_token_and_a_same_origin(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    job = _job(svc)
    body = {"status": "shortlisted"}
    url = f"/api/v1/jobs/{job}/status"
    token = client.cookies.get(CSRF) or ""
    cases = [
        {},  # nothing
        {"Origin": ORIGIN},  # no token
        {"Origin": ORIGIN, "X-CSRF-Token": "forged"},  # wrong token
        {"Origin": "https://evil.example", "X-CSRF-Token": token},  # other site
        {"X-CSRF-Token": token},  # no origin
    ]
    for headers in cases:
        r = client.post(url, json=body, headers=headers)
        assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed", headers
    ok = client.post(url, json=body, headers=_headers(client))
    assert ok.status_code == 200 and ok.json()["application"]["status"] == "shortlisted"


# ------------------------------------------------------------------ reads and writes


def test_jobs_dashboard_and_detail(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    wants_jobs_in(svc, "IN")
    job = _job(svc)
    jobs = client.get("/api/v1/jobs", params={"eligibility": "eligible"}).json()["items"]
    assert [j["id"] for j in jobs] == [job]
    assert client.get("/api/v1/jobs", params={"q": "acme"}).json()["items"][0]["id"] == job
    assert client.get("/api/v1/jobs", params={"q": "nothing like it"}).json()["items"] == []
    detail = client.get(f"/api/v1/jobs/{job}").json()
    assert detail["job"]["company"] == "Acme"
    assert detail["explanation"]["eligibility"] == "eligible"
    # One score: the detail, the list and the explanation of the match show the same one.
    assert detail["match"]["rank_score"] == detail["job"]["priority"] == jobs[0]["priority"]
    assert detail["match"]["band"] == detail["job"]["band"] == jobs[0]["band"]
    assert detail["application"]["status"] == "new" and detail["materials"] == []
    summary = client.get("/api/v1/dashboard/summary").json()
    assert summary["top_jobs"][0]["id"] == job
    assert client.get("/api/v1/runs").json()["items"] == []
    assert client.get("/api/v1/companies", params={"status": "approved"}).status_code == 200


@pytest.mark.personal
@pytest.mark.parametrize(
    ("path", "status", "code"),
    [
        ("/api/v1/jobs/not-a-uuid", 422, "validation_failed"),
        ("/api/v1/jobs/00000000-0000-0000-0000-000000000000", 404, "not_found"),
        ("/api/v1/jobs?sort=drop+table", 422, "validation_failed"),
        ("/api/v1/jobs?limit=100000", 422, "validation_failed"),
        ("/api/v1/jobs?eligibility=everything", 422, "validation_failed"),
        ("/api/v1/companies?status=x%27%3B--", 422, "validation_failed"),
        ("/api/v1/materials/00000000-0000-0000-0000-000000000000/download", 404, "not_found"),
        ("/api/v1/nothing-here", 404, "not_found"),
    ],
)
def test_bad_requests_get_the_error_envelope(
    client: TestClient, svc: Services, path: str, status: int, code: str
) -> None:
    _login(client, svc)
    r = client.get(path)
    assert r.status_code == status, r.text
    err = r.json()["error"]
    assert err["code"] == code and err["request_id"] == r.headers["x-request-id"]
    assert "Traceback" not in r.text and "sqlalchemy" not in r.text.lower()


def test_status_changes_are_validated_and_audited(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    job = _job(svc)
    url = f"/api/v1/jobs/{job}/status"
    bad = client.post(url, json={"status": "hired"}, headers=_headers(client))
    assert bad.status_code == 422 and "unknown status" in bad.json()["error"]["message"]
    injected = client.post(
        url, json={"status": "applied'; DROP TABLE job;--"}, headers=_headers(client)
    )
    assert injected.status_code == 422
    ok = client.post(url, json={"status": "applied", "note": "referral"}, headers=_headers(client))
    assert ok.json()["changed"] is True
    again = client.post(url, json={"status": "applied"}, headers=_headers(client))
    assert again.json()["changed"] is False
    apps = client.get("/api/v1/applications").json()["items"]
    assert apps[0]["status"] == "applied"
    with svc.auth._sessions() as s:
        actors = set(s.scalars(select(AuditEvent.actor_kind)).all())
        assert "web" in actors


@pytest.mark.personal
def test_material_download_stays_inside_the_materials_folder(
    client: TestClient, svc: Services, tmp_path: Path
) -> None:
    _login(client, svc)
    profile = (Path(__file__).parents[1] / "fixtures" / "claims" / "profile.yaml").read_text()
    view = svc.materials.import_profile(CLI, profile)
    svc.materials.approve_profile(CLI, view.revision)
    job = _job(svc)
    m = svc.materials.generate(CLI, job, "resume_in", tailor=False)
    r = client.get(f"/api/v1/materials/{m.id}/download")
    assert r.status_code == 200 and r.content[:2] == b"PK"  # a DOCX (zip)
    assert "attachment" in r.headers["content-disposition"]


# ------------------------------------------------------------------ service rules


def test_password_rules(svc: Services) -> None:
    with pytest.raises(ValidationFailedError):
        svc.auth.set_password(CLI, "owner", "short")
    with pytest.raises(ValidationFailedError):
        svc.auth.set_password(CLI, "ownerowner12", "OwnerOwner12")
    with pytest.raises(ValidationFailedError):
        svc.auth.set_password(Actor(ActorKind.WEB, "x"), "owner", PASSWORD)  # host shell only
    svc.auth.set_password(CLI, "owner", PASSWORD)
    with svc.auth._sessions() as s:
        owner = s.get(OwnerAccount, 1)
        assert owner is not None and verify_password(PASSWORD, owner.password_hash)
        assert not verify_password("wrong", owner.password_hash)


def test_sessions_expire_when_idle(sessions: sessionmaker[Session], svc: Services) -> None:
    svc.auth.set_password(CLI, "owner", PASSWORD)
    clock = [datetime(2026, 12, 1, tzinfo=UTC)]
    auth = AuthService(sessions, now=lambda: clock[0])
    token = auth.login("owner", PASSWORD, client_key="t").token
    auth.authenticate(token)
    clock[0] += timedelta(days=8)
    with pytest.raises(Exception, match="ended"):
        auth.authenticate(token)


def test_failure_limiter_windows() -> None:
    now = [0.0]
    limiter = FailureLimiter(
        per_key=2, per_key_window_s=10, global_max=3, global_window_s=100, clock=lambda: now[0]
    )
    limiter.fail("a")
    limiter.fail("a")
    with pytest.raises(Exception, match="Too many"):
        limiter.check("a")
    limiter.check("b")  # another client is not blocked yet
    now[0] = 11
    limiter.check("a")  # window passed
    limiter.fail("b")
    with pytest.raises(Exception, match="Too many"):
        limiter.check("c")  # global cap: 3 failures in 100 s


def test_jobs_api_lists_each_posting_on_its_own(client: TestClient, svc: Services) -> None:
    """TC-DEDUP-08: the v1 grouping is retired; old fields stay, empty."""
    _login(client, svc)
    ids = []
    for city in ("Berlin", "London"):
        r = svc.intake.from_text(
            CLI,
            title="Staff Engineer",
            company="Wrike",
            text=f"Hybrid role in {city}. 7+ years of experience with Java and Spring Boot.",
            location=city,
            url=f"https://example.com/wrike/{city}",
        )
        ids.append(str(r.job_id))
    items = client.get(
        "/api/v1/jobs", params={"eligibility": ["eligible", "uncertain", "rejected", "unevaluated"]}
    ).json()["items"]
    assert {i["id"] for i in items} == set(ids)
    for row in items:
        assert row["similar_ids"] == [] and row["other_postings"] == []
        assert row["other_postings_total"] == 0 and row["also_posted"] == 0
    detail = client.get(f"/api/v1/jobs/{ids[1]}").json()["job"]
    assert detail["id"] == ids[1] and detail["also_posted"] == 0


def test_missing_data_key_is_a_clear_503(
    client: TestClient, svc: Services, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jobradar.infrastructure.crypto import DataKeyError

    def _no_key(*args: object, **kwargs: object) -> None:
        raise DataKeyError("no data key yet: run `jobradar secrets init` once on this machine")

    _login(client, svc)
    monkeypatch.setattr(svc.resumes, "upload", _no_key)
    r = client.post(
        "/api/v1/resumes",
        files={"file": ("cv.txt", b"Java engineer", "text/plain")},
        headers=_headers(client),
    )
    assert r.status_code == 503
    assert r.json()["error"]["code"] == "data_key_unavailable"
    assert "secrets init" in r.json()["error"]["message"]


def test_owner_sees_consents_and_the_ai_reader(client: TestClient, svc: Services) -> None:
    """EB-034: the Account page names the AI reader; the owner's consent can change."""
    _login(client, svc)
    got = client.get("/api/v1/me/consents")
    assert got.status_code == 200, got.text
    ai = got.json()["ai"]
    assert ai["available"] is False  # llm_enabled=False here; SaaS has no provider yet
    put = client.post(
        "/api/v1/me/consents", json={"kind": "marketing", "granted": True}, headers=_headers(client)
    )
    assert put.status_code == 200
    kinds = {c["kind"]: c["granted"] for c in client.get("/api/v1/me/consents").json()["consents"]}
    assert kinds["marketing"] is True
