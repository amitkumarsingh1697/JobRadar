"""Role families and skills of jobs (M3.1, migration 0017c, EB-035; PRD-ROLE-*).

* The taxonomy reference rows are seeded from ``taxonomy_v1.yaml``.
* Collection writes each job's skills (with importance and evidence) and role families.
* The upgrade backfill classifies every job once; ``verify-v2`` checks it.
* ``sync`` is a no-op at the same version and upserts a newer one.
"""

from __future__ import annotations

import json
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.taxonomy import TaxonomyService
from jobradar.application.upgrade_checks import UpgradeChecks
from jobradar.domain import taxonomy
from jobradar.infrastructure.db.models import (
    Job,
    JobRoleMapping,
    JobSkill,
    RoleFamily,
    RoleTitle,
    Skill,
    SkillAlias,
)
from tests.integration.helpers import ACTOR, services
from tests.integration.test_pipeline import _add_board

pytestmark = pytest.mark.integration

POSTINGS = {
    1: ("Senior Java Developer", "<p>Requirements:</p><ul><li>Java and Spring Boot</li>"
        "<li>Kafka is a plus</li></ul><p>Benefits</p><ul><li>React training</li></ul>"),
    2: ("Sales Engineer", "<p>Know Java.</p>"),
    3: ("Software Engineer", "<p>Requirements:</p><ul><li>Python, LLMs and RAG</li>"
        "<li>LangChain</li></ul>"),
}  # fmt: skip


def _handler(request: httpx.Request) -> httpx.Response:
    if request.headers["host"] != "boards-api.greenhouse.io":
        return httpx.Response(503)
    jobs = [
        {
            "id": i,
            "title": title,
            "updated_at": "2026-11-29T00:00:00Z",
            "location": {"name": "Remote"},
            "absolute_url": f"https://boards.greenhouse.io/stripe/jobs/{i}",
            "content": content.replace("<", "&lt;").replace(">", "&gt;"),
        }
        for i, (title, content) in POSTINGS.items()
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


def _families(s: Session, job: Job) -> dict[str, str]:
    rows = s.execute(
        select(RoleFamily.slug, JobRoleMapping.method)
        .join(JobRoleMapping, JobRoleMapping.role_family_id == RoleFamily.id)
        .where(JobRoleMapping.job_id == job.id)
    ).all()
    return {slug: method for slug, method in rows}


def _skills(s: Session, job: Job) -> dict[str, str]:
    rows = s.execute(
        select(Skill.slug, JobSkill.importance)
        .join(JobSkill, JobSkill.skill_id == Skill.id)
        .where(JobSkill.job_id == job.id)
    ).all()
    return {slug: importance for slug, importance in rows}


def test_reference_rows_are_seeded(sessions: sessionmaker[Session]) -> None:
    rows = taxonomy.seed_rows()
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(RoleFamily)) == len(rows["role_family"])
        assert s.scalar(select(func.count()).select_from(Skill)) == len(rows["skill"])
        assert s.scalar(select(func.count()).select_from(SkillAlias)) == len(rows["skill_alias"])
        java = s.scalars(select(RoleFamily).where(RoleFamily.slug == "java_backend")).one()
        assert java.parent_id == taxonomy.entity_id("family", "backend_engineering")
        assert java.id == taxonomy.entity_id("family", "java_backend")
        excluded = s.scalars(select(RoleTitle.normalized).where(RoleTitle.kind == "excluded"))
        assert "sales engineer" in set(excluded)
        k8s = s.get(SkillAlias, "k8s")
        assert k8s is not None and k8s.skill_id == taxonomy.entity_id("skill", "kubernetes")


def test_collection_classifies_jobs(sessions: sessionmaker[Session], collected: None) -> None:
    with sessions() as s:
        java = _job(s, 1)
        assert _families(s, java) == {
            "java_backend": "title_exact",
            "backend_engineering": "title_exact",
        }
        assert _skills(s, java) == {
            "java": "required",
            "spring_boot": "required",
            "kafka": "preferred",
            "react": "mentioned",
        }
        evidence = s.scalars(
            select(JobSkill.evidence).where(
                JobSkill.job_id == java.id,
                JobSkill.skill_id == taxonomy.entity_id("skill", "kafka"),
            )
        ).one()
        assert evidence == "Kafka is a plus"
        assert _families(s, _job(s, 2)) == {}  # excluded title, whatever its skills
        generic = _job(s, 3)
        # The title names no family, so the skills decide (child implies parent).
        assert _families(s, generic) == {"llm_engineering": "skills", "ai_engineering": "skills"}
        assert all(j.taxonomy_version == taxonomy.load().version for j in s.scalars(select(Job)))


def test_backfill_and_verify(sessions: sessionmaker[Session], collected: None) -> None:
    with sessions.begin() as s:
        s.execute(update(Job).values(taxonomy_version=0))
        s.execute(JobRoleMapping.__table__.delete())
        s.execute(JobSkill.__table__.delete())

    def check() -> tuple[str, str]:
        checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None)
        found = next(c for c in checks.run() if c.name == "Roles")
        return found.result, found.detail

    result, detail = check()
    assert result == "fail" and "3 jobs not classified" in detail
    svc = TaxonomyService(sessions)
    assert svc.backfill(batch=2) == 3
    assert svc.backfill() == 0
    assert check() == ("pass", "every job classified; 2 of 3 in a role family")
    stats = svc.stats()
    assert (stats.jobs, stats.classified, stats.mapped) == (3, 3, 2)
    assert dict(stats.families)["java_backend"] == 1


def test_sync_upserts_only_a_newer_version(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    svc = TaxonomyService(sessions)
    assert svc.sync() == 0  # the migration seeded this version
    current = taxonomy.load()
    renamed = replace(
        current,
        version=current.version + 1,
        families={
            **current.families,
            "java_backend": replace(current.families["java_backend"], name="Java / JVM Backend"),
        },
    )
    monkeypatch.setattr(taxonomy, "load", lambda: renamed)
    try:
        assert svc.sync() > 0
        assert svc.sync() == 0
        with sessions() as s:
            java = s.get(RoleFamily, taxonomy.entity_id("family", "java_backend"))
            assert java is not None
            assert (java.name, java.taxonomy_version) == ("Java / JVM Backend", current.version + 1)
    finally:  # reference rows outlive the test: put version 1 back
        with sessions.begin() as s:
            s.execute(update(RoleFamily).values(taxonomy_version=current.version))
            s.execute(
                update(RoleFamily)
                .where(RoleFamily.slug == "java_backend")
                .values(name=current.families["java_backend"].name)
            )
