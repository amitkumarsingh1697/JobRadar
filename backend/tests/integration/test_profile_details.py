"""Profile details and expected salary (JR-P1-05, JR-P1-06)."""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import AuditEvent, ProfileRevision
from jobradar.interfaces.api.app import create_app
from tests.integration.test_api import ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
URL = "/api/v1/career/details"


@pytest.fixture
def svc(api_svc: Services) -> Services:  # noqa: F811
    return api_svc


@pytest.fixture
def client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(svc), base_url=ORIGIN) as c:
        _login(c, svc)
        yield c


def _approved_profile(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as s:
        s.add(ProfileRevision(
            revision=1, status="approved", source_sha256="x" * 64, actor_kind="cli",
            data={"contact": {"name": "Asha Rao", "phone": "+91 98100 00000",
                              "location": "Noida, India"}},
        ))  # fmt: skip


def test_details_fill_once_from_the_profile_file(
    client: TestClient, sessions: sessionmaker[Session]
) -> None:
    _approved_profile(sessions)
    d = client.get(URL).json()["details"]
    assert (d["full_name"], d["phone"], d["city"]) == ("Asha Rao", "+91 98100 00000",
                                                      "Noida, India")  # fmt: skip
    assert d["email"]  # the sign-in address, shown read-only
    assert d["current_ctc"] is None and d["notice_period_days"] is None
    assert d["completeness"]["required"]["full_name"] is True
    # Cleared by the owner: the file is not copied again.
    r = client.patch(URL, headers=_headers(client), json={"phone": None})
    assert r.status_code == 200 and r.json()["details"]["phone"] is None
    assert client.get(URL).json()["details"]["phone"] is None


def test_details_save_and_validate(client: TestClient, sessions: sessionmaker[Session]) -> None:
    h = _headers(client)
    body = {
        "full_name": "  Asha   Rao ", "city": "Gurugram", "country_code": "in",
        "current_ctc_amount": "4500000", "current_ctc_currency": "inr",
        "current_ctc_period": "year", "notice_period_days": 60, "notice_negotiable": True,
        "cover_letter_text": "Dear team,\r\nI build payment systems.",
    }  # fmt: skip
    r = client.patch(URL, headers=h, json=body)
    assert r.status_code == 200, r.text
    d = r.json()["details"]
    assert d["full_name"] == "Asha Rao" and d["country_code"] == "IN"
    assert d["current_ctc"] == {"amount": "4500000.00", "currency": "INR", "period": "year"}
    assert d["notice_period_days"] == 60 and d["notice_negotiable"] is True
    assert d["cover_letter_text"] == "Dear team,\nI build payment systems."
    assert d["cover_letter_updated_at"]
    assert client.get(URL).json()["details"]["full_name"] == "Asha Rao"
    # The audit names fields, never the CTC value.
    with sessions() as s:
        events = s.scalars(
            select(AuditEvent).where(AuditEvent.action == "profile.details_updated")
        ).all()
        assert events and "4500000" not in str([e.details for e in events])
    bad = [
        {"notice_period_days": 400},
        {"notice_period_days": -1},
        {"current_ctc_amount": 0},
        {"current_ctc_period": "week"},
        {"country_code": "IND"},
        {"phone": "call me"},
        {"full_name": ""},
        {"cover_letter_text": "x" * 20001},
        {"unknown": 1},
        {},
    ]
    for change in bad:
        assert client.patch(URL, headers=h, json=change).status_code == 422, change
    # A CTC needs all three parts or none.
    r = client.patch(URL, headers=h, json={"current_ctc_currency": None})
    assert r.status_code == 422
    r = client.patch(URL, headers=h, json={"current_ctc_amount": None,
                                          "current_ctc_currency": None,
                                          "current_ctc_period": None})  # fmt: skip
    assert r.status_code == 200 and r.json()["details"]["current_ctc"] is None


def test_details_need_a_session(svc: Services) -> None:
    with TestClient(create_app(svc), base_url=ORIGIN) as anon:
        assert anon.get(URL).status_code == 401


def test_cover_letter_upload(client: TestClient) -> None:
    h = _headers(client)
    text = "Dear hiring team,\n\nI have led backend teams for nine years. " * 8
    files = {"file": ("letter.txt", text.encode(), "text/plain")}
    r = client.post(f"{URL}/cover-letter", headers=h, files=files)
    assert r.status_code == 200, r.text
    assert r.json()["details"]["cover_letter_text"].startswith("Dear hiring team")
    files = {"file": ("letter.bin", b"\x00\x01\x02" * 50, "application/octet-stream")}
    assert client.post(f"{URL}/cover-letter", headers=h, files=files).status_code == 422


def test_expected_salary(client: TestClient, svc: Services) -> None:
    h = _headers(client)
    url = "/api/v1/preferences/search"
    r = client.patch(url, headers=h, json={
        "salary_floor_amount": 6_000_000, "salary_floor_currency": "INR",
        "salary_floor_period": "year", "salary_target_amount": 8_000_000,
        "salary_flex_pct": 10, "salary_negotiable": True,
    })  # fmt: skip
    assert r.status_code == 200, r.text
    search = r.json()["search"]
    assert Decimal(str(search["salary_target_amount"])) == Decimal(8_000_000)
    assert search["salary_flex_pct"] == 10 and search["salary_negotiable"] is True
    # The v1 floor follows an annual INR floor, so JR_MATCH_SOURCE=v1 agrees.
    assert svc.preferences.current().prefs.compensation.floor_inr_annual == 6_000_000
    r = client.patch(url, headers=h, json={"salary_floor_amount": 7_000_000})
    assert svc.preferences.current().prefs.compensation.floor_inr_annual == 7_000_000
    for change in (
        {"salary_target_amount": 5_000_000},  # below the minimum
        {"salary_flex_pct": 60},
        {"salary_flex_pct": True},
        {"salary_negotiable": "yes"},
        {"salary_target_amount": "lots"},
    ):
        assert client.patch(url, headers=h, json=change).status_code == 422, change
    # Clearing the floor needs the preferred amount cleared too.
    r = client.patch(url, headers=h, json={"salary_floor_amount": None,
                                          "salary_floor_currency": None,
                                          "salary_floor_period": None})  # fmt: skip
    assert r.status_code == 422
    r = client.patch(url, headers=h, json={"salary_floor_amount": None,
                                          "salary_floor_currency": None,
                                          "salary_floor_period": None,
                                          "salary_target_amount": None})  # fmt: skip
    assert r.status_code == 200 and r.json()["search"]["salary_floor_amount"] is None
