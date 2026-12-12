"""M4.1: job search, saved and hidden jobs, saved searches (API-JOB-04, 06–11,
API-SRCH-01..05; migration 0019)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import JobMatch
from tests.integration.test_api import CLI, _headers, _login
from tests.integration.test_api import client as client  # noqa: PLC0414 (fixture)
from tests.integration.test_api import svc as svc  # noqa: PLC0414 (fixture)

V2 = "/api/v2"


def _add(svc: Services, title: str, company: str, text_: str, location: str) -> str:
    return str(
        svc.intake.from_text(
            CLI, title=title, company=company, text=text_, location=location
        ).job_id
    )


def _jobs(svc: Services) -> dict[str, str]:
    return {
        "java": _add(svc, "Senior Java Engineer", "Acme",
                     "Build payment services with Java, Spring Boot and Kafka.", "Bengaluru, India"),
        "python": _add(svc, "Data Engineer", "Globex",
                       "Pipelines in Python and Airflow on AWS.", "Berlin, Germany"),
        "rust": _add(svc, "Systems Programmer", "Initech",
                     "Low-latency trading engine written in Rust.", "Remote"),
    }  # fmt: skip


def _ids(r: object) -> list[str]:
    return [i["job_id"] for i in r.json()["items"]]  # type: ignore[attr-defined]


def test_search_finds_jobs_by_text_and_title_typos(client: TestClient, svc: Services) -> None:
    jobs = _jobs(svc)
    _login(client, svc)
    all_ = client.get(f"{V2}/jobs/search")
    assert all_.status_code == 200, all_.text
    assert set(_ids(all_)) == set(jobs.values())
    card = all_.json()["items"][0]
    assert {"job_id", "title", "employer", "locations", "match", "user_state"} <= set(card)

    assert _ids(client.get(f"{V2}/jobs/search", params={"q": "kafka"})) == [jobs["java"]]
    assert _ids(client.get(f"{V2}/jobs/search", params={"q": "airflow pipelines"})) == [
        jobs["python"]
    ]
    # a misspelt title still finds the job through trigram similarity
    assert jobs["rust"] in _ids(client.get(f"{V2}/jobs/search", params={"q": "systems programer"}))
    assert _ids(client.get(f"{V2}/jobs/search", params={"q": "cobol mainframe"})) == []


def test_search_filters_and_pages(client: TestClient, svc: Services) -> None:
    jobs = _jobs(svc)
    _login(client, svc)
    de = client.get(f"{V2}/jobs/search", params={"country": "DE"})
    assert _ids(de) == [jobs["python"]]
    assert de.json()["applied_filters"] == {"country": ["DE"]}
    first = client.get(f"{V2}/jobs/search", params={"limit": 2})
    assert len(_ids(first)) == 2 and first.json()["next_cursor"]
    second = client.get(
        f"{V2}/jobs/search", params={"limit": 2, "cursor": first.json()["next_cursor"]}
    )
    assert len(_ids(second)) == 1 and second.json()["next_cursor"] is None
    assert set(_ids(first) + _ids(second)) == set(jobs.values())

    bad = client.get(f"{V2}/jobs/search", params={"band": "amazing", "colour": "red"})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_filter"
    assert client.get(f"{V2}/jobs/search", params={"cursor": "!!"}).status_code == 422


def test_save_dismiss_and_seen(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    jobs = _jobs(svc)
    _login(client, svc)
    h = _headers(client)
    assert client.post(f"{V2}/jobs/{jobs['java']}/save", headers=h).json()["user_state"] == "saved"
    saved = client.get(f"{V2}/saved-jobs")
    assert _ids(saved) == [jobs["java"]]
    assert saved.json()["items"][0]["user_state"] == "saved"

    assert client.post(f"{V2}/jobs/{jobs['rust']}/dismiss", headers=h).status_code == 200
    assert jobs["rust"] not in _ids(client.get(f"{V2}/jobs/search"))
    assert jobs["rust"] in _ids(
        client.get(f"{V2}/jobs/search", params={"include_dismissed": "true"})
    )
    # undoing a state that is not current changes nothing
    assert client.delete(f"{V2}/jobs/{jobs['rust']}/save", headers=h).json()["user_state"] == (
        "dismissed"
    )
    assert client.delete(f"{V2}/jobs/{jobs['rust']}/dismiss", headers=h).json()["user_state"] == (
        "seen"
    )
    assert jobs["rust"] in _ids(client.get(f"{V2}/jobs/search"))

    missing = client.post(f"{V2}/jobs/{uuid.uuid4()}/save", headers=h)
    assert missing.status_code == 404
    assert client.post(f"{V2}/jobs/not-a-job/save", headers=h).status_code == 404
    assert client.post(f"{V2}/jobs/{jobs['java']}/save").status_code == 403  # CSRF

    # seen: only "new" rows change; saved stays saved
    with sessions() as s:
        s.execute(text("SELECT 1"))
    seen = client.post(
        f"{V2}/feed/seen", json={"job_ids": [jobs["java"], jobs["python"]]}, headers=h
    )
    assert seen.status_code == 200
    with sessions() as s:
        states = dict(s.execute(select(JobMatch.job_id, JobMatch.user_state)).all())
    assert states[uuid.UUID(jobs["java"])] == "saved"
    too_many = client.post(
        f"{V2}/feed/seen", json={"job_ids": [str(uuid.uuid4())] * 201}, headers=h
    )
    assert too_many.status_code == 422


def test_saved_searches(client: TestClient, svc: Services) -> None:
    _login(client, svc)
    h = _headers(client)
    body = {
        "name": "Remote Java",
        "filters": {"q": "java", "arrangement": ["remote"]},
        "grouping": {"group_by": "country"},
        "alert_mode": "daily",
        "channels": ["telegram"],
        "is_default": True,
    }
    created = client.post(f"{V2}/saved-searches", json=body, headers=h)
    assert created.status_code == 201, created.text
    sid = created.json()["saved_search"]["id"]
    assert created.json()["saved_search"]["filters"] == {"q": "java", "arrangement": ["remote"]}
    assert client.post(f"{V2}/saved-searches", json=body, headers=h).status_code == 409

    other = client.post(
        f"{V2}/saved-searches", json={"name": "Berlin", "is_default": True}, headers=h
    ).json()["saved_search"]
    listed = client.get(f"{V2}/saved-searches").json()["saved_searches"]
    assert [s["name"] for s in listed] == ["Berlin", "Remote Java"]  # one default only
    assert [s["is_default"] for s in listed] == [True, False]

    patched = client.patch(f"{V2}/saved-searches/{sid}", json={"alert_mode": "weekly"}, headers=h)
    assert patched.json()["saved_search"]["alert_mode"] == "weekly"
    assert patched.json()["saved_search"]["name"] == "Remote Java"
    for bad in (
        {"filters": {"band": "amazing"}},
        {"alert_mode": "hourly"},
        {"channels": ["fax"]},
        {"grouping": {"group_by": "moon"}},
        {"name": ""},
    ):
        r = client.patch(f"{V2}/saved-searches/{sid}", json=bad, headers=h)
        assert r.status_code == 422, (bad, r.text)
    assert client.delete(f"{V2}/saved-searches/{other['id']}", headers=h).status_code == 204
    assert client.get(f"{V2}/saved-searches/{other['id']}").status_code == 404
    assert client.get(f"{V2}/saved-searches/nope").status_code == 404
