"""The review queue (PRD-UX-014, TC-UX-13): only items that need a human, in four
separate categories, each linking to the screen that resolves it."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import Application, DedupeCandidate
from tests.integration.test_api import CLI, _login
from tests.integration.test_api import client as client  # noqa: PLC0414 (fixture)
from tests.integration.test_api import svc as svc  # noqa: PLC0414 (fixture)
from tests.integration.test_search import _add, _jobs, _score

CATS = ["needs_decision", "needs_verification", "system_issue", "awaiting_external"]


def _queue(client: TestClient) -> dict[str, dict[str, object]]:
    r = client.get("/api/v2/review")
    assert r.status_code == 200
    body = r.json()
    assert [c["key"] for c in body["categories"]] == CATS
    return {c["key"]: c for c in body["categories"]} | {"_total": body["total"]}


def test_empty_queue_has_four_categories(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    q = _queue(client)
    assert q["_total"] == 0
    assert all(q[c]["items"] == [] for c in CATS)


def test_queue_items_and_links(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    jobs = _jobs(svc)
    twin = _add(svc, "Senior Java Engineer", "Acme", "Payments in Java.", "Pune, India")
    _score(sessions, jobs, {"java": ("strong", 0.9), "python": ("good", 0.6)})
    with sessions() as s, s.begin():
        a, b = sorted((uuid.UUID(jobs["java"]), uuid.UUID(twin)))
        if not s.query(DedupeCandidate).filter_by(job_a=a, job_b=b).count():
            s.add(DedupeCandidate(job_a=a, job_b=b, similarity=91, signals={}))
    svc.tracker.set_status(CLI, jobs["rust"], "applied")
    with sessions() as s, s.begin():
        s.execute(
            update(Application).values(status_changed_at=datetime.now(UTC) - timedelta(days=20))
        )
    _login(client, svc)
    q = _queue(client)
    verify = {i["kind"]: i for i in q["needs_verification"]["items"]}
    assert verify["possible_duplicates"]["count"] >= 1
    assert verify["possible_duplicates"]["to"] == "/jobs"
    [waiting] = q["awaiting_external"]["items"]
    assert waiting["count"] == 1 and waiting["to"] == "/applications?stage=applied"
    assert "no reply for over 14 days" in waiting["text"]
    assert q["_total"] == sum(q[c]["count"] for c in CATS)  # type: ignore[misc]
    # routine items (a finished run, a fresh application) never appear
    svc.tracker.set_status(CLI, jobs["python"], "applied")
    assert _queue(client)["awaiting_external"]["items"][0]["count"] == 1
