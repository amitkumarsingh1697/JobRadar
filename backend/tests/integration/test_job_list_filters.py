"""The Jobs list with every filter on the server (JR-P2-04), by designation and
experience (JR-P2-02), and the options its menus offer."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.bootstrap import Services
from jobradar.domain import job_filter as jf
from jobradar.infrastructure.db.models import Company
from tests.integration.people import wants_jobs_in
from tests.integration.test_api import CLI, _headers, _login
from tests.integration.test_api import client as client  # noqa: PLC0414 (fixture)
from tests.integration.test_api import svc as svc  # noqa: PLC0414 (fixture)

pytestmark = pytest.mark.integration
URL = "/api/v2/jobs/list"

ROWS = {  # key: title, company, text, place
    "java": ("Senior Java Engineer", "Acme",
             "8+ years of experience with Java and Spring Boot. Salary ₹45,00,000 - ₹60,00,000 "
             "per year.", "Bengaluru, India"),
    "backend": ("Lead Backend Engineer", "Globex",
                "10+ years of experience building services in Go and Kafka.", "Pune, India"),
    "junior": ("Junior Java Developer", "Initech",
               "1-3 years of experience with Java.", "Pune, India"),
    "data": ("Data Engineer", "Umbrella", "Pipelines in Python and Airflow.", "Berlin, Germany"),
    "manager": ("Engineering Manager", "Hooli",
                "5-8 years of experience. Lead a team of backend engineers.", "Noida, India"),
}  # fmt: skip


@pytest.fixture
def jobs(svc: Services, client: TestClient, sessions: sessionmaker[Session]) -> dict[str, str]:
    wants_jobs_in(svc, "IN", "DE")
    _login(client, svc)
    ids = {
        k: str(svc.intake.from_text(CLI, title=t, company=c, text=x, location=p).job_id)
        for k, (t, c, x, p) in ROWS.items()
    }
    with sessions() as s, s.begin():
        s.execute(update(Company).where(Company.name == "Acme").values(tier=1, industry="Finance"))
        s.execute(update(Company).where(Company.name == "Globex").values(tier=3))
    return ids


def _got(client: TestClient, jobs: dict[str, str], **params: Any) -> set[str]:
    r = client.get(URL, params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    names = {v: k for k, v in jobs.items()}
    assert body["total"] == len(body["items"])
    return {names[j["id"]] for j in body["items"]}


def test_designation_finds_similar_titles_at_a_close_level(
    client: TestClient, jobs: dict[str, str]
) -> None:
    similar = _got(client, jobs, title="Senior Backend Engineer")
    assert {"java", "backend"} <= similar  # same family; Lead is close to Senior
    assert not similar & {"junior", "data", "manager"}
    assert _got(client, jobs, title="Senior Backend Engineer", title_exact="true") == set()
    assert _got(client, jobs, title="Backend Engineer", title_exact="true") == {"backend"}
    assert "junior" in _got(client, jobs, title="Java Developer")  # no level: any level
    assert _got(client, jobs, title="Engineering Manager") == {"manager"}
    assert _got(client, jobs, title=["Engineering Manager", "Data Engineer"]) == {"manager", "data"}


def test_experience_ranges_overlap(client: TestClient, jobs: dict[str, str]) -> None:
    # "data" states none: kept unless you ask for stated only
    assert _got(client, jobs, experience_min=9, experience_max=12) == {"java", "backend", "data"}
    known = _got(client, jobs, experience_min=9, experience_max=12, experience_stated="true")
    assert known == {"java", "backend"}
    assert _got(client, jobs, experience_max=2, experience_stated="true") == {"junior"}
    assert _got(client, jobs, experience_min=6, experience_max=7, experience_stated="true") == {
        "manager"
    }
    bad = client.get(URL, params={"experience_min": 9, "experience_max": 3})
    assert bad.status_code == 400 and "experience_max" in bad.json()["error"]["message"]


def test_company_tier_source_place_skill_and_pay(client: TestClient, jobs: dict[str, str]) -> None:
    assert _got(client, jobs, company_tier="1") == {"java"}
    assert _got(client, jobs, company_tier=["3", "unknown"]) == set(jobs) - {"java"}
    assert _got(client, jobs, source="greenhouse") == set()
    assert _got(client, jobs, source="manual") == set(jobs)
    assert _got(client, jobs, location_fit="noida") == {"manager"}
    assert _got(client, jobs, country="DE") == {"data"}
    assert _got(client, jobs, skill="kafka") == {"backend"}
    assert _got(client, jobs, industry="finance") == {"java"}
    # pay in the currency you typed is compared as posted, with no exchange rate needed
    assert _got(client, jobs, salary_min=5_000_000, salary_currency="INR") == {"java"}
    assert _got(client, jobs, salary_min=7_000_000, salary_currency="INR") == set()
    missing = client.get(URL, params={"salary_min": 10})
    assert missing.status_code == 400 and "currency" in missing.json()["error"]["message"]
    assert _got(client, jobs, q="globex") == {"backend"}  # by company name too


def test_status_eligibility_and_score(
    client: TestClient, svc: Services, jobs: dict[str, str]
) -> None:
    h = _headers(client)
    for key, status in (("java", "applied"), ("junior", "skipped")):
        r = client.post(f"/api/v1/jobs/{jobs[key]}/status", json={"status": status}, headers=h)
        assert r.status_code == 200
    assert _got(client, jobs, application_status="applied") == {"java"}
    assert _got(client, jobs, application_status="untracked") == {"backend", "data", "manager"}
    assert "junior" not in _got(client, jobs)  # dismissed
    assert "junior" in _got(client, jobs, include_dismissed="true")

    client.put(f"/api/v2/jobs/{jobs['data']}/eligibility", json={"verdict": "ineligible"},
               headers=h)  # fmt: skip
    assert "data" not in _got(client, jobs)
    assert _got(client, jobs, eligibility="rejected") == {"data"}

    score = svc.runs.get_job(jobs["java"]).priority
    assert score is not None
    assert "java" in _got(client, jobs, score_min=int(score))
    assert "java" not in _got(client, jobs, score_min=int(score) + 1)


def test_pages_total_and_order(client: TestClient, jobs: dict[str, str]) -> None:
    first = client.get(URL, params={"limit": 2}).json()
    assert first["total"] == 5 and len(first["items"]) == 2
    rest, cursor = [], first["next_cursor"]
    while cursor:
        page = client.get(URL, params={"limit": 2, "cursor": cursor}).json()
        rest += page["items"]
        cursor = page["next_cursor"]
    every = first["items"] + rest
    assert {j["id"] for j in every} == set(jobs.values()) and len(every) == 5
    scores = [j["priority"] for j in every]
    assert scores == sorted(scores, reverse=True)
    newest = client.get(URL, params={"sort": "recent"}).json()["items"]
    assert newest[0]["id"] == jobs["manager"]
    assert client.get(URL, params={"colour": "red"}).status_code == 400


def test_options_count_open_jobs(client: TestClient, jobs: dict[str, str]) -> None:
    o = client.get("/api/v2/jobs/options").json()["options"]
    assert {"value": "IN", "label": "India", "count": 4} in o["country"]
    assert o["country"][0]["value"] == "IN"
    assert any(x["value"] == "Pune" and x["count"] == 2 for x in o["city"])
    assert any(x["value"] == "java" and x["count"] == 2 for x in o["skill"])
    assert [x["value"] for x in o["industry"]] == ["Finance"]


def test_a_saved_view_keeps_every_filter(client: TestClient, jobs: dict[str, str]) -> None:
    filters = {"title": ["Senior Java Engineer"], "experience_min": 8, "company_tier": ["1"],
               "application_status": ["untracked"], "score_min": 0, "eligibility": ["eligible"],
               "salary_min": 100, "salary_currency": "INR"}  # fmt: skip
    r = client.post("/api/v2/saved-searches", json={"name": "Java, big companies",
                    "filters": filters}, headers=_headers(client))  # fmt: skip
    assert r.status_code == 201, r.text
    saved = r.json()["saved_search"]["filters"]
    assert saved == filters
    again = jf.parse(saved)
    assert again.to_json() == saved
    assert str(uuid.UUID(r.json()["saved_search"]["id"]))
