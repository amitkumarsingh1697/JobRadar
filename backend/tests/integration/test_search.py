"""M4.1: job search, saved and hidden jobs, saved searches (API-JOB-04, 06–11,
API-SRCH-01..05; migration 0019)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.bootstrap import Services
from jobradar.infrastructure.db.models import JobMatch
from tests.integration.people import wants_jobs_in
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
    wants_jobs_in(svc, "IN", "DE")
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


# ------------------------------------------------------------------ feed (M4.2)


def _score(
    sessions: sessionmaker[Session], jobs: dict[str, str], bands: dict[str, tuple[str, float]]
) -> tuple[uuid.UUID, uuid.UUID]:
    """Give the owner a scored match per job and approve one role family for the java
    job; returns (owner id, family id)."""
    from jobradar.infrastructure.db.models import (
        AppUser,
        CandidateRole,
        JobLocation,
        JobRoleMapping,
        RoleFamily,
    )

    with sessions() as s, s.begin():
        owner = s.scalar(select(AppUser.id).order_by(AppUser.created_at).limit(1))
        assert owner is not None
        fam = s.scalar(select(RoleFamily.id).where(RoleFamily.slug == "backend_engineering"))
        assert fam is not None
        for key, (band, rank) in bands.items():
            values = {"band": band, "rank_score": rank, "relevance": rank,
                      "eligibility": "eligible", "geo_eligibility": "eligible",
                      "scoring_version": "m2.0", "user_state": "new"}  # fmt: skip
            s.execute(
                pg_insert(JobMatch)
                .values(user_id=owner, job_id=uuid.UUID(jobs[key]), **values)
                .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values)
            )
        s.execute(text("DELETE FROM job_role_mapping WHERE job_id = :j"), {"j": jobs["java"]})
        s.add(JobRoleMapping(job_id=uuid.UUID(jobs["java"]), role_family_id=fam,
                             confidence=0.9, method="title_exact", classifier_version=3))  # fmt: skip
        s.add(CandidateRole(user_id=owner, role_family_id=fam, state="approved"))
        # the Python job has no parsed place yet in some fixtures: give it Berlin
        if not s.scalar(
            select(JobLocation.id).where(JobLocation.job_id == uuid.UUID(jobs["python"]))
        ):
            s.add(JobLocation(job_id=uuid.UUID(jobs["python"]), raw="Berlin, Germany",
                              country_code="DE", city="Berlin", kind="office", confidence=0.9))  # fmt: skip
    return owner, fam


def test_feed_sections_groups_and_facets(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    jobs = _jobs(svc)
    _login(client, svc)
    _, fam = _score(sessions, jobs, {"java": ("strong", 90), "python": ("good", 70),
                                     "rust": ("weak", 30)})  # fmt: skip

    sections = client.get(f"{V2}/feed/sections").json()["sections"]
    assert sections[0] == {"id": "all", "name": "All roles", "total": 3, "new": 3, "strong": 1}
    assert sections[1]["id"] == str(fam) and sections[1]["total"] == 1

    flat = client.get(f"{V2}/feed").json()
    assert flat["total"] == 3 and [g["key"] for g in flat["groups"]] == ["all"]
    assert [i["job_id"] for i in flat["groups"][0]["items"]] == [
        jobs["java"],
        jobs["python"],
        jobs["rust"],
    ]  # best first

    by_country = client.get(f"{V2}/feed", params={"group_by": "country", "limit": 1}).json()
    keys = {g["key"]: g for g in by_country["groups"]}
    assert keys["DE"]["label"] == "Germany" and keys["DE"]["count"] == 1
    assert sum(g["count"] for g in by_country["groups"]) == 3  # each job once

    two = client.get(f"{V2}/feed", params={"group_by": "remote", "then_by": "salary_band"}).json()
    assert all("subgroups" in g for g in two["groups"])
    assert {s["key"] for g in two["groups"] for s in g["subgroups"]} == {"not_disclosed"}

    in_section = client.get(f"{V2}/feed", params={"section": str(fam)}).json()
    assert in_section["total"] == 1

    # one leaf pages on by itself
    page = client.get(f"{V2}/feed", params={"group": "all", "limit": 2}).json()
    assert len(page["items"]) == 2 and page["next_cursor"]
    rest = client.get(
        f"{V2}/feed", params={"group": "all", "limit": 2, "cursor": page["next_cursor"]}
    ).json()
    assert [i["job_id"] for i in rest["items"]] == [jobs["rust"]] and rest["next_cursor"] is None

    facets = client.get(f"{V2}/feed/facets", params={"band": "strong"}).json()["facets"]
    assert set(facets) == {"country", "salary_band", "remote", "seniority", "employer", "industry"}
    assert sum(v["count"] for v in facets["remote"]) == 1
    assert facets["employer"][0]["label"] == "Acme"

    for bad in ({"group_by": "moon"}, {"then_by": "country"},
                {"group_by": "country", "then_by": "country"}):  # fmt: skip
        assert client.get(f"{V2}/feed", params=bad).status_code == 422, bad
    assert client.get(f"{V2}/feed", params={"band": "nope"}).status_code == 400


# ------------------------------------------------------- postings (M4.3, EB-074)


def test_postings_and_possible_duplicates(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    from jobradar.infrastructure.db.models import (
        DedupeCandidate,
        Source,
        SourceJobIdentity,
        SourceObservation,
    )

    jobs = _jobs(svc)
    twin = _add(svc, "Senior Java Engineer", "Acme", "Payments platform in Java.", "Pune, India")
    java = uuid.UUID(jobs["java"])
    with sessions() as s, s.begin():
        keys = list(s.scalars(select(Source.key).order_by(Source.key).limit(2)))
        before = s.scalar(
            select(text("count(*)"))
            .select_from(SourceJobIdentity)
            .where(SourceJobIdentity.job_id == java)
        )
        for n, key in enumerate(keys):
            s.add(SourceJobIdentity(source_key=key, source_job_id=f"x-{n}", job_id=java))
            s.add(SourceObservation(job_id=java, source_key=key, source_job_id=f"x-{n}",
                                    url=f"https://jobs.example.com/{key}/{n}",
                                    content_hash=f"h{n}", fields={"locations": ["Bengaluru"]}))  # fmt: skip
        a, b = sorted((java, uuid.UUID(twin)))
        s.add(DedupeCandidate(job_a=a, job_b=b, similarity=91,
                              signals={"title": 100, "location_overlap": False}))  # fmt: skip
    _login(client, svc)
    info = client.get(f"{V2}/jobs/{jobs['java']}/postings").json()
    assert len(info["postings"]) == before + 2
    assert info["also_posted"] == before + 1
    urls = {p["url"] for p in info["postings"]}
    assert {f"https://jobs.example.com/{k}/{n}" for n, k in enumerate(keys)} <= urls
    assert info["postings"][-1]["location_as_posted"] == "Bengaluru"
    [dup] = info["possible_duplicates"]
    assert dup["job_id"] == twin and dup["reason"] == "Same company and title, a different place"

    cards = {c["job_id"]: c for c in client.get(f"{V2}/jobs/search").json()["items"]}
    assert cards[jobs["java"]]["also_posted"] == before + 1
    assert cards[jobs["java"]]["possible_duplicates"] == 1
    assert cards[twin]["possible_duplicates"] == 1 and cards[twin]["also_posted"] == 0
    assert client.get(f"{V2}/jobs/{uuid.uuid4()}/postings").status_code == 404


# ------------------------------------------------------- job detail v2 (M4.4)


def test_job_detail_v2_header_pay_and_tabs(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    from decimal import Decimal

    from jobradar.infrastructure.db.models import JobCompensation

    jobs = _jobs(svc)
    java = uuid.UUID(jobs["java"])
    with sessions() as s, s.begin():
        s.execute(text("DELETE FROM job_compensation WHERE job_id = :j"), {"j": java})
        s.add(JobCompensation(job_id=java, component="base", disclosure_type="employer_disclosed",
                              amount_min=Decimal(4_000_000), amount_max=Decimal(6_000_000),
                              currency="INR", currency_basis="symbol", period="year",
                              amount_kind="range",
                              confidence="high"))  # fmt: skip
    _login(client, svc)
    view = client.get(f"{V2}/jobs/{jobs['java']}").json()
    assert view["job_id"] == jobs["java"] and view["title"]
    assert view["description"]
    [base] = view["pay"]
    assert base["text"] == "₹40–60 lakh a year" and base["status"] == "disclosed"
    assert view["application"] is None
    assert "match_detail" in view

    other = client.get(f"{V2}/jobs/{jobs['python']}").json()
    assert other["pay"][0]["status"] == "not_disclosed"
    assert client.get(f"{V2}/jobs/{uuid.uuid4()}").status_code == 404
    assert client.get(f"{V2}/jobs/not-a-uuid").status_code in (400, 404)


def test_detail_and_contact_list_show_emails_the_posting_publishes(
    client: TestClient, svc: Services, sessions: sessionmaker[Session]
) -> None:
    from jobradar.infrastructure.db.models import AppUser

    hr = _add(
        svc,
        "HR Executive",
        "Acme",
        "Send your CV to hr@acme.in. Privacy questions: privacy@acme.in.",
        "Noida, India",
    )
    quiet = _add(svc, "HR Associate", "Globex", "Apply on our careers site.", "Delhi, India")
    gone = _add(svc, "Recruiter", "Initech", "Mail jobs@initech.in", "Delhi, India")
    _login(client, svc)
    detail = client.get(f"{V2}/jobs/{hr}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["contacts"] == [{"email": "hr@acme.in", "kind": "hr"}]
    assert client.get(f"{V2}/jobs/{quiet}").json()["contacts"] == []

    with sessions() as s, s.begin():
        owner = s.scalar(select(AppUser.id).order_by(AppUser.created_at).limit(1))
        for jid, state in ((hr, "new"), (quiet, "new"), (gone, "dismissed")):
            values = {"band": "good", "rank_score": 70, "eligibility": "eligible",
                      "geo_eligibility": "eligible", "scoring_version": "m2.0",
                      "user_state": state}  # fmt: skip
            s.execute(
                pg_insert(JobMatch)
                .values(user_id=owner, job_id=uuid.UUID(jid), **values)
                .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values)
            )
    rows = svc.contacts.jobs_with_contacts()
    assert [(r.job_id, [c.email for c in r.contacts]) for r in rows] == [(hr, ["hr@acme.in"])]
