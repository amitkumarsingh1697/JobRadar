"""Job locations and remote scope (M2.4b, EB-024, PRD-GEO-001..003, 005).

:func:`write_geo` replaces a job's ``job_location`` and ``job_remote_eligibility`` rows
and sets its work arrangement, remote scope, visa sponsorship and relocation from the
posting (``domain/geo``). It runs whenever collection or intake records a changed
posting, and :meth:`GeoService.backfill` runs it once for existing jobs (``jobradar db
upgrade``).
"""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.domain import geo
from jobradar.infrastructure.db.models import Job, JobLocation, JobRemoteEligibility
from jobradar.infrastructure.db.session import transaction

PROCESSING_VERSION = (
    4  # 4: "U.S." and "Hybrid - <city>"; bump when the parser changes enough to redo every job
)
BACKFILL_BATCH = 500


def _conf(value: float) -> Decimal:
    return Decimal(str(round(value, 2)))


def write_geo(session: Session, job: Job) -> geo.Scope:
    session.execute(delete(JobLocation).where(JobLocation.job_id == job.id))
    session.execute(delete(JobRemoteEligibility).where(JobRemoteEligibility.job_id == job.id))
    for raw in job.locations or []:
        for place in geo.parse_location(raw):
            session.add(
                JobLocation(
                    job_id=job.id,
                    raw=place.raw[:300],
                    country_code=place.country_code,
                    region=(place.region or None) and place.region[:120],
                    city=(place.city or None) and place.city[:120],
                    geo_region_code=place.geo_region_code,
                    kind=place.kind,
                    confidence=_conf(place.confidence),
                )
            )
    scope = geo.remote_scope(
        job.remote_type,
        job.locations or [],
        job.allowed_regions or [],
        job.description_text,
        job.title,
    )
    for e in scope.eligibility:
        session.add(
            JobRemoteEligibility(
                job_id=job.id,
                kind=e.kind,
                value=e.value[:40],
                evidence=e.evidence,
                confidence=_conf(e.confidence),
            )
        )
    job.work_arrangement, job.remote_scope = scope.arrangement, scope.scope
    job.visa_sponsorship = geo.visa_sponsorship(job.description_text)
    job.relocation = geo.relocation(job.description_text)
    job.processing_version = PROCESSING_VERSION
    return scope


class GeoService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def backfill(self, batch: int = BACKFILL_BATCH) -> int:
        """Process every job an older parser (or none) processed. Returns jobs written."""
        written = 0
        while True:
            with transaction(self._sessions) as session:
                jobs = list(
                    session.scalars(
                        select(Job)
                        .where(Job.processing_version < PROCESSING_VERSION)
                        .limit(batch)
                        .with_for_update(skip_locked=True)
                    )
                )
                for job in jobs:
                    write_geo(session, job)
            written += len(jobs)
            if len(jobs) < batch:
                return written
