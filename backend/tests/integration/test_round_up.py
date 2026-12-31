"""The regular round-up of matching jobs (JR-P2-06)."""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import ValidationFailedError
from jobradar.application.notifications import NotificationService
from jobradar.application.round_up import RoundUpService, RoundUpSettings, is_due
from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import Job, Notification, NotificationItem
from tests.integration.people import wants_jobs_in
from tests.integration.test_api import CLI, _headers, _login
from tests.integration.test_api import client as client  # noqa: PLC0414 (fixture)
from tests.integration.test_api import svc as svc  # noqa: PLC0414 (fixture)

pytestmark = pytest.mark.integration


def _job(svc: Services, title: str, company: str, location: str = "Bengaluru, India") -> str:
    return str(svc.intake.from_text(
        CLI, title=title, company=company, location=location, url=None,
        text=f"{title} at {location}. 5+ years with Java and Spring Boot. "
             "Salary ₹70,00,000 - ₹90,00,000 per year.",
    ).job_id)  # fmt: skip


class Rounds:
    """The service at a time the test moves."""

    def __init__(self, svc: Services) -> None:
        self.now = datetime.now(UTC).replace(hour=12) + timedelta(days=1)
        sessions = svc.auth._sessions
        self.notes = NotificationService(sessions, svc.runs, svc.exports, svc.preferences,
                                         clock=lambda: self.now)  # fmt: skip
        self.allowed = True
        self.service = RoundUpService(
            sessions, svc.search, self.notes, explain=svc.matching.explain,
            allowed=lambda: self.allowed, clock=lambda: self.now,
        )  # fmt: skip
        self.service.update({"min_score": 0, "quiet_start": None, "quiet_end": None})


@pytest.fixture
def rounds(svc: Services) -> Rounds:
    wants_jobs_in(svc, "IN")
    return Rounds(svc)


def _sent(sessions: sessionmaker[Session]) -> list[dict[str, Any]]:
    with sessions() as s:
        return [n.payload for n in s.scalars(
            select(Notification).where(Notification.dedupe_key.like("roundup:%"))
            .order_by(Notification.created_at)
        )]  # fmt: skip


def test_announces_once_then_reminds_once(
    svc: Services, rounds: Rounds, sessions: sessionmaker[Session]
) -> None:
    first = _job(svc, "Senior Java Engineer", "Globex")
    second = _job(svc, "Senior Backend Engineer", "Acme")
    svc.matching.run()
    r = rounds.service.run()
    assert (r.messages, r.jobs, r.reminders) == (1, 2, 0)
    (msg,) = _sent(sessions)
    text = msg["text"]
    assert text.startswith("2 new matches for you")
    assert "Senior Java Engineer\nGlobex · Bengaluru" in text and "Match " in text
    assert "₹" in text and "Why: " in text
    assert len(msg["buttons"]) == 2
    assert any(b.get("callback_data") == f"st:{uuid.UUID(first).hex}:applied"
               for row in msg["buttons"] for b in row)  # fmt: skip

    # Too soon, then due with nothing to say: no message, and the clock still moves on.
    rounds.now += timedelta(hours=1)
    assert rounds.service.run().messages == 0
    rounds.now += timedelta(hours=5)
    assert rounds.service.run().messages == 0
    assert rounds.service.settings().last_run_at == rounds.now

    # Three days on, only the job nobody touched is worth a reminder, and only once.
    svc.tracker.set_status(CLI, first, "applied")
    rounds.now += timedelta(days=3)
    r = rounds.service.run()
    assert (r.messages, r.jobs, r.reminders) == (1, 0, 1)
    assert _sent(sessions)[-1]["text"].startswith(
        "Still open and waiting for you\n\n1. Senior Back"
    )
    with sessions() as s:
        assert s.scalars(select(NotificationItem.job_id)
                         .where(NotificationItem.reason == "reminder")).all() == [uuid.UUID(second)]  # fmt: skip
    rounds.now += timedelta(days=1)
    assert rounds.service.run().messages == 0


def test_same_title_at_one_company_is_one_entry(
    svc: Services, rounds: Rounds, sessions: sessionmaker[Session]
) -> None:
    for city in ("Bengaluru, India", "Pune, India", "Hyderabad, India"):
        _job(svc, "Staff Java Engineer", "Okta", city)
    svc.matching.run()
    found = rounds.service.send()
    assert found is not None and len(found.new) == 3
    assert found.text.startswith("1 new match for you") and "3 listings" in found.text
    _job(svc, "Staff Java Engineer", "Okta", "Chennai, India")  # listed again: not news
    svc.matching.run()
    rounds.now += timedelta(hours=6)
    assert rounds.service.run().messages == 0


def test_only_recent_open_matches_above_the_minimum(
    svc: Services, rounds: Rounds, sessions: sessionmaker[Session]
) -> None:
    old = _job(svc, "Senior Java Engineer", "Globex")
    _job(svc, "Java Developer", "Abroad Inc", "Berlin, Germany")  # not a place they chose
    svc.matching.run()
    with sessions() as s, s.begin():
        s.execute(update(Job).where(Job.id == uuid.UUID(old))
                  .values(first_seen_at=rounds.now - timedelta(days=4)))  # fmt: skip
    assert rounds.service.preview() is None
    _job(svc, "Senior Java Engineer", "Initech")
    svc.matching.run()
    assert rounds.service.preview() is not None
    rounds.service.update({"min_score": 100})
    assert rounds.service.preview() is None


def test_five_jobs_then_the_rest_next_time(svc: Services, rounds: Rounds) -> None:
    for i in range(7):
        _job(svc, f"Senior Java Engineer {'ABCDEFG'[i]}", f"Company {'ABCDEFG'[i]}")
    svc.matching.run()
    found = rounds.service.send()
    assert found is not None and len(found.new) == 5 and "And 2 more" in found.text
    again = rounds.service.send() if _tick(rounds) else None
    assert again is not None and len(again.new) == 2


def _tick(rounds: Rounds) -> bool:
    rounds.now += timedelta(hours=6)
    return True


def test_off_switches(svc: Services, rounds: Rounds) -> None:
    _job(svc, "Senior Java Engineer", "Globex")
    svc.matching.run()
    rounds.allowed = False
    assert rounds.service.run().messages == 0
    rounds.allowed = True
    rounds.service.update({"enabled": False})
    assert rounds.service.run().messages == 0


def test_links_count_utf16_units(svc: Services, rounds: Rounds) -> None:
    from jobradar.application.round_up import _Text

    t = _Text()
    t.add("🚀 ")
    t.link("Java 🚀", "https://jobs.example.test/1")
    t.link("no link", "javascript:alert(1)")
    assert t.entities == [
        {"type": "text_link", "offset": 3, "length": 7, "url": "https://jobs.example.test/1"}
    ]


def test_due_times_in_the_persons_time_zone() -> None:
    s = RoundUpSettings()
    at = lambda h, m=0: datetime(2027, 1, 5, h, m, tzinfo=UTC)  # noqa: E731
    assert not is_due(s, at(17, 0), "Asia/Kolkata")  # 22:30
    assert not is_due(s, at(2, 0), "Asia/Kolkata")  # 07:30
    assert is_due(s, at(3, 0), "Asia/Kolkata")  # 08:30
    ran = dataclasses.replace(s, last_run_at=at(3, 0))
    assert not is_due(ran, at(8, 0), "Asia/Kolkata")
    assert is_due(ran, at(8, 45), "Asia/Kolkata")  # the hourly tick drifts a little
    assert not is_due(dataclasses.replace(ran, enabled=False), at(12), "Asia/Kolkata")
    assert is_due(RoundUpSettings(quiet_start=None, quiet_end=None), at(20), "Not/AZone")


def test_settings_api(client: TestClient, svc: Services) -> None:
    url = "/api/v2/round-up"
    assert client.get(url).status_code == 401
    _login(client, svc)
    got = client.get(url).json()["round_up"]
    assert (got["enabled"], got["every_hours"], got["min_score"]) == (True, 6, 70)
    assert (got["quiet_start"], got["quiet_end"], got["last_run_at"]) == (
        "22:00:00",
        "08:00:00",
        None,
    )
    r = client.patch(url, json={"every_hours": 12, "quiet_start": None, "quiet_end": None},
                     headers=_headers(client))  # fmt: skip
    got = r.json()["round_up"]
    assert (got["every_hours"], got["quiet_start"], got["min_score"]) == (12, None, 70)
    for bad in ({"every_hours": 0}, {"min_score": 101}, {"quiet_start": "21:00"}, {"x": 1}):
        assert client.patch(url, json=bad, headers=_headers(client)).status_code == 422, bad
    assert client.get(f"{url}/preview").json() == {"text": None}
    with pytest.raises(ValidationFailedError):
        svc.round_up.update({"quiet_end": time(8), "nope": 1})
