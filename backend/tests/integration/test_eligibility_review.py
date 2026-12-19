"""JR-P1-01: Needs Review reads the matching; your own verdict wins and is audited."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.exports import ExportFilters
from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import AppUser, AuditEvent, JobMatch
from tests.integration.test_api import _headers, _login
from tests.integration.test_api import client as client  # noqa: PLC0414 (fixture)
from tests.integration.test_api import svc as svc  # noqa: PLC0414 (fixture)
from tests.integration.test_search import _jobs

V1 = "/api/v1"
V2 = "/api/v2"


def _verdicts(sessions: sessionmaker[Session], jobs: dict[str, str]) -> None:
    verdicts = {"java": "likely_eligible", "python": "ineligible", "rust": "unknown"}
    with sessions() as s, s.begin():
        owner = s.scalar(select(AppUser.id).order_by(AppUser.created_at).limit(1))
        for key, verdict in verdicts.items():
            values = {"eligibility": verdict, "scoring_version": "m2.0", "band": "good",
                      "rank_score": 60, "confidence": "medium", "salary_status": "near_floor"}  # fmt: skip
            s.execute(
                pg_insert(JobMatch)
                .values(user_id=owner, job_id=uuid.UUID(jobs[key]), **values)
                .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values)
            )


def _listed(client: TestClient, eligibility: str) -> dict[str, dict[str, object]]:
    r = client.get(f"{V1}/jobs", params={"eligibility": eligibility})
    assert r.status_code == 200, r.text
    return {j["id"]: j for j in r.json()["items"]}


def test_lists_and_counts_follow_the_matching(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    jobs = _jobs(svc)
    _verdicts(sessions, jobs)
    _login(client, svc)
    review = _listed(client, "uncertain")
    assert set(review) == {jobs["rust"]}
    assert review[jobs["rust"]]["eligibility_source"] == "matching"
    eligible = _listed(client, "eligible")
    assert jobs["java"] in eligible and eligible[jobs["java"]]["salary_status"] == "near_floor"
    assert jobs["python"] in _listed(client, "rejected")
    counts = client.get(f"{V1}/jobs/counts").json()["counts"]
    assert counts["review"] == 1


def test_your_verdict_wins_survives_and_is_audited(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    jobs = _jobs(svc)
    _verdicts(sessions, jobs)
    _login(client, svc)
    rust = jobs["rust"]
    why = client.get(f"{V2}/jobs/{rust}/eligibility")
    assert why.status_code == 200, why.text
    body = why.json()
    assert body["eligibility"] == "uncertain" and body["decided_by"] == "matching"
    assert body["recommended_action"] and body["your_verdict"] is None
    assert {"missing", "evidence", "confidence", "failed"} <= set(body)

    put = client.put(f"{V2}/jobs/{rust}/eligibility", headers=_headers(client),
                     json={"verdict": "eligible", "note": "  They hire in India  "})  # fmt: skip
    assert put.status_code == 200, put.text
    assert put.json()["decided_by"] == "you"
    assert put.json()["your_verdict"]["note"] == "They hire in India"
    assert jobs["rust"] in _listed(client, "eligible")
    assert client.get(f"{V1}/jobs/counts").json()["counts"]["review"] == 0

    # a matching re-run does not undo it
    _verdicts(sessions, jobs)
    assert _listed(client, "eligible")[rust]["eligibility_source"] == "you"

    # "Not for me" on an eligible job hides it from the eligible list
    client.put(f"{V2}/jobs/{jobs['java']}/eligibility", headers=_headers(client),
               json={"verdict": "ineligible"})  # fmt: skip
    assert jobs["java"] in _listed(client, "rejected")

    undo = client.delete(f"{V2}/jobs/{rust}/eligibility", headers=_headers(client))
    assert undo.status_code == 200 and undo.json()["decided_by"] == "matching"
    assert rust in _listed(client, "uncertain")

    with sessions() as s:
        actions = list(s.scalars(select(AuditEvent.action).where(
            AuditEvent.target_id == rust, AuditEvent.action.like("job.eligibility%")).order_by(AuditEvent.id)))  # fmt: skip
    assert actions == ["job.eligibility_set", "job.eligibility_cleared"]


def test_bad_verdicts_are_refused(client: TestClient, svc: Services) -> None:
    jobs = _jobs(svc)
    _login(client, svc)
    url = f"{V2}/jobs/{jobs['rust']}/eligibility"
    assert client.put(url, headers=_headers(client), json={"verdict": "maybe"}).status_code == 422
    long = client.put(
        url, headers=_headers(client), json={"verdict": "eligible", "note": "x" * 501}
    )
    assert long.status_code == 422
    assert client.put(f"{V2}/jobs/{uuid.uuid4()}/eligibility", headers=_headers(client),
                      json={"verdict": "eligible"}).status_code == 404  # fmt: skip
    assert client.get(f"{V2}/jobs/not-a-job/eligibility").status_code == 404


def test_exports_list_the_same_jobs_as_the_jobs_list(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    jobs = _jobs(svc)
    _verdicts(sessions, jobs)
    rows = {r["job_id"]: r for r in svc.exports.rows(ExportFilters())}
    # The matching rejected "python", so it is left out even if the old evaluator kept it.
    assert jobs["python"] not in rows
    assert rows[jobs["java"]]["eligibility"] == "eligible"
    assert rows[jobs["rust"]]["eligibility"] == "uncertain"
    only_eligible = svc.exports.rows(ExportFilters(eligibility=("eligible",)))
    assert jobs["java"] in {r["job_id"] for r in only_eligible}
    assert jobs["rust"] not in {r["job_id"] for r in only_eligible}
