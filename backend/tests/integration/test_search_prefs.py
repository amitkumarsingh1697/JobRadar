"""Where and how a user searches (M3.3c; API-PREF-01..03, 06..08, 10, PRD-PREF-001..005)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.upgrade_checks import FAIL, PASS, UpgradeChecks
from jobradar.bootstrap import Services
from jobradar.config.settings import Mode
from jobradar.infrastructure.db.models import AppUser, Company
from jobradar.infrastructure.db.scope import user_scope
from jobradar.interfaces.api.app import create_app
from tests.integration.test_api import ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
ACTOR = Actor.cli()


@pytest.fixture
def svc(api_svc: Services) -> Services:  # noqa: F811
    return api_svc


def _company(sessions: sessionmaker[Session], name: str, status: str = "approved") -> str:
    with sessions.begin() as s:
        row = Company(name=name, normalized_name=name.lower(), status=status)
        s.add(row)
        s.flush()
        return str(row.id)


def test_backfill_once_from_the_document(svc: Services, sessions: sessionmaker[Session]) -> None:
    _company(sessions, "Blocked Co", "blocked")
    _company(sessions, "Dream Co", "priority")
    _company(sessions, "Plain Co")
    svc.preferences.set_value(ACTOR, "freshness.flag_days", "21")  # a stored document
    checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None)

    def status() -> str:
        return next(c for c in checks.run() if c.name == "Preferences").result

    assert status() == FAIL
    first = svc.search_prefs.backfill_from_preferences()
    assert status() == PASS
    assert first.search and first.locations >= 3
    prefs = svc.search_prefs.all()
    places = [(p["country_code"], p["city"], p["priority"]) for p in prefs["locations"]]
    assert places[0] == ("IN", None, 1)
    assert ("IN", "Noida", 1) in places and ("IN", "Gurugram", 1) in places
    assert all(p[2] in (1, 2) for p in places)
    search = prefs["search"]
    assert search["salary_floor_currency"] == "INR" and search["salary_floor_period"] == "year"
    assert search["salary_floor_amount"] > 0 and search["employment_types"] == ["full_time"]
    current = svc.preferences.current().prefs
    assert search["freshness_max_days"] == current.freshness.exclude_days
    choices = {e["name"]: e["preference"] for e in prefs["employers"]}
    if svc.settings.mode is Mode.SELF_HOSTED:
        assert {"Blocked Co": "exclude", "Dream Co": "follow"}.items() <= choices.items()
        assert "Plain Co" not in choices
    else:
        assert choices == {}  # the shared registry's statuses are not a user's choices
    # Runs once: a second call changes nothing, even after the user edits.
    svc.search_prefs.put_locations(ACTOR, [{"country_code": "DE"}])
    again = svc.search_prefs.backfill_from_preferences()
    assert not again.search and again.locations == 0
    assert [p["country_code"] for p in svc.search_prefs.all()["locations"]] == ["DE"]


def test_locations_replace_and_validate(svc: Services) -> None:  # TC-PREF-01
    rows = svc.search_prefs.put_locations(ACTOR, [
        {"country_code": "in", "city": "  Pune ", "priority": 2, "arrangements": ["onsite"]},
        {"country_code": "DE", "arrangements": ["remote", "hybrid"], "needs_sponsorship": "yes",
         "willing_to_relocate": True},
    ])  # fmt: skip
    assert [(r["country_code"], r["city"]) for r in rows] == [("DE", None), ("IN", "Pune")]
    assert rows[0]["arrangements"] == ["remote", "hybrid"] and rows[0]["needs_sponsorship"] == "yes"
    bad: list[list[dict[str, object]]] = [
        [{"country_code": "XX"}],  # unsupported
        [{"country_code": "India"}],
        [{"country_code": "IN", "priority": 4}],
        [{"country_code": "IN", "priority": True}],
        [{"country_code": "IN", "arrangements": []}],
        [{"country_code": "IN", "arrangements": ["moon"]}],
        [{"country_code": "IN", "needs_sponsorship": "maybe"}],
        [{"country_code": "IN", "enabled": "yes"}],
        [{"country_code": "IN", "salary": 1}],
        [{"country_code": "IN", "city": "Pune"}, {"country_code": "IN", "city": "pune"}],
        [{"country_code": "IN", "city": f"C{i}"} for i in range(31)],
    ]
    for items in bad:
        with pytest.raises(ValidationFailedError):
            svc.search_prefs.put_locations(ACTOR, items)
    assert len(svc.search_prefs.all()["locations"]) == 2  # a refused list changes nothing
    assert svc.search_prefs.put_locations(ACTOR, []) == []


def test_search_settings(svc: Services) -> None:  # TC-PREF-02, TC-SALARY floor in any currency
    s = svc.search_prefs.patch_search(ACTOR, {"remote_mode": "remote_only", "min_relevance": 70})
    assert s["remote_mode"] == "remote_only" and s["min_relevance"] == 70
    assert s["employment_types"] == ["full_time"]  # defaults kept
    s = svc.search_prefs.patch_search(ACTOR, {
        "salary_floor_amount": "150000", "salary_floor_currency": "eur",
        "salary_floor_period": "year", "salary_floor_component": "total",
        "employment_types": ["contract", "full_time", "contract"],
        "excluded_locations": [" Bengaluru ", "Bengaluru", ""],
        "timezone_window": {"min_offset": -1, "max_offset": 5.5},
    })  # fmt: skip
    assert (s["salary_floor_amount"], s["salary_floor_currency"]) == (150000.0, "EUR")
    assert s["employment_types"] == ["full_time", "contract"]
    assert s["excluded_locations"] == ["Bengaluru"]
    assert s["timezone_window"] == {"min_offset": -1.0, "max_offset": 5.5}
    bad = [
        {"remote_mode": "sometimes"},
        {"min_relevance": 101},
        {"freshness_max_days": 0},
        {"salary_floor_amount": -5},
        {"salary_floor_amount": "lots"},
        {"salary_floor_currency": "EURO"},
        {"salary_floor_period": "fortnight"},
        {"salary_floor_amount": None},  # leaves a currency and period without an amount
        {"timezone_window": {"min_offset": 3, "max_offset": 1}},
        {"timezone_window": {"min_offset": -20, "max_offset": 1}},
        {"employment_types": []},
        {"include_undisclosed_salary": "no"},
        {"pay": 1},
    ]
    for changes in bad:
        with pytest.raises(ValidationFailedError):
            svc.search_prefs.patch_search(ACTOR, changes)
    after = svc.search_prefs.all()["search"]
    assert after["salary_floor_amount"] == 150000.0  # refused changes were not kept
    cleared = svc.search_prefs.patch_search(ACTOR, {
        "salary_floor_amount": None, "salary_floor_currency": None, "salary_floor_period": None,
    })  # fmt: skip
    assert cleared["salary_floor_amount"] is None


def test_employers(svc: Services, sessions: sessionmaker[Session]) -> None:  # TC-PREF-03
    acme = _company(sessions, "Acme Robotics")
    row = svc.search_prefs.set_employer(ACTOR, acme, "follow", "  great   team ")
    assert row == {"employer_id": acme, "name": "Acme Robotics", "preference": "follow",
                   "reason": "great team"}  # fmt: skip
    svc.search_prefs.set_employer(ACTOR, acme, "exclude")
    [e] = svc.search_prefs.all()["employers"]
    assert e["preference"] == "exclude" and e["reason"] is None
    assert svc.search_prefs.employer_id_for("acme robotics") == acme
    with pytest.raises(NotFoundError):
        svc.search_prefs.employer_id_for("Nobody Inc")
    with pytest.raises(ValidationFailedError):
        svc.search_prefs.set_employer(ACTOR, acme, "love")
    with pytest.raises(NotFoundError):
        svc.search_prefs.set_employer(ACTOR, "00000000-0000-0000-0000-000000000000", "follow")
    svc.search_prefs.clear_employer(ACTOR, acme)
    assert svc.search_prefs.all()["employers"] == []


def test_preferences_are_per_user(svc: Services, sessions: sessionmaker[Session]) -> None:
    acme = _company(sessions, "Acme Robotics")
    with sessions.begin() as s:
        users = [AppUser(email=e, status="active", role="user") for e in ("a@x.test", "b@x.test")]
        s.add_all(users)
        s.flush()
        a, b = str(users[0].id), str(users[1].id)
    with user_scope(a):
        svc.search_prefs.put_locations(ACTOR, [{"country_code": "IN"}])
        svc.search_prefs.patch_search(ACTOR, {"min_relevance": 90})
        svc.search_prefs.set_employer(ACTOR, acme, "follow")
    with user_scope(b):
        assert svc.search_prefs.all() == {"locations": [], "search": None, "employers": []}
        svc.search_prefs.clear_employer(ACTOR, acme)  # clears only b's (none)
        svc.search_prefs.put_locations(ACTOR, [{"country_code": "DE"}])
    with user_scope(a):
        prefs = svc.search_prefs.all()
        assert [p["country_code"] for p in prefs["locations"]] == ["IN"]
        assert prefs["search"]["min_relevance"] == 90 and len(prefs["employers"]) == 1


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        _login(c, svc)
        yield c


def test_api_preferences(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    h = _headers(client)
    countries = client.get("/api/v1/countries").json()["items"]
    assert "IN" in {c["code"] for c in countries}
    body = client.get("/api/v1/preferences").json()
    assert {"revision", "preferences", "locations", "search", "employers"} <= set(body)
    r = client.put("/api/v1/preferences/locations", headers=h,
                   json=[{"country_code": "IN", "city": "Noida"}])  # fmt: skip
    assert r.status_code == 200 and r.json()["items"][0]["city"] == "Noida"
    r = client.put("/api/v1/preferences/locations", headers=h, json=[{"country_code": "ZZ"}])
    assert r.status_code == 422
    r = client.patch("/api/v1/preferences/search", headers=h, json={"min_relevance": 65})
    assert r.status_code == 200 and r.json()["search"]["min_relevance"] == 65
    r = client.patch("/api/v1/preferences/search", headers=h, json={"min_relevance": "high"})
    assert r.status_code == 422
    acme = _company(sessions, "Acme Robotics")
    r = client.put(f"/api/v1/preferences/employers/{acme}", headers=h,
                   json={"preference": "follow"})  # fmt: skip
    assert r.status_code == 200 and r.json()["employer"]["name"] == "Acme Robotics"
    r = client.put(f"/api/v1/preferences/employers/{acme}", headers=h, json={"preference": "x"})
    assert r.status_code == 422
    missing = "00000000-0000-0000-0000-000000000000"
    r = client.put(f"/api/v1/preferences/employers/{missing}", headers=h,
                   json={"preference": "follow"})  # fmt: skip
    assert r.status_code == 404
    assert len(client.get("/api/v1/preferences/employers").json()["items"]) == 1
    r = client.delete(f"/api/v1/preferences/employers/{acme}", headers=h)
    assert r.status_code == 204
    assert client.get("/api/v1/preferences/employers").json()["items"] == []
    # The v1 document still works as before.
    r = client.patch("/api/v1/preferences", headers=h,
                     json={"path": "freshness.flag_days", "value": "21"})  # fmt: skip
    assert r.status_code == 200
