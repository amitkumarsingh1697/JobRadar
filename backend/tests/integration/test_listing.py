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


def _add(svc: Services, title: str, company: str, city: str) -> str:
    result = svc.intake.from_text(
        CLI,
        title=title,
        company=company,
        text=f"Hybrid role in {city}. 7+ years of experience with Java and Spring Boot.",
        location=city,
        url=f"https://example.com/{company}/{title}/{city}".replace(" ", "-"),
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
