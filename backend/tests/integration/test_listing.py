"""Listings show every job on its own (TC-DEDUP-08): the v1 company-and-title grouping
is retired in M4.5, and postings merged by a deterministic key count as ``also_posted``."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.bootstrap import Services, build_services
from jobradar.config.settings import Settings
from tests.integration.people import wants_jobs_in

pytestmark = pytest.mark.integration
CLI = Actor.cli()


@pytest.fixture
def svc(sessions: sessionmaker[Session], migrated: str, tmp_path: Path) -> Services:
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data", llm_enabled=False)  # type: ignore[arg-type]
    services = build_services(settings)
    wants_jobs_in(services, "IN", "DE")
    return services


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


def test_same_title_same_company_stays_separate(svc: Services) -> None:
    a = _add(svc, "Staff Software Engineer", "Wrike", "Noida")
    b = _add(svc, "Staff Software Engineer", "Wrike", "Gurugram")
    c = _add(svc, "Staff Software Engineer", "Acme", "Noida")
    d = _add(svc, "Senior Java Engineer", "Wrike", "Noida")
    jobs = svc.runs.list_jobs(50, eligibility=None)
    assert {j.id for j in jobs} == {a, b, c, d}
    assert all(not j.similar_ids and not j.other_postings for j in jobs)
    counts = svc.runs.job_counts()
    assert counts.all == 4  # one per job, like the list


def test_list_respects_the_limit(svc: Services) -> None:
    for i in range(4):
        _add(svc, f"Engineer {i}", "Acme", "Noida")
    assert len(svc.runs.list_jobs(2, eligibility=None)) == 2


def test_also_posted_counts_merged_postings(svc: Services, sessions: sessionmaker[Session]) -> None:
    from jobradar.infrastructure.db.models import Source, SourceJobIdentity

    a = _add(svc, "Principal Engineer", "Acme", "Pune")
    b = _add(svc, "Principal Engineer", "Acme", "Berlin")
    with sessions.begin() as s:
        before = len(
            list(s.scalars(select(SourceJobIdentity).where(SourceJobIdentity.job_id == a)))
        )
        key = s.scalars(select(Source.key).order_by(Source.key).limit(1)).one()
        s.add(SourceJobIdentity(source_key=key, source_job_id="extra-1", job_id=a))
    rows = {j.id: j for j in svc.runs.list_jobs(50, eligibility=None)}
    assert rows[a].also_posted == before  # one more identity than before, minus itself
    assert rows[b].also_posted == max(0, before - 1)
    assert svc.runs.get_job(a).also_posted == before


def test_stored_jobs_are_not_changed(svc: Services) -> None:
    ids = [_add(svc, "Staff Software Engineer", "Wrike", c) for c in ("Berlin", "London")]
    before = [svc.runs.get_job(i) for i in ids]
    svc.runs.list_jobs(50, eligibility=None)
    assert [svc.runs.get_job(i) for i in ids] == before
    assert {j.id for j in svc.runs.list_jobs(50, eligibility=None)} == set(ids)
