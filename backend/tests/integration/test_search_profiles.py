"""Saved searches with their own focus, weights and alerts (JR-P2-01), and "Worth a look"
(JR-P2-03)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.digests import DigestService
from jobradar.application.errors import ValidationFailedError
from jobradar.application.notifications import NotificationService
from jobradar.bootstrap import Services
from jobradar.domain import job_filter as jf
from jobradar.domain.search_lens import Lens
from jobradar.infrastructure.db.models import (
    CandidateProfile,
    Company,
    Job,
    JobMatch,
    JobMatchScore,
    SavedSearch,
)
from tests.integration.people import wants_jobs_in
from tests.integration.test_api import CLI, _headers, _login
from tests.integration.test_api import client as client  # noqa: PLC0414 (fixture)
from tests.integration.test_api import svc as svc  # noqa: PLC0414 (fixture)

pytestmark = pytest.mark.integration
URL = "/api/v2/saved-searches"

ROWS = {  # key: title, company, text
    "lead": ("Lead Backend Engineer", "Acme",
             "8+ years of experience with Java. Salary ₹45,00,000 - ₹54,00,000 per year."),
    "java": ("Senior Java Engineer", "Globex",
             "5+ years with Java and Spring Boot. Salary ₹30,00,000 - ₹36,00,000 per year."),
    "manager": ("Engineering Manager", "Initech",
                "8+ years of experience. Salary ₹70,00,000 - ₹90,00,000 per year."),
    "data": ("Senior Data Engineer", "Umbrella", "5+ years with Python and Airflow."),
}  # fmt: skip


@pytest.fixture
def jobs(svc: Services, client: TestClient, sessions: sessionmaker[Session]) -> dict[str, str]:
    wants_jobs_in(svc, "IN")
    svc.search_prefs.patch_search(CLI, {
        "salary_floor_amount": 6_000_000, "salary_floor_currency": "INR",
        "salary_floor_period": "year", "salary_floor_component": "base",
    })  # fmt: skip
    _login(client, svc)
    ids = {
        k: str(svc.intake.from_text(CLI, title=t, company=c, text=x,
                                    location="Bengaluru, India").job_id)
        for k, (t, c, x) in ROWS.items()
    }  # fmt: skip
    svc.matching.run()
    return ids


def _post(client: TestClient, url: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(url, json=body or {}, headers=_headers(client))


def _create(client: TestClient, **body: Any) -> dict[str, Any]:
    r = _post(client, URL, {"name": "Mine", "filters": {}, **body})
    assert r.status_code == 201, r.text
    return dict(r.json()["saved_search"])


def _parts(sessions: sessionmaker[Session], job: str, **components: float | None) -> None:
    """Give a job known match parts, so scores can be worked out by hand."""
    with sessions() as s, s.begin():
        row = s.scalars(select(JobMatchScore).where(JobMatchScore.job_id == uuid.UUID(job))
                        .order_by(JobMatchScore.computed_at.desc())).first()  # fmt: skip
        assert row is not None
        empty = dict.fromkeys(row.components)
        row.components = {**empty, **components}
        s.execute(update(JobMatch).where(JobMatch.job_id == uuid.UUID(job))
                  .values(preference_fit=60))  # fmt: skip


# ------------------------------------------------------------------ search profiles


def test_weights_and_focus_reorder_one_search_only(
    svc: Services, client: TestClient, jobs: dict[str, str], sessions: sessionmaker[Session]
) -> None:
    _parts(sessions, jobs["java"], core_skills=1.0, leadership=0.0)
    _parts(sessions, jobs["lead"], core_skills=0.0, leadership=1.0)

    def score(key: str, lens: Lens | None) -> float:
        rows = svc.search.listing(jf.parse({}), lens=lens).items
        return next(float(j.priority or 0) for j in rows if j.id == jobs[key])

    usual = {k: score(k, None) for k in jobs}
    leader = Lens(weights={"leadership": "more", "skills": "off"})
    # leadership 0.2, role 0.2, experience 0.15, domain 0.1, education 0.05 -> 0.7
    assert score("lead", leader) == pytest.approx(
        0.75 * 100 * (0.2 + 0.5 * 0.5) / 0.7 + 0.25 * 60, abs=0.06
    )
    assert score("lead", leader) > score("java", leader)
    assert score("java", Lens(weights={"skills": "more"})) > score(
        "lead", Lens(weights={"skills": "more"})
    )
    assert {k: score(k, None) for k in jobs} == usual  # other lists don't change

    only = svc.search.listing(jf.parse({}), lens=Lens(focus=("engineering_manager",))).items
    assert [j.id for j in only] == [jobs["manager"]]


def test_equal_weights_give_the_match_score_itself(
    svc: Services, jobs: dict[str, str]
) -> None:  # the SQL formula and the matching agree
    usual = {j.id: j.priority for j in svc.search.listing(jf.parse({})).items}

    class Same(Lens):
        reweighs = True  # type: ignore[assignment]

    again = {j.id: j.priority for j in svc.search.listing(jf.parse({}), lens=Same()).items}
    assert set(usual) == set(jobs.values()) == set(again)
    for k, v in usual.items():
        assert again[k] == pytest.approx(v, abs=0.15)


def test_create_edit_duplicate_pause_and_run(client: TestClient, jobs: dict[str, str]) -> None:
    row = _create(client, role_focus=["engineering_manager"], weights={"leadership": "more"},
                  min_score=70, alert_mode="daily", channels=["web"])  # fmt: skip
    assert row["weights"] == {"leadership": "more"} and row["paused"] is False
    ran = _post(client, f"{URL}/{row['id']}/run").json()
    assert ran["total"] == 1 and ran["jobs"][0]["id"] == jobs["manager"]
    assert ran["saved_search"]["last_run_at"]
    assert _post(client, f"{URL}/{row['id']}/run").json()["new"] == 0  # none since that run

    r = client.get("/api/v2/jobs/list", params={"search_id": row["id"]})
    assert [j["id"] for j in r.json()["items"]] == [jobs["manager"]]
    assert "search_id" not in r.json()["applied_filters"]

    copy = _post(client, f"{URL}/{row['id']}/duplicate").json()["saved_search"]
    assert copy["name"] == "Mine (copy)" and copy["alert_mode"] == "none"
    assert copy["role_focus"] == ["engineering_manager"] and copy["min_score"] == 70
    second = _post(client, f"{URL}/{row['id']}/duplicate").json()["saved_search"]
    assert second["name"] == "Mine (copy 2)"

    r = client.patch(f"{URL}/{row['id']}", json={"paused": True, "min_score": None},
                     headers=_headers(client))  # fmt: skip
    assert r.json()["saved_search"]["paused"] is True
    assert r.json()["saved_search"]["min_score"] is None

    for bad in ({"weights": {"luck": "more"}}, {"role_focus": ["wizard"]}, {"min_score": 101}):
        r = client.patch(f"{URL}/{row['id']}", json=bad, headers=_headers(client))
        assert r.status_code in (400, 422), bad
    missing = uuid.uuid4()
    assert _post(client, f"{URL}/{missing}/run").status_code == 404
    assert _post(client, f"{URL}/{missing}/duplicate").status_code == 404
    assert client.get("/api/v2/jobs/list", params={"search_id": missing}).status_code == 404


def test_paused_searches_stay_quiet_and_resume_without_a_backlog(
    svc: Services, client: TestClient, jobs: dict[str, str], sessions: sessionmaker[Session]
) -> None:
    row = _create(client, alert_mode="instant", channels=["web"])
    now = datetime.now(UTC) + timedelta(hours=2)
    notes = NotificationService(sessions, svc.runs, svc.exports, svc.preferences,
                                clock=lambda: now)  # fmt: skip
    digests = DigestService(sessions, svc.search, notes, clock=lambda: now)

    def patch(**body: Any) -> None:
        r = client.patch(f"{URL}/{row['id']}", json=body, headers=_headers(client))
        assert r.status_code == 200, r.text

    patch(paused=True)
    assert digests.run().searches == 0
    patch(paused=False)
    with sessions() as s:
        saved = s.scalar(select(SavedSearch))
        assert saved is not None and saved.last_alert_at is not None

    # Below the alert score: nothing. Then one that all jobs reach.
    with sessions() as s, s.begin():
        s.execute(update(SavedSearch).values(last_alert_at=now - timedelta(days=1), min_score=100))
    assert digests.run().jobs == 0
    with sessions() as s, s.begin():
        s.execute(update(SavedSearch).values(last_alert_at=now - timedelta(days=1), min_score=0))
    assert digests.run().jobs == len(jobs)
    assert "(match " in (notes.inbox()[0][0].body or "")


# --------------------------------------------------------------------- worth a look


def _worth(client: TestClient) -> dict[str, list[str]]:
    r = client.get("/api/v2/jobs/list", params={"worth_a_look": "true"})
    assert r.status_code == 200, r.text
    return {j["id"]: j["worth_reasons"] for j in r.json()["items"]}


def test_worth_a_look_needs_a_high_score_pay_just_under_and_a_reason(
    svc: Services, client: TestClient, jobs: dict[str, str], sessions: sessionmaker[Session]
) -> None:
    with sessions() as s, s.begin():
        s.execute(update(JobMatch).values(rank_score=85))
        s.execute(update(Company).values(tier=None))
        s.execute(update(CandidateProfile).values(seniority_level="staff"))
    assert _worth(client) == {}  # nothing speaks for them yet

    with sessions() as s, s.begin():
        s.execute(update(Company).values(tier=1))
    found = _worth(client)
    # 54 of 60 lakh. "java" pays 40% less, "manager" enough, "data" says nothing.
    assert set(found) == {jobs["lead"]}
    assert found[jobs["lead"]] == ["Top pay is 10% below your minimum", "Large company"]
    counts = client.get("/api/v1/jobs/counts").json()["counts"]
    assert counts["worth"] == 1

    svc.search_prefs.patch_search(CLI, {"worth_look_pct": 45})
    assert set(_worth(client)) == {jobs["lead"], jobs["java"]}
    svc.search_prefs.patch_search(CLI, {"worth_look_min_score": 90})
    assert _worth(client) == {}
    svc.search_prefs.patch_search(CLI, {"worth_look_min_score": 80, "worth_look_pct": 0})
    assert _worth(client) == {}  # turned off
    assert client.get("/api/v1/jobs/counts").json()["counts"]["worth"] == 0


def test_following_or_a_step_up_is_a_reason_and_ineligible_never_shows(
    svc: Services, client: TestClient, jobs: dict[str, str], sessions: sessionmaker[Session]
) -> None:
    with sessions() as s, s.begin():
        s.execute(update(JobMatch).values(rank_score=85))
        s.execute(update(Company).values(tier=3))
        employer = s.scalar(select(Job.company_id).where(Job.id == uuid.UUID(jobs["lead"])))
    svc.search_prefs.set_employer(CLI, str(employer), "follow")
    assert _worth(client)[jobs["lead"]][1:] == ["You follow this company"]
    svc.eligibility_review.decide(CLI, jobs["lead"], "ineligible", None)
    assert _worth(client) == {}


@pytest.mark.parametrize("bad", [{"worth_look_pct": 60}, {"worth_look_min_score": -1}])
def test_worth_a_look_limits_are_checked(svc: Services, bad: dict[str, int]) -> None:
    with pytest.raises(ValidationFailedError):
        svc.search_prefs.patch_search(CLI, bad)
