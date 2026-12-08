# ruff: noqa: F811  (pytest fixtures imported from test_api)
"""Employer sources, source runs and source health for operators (M2.5a).

API-ADM-06/08/10 and API-OPS-03..05 under ``/api/v1/admin``: lists with health and
freshness, pause / resume / retire and refresh interval (audited), "refresh now" as one
collect task (409 while busy, 429 inside the cooldown). In SaaS every Operations and
Advanced feature is the administrator's: a signed-in user gets 403 and the SPA is not
offered them (DEC-10.5).
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from jobradar.application.auth import hash_password
from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import AppUser, AuditEvent, CompanyBoard, Task, UserIdentity
from jobradar.interfaces.api.app import create_app
from tests.integration.test_api import ORIGIN, _headers, _login, svc  # noqa: F401
from tests.integration.test_pipeline import _add_board

pytestmark = pytest.mark.integration
_SAAS = os.environ.get("JR_MODE") == "saas"
ADMIN = "/api/v1/admin"


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        yield c


def _source(svc: Services) -> str:
    _add_board(svc.auth._sessions, "Stripe", "stripe")
    with svc.auth._sessions() as s:
        return str(s.scalars(select(CompanyBoard.id)).one())


def test_sources_list_detail_and_health(client: TestClient, svc: Services) -> None:
    sid = _source(svc)
    _login(client, svc)
    r = client.get(f"{ADMIN}/employer-sources")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 1
    (row,) = body["items"]
    assert (row["id"], row["employer"], row["provider"]) == (sid, "Stripe", "greenhouse")
    assert row["fresh"] == "never" and row["health"] == "unknown"
    assert (
        client.get(f"{ADMIN}/employer-sources", params={"provider": "lever"}).json()["total"] == 0
    )
    assert client.get(f"{ADMIN}/employer-sources", params={"health": "sideways"}).status_code == 422
    detail = client.get(f"{ADMIN}/employer-sources/{sid}").json()
    assert detail["source"]["id"] == sid and detail["health_events"] == []
    health = client.get(f"{ADMIN}/source-health").json()
    (gh,) = [p for p in health["providers"] if p["provider"] == "greenhouse"]
    assert gh["sources"] == 1 and gh["never"] == 1
    assert (
        client.get(f"{ADMIN}/employer-sources/00000000-0000-0000-0000-000000000000").status_code
        == 404
    )


def test_pause_resume_and_interval_are_validated_and_audited(
    client: TestClient, svc: Services
) -> None:
    sid = _source(svc)
    _login(client, svc)
    url = f"{ADMIN}/employer-sources/{sid}"
    assert (
        client.patch(url, json={"refresh_minutes": 5}, headers=_headers(client)).status_code == 422
    )
    assert (
        client.patch(url, json={"status": "deleted"}, headers=_headers(client)).status_code == 422
    )
    r = client.patch(
        url, json={"status": "paused", "refresh_minutes": 720}, headers=_headers(client)
    )
    assert r.status_code == 200, r.text
    assert (r.json()["source"]["status"], r.json()["source"]["refresh_minutes"]) == ("paused", 720)
    # A paused source is not refreshed.
    assert client.post(f"{url}/refresh", headers=_headers(client)).status_code == 409
    r = client.patch(url, json={"status": "active"}, headers=_headers(client))
    assert r.json()["source"]["status"] == "active"
    with svc.auth._sessions() as s:
        actions = s.scalars(
            select(AuditEvent.action).where(AuditEvent.action == "source.updated")
        ).all()
    assert len(actions) == 2


def test_refresh_now_queues_one_collect_task(client: TestClient, svc: Services) -> None:
    sid = _source(svc)
    _login(client, svc)
    url = f"{ADMIN}/employer-sources/{sid}/refresh"
    svc.worker.stop()  # keep the task queued so the test sees it
    r = client.post(url, headers=_headers(client))
    assert r.status_code == 202, r.text
    task_id = r.json()["task"]["id"]
    assert client.post(url, headers=_headers(client)).status_code == 409  # still queued
    with svc.auth._sessions.begin() as s:
        s.execute(update(Task).values(status="succeeded"))
    r = client.post(url, headers=_headers(client))
    assert r.status_code == 429 and "try again" in r.json()["error"]["message"]
    with svc.auth._sessions() as s:
        task = s.scalars(select(Task)).one()
    assert task.id.hex == task_id and task.priority == 10
    assert task.payload["employer_source_id"] == sid


def test_source_runs_after_a_collection(client: TestClient, svc: Services) -> None:
    from tests.integration.test_source_runs import Board, _collect

    _add_board(svc.auth._sessions, "Stripe", "stripe")
    _collect(svc.auth._sessions, Board())
    _login(client, svc)
    (run,) = client.get(f"{ADMIN}/source-runs").json()["items"]
    assert (run["status"], run["new_jobs"], run["trigger"]) == ("succeeded", 10, "pipeline")
    assert client.get(f"{ADMIN}/source-runs", params={"status": "bogus"}).status_code == 422
    assert client.get(f"{ADMIN}/source-runs/{run['id']}").json()["run"]["fetched"] == 10
    assert client.get(f"{ADMIN}/source-runs", params={"status": "failed"}).json()["items"] == []


@pytest.mark.skipif(not _SAAS, reason="roles apply in SaaS; the personal edition has one owner")
def test_saas_users_cannot_reach_operations(svc: Services) -> None:
    with svc.auth._sessions.begin() as s:
        user = AppUser(email="user@example.com", status="active", role="user")
        s.add(user)
        s.flush()
        s.add(UserIdentity(user_id=user.id, provider="password", subject="user@example.com",
                           password_hash=hash_password("another long phrase")))  # fmt: skip
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        token = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        r = c.post("/api/v1/auth/session",
                   json={"email": "user@example.com", "password": "another long phrase"},
                   headers={"Origin": ORIGIN, "X-CSRF-Token": token})  # fmt: skip
        assert r.status_code == 200, r.text
        for path in (f"{ADMIN}/employer-sources", f"{ADMIN}/source-health", "/api/v1/runs",
                     "/api/v1/schedules", "/api/v1/sources"):  # fmt: skip
            got = c.get(path)
            assert got.status_code == 403 and got.json()["error"]["code"] == "forbidden", path
        assert c.get("/api/v1/jobs").status_code == 200  # everyday features stay open
        layers = {cap["layer"] for cap in c.get("/api/v1/auth/me").json()["capabilities"]}
        assert layers == {"everyday"}


def test_admins_keep_operations(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    assert client.get("/api/v1/runs").status_code == 200
    layers = {cap["layer"] for cap in client.get("/api/v1/auth/me").json()["capabilities"]}
    assert "operations" in layers
