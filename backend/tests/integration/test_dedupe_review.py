"""Reviewed duplicates (M5.4c): API-OPS-13/14 and split; TC-DEDUP-05, TC-ADM-04."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import (
    Application,
    DedupeCandidate,
    Job,
    JobEvent,
    JobMatch,
    SourceJobIdentity,
)
from jobradar.interfaces.api.app import create_app
from tests.integration.people import wants_jobs_in
from tests.integration.test_api import CLI, ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration


@pytest.fixture
def owner(api_svc: Services) -> Iterator[TestClient]:  # noqa: F811
    with TestClient(create_app(api_svc), base_url=ORIGIN) as c:
        _login(c, api_svc)
        yield c


def _pair(
    svc: Services, sessions: sessionmaker[Session], company: str = "Acme"
) -> tuple[str, str, str]:
    wants_jobs_in(svc, "IN")
    older = str(svc.intake.from_text(
        CLI, title="Senior Java Engineer", company=company, location="Pune",
        text="Senior Java Engineer: Java and Spring Boot services.",
    ).job_id)  # fmt: skip
    newer = str(svc.intake.from_text(
        CLI, title="Senior Java Engineer (Backend)", company=company, location="Pune",
        text="Senior Java Engineer (Backend): Java, Spring Boot and Kafka.",
    ).job_id)  # fmt: skip
    a, b = sorted((uuid.UUID(older), uuid.UUID(newer)))
    with sessions.begin() as s:
        s.execute(update(Job).where(Job.id == uuid.UUID(older))
                  .values(first_seen_at=datetime.now(UTC) - timedelta(days=3)))  # fmt: skip
        cand = s.scalar(select(DedupeCandidate).where(DedupeCandidate.job_a == a,
                                                      DedupeCandidate.job_b == b))  # fmt: skip
        if cand is None:  # collection proposes it when the titles are close enough
            cand = DedupeCandidate(job_a=a, job_b=b, similarity=93.5,
                                   signals={"title": 93.5, "location_overlap": True})  # fmt: skip
            s.add(cand)
            s.flush()
        cid = str(cand.id)
    return cid, older, newer


def test_merge_moves_saves_and_applications_and_split_undoes_it(
    owner: TestClient,
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-DEDUP-05, PRD-JOB-007
    cid, older, newer = _pair(api_svc, sessions)
    api_svc.tracker.set_status(CLI, newer, "applied")
    api_svc.search.set_state(newer, "saved")

    queue = owner.get("/api/v1/admin/dedupe-candidates").json()["items"]
    assert [q["id"] for q in queue] == [cid]
    assert queue[0]["same_place"] and {queue[0]["a"]["id"], queue[0]["b"]["id"]} == {older, newer}
    assert owner.get(f"/api/v2/jobs/{newer}/postings").json()["possible_duplicates"]

    url = f"/api/v1/admin/dedupe-candidates/{cid}/decision"
    bad = owner.post(url, json={"decision": "merge", "keep": str(uuid.uuid4())},
                     headers=_headers(owner))  # fmt: skip
    assert bad.status_code == 422
    assert owner.post(url, json={"decision": "merge"}).status_code == 403  # CSRF
    merged = owner.post(url, json={"decision": "merge"}, headers=_headers(owner))
    assert merged.status_code == 200, merged.text
    row = merged.json()["candidate"]
    assert row["status"] == "merged" and row["survivor_id"] == older  # the one seen first
    assert (
        owner.post(url, json={"decision": "distinct"}, headers=_headers(owner)).status_code == 409
    )

    with sessions() as s:
        loser = s.get(Job, uuid.UUID(newer))
        assert loser is not None and str(loser.merged_into_id) == older
        assert s.scalar(select(Application.job_id)) == uuid.UUID(older)
        state = s.scalar(select(JobMatch.user_state).where(JobMatch.job_id == uuid.UUID(older)))
        assert state == "saved"
        owners = set(s.scalars(select(SourceJobIdentity.job_id)))
        assert owners == {uuid.UUID(older)}  # every posting now lands on the survivor
        kinds = s.scalars(select(JobEvent.kind).where(JobEvent.kind == "merged")).all()
        assert len(kinds) == 2

    listed = {j["id"] for j in owner.get("/api/v1/jobs?limit=50").json()["items"]}
    assert older in listed and newer not in listed
    found = owner.get("/api/v2/jobs/search").json()
    assert newer not in {j["job_id"] for j in found["items"]}
    assert owner.get(f"/api/v2/jobs/{newer}").json()["merged_into_id"] == older
    assert owner.get("/api/v1/admin/dedupe-candidates").json()["items"] == []

    split = owner.post(f"/api/v1/admin/dedupe-candidates/{cid}/split", headers=_headers(owner))
    assert split.status_code == 200 and split.json()["candidate"]["status"] == "distinct"
    with sessions() as s:
        assert s.scalar(select(Job.merged_into_id).where(Job.id == uuid.UUID(newer))) is None
        moved_back = s.scalars(
            select(SourceJobIdentity.job_id).where(SourceJobIdentity.job_id == uuid.UUID(newer))
        ).all()
        assert moved_back
        assert s.scalar(select(Application.job_id)) == uuid.UUID(older)  # stays on survivor
    again = owner.post(f"/api/v1/admin/dedupe-candidates/{cid}/split", headers=_headers(owner))
    assert again.status_code == 409
    log = owner.get("/api/v1/admin/audit-events?action=admin.duplicate").json()["items"]
    assert [e["action"] for e in log] == ["admin.duplicate_split", "admin.duplicate_merged"]


def test_distinct_and_keep_choice(
    owner: TestClient,
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-ADM-04
    cid, older, newer = _pair(api_svc, sessions)
    url = f"/api/v1/admin/dedupe-candidates/{cid}/decision"
    kept = owner.post(url, json={"decision": "merge", "keep": newer}, headers=_headers(owner))
    assert kept.json()["candidate"]["survivor_id"] == newer
    with sessions() as s:
        assert str(s.scalar(select(Job.merged_into_id).where(Job.id == uuid.UUID(older)))) == newer

    cid2, a2, _ = _pair(api_svc, sessions, company="Globex")
    no = owner.post(f"/api/v1/admin/dedupe-candidates/{cid2}/decision",
                    json={"decision": "distinct"}, headers=_headers(owner))  # fmt: skip
    assert no.json()["candidate"]["status"] == "distinct"
    assert owner.get(f"/api/v2/jobs/{a2}/postings").json()["possible_duplicates"] == []
    done = owner.get("/api/v1/admin/dedupe-candidates?status=distinct").json()["items"]
    assert [d["id"] for d in done] == [cid2]
    assert owner.post(f"/api/v1/admin/dedupe-candidates/{uuid.uuid4()}/decision",
                      json={"decision": "distinct"},
                      headers=_headers(owner)).status_code == 404  # fmt: skip
    assert owner.get("/api/v1/admin/employer-merge-candidates").status_code == 200
