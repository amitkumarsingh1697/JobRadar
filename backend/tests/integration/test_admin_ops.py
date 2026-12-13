"""Operator screens (M5.4): SCR-25 overview, API-OPS-06..09 tasks and audit, API-OPS-15."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.tasks import TaskQueue
from jobradar.bootstrap import Services
from jobradar.config.settings import Mode
from jobradar.infrastructure.db.models import AppUser, Task
from jobradar.interfaces.api.app import create_app
from tests.integration.test_accounts import (
    PHRASE,
    _body,
    _h,
    saas_svc,  # noqa: F401 (fixture)
    web,  # noqa: F401 (fixture)
)
from tests.integration.test_api import ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_editions import SAAS_ORIGIN

pytestmark = pytest.mark.integration


@pytest.fixture
def owner(api_svc: Services) -> Iterator[TestClient]:  # noqa: F811
    with TestClient(create_app(api_svc), base_url=ORIGIN) as c:
        _login(c, api_svc)
        yield c


def _dead_task(sessions: sessionmaker[Session], kind: str = "maintenance.digests") -> str:
    tid = TaskQueue(sessions).enqueue("maintenance", kind, {"secret": "x"}, max_attempts=1)
    with sessions() as s:
        t = s.get(Task, tid)
        assert t is not None
        t.status, t.attempts = "dead", 1
        t.last_error = "boom token=abc123SECRETVALUE"
        t.finished_at = datetime.now(UTC)
        s.commit()
    return str(tid)


def test_overview_and_failed_tasks(
    owner: TestClient, sessions: sessionmaker[Session]
) -> None:  # TC-OPS-01..03
    tid = _dead_task(sessions)
    over = owner.get("/api/v1/admin/overview")
    assert over.status_code == 200, over.text
    body = over.json()
    assert body["tasks"]["needs_attention"] == 1 and body["users"]["active"] >= 0
    assert body["maintenance"][0]["kind"] == "maintenance.digests"

    (row,) = owner.get("/api/v1/admin/tasks").json()["items"]
    assert row["id"] == tid and row["status"] == "dead" and "payload" not in row
    assert "abc123SECRETVALUE" not in (row["last_error"] or "")

    retried = owner.post(f"/api/v1/admin/tasks/{tid}/retry", headers=_headers(owner))
    assert retried.status_code == 200 and retried.json()["task"]["status"] == "queued"
    again = owner.post(f"/api/v1/admin/tasks/{tid}/retry", headers=_headers(owner))
    assert again.status_code == 409
    cancelled = owner.post(f"/api/v1/admin/tasks/{tid}/cancel", headers=_headers(owner))
    assert cancelled.json()["task"]["status"] == "cancelled"
    assert (
        owner.post(f"/api/v1/admin/tasks/{tid}/cancel", headers=_headers(owner)).status_code == 409
    )
    assert owner.post(f"/api/v1/admin/tasks/{uuid.uuid4()}/retry",
                      headers=_headers(owner)).status_code == 404  # fmt: skip
    assert owner.get("/api/v1/admin/tasks?status=bogus").status_code == 422
    assert owner.post(f"/api/v1/admin/tasks/{tid}/retry").status_code == 403  # CSRF

    log = owner.get("/api/v1/admin/audit-events?action=admin.task").json()["items"]
    assert [e["action"] for e in log] == ["admin.task_cancelled", "admin.task_retried"]
    viewed = owner.get("/api/v1/admin/audit-events?action=admin.audit_viewed").json()["items"]
    assert viewed  # reading the log is itself logged


def test_suspend_and_reinstate_accounts(
    web: TestClient,  # noqa: F811
    saas_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-OPS-04, API-OPS-15
    web.post("/api/v1/auth/register", json=_body(), headers=_h(web))
    asha = web.post("/api/v1/auth/session", json={"email": "asha@example.com",
                                                  "password": PHRASE}, headers=_h(web))  # fmt: skip
    assert asha.status_code == 200
    with sessions() as s:
        uid = s.scalar(select(AppUser.id).where(AppUser.email == "asha@example.com"))

    # Asha is not an admin: operator routes are closed to her.
    assert web.get("/api/v1/admin/users").status_code in (403, 404)

    with TestClient(create_app(saas_svc), base_url=SAAS_ORIGIN) as admin:
        _login(admin, saas_svc)
        users = admin.get("/api/v1/admin/users?email=asha").json()["items"]
        assert [u["email"] for u in users] == ["asha@example.com"]
        assert set(users[0]) == {"id", "email", "status", "role", "created_at", "last_seen_at"}
        r = admin.post(f"/api/v1/admin/users/{uid}/suspend", headers=_headers(admin))
        assert r.status_code == 200 and r.json()["user"]["status"] == "suspended"
        assert web.get("/api/v1/me").status_code == 401  # her session ended
        assert admin.post(f"/api/v1/admin/users/{uid}/suspend",
                          headers=_headers(admin)).status_code == 409  # fmt: skip
        back = admin.post(f"/api/v1/admin/users/{uid}/reinstate", headers=_headers(admin))
        assert back.json()["user"]["status"] == "pending_verification"
        with sessions() as s:
            owner_id = s.scalar(select(AppUser.id).where(AppUser.role == "admin"))
        refused = admin.post(f"/api/v1/admin/users/{owner_id}/suspend", headers=_headers(admin))
        assert refused.status_code == 409


def test_accounts_screen_is_saas_only(api_svc: Services) -> None:  # noqa: F811
    if api_svc.settings.mode is Mode.SAAS:
        pytest.skip("this leg runs the SaaS edition")
    with TestClient(create_app(api_svc), base_url=ORIGIN) as c:
        _login(c, api_svc)
        r = c.get("/api/v1/admin/users")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_available_in_mode"
