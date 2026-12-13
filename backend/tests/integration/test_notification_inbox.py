"""Notification inbox and delivery settings (M5.2): API-NOTIF-01..02, API-PREF-04..05."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.notifications import NotificationService
from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import AppUser
from jobradar.interfaces.api.app import create_app
from tests.integration.test_api import ORIGIN, _headers, _job, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 13, 17, 0, tzinfo=UTC)  # 22:30 in India


@pytest.fixture
def web(api_svc: Services) -> Iterator[TestClient]:  # noqa: F811
    with TestClient(create_app(api_svc), base_url=ORIGIN) as c:
        _login(c, api_svc)
        yield c


def _notes(svc: Services, now: datetime = NOW) -> NotificationService:
    return NotificationService(
        svc.auth._sessions, svc.runs, svc.exports, svc.preferences, clock=lambda: now
    )


def test_inbox_lists_every_message_and_marks_it_read(
    web: TestClient,
    api_svc: Services,  # noqa: F811
) -> None:  # TC-NOTIF-01
    notes = _notes(api_svc)
    notes.text("run:r1:summary", "Job search finished: succeeded\nJobs seen: 12 · kept: 4")
    job_id = _job(api_svc)
    notes.enqueue("job_alert", f"alert:{job_id}", {"job_id": job_id})
    assert notes.text("run:r1:summary", "again") is False  # same key, once

    got = web.get("/api/v1/notifications").json()
    assert got["unread"] == 2
    alert, summary = got["items"]
    assert alert["title"] == "New match: Senior Java Engineer" and alert["body"] == "Acme"
    assert alert["job_id"] == job_id and alert["category"] == "instant_alert"
    assert summary["title"] == "Job search finished: succeeded"
    assert summary["body"] == "Jobs seen: 12 · kept: 4" and summary["category"] == "source_issue"
    assert summary["delivery"] == "pending" and summary["read_at"] is None

    r = web.post(f"/api/v1/notifications/{summary['id']}/read", headers=_headers(web))
    assert r.status_code == 200
    assert web.get("/api/v1/notifications?unread=true").json()["items"][0]["id"] == alert["id"]
    missing = web.post(f"/api/v1/notifications/{'0' * 32}/read", headers=_headers(web))
    assert missing.status_code == 404
    assert web.post("/api/v1/notifications/nope/read", headers=_headers(web)).status_code == 404
    assert web.post("/api/v1/notifications/read-all", headers=_headers(web)).json() == {"marked": 1}
    assert web.get("/api/v1/notifications").json()["unread"] == 0
    assert web.post("/api/v1/notifications/read-all").status_code == 403  # CSRF


def test_settings_default_to_everything_on(web: TestClient) -> None:  # TC-NOTIF-02
    got = web.get("/api/v1/preferences/notifications").json()
    assert got["channels"] == ["telegram"]
    assert len(got["items"]) == 6
    assert all(i["enabled"] and i["max_per_day"] is None for i in got["items"])
    assert all(i["quiet_start"] is None for i in got["items"])


@pytest.mark.parametrize(
    "item",
    [
        {"channel": "telegram", "kind": "instant_alert", "quiet_start": "22:00"},
        {"channel": "telegram", "kind": "gossip"},
        {"channel": "email", "kind": "instant_alert"},
        {"channel": "telegram", "kind": "instant_alert", "max_per_day": 0},
        {"channel": "telegram", "kind": "instant_alert", "max_per_day": 500},
    ],
)
def test_settings_are_validated(web: TestClient, item: dict[str, object]) -> None:
    r = web.patch("/api/v1/preferences/notifications", json={"items": [item]},
                  headers=_headers(web))  # fmt: skip
    assert r.status_code == 422


def test_off_capped_and_quiet_messages_wait_or_stay_in_the_inbox(
    web: TestClient,
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-NOTIF-03..05
    with sessions() as s:
        s.execute(update(AppUser).values(timezone="Asia/Kolkata"))
        s.commit()
    r = web.patch(
        "/api/v1/preferences/notifications",
        json={"items": [
            {"channel": "telegram", "kind": "instant_alert", "enabled": False},
            {"channel": "telegram", "kind": "source_issue", "max_per_day": 1},
            {"channel": "telegram", "kind": "account", "quiet_start": "22:00",
             "quiet_end": "07:00"},
        ]},
        headers=_headers(web),
    )  # fmt: skip
    assert r.status_code == 200, r.text
    saved = {i["kind"]: i for i in r.json()["items"]}
    assert saved["instant_alert"]["enabled"] is False
    assert saved["account"]["quiet_start"] == "22:00:00"

    notes = _notes(api_svc)
    job_id = _job(api_svc)
    notes.enqueue("job_alert", f"alert:{job_id}", {"job_id": job_id})  # turned off
    notes.text("run:a:summary", "first run")
    notes.text("run:b:summary", "second run")  # over the cap of 1 a day
    notes.text("gmail:expired:1", "Gmail needs a new sign-in")  # quiet until 07:00 IST

    delivery = {i["title"]: i["delivery"] for i in web.get("/api/v1/notifications").json()["items"]}
    assert delivery["first run"] == "pending"
    assert delivery["second run"] == delivery["New match: Senior Java Engineer"] == "suppressed"
    assert delivery["Gmail needs a new sign-in"] == "pending"

    assert [n.payload.get("text") for n in notes.pending()] == ["first run"]
    morning = _notes(api_svc, datetime(2026, 12, 14, 1, 31, tzinfo=UTC))
    texts = [n.payload.get("text") for n in morning.pending()]
    assert "Gmail needs a new sign-in" in texts

    # Turning a kind back on affects new messages only.
    web.patch("/api/v1/preferences/notifications",
              json={"items": [{"channel": "telegram", "kind": "source_issue"}]},
              headers=_headers(web))  # fmt: skip
    later = _notes(api_svc, NOW + timedelta(minutes=5))
    later.text("run:c:summary", "third run")
    assert "third run" in [n.payload.get("text") for n in later.pending()]
