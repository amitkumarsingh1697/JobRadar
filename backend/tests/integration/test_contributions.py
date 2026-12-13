"""Employer suggestions and job reports (M5.4b): API-EMP-05/06, API-ADM-01/02,
API-JOB-12, API-OPS-11/12; TC-ADM-01, TC-ADM-04, TC-JOB-01."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.bootstrap import Services
from jobradar.config.settings import Mode
from jobradar.infrastructure.db.models import AppUser, EmployerSuggestion, JobReport
from jobradar.infrastructure.db.scope import user_scope
from jobradar.interfaces.api.app import create_app
from tests.integration.test_accounts import (
    PHRASE,
    _body,
    _h,
    saas_svc,  # noqa: F401 (fixture)
    web,  # noqa: F401 (fixture)
)
from tests.integration.test_api import CLI, ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_editions import SAAS_ORIGIN

pytestmark = pytest.mark.integration


def _asha(client: TestClient, sessions: sessionmaker[Session]) -> AppUser:
    client.post("/api/v1/auth/register", json=_body(), headers=_h(client))
    r = client.post("/api/v1/auth/session", json={"email": "asha@example.com",
                                               "password": PHRASE}, headers=_h(client))  # fmt: skip
    assert r.status_code == 200, r.text
    with sessions() as s:
        user = s.scalar(select(AppUser).where(AppUser.email == "asha@example.com"))
    assert user is not None
    return user


def _job(svc: Services, owner_id: object) -> str:
    with user_scope(str(owner_id)):
        return str(svc.intake.from_text(
            CLI, title="Senior Java Engineer", company="Acme", location="Remote",
            text="Senior Java Engineer: Java and Spring Boot services.",
        ).job_id)  # fmt: skip


def _inbox(client: TestClient) -> list[str]:
    return [i["title"] for i in client.get("/api/v1/notifications").json()["items"]]


def test_suggestions_are_reviewed_and_the_sender_is_told(
    web: TestClient,  # noqa: F811
    saas_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-ADM-01, PRD-EMP-002
    asha = _asha(web, sessions)
    url = "/api/v2/employer-suggestions"
    bad = web.post(url, json={"name": "Evil", "url": "http://localhost/x"}, headers=_h(web))
    assert bad.status_code == 422
    first = web.post(url, json={"name": "Acme Corp", "url": "https://boards.greenhouse.io/acme",
                                "note": "They hire Java people"}, headers=_h(web))  # fmt: skip
    assert first.status_code == 201, first.text
    second = web.post(url, json={"name": "No Link Ltd"}, headers=_h(web))
    third = web.post(url, json={"name": "Spam Inc"}, headers=_h(web))
    assert web.post(url, json={"name": "x"}).status_code == 403  # CSRF
    mine = web.get(url).json()["items"]
    assert [m["employer_name"] for m in mine] == ["Spam Inc", "No Link Ltd", "Acme Corp"]

    # Asha is not an operator.
    assert web.get("/api/v1/admin/employer-suggestions").status_code in (403, 404)

    with TestClient(create_app(saas_svc), base_url=SAAS_ORIGIN) as admin:
        _login(admin, saas_svc)
        queue = admin.get("/api/v1/admin/employer-suggestions").json()["items"]
        assert [q["employer_name"] for q in queue] == ["Acme Corp", "No Link Ltd", "Spam Inc"]
        assert all("user_id" not in q for q in queue)  # the sender is never shown

        def decide(sid: str, **body: object) -> Response:
            return admin.post(f"/api/v1/admin/employer-suggestions/{sid}/decision",
                              json=body, headers=_headers(admin))  # fmt: skip

        sid = first.json()["suggestion"]["id"]
        accepted = decide(sid, decision="accepted", note="Welcome aboard")
        assert accepted.status_code == 200, accepted.text
        row = accepted.json()["suggestion"]
        assert row["status"] == "accepted" and row["employer_id"]
        assert decide(sid, decision="rejected").status_code == 409

        no_link = second.json()["suggestion"]["id"]
        refused = decide(no_link, decision="accepted")
        assert refused.status_code == 422
        assert decide(no_link, decision="duplicate").status_code == 422
        dup = decide(no_link, decision="duplicate", employer_id=row["employer_id"])
        assert dup.json()["suggestion"]["status"] == "duplicate"
        rej = decide(third.json()["suggestion"]["id"], decision="rejected")
        assert rej.status_code == 200
        assert admin.get("/api/v1/admin/employer-suggestions").json()["items"] == []
        log = admin.get("/api/v1/admin/audit-events?action=admin.suggestion").json()["items"]
        assert {e["action"] for e in log} == {
            "admin.suggestion_accepted", "admin.suggestion_duplicate", "admin.suggestion_rejected"
        }  # fmt: skip

    titles = _inbox(web)
    assert "Your employer suggestion: Acme Corp" in titles
    assert len([t for t in titles if t.startswith("Your employer suggestion")]) == 3
    with sessions() as s:
        assert s.scalar(select(EmployerSuggestion.reviewed_by).where(
            EmployerSuggestion.user_id == asha.id).limit(1)) is not None  # fmt: skip


def test_job_reports_are_confirmed_or_rejected(
    web: TestClient,  # noqa: F811
    saas_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-JOB-01, TC-ADM-04, PRD-JOB-009
    asha = _asha(web, sessions)
    with sessions() as s:
        owner_id = s.scalar(select(AppUser.id).where(AppUser.role == "admin"))
    job = _job(saas_svc, owner_id)
    url = f"/api/v2/jobs/{job}/reports"
    first = web.post(url, json={"kind": "closed"}, headers=_h(web))
    assert first.status_code == 201, first.text
    assert first.json()["report"]["kind_label"] == "The job is closed"
    assert web.post(url, json={"kind": "closed"}, headers=_h(web)).status_code == 409
    assert web.post(url, json={"kind": "other"}, headers=_h(web)).status_code == 422  # no note
    assert web.post(url, json={"kind": "bogus"}, headers=_h(web)).status_code == 422
    second = web.post(url, json={"kind": "wrong_salary", "note": "It says USD, it is INR"},
                      headers=_h(web))  # fmt: skip
    assert second.status_code == 201
    missing = "/api/v2/jobs/00000000-0000-0000-0000-000000000009/reports"
    assert web.post(missing, json={"kind": "spam"}, headers=_h(web)).status_code == 404

    with TestClient(create_app(saas_svc), base_url=SAAS_ORIGIN) as admin:
        _login(admin, saas_svc)
        queue = admin.get("/api/v1/admin/job-reports").json()["items"]
        assert [q["kind"] for q in queue] == ["closed", "wrong_salary"]
        assert queue[0]["open_reports_for_job"] == 2 and queue[0]["job_title"]
        rid = first.json()["report"]["id"]
        ok = admin.post(f"/api/v1/admin/job-reports/{rid}/resolve",
                        json={"decision": "confirmed"}, headers=_headers(admin))  # fmt: skip
        assert ok.status_code == 200 and ok.json()["report"]["status"] == "confirmed"
        again = admin.post(f"/api/v1/admin/job-reports/{rid}/resolve",
                           json={"decision": "rejected"}, headers=_headers(admin))  # fmt: skip
        assert again.status_code == 409
        other = second.json()["report"]["id"]
        no = admin.post(f"/api/v1/admin/job-reports/{other}/resolve",
                        json={"decision": "rejected", "note": "The listing says USD"},
                        headers=_headers(admin))  # fmt: skip
        assert no.json()["report"]["resolution_note"] == "The listing says USD"
        done = admin.get("/api/v1/admin/job-reports?status=confirmed").json()["items"]
        assert [d["id"] for d in done] == [rid]

    # A resolved report can be sent again; the outcome is in the inbox.
    assert web.post(url, json={"kind": "closed"}, headers=_h(web)).status_code == 201
    assert len(web.get("/api/v2/job-reports").json()["items"]) == 3
    assert sum(t.startswith("Your report on Senior Java Engineer") for t in _inbox(web)) == 2

    # Erasure keeps the report but forgets who sent it and what they wrote.
    saas_svc.account_data.purge_user(asha.id)
    with sessions() as s:
        rows = s.scalars(select(JobReport)).all()
        assert len(rows) == 3 and all(r.user_id is None and r.note is None for r in rows)


def test_contributions_are_saas_only(api_svc: Services) -> None:  # noqa: F811
    if api_svc.settings.mode is Mode.SAAS:
        pytest.skip("this leg runs the SaaS edition")
    with TestClient(create_app(api_svc), base_url=ORIGIN) as c:
        _login(c, api_svc)
        for path in ("/api/v2/employer-suggestions", "/api/v1/admin/job-reports"):
            r = c.get(path)
            assert r.status_code == 404 and r.json()["error"]["code"] == "not_available_in_mode"
