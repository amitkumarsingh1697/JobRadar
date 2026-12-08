"""Role families and skills of jobs (M3.1, EB-035, ROLE_TAXONOMY, PRD-ROLE-*).

:func:`write_roles` replaces a job's ``job_skill`` and ``job_role_mapping`` rows from its
title and description (``domain/taxonomy``). Collection calls it whenever it records a
changed posting; :meth:`TaxonomyService.backfill` runs it once for every job an older
taxonomy (or none) classified (``jobradar db upgrade``).

Classification is written only; v1 evaluation still reads its own role keywords until
matching moves to v2 (KI-13).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.domain import taxonomy
from jobradar.infrastructure.db.models import (
    Base,
    Job,
    JobRoleMapping,
    JobSkill,
    RoleFamily,
)
from jobradar.infrastructure.db.session import transaction

BACKFILL_BATCH = 500


def write_roles(session: Session, job: Job, tax: taxonomy.Taxonomy | None = None) -> int:
    """Classify one job. Returns the number of role families it maps to."""
    t = tax or taxonomy.load()
    session.execute(delete(JobSkill).where(JobSkill.job_id == job.id))
    session.execute(delete(JobRoleMapping).where(JobRoleMapping.job_id == job.id))
    hits = taxonomy.extract_skills(job.title or "", job.description_text, t)
    for hit in hits:
        session.add(
            JobSkill(
                job_id=job.id,
                skill_id=taxonomy.entity_id("skill", hit.skill),
                importance=hit.importance,
                evidence=hit.evidence or None,
                extractor_version=taxonomy.EXTRACTOR_VERSION,
            )
        )
    mappings = taxonomy.classify(job.title or "", hits, t)
    for m in mappings:
        session.add(
            JobRoleMapping(
                job_id=job.id,
                role_family_id=taxonomy.entity_id("family", m.family),
                role_title_id=m.title.id if m.title is not None else None,
                confidence=Decimal(str(round(m.confidence, 2))),
                method=m.method,
                classifier_version=taxonomy.CLASSIFIER_VERSION,
            )
        )
    job.taxonomy_version = t.version
    return len(mappings)


@dataclass(frozen=True, slots=True)
class TaxonomyStats:
    version: int
    jobs: int
    classified: int
    mapped: int
    families: list[tuple[str, int]]


class TaxonomyService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def sync(self) -> int:
        """Bring the reference rows up to the released taxonomy. Returns rows written.

        Migration 0017c seeds version 1; a later YAML version only needs ``db upgrade``.
        Rows are upserted by key and never deleted (a removed slug stays for old mappings).
        """
        tax = taxonomy.load()
        with transaction(self._sessions) as session:
            current = session.scalar(select(func.max(RoleFamily.taxonomy_version)))
            if current is not None and current >= tax.version:
                return 0
            written = 0
            for name, rows in taxonomy.seed_rows(tax).items():
                table = Base.metadata.tables[name]
                keys = [c.name for c in table.primary_key.columns]
                for row in rows:
                    stmt = pg_insert(table).values(**row)
                    updates = {k: v for k, v in row.items() if k not in keys}
                    session.execute(
                        stmt.on_conflict_do_update(index_elements=keys, set_=updates)
                        if updates
                        else stmt.on_conflict_do_nothing()
                    )
                    written += 1
            return written

    def backfill(self, batch: int = BACKFILL_BATCH) -> int:
        """Classify every job an older taxonomy (or none) classified. Returns jobs written."""
        tax = taxonomy.load()
        written = 0
        while True:
            with transaction(self._sessions) as session:
                jobs = list(
                    session.scalars(
                        select(Job)
                        .where(Job.taxonomy_version < tax.version)
                        .limit(batch)
                        .with_for_update(skip_locked=True)
                    )
                )
                for job in jobs:
                    write_roles(session, job, tax)
            written += len(jobs)
            if len(jobs) < batch:
                return written

    def stats(self) -> TaxonomyStats:
        tax = taxonomy.load()
        with self._sessions() as session:
            jobs = session.scalar(select(func.count()).select_from(Job)) or 0
            classified = (
                session.scalar(
                    select(func.count()).select_from(Job).where(Job.taxonomy_version >= tax.version)
                )
                or 0
            )
            mapped = session.scalar(select(func.count(func.distinct(JobRoleMapping.job_id)))) or 0
            rows = session.execute(
                select(RoleFamily.slug, func.count(JobRoleMapping.job_id))
                .join(JobRoleMapping, JobRoleMapping.role_family_id == RoleFamily.id)
                .group_by(RoleFamily.slug)
            ).all()
        counts = Counter({slug: n for slug, n in rows})
        return TaxonomyStats(tax.version, jobs, classified, mapped, counts.most_common())
