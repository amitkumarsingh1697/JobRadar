"""Ranked listings fold duplicate postings (same company and title) into one entry."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.bootstrap import Services, build_services
from jobradar.config.settings import Settings

pytestmark = pytest.mark.integration
CLI = Actor.cli()


@pytest.fixture
def svc(sessions: sessionmaker[Session], migrated: str, tmp_path: Path) -> Services:
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data", llm_enabled=False)  # type: ignore[arg-type]
    return build_services(settings)


def _add(svc: Services, title: str, company: str, city: str, n: int = 0) -> str:
    result = svc.intake.from_text(
        CLI,
        title=title,
        company=company,
        text=f"Hybrid role in {city}. 7+ years of experience with Java and Spring Boot.",
        location=city,
        url=f"https://example.com/{company}/{title}/{city}{f'/{n}' if n else ''}".replace(" ", "-"),
    )
    return str(result.job_id)


def test_same_title_same_company_is_grouped(svc: Services) -> None:
    a = _add(svc, "Staff Software Engineer", "Wrike", "Noida")
    b = _add(svc, "Staff Software Engineer", "Wrike", "Gurugram")
    c = _add(svc, "Staff Software Engineer", "Acme", "Noida")
    d = _add(svc, "Senior Java Engineer", "Wrike", "Noida")
    flat = svc.runs.list_jobs(50, eligibility=None)
    assert {j.id for j in flat} == {a, b, c, d}
    grouped = svc.runs.list_jobs(50, eligibility=None, group=True)
    assert len(grouped) == 3
    wrike = next(j for j in grouped if j.company == "Wrike" and j.title.startswith("Staff"))
    assert len(wrike.similar_ids) == 1 and {wrike.id, wrike.similar_ids[0]} == {a, b}
    assert all(not j.similar_ids for j in grouped if j is not wrike)


def test_group_respects_the_limit(svc: Services) -> None:
    for i in range(4):
        _add(svc, f"Engineer {i}", "Acme", "Noida")
    assert len(svc.runs.list_jobs(2, eligibility=None, group=True)) == 2


# ----------------------------------------------- interim other postings (DEC-10.10)


def _set(sessions: sessionmaker[Session], job_id: str, **values: object) -> None:
    from sqlalchemy import update

    from jobradar.infrastructure.db.models import Job

    with sessions.begin() as s:
        s.execute(update(Job).where(Job.id == job_id).values(**values))


def test_other_postings_keep_each_posting_identity(
    svc: Services, sessions: sessionmaker[Session]
) -> None:
    a = _add(svc, "Staff Software Engineer", "Wrike", "Berlin")
    b = _add(svc, "Staff Software Engineer", "Wrike", "London")
    c = _add(svc, "Staff Software Engineer", "Wrike", "London", n=2)  # same city, own posting
    d = _add(svc, "Staff Software Engineer", "Wrike", "Remote")
    e = _add(svc, "Staff Software Engineer", "Wrike", "Somewhere")
    _set(sessions, d, locations=[], remote_type="remote")
    _set(sessions, e, locations=[], remote_type="unknown", eligibility="rejected")
    _set(sessions, b, apply_url="https://example.com/apply/b")
    svc.tracker.set_status(CLI, c, "shortlisted")

    grouped = svc.runs.list_jobs(50, eligibility=None, group=True)
    assert len(grouped) == 1  # grouping unchanged
    top = grouped[0]
    others = {p.id: p for p in top.other_postings}
    assert set(others) == {a, b, c, d, e} - {top.id}
    assert top.other_postings_total == 4
    assert set(top.similar_ids) == {a, b, c, d, e} - {top.id}  # old field kept
    # each posting keeps its own id, links, place, eligibility and tracker status
    for p in top.other_postings:
        own = svc.runs.get_job(p.id)
        assert (p.url, p.apply_url, p.locations, p.remote_type, p.sources, p.eligibility) == (
            own.url, own.apply_url, own.locations, own.remote_type, own.sources, own.eligibility
        )  # fmt: skip
        assert p.application_status == own.application_status
    if top.id != b:
        assert others[b].apply_url == "https://example.com/apply/b"
    if top.id != c:
        assert others[c].application_status == "shortlisted"
    if top.id != d:
        assert others[d].place == "Remote"
    if top.id != e:
        assert others[e].place == "Location not stated" and others[e].eligibility == "rejected"
    places = [p.place for p in top.other_postings]
    if top.id not in (b, c):
        assert places.count("London") == 2  # same city, two separate postings

    # the detail view lists the same postings, and each posting lists the rest
    assert [p.id for p in svc.runs.get_job(top.id).other_postings] == [
        p.id for p in top.other_postings
    ]
    for pid in (a, b, c, d, e):
        view = svc.runs.get_job(pid)
        assert view.id == pid  # never redirected to the grouped entry
        assert {p.id for p in view.other_postings} == {a, b, c, d, e} - {pid}


def test_no_other_postings_for_a_unique_title(svc: Services) -> None:
    a = _add(svc, "Principal Engineer", "Acme", "Pune")
    _add(svc, "Principal Engineer", "Other Co", "Pune")
    view = svc.runs.get_job(a)
    assert view.other_postings == [] and view.other_postings_total == 0
    assert all(not j.other_postings for j in svc.runs.list_jobs(50, eligibility=None, group=True))
    assert all(not j.other_postings for j in svc.runs.list_jobs(50, eligibility=None))


def test_stored_jobs_are_not_changed(svc: Services) -> None:
    ids = [_add(svc, "Staff Software Engineer", "Wrike", c) for c in ("Berlin", "London")]
    before = [svc.runs.get_job(i) for i in ids]
    svc.runs.list_jobs(50, eligibility=None, group=True)
    assert [svc.runs.get_job(i) for i in ids] == before
    assert {j.id for j in svc.runs.list_jobs(50, eligibility=None)} == set(ids)
