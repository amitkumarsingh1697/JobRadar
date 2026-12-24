"""A second install with the "hr" taxonomy pack, on its own database (JR_TAXONOMY_PACKS).

Migrating a fresh database with the pack configured seeds the HR families next to the
released ones, and jobs are classified into them. Uses its own throwaway database, so the
shared test database keeps the owner's reference rows.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from jobradar import config
from jobradar.application.taxonomy import TaxonomyService, write_roles
from jobradar.domain import taxonomy
from jobradar.infrastructure.db.models import Job, JobRoleMapping, RoleFamily
from jobradar.infrastructure.db.session import session_factory
from tests.integration.conftest import _alembic

pytestmark = pytest.mark.integration


@pytest.fixture
def hr_db(migrated: str, monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    base = make_url(migrated)
    name = f"{base.database}_hrpack_{uuid.uuid4().hex[:8]}"
    admin = create_engine(base.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = base.set(database=name).render_as_string(hide_password=False)
    monkeypatch.setenv("JR_TAXONOMY_PACKS", "hr")
    config.settings.get_settings.cache_clear()
    try:
        cfg = _alembic()
        cfg.attributes["database_url"] = url
        command.upgrade(cfg, "head")
        yield url
    finally:
        config.settings.get_settings.cache_clear()
        taxonomy.configure("")
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def test_fresh_instance_is_seeded_with_the_pack_and_classifies_hr_jobs(hr_db: str) -> None:
    sessions: sessionmaker[Session] = session_factory(hr_db)
    tax = taxonomy.load()
<<<<<<< HEAD
    assert tax.version == 3 * taxonomy.PACK_VERSION_BASE + 3
=======
    assert tax.version == 3 * taxonomy.PACK_VERSION_BASE + 2
>>>>>>> 5e2bede51546ab4345697a84a7e60ffed571e60d
    assert TaxonomyService(sessions).sync() == 0  # the migration seeded the packed version
    with sessions() as s:
        slugs = set(s.scalars(select(RoleFamily.slug)))
        assert {"hr_operations", "talent_acquisition", "it_recruiter", "ba_transition",
                "java_backend"} <= slugs  # fmt: skip
        assert s.scalar(select(func.max(RoleFamily.taxonomy_version))) == tax.version
    with sessions.begin() as s:
        employer_id = s.execute(
            text(
                "INSERT INTO employer (id, name, normalized_name, status) "
                "VALUES (gen_random_uuid(), 'Acme', 'acme', 'approved') RETURNING id"
            )
        ).scalar_one()
        job = Job(
            company_id=employer_id,
            title="IT Recruiter",
            normalized_title="it recruiter",
            canonical_url="https://example.com/jobs/1",
            canonical_url_hash="0" * 64,
            description_text="Requirements: technical recruitment, Boolean search, Naukri",
            description_sha256="0" * 64,
        )
        s.add(job)
        s.flush()
        assert write_roles(s, job) == 2
        found = set(
            s.scalars(
                select(RoleFamily.slug)
                .join(JobRoleMapping, JobRoleMapping.role_family_id == RoleFamily.id)
                .where(JobRoleMapping.job_id == job.id)
            )
        )
        assert found == {"it_recruiter", "talent_acquisition"}
        assert job.taxonomy_version == tax.version
