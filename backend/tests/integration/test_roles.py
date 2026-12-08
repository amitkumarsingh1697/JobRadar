"""A user's role families (M3.3b; API-ROLE-01..06, PRD-ROLE-002..004/006, TC-ROLE-02..05/08)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import AppUser
from jobradar.infrastructure.db.scope import user_scope
from jobradar.interfaces.api.app import create_app
from tests.integration.test_api import ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
ACTOR = Actor.cli()


@pytest.fixture
def svc(api_svc: Services) -> Services:  # noqa: F811
    return api_svc


def _java_profile(svc: Services) -> None:
    for name in ("Java", "Spring Boot", "Kafka", "Microservices", "SQL", "REST API", "Hibernate"):
        svc.career.add_skill(ACTOR, name, tier="primary" if name == "Java" else "secondary")
    svc.career.add_entry(ACTOR, "experience", {"title": "Senior Java Developer",
                                                "employer_name": "Acme", "start_month": "2020-01",
                                                "is_current": True})  # fmt: skip
    svc.career.add_entry(ACTOR, "experience", {"title": "Backend Engineer",
                                                "employer_name": "Beta", "start_month": "2016-06",
                                                "end_month": "2019-12"})  # fmt: skip
    v = svc.career.profile()["version"]
    svc.career.update(ACTOR, v, {"seniority_level": "senior"})


def test_suggest_approve_reject_and_resuggest(svc: Services) -> None:  # TC-ROLE-02, TC-ROLE-04
    assert svc.roles.suggest(ACTOR) == []  # empty profile: nothing to suggest
    _java_profile(svc)
    items = svc.roles.suggest(ACTOR)
    by_slug = {r["role_family"]["slug"]: r for r in items}
    java = by_slug["java_backend"]
    assert java["state"] == "suggested" and java["suggestion_score"] >= 80
    assert {r["kind"] for r in java["reasons"]} == {"skills", "titles", "experience"}
    assert (java["seniority_min"], java["seniority_max"]) == ("senior", "staff")
    assert "engineering_manager" not in by_slug
    approved = svc.roles.update(ACTOR, java["id"], state="approved", priority=1,
                                excluded_titles=["Sales Engineer", "sales engineer", " "])  # fmt: skip
    assert approved["state"] == "approved" and approved["decided_at"]
    assert approved["excluded_titles"] == ["Sales Engineer"]
    # Re-suggesting keeps the user's decision and refreshes the score.
    again = {r["role_family"]["slug"]: r for r in svc.roles.suggest(ACTOR)}
    assert again["java_backend"]["state"] == "approved" and again["java_backend"]["priority"] == 1
    others = [r for r in again.values() if r["state"] == "suggested"]
    for r in others:
        svc.roles.update(ACTOR, r["id"], state="rejected")
    after = svc.roles.suggest(ACTOR)
    assert all(r["state"] != "suggested" for r in after)  # rejected ones stay rejected


def test_add_by_hand_and_validation(svc: Services) -> None:  # TC-ROLE-04, TC-ROLE-05
    em = svc.roles.add(ACTOR, "engineering_manager")
    assert em["state"] == "approved" and em["role_family"]["name"]
    with pytest.raises(ConflictError):
        svc.roles.add(ACTOR, "engineering_manager")
    with pytest.raises(NotFoundError):
        svc.roles.add(ACTOR, "astronaut")
    for bad in ({"state": "maybe"}, {"priority": 0}, {"seniority_min": "wizard"},
                {"custom_titles": ["x" * 121]}, {"custom_titles": [f"t{i}" for i in range(21)]}):  # fmt: skip
        with pytest.raises(ValidationFailedError):
            svc.roles.update(ACTOR, em["id"], **bad)
    svc.roles.update(ACTOR, em["id"], seniority_min="manager")
    with pytest.raises(ValidationFailedError, match="above the highest"):
        svc.roles.update(ACTOR, em["id"], seniority_max="senior")
    cleared = svc.roles.update(ACTOR, em["id"], clear=frozenset({"seniority_min"}))
    assert cleared["seniority_min"] is None
    with pytest.raises(NotFoundError):
        svc.roles.update(ACTOR, "nope", state="approved")


def test_strategy_for_approved_families(svc: Services) -> None:  # TC-ROLE-08
    _java_profile(svc)
    assert svc.roles.strategies() == []
    java = next(r for r in svc.roles.suggest(ACTOR) if r["role_family"]["slug"] == "java_backend")
    svc.roles.update(ACTOR, java["id"], state="approved", custom_titles=["JVM Engineer"])
    svc.roles.add(ACTOR, "frontend")
    fe = next(r for r in svc.roles.list_roles() if r["role_family"]["slug"] == "frontend")
    svc.roles.update(ACTOR, fe["id"], state="rejected")
    [s] = svc.roles.strategies()
    assert s["role_family"] == "java_backend" and "JVM Engineer" in s["alternative_titles"]
    assert s["skill_keywords"] == ["java"]  # only primary skills
    assert "Frontend Engineer" in s["excluded_titles"] or any(
        "rontend" in x for x in s["excluded_titles"])  # fmt: skip
    assert s["seniority_variants"][:2] == ["senior", "sr"]


def test_role_families_are_per_user(svc: Services, sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as s:
        users = [AppUser(email=e, status="active", role="user") for e in ("a@x.test", "b@x.test")]
        s.add_all(users)
        s.flush()
        a, b = str(users[0].id), str(users[1].id)
    with user_scope(a):
        mine = svc.roles.add(ACTOR, "devops_sre")
    with user_scope(b):
        assert svc.roles.list_roles() == []
        with pytest.raises(NotFoundError):
            svc.roles.update(ACTOR, mine["id"], state="rejected")
        assert svc.roles.add(ACTOR, "devops_sre")["id"] != mine["id"]


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        _login(c, svc)
        yield c


def test_api_roles(client: TestClient, svc: Services) -> None:
    h = _headers(client)
    fams = client.get("/api/v1/role-families").json()["items"]
    assert {"java_backend", "engineering_manager"} <= {f["slug"] for f in fams}
    _java_profile(svc)
    r = client.post("/api/v1/career/roles/suggest", headers=h)
    assert r.status_code == 200
    rid = next(i["id"] for i in r.json()["items"] if i["role_family"]["slug"] == "java_backend")
    r = client.patch(f"/api/v1/career/roles/{rid}", json={"state": "approved", "priority": 1,
                     "seniority_min": "senior", "seniority_max": "principal"}, headers=h)  # fmt: skip
    assert r.status_code == 200 and r.json()["role"]["seniority_max"] == "principal"
    r = client.patch(f"/api/v1/career/roles/{rid}", json={"seniority_min": "boss"}, headers=h)
    assert r.status_code == 422
    r = client.post("/api/v1/career/roles", json={"family": "ml_engineering"}, headers=h)
    assert r.status_code == 201
    assert client.post("/api/v1/career/roles", json={"family": "ml_engineering"},
                       headers=h).status_code == 409  # fmt: skip
    assert client.post("/api/v1/career/roles", json={"family": "nope_x"},
                       headers=h).status_code == 404  # fmt: skip
    items = client.get("/api/v1/career/roles").json()["items"]
    assert items[0]["role_family"]["slug"] == "java_backend"  # priority first
    strat = client.get("/api/v1/career/search-strategy").json()["items"]
    assert [s["role_family"] for s in strat] == ["java_backend", "ml_engineering"]
