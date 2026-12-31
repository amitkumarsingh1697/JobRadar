"""Web API additions for the Discover screen: posting text, list filters, quick-view
counts, read-only catalogues and browser routes for the web app."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.bootstrap import Services, build_services
from jobradar.config.settings import Mode, Settings
from jobradar.infrastructure.db.models import Job
from jobradar.interfaces.api.app import create_app
from tests.integration.people import wants_jobs_in
from tests.integration.test_api import ORIGIN

pytestmark = pytest.mark.integration

CLI = Actor.cli()
PASSWORD = "correct horse battery"


@pytest.fixture
def svc(sessions: sessionmaker[Session], migrated: str, tmp_path: Path) -> Services:
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data", llm_enabled=False)  # type: ignore[arg-type]
    services = build_services(settings)
    services.sources.sync_registry()
    return services


def _csrf_cookie(c: TestClient) -> str:
    # Personal-edition tests run self-hosted (jr_csrf) even in the SaaS leg (__Host-jr_csrf).
    return c.cookies.get("jr_csrf") or c.cookies.get("__Host-jr_csrf") or ""


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        svc.auth.set_password(CLI, "owner", PASSWORD)
        c.get("/api/v1/auth/csrf")
        r = c.post(
            "/api/v1/auth/session",
            json={
                "username": "owner@localhost" if c.app.state.mode is Mode.SAAS else "owner",
                "password": PASSWORD,
            },
            headers={"Origin": ORIGIN, "X-CSRF-Token": _csrf_cookie(c)},
        )
        assert r.status_code == 200
        yield c


def _headers(client: TestClient) -> dict[str, str]:
    return {"Origin": ORIGIN, "X-CSRF-Token": _csrf_cookie(client)}


def _job(svc: Services, title: str, company: str, text: str, location: str) -> str:
    return str(
        svc.intake.from_text(CLI, title=title, company=company, text=text, location=location).job_id
    )


@pytest.fixture
def two_jobs(svc: Services) -> tuple[str, str]:
    wants_jobs_in(svc, "IN")
    noida = _job(
        svc,
        "Senior Java Engineer",
        "Acme",
        "Hybrid role in Noida. 7+ years of experience with Java and Spring Boot.",
        "Noida",
    )
    pune = _job(
        svc,
        "Staff Backend Engineer",
        "Globex",
        "Onsite in Pune, India. 8+ years of experience with Java and Kafka.",
        "Pune, India",
    )
    return noida, pune


def _ids(client: TestClient, **params: object) -> set[str]:
    r = client.get("/api/v1/jobs", params=params)  # type: ignore[arg-type]
    assert r.status_code == 200, r.text
    return {j["id"] for j in r.json()["items"]}


def test_job_detail_includes_the_posting(client: TestClient, two_jobs: tuple[str, str]) -> None:
    noida, _ = two_jobs
    detail = client.get(f"/api/v1/jobs/{noida}").json()
    posting = detail["posting"]
    assert "Spring Boot" in posting["description"]
    assert posting["experience_min"] == 7.0
    assert detail["job"]["application_status"] in (None, "new")  # intake: not tracked yet


def test_list_rows_carry_status_and_experience(
    client: TestClient, two_jobs: tuple[str, str]
) -> None:
    items = client.get("/api/v1/jobs").json()["items"]
    row = next(j for j in items if j["id"] == two_jobs[0])
    assert row["application_status"] in (None, "new")
    assert row["experience_min"] == 7.0
    assert "seniority" in row and "employment_type" in row


def test_location_and_status_filters(
    client: TestClient, svc: Services, two_jobs: tuple[str, str]
) -> None:
    noida, pune = two_jobs
    assert _ids(client, location="noida") == {noida}
    assert _ids(client, location="india") == {pune}
    assert _ids(client, location=["noida", "india"]) == {noida, pune}
    assert _ids(client, location="remote_india") == set()

    r = client.post(
        f"/api/v1/jobs/{noida}/status", json={"status": "shortlisted"}, headers=_headers(client)
    )
    assert r.status_code == 200
    assert _ids(client, status="shortlisted") == {noida}
    assert _ids(client, status="untracked") == {pune}
    assert _ids(client, exclude_status=["shortlisted", "skipped"]) == {pune}
    assert _ids(client, exclude_status="untracked") == {noida}


def test_company_filter(client: TestClient, svc: Services, two_jobs: tuple[str, str]) -> None:
    noida, _ = two_jobs
    detail = client.get(f"/api/v1/jobs/{noida}").json()
    with svc.auth._sessions() as s:
        company_id = s.get(Job, noida).company_id  # type: ignore[union-attr]
    assert detail["job"]["company"] == "Acme"
    assert _ids(client, company_id=str(company_id)) == {noida}
    r = client.get("/api/v1/jobs", params={"company_id": "nope"})
    assert r.status_code == 422


def test_time_priority_and_source_filters(
    client: TestClient, svc: Services, two_jobs: tuple[str, str]
) -> None:
    noida, pune = two_jobs
    old = datetime.now(UTC) - timedelta(days=20)
    with svc.auth._sessions() as s, s.begin():
        s.execute(update(Job).where(Job.id == pune).values(posted_at=old, first_seen_at=old))
    assert _ids(client, posted_within_days=7) == {noida}
    assert _ids(client, posted_within_days=30) == {noida, pune}
    since = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    assert _ids(client, first_seen_after=since) == {noida}
    assert _ids(client, min_priority=100) == set()
    assert _ids(client, min_priority=0) == {noida, pune}
    assert _ids(client, source="manual") == {noida, pune}
    assert _ids(client, source="greenhouse") == set()


def test_job_counts(client: TestClient, svc: Services, two_jobs: tuple[str, str]) -> None:
    noida, _ = two_jobs
    counts = client.get("/api/v1/jobs/counts").json()["counts"]
    assert counts["all"] == 2 and counts["new"] == 2 and counts["saved"] == 0
    client.post(
        f"/api/v1/jobs/{noida}/status", json={"status": "shortlisted"}, headers=_headers(client)
    )
    counts = client.get("/api/v1/jobs/counts").json()["counts"]
    assert counts["saved"] == 1
    later = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    assert client.get("/api/v1/jobs/counts", params={"since": later}).json()["counts"]["new"] == 0


@pytest.mark.parametrize(
    "params",
    [
        {"location": "mars"},
        {"remote_type": "space"},
        {"status": "hired"},
        {"exclude_status": "x';--"},
        {"posted_within_days": 0},
        {"min_priority": 101},
        {"source": "Bad Source"},
        {"first_seen_after": "2026-01-01T00:00:00"},
    ],
)
def test_bad_filters_are_refused(client: TestClient, params: dict[str, object]) -> None:
    r = client.get("/api/v1/jobs", params=params)  # type: ignore[arg-type]
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "validation_failed"


def test_naive_since_is_refused(client: TestClient) -> None:
    r = client.get("/api/v1/jobs/counts", params={"since": "2026-01-01T00:00:00"})
    assert r.status_code == 422


@pytest.mark.personal
def test_catalogues(client: TestClient) -> None:
    assert client.get("/api/v1/materials").json()["items"] == []
    assert client.get("/api/v1/profile").json()["revisions"] == []
    sources = client.get("/api/v1/sources").json()["items"]
    assert any(s["key"] == "greenhouse" for s in sources)


def test_web_app_routes_get_the_page(client: TestClient) -> None:
    for path in ("/jobs", "/jobs/00000000-0000-0000-0000-000000000000", "/settings/matching"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert "<title>JobRadar</title>" in r.text
    assert client.get("/api/v1/nothing").status_code == 404
    assert client.get("/static/missing.js").status_code == 404
    assert client.get("/favicon.ico").status_code == 404


@pytest.mark.personal
def test_catalogues_need_a_session(svc: Services) -> None:
    with TestClient(create_app(svc), base_url=ORIGIN) as anon:
        for path in (
            "/api/v1/materials",
            "/api/v1/profile",
            "/api/v1/sources",
            "/api/v1/jobs/counts",
        ):
            assert anon.get(path).status_code == 401, path
