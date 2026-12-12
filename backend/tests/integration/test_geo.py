"""Job locations and remote scope (M2.4b, migration 0017b, EB-024; PRD-GEO-001..003, 005).

* Collection writes every place a posting names and a remote job's scope with evidence.
* A remote job with no stated scope is ``unknown``, never worldwide (G-1, TC-GEO-03).
* The upgrade backfill processes every job once; ``verify-v2`` checks it.
* Reference data: 249 countries and the named regions are seeded.
"""

from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.geo import PROCESSING_VERSION, GeoService
from jobradar.application.upgrade_checks import UpgradeChecks
from jobradar.infrastructure.db.models import (
    Country,
    GeoRegionCountry,
    Job,
    JobLocation,
    JobRemoteEligibility,
)
from tests.integration.helpers import ACTOR, services
from tests.integration.test_pipeline import _add_board

pytestmark = pytest.mark.integration

POSTINGS = {
    1: ("Bengaluru, India; London, UK", "&lt;p&gt;Hybrid. Relocation assistance provided.&lt;/p&gt;"),
    2: ("Remote", "&lt;p&gt;You must be based in the United States. We do not sponsor visas.&lt;/p&gt;"),
    3: ("Remote", "&lt;p&gt;Great team.&lt;/p&gt;"),
    4: ("Remote", "&lt;p&gt;Work from anywhere in the world.&lt;/p&gt;"),
}  # fmt: skip


def _handler(request: httpx.Request) -> httpx.Response:
    if request.headers["host"] != "boards-api.greenhouse.io":
        return httpx.Response(503)
    jobs = [
        {
            "id": i,
            "title": f"Backend Engineer {i}",
            "updated_at": "2026-11-29T00:00:00Z",
            "location": {"name": where},
            "absolute_url": f"https://boards.greenhouse.io/stripe/jobs/{i}",
            "content": content,
        }
        for i, (where, content) in POSTINGS.items()
    ]
    return httpx.Response(
        200, text=json.dumps({"jobs": jobs}), headers={"content-type": "application/json"}
    )


@pytest.fixture
def collected(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Stripe", "stripe")
    _, _, runs, _ = services(sessions, _handler)
    runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))


def _job(s: Session, n: int) -> Job:
    return s.scalars(select(Job).where(Job.canonical_url.like(f"%/jobs/{n}"))).one()


def _evidence(s: Session, job: Job) -> set[tuple[str, str]]:
    rows = s.scalars(select(JobRemoteEligibility).where(JobRemoteEligibility.job_id == job.id))
    return {(r.kind, r.value) for r in rows}


def test_collection_writes_locations_and_scope(
    sessions: sessionmaker[Session], collected: None
) -> None:  # TC-GEO-01, TC-GEO-04, TC-GEO-06
    with sessions() as s:
        office = _job(s, 1)
        places = s.scalars(
            select(JobLocation).where(JobLocation.job_id == office.id).order_by(JobLocation.raw)
        ).all()
        assert [(p.country_code, p.city, p.kind) for p in places] == [
            ("IN", "Bengaluru", "office"),
            ("GB", "London", "office"),
        ]
        assert office.remote_scope is None and office.relocation == "offered"
        us = _job(s, 2)
        assert (us.work_arrangement, us.remote_scope, us.visa_sponsorship) == (
            "remote",
            "countries",
            "not_offered",
        )
        assert _evidence(s, us) == {("country", "US")}
        silent = _job(s, 3)
        assert (silent.work_arrangement, silent.remote_scope) == ("remote", "unknown")  # G-1
        assert _evidence(s, silent) == set()
        anywhere = _job(s, 4)
        assert anywhere.remote_scope == "worldwide" and _evidence(s, anywhere) == {
            ("worldwide", "*")
        }
        worldwide = s.scalars(select(Job.id).where(Job.remote_scope == "worldwide")).all()
        assert silent.id not in worldwide  # TC-GEO-03
        assert all(j.processing_version == PROCESSING_VERSION for j in s.scalars(select(Job)))


def test_backfill_and_verify(sessions: sessionmaker[Session], collected: None) -> None:
    with sessions.begin() as s:
        s.execute(
            update(Job).values(processing_version=0, work_arrangement="unknown", remote_scope=None)
        )
        s.execute(JobLocation.__table__.delete())
        s.execute(JobRemoteEligibility.__table__.delete())

    def check() -> tuple[str, str]:
        checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None)
        found = next(c for c in checks.run() if c.name == "Locations")
        return found.result, found.detail

    result, detail = check()
    assert result == "fail" and "4 jobs not read" in detail and "3 remote jobs not remote" in detail
    geo = GeoService(sessions)
    assert geo.backfill(batch=3) == 4
    assert geo.backfill() == 0
    assert check() == ("pass", "every job read; remote kept; worldwide only with evidence")
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(JobLocation)) >= 5


def test_reference_data_is_seeded(sessions: sessionmaker[Session]) -> None:
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Country)) == 249
        india = s.get(Country, "IN")
        assert india is not None and india.currency == "INR" and "APAC" in india.region_codes
        assert india.default_priority is None
        gcc = set(
            s.scalars(
                select(GeoRegionCountry.country_code).where(GeoRegionCountry.region_code == "GCC")
            )
        )
        assert gcc == {"AE", "SA", "QA", "BH", "OM", "KW"}
