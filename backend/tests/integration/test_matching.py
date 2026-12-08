"""Per-user matching on stored facts (M3.4b, migration 0018d; TC-MATCH-01/06, PRD-MATCH-005)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.career import CareerService
from jobradar.application.matching import MatchService, _spearman
from jobradar.application.roles import RoleService
from jobradar.application.search_prefs import SearchPreferenceService
from jobradar.application.upgrade_checks import PASS, UpgradeChecks
from jobradar.domain import matching
from jobradar.infrastructure.db.models import AppUser, JobMatchScore, ScoringConfig
from jobradar.infrastructure.db.scope import user_scope
from tests.integration.test_taxonomy import _job, collected  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
ACTOR = Actor.cli()


def _user(sessions: sessionmaker[Session], email: str) -> str:
    with sessions.begin() as s:
        u = AppUser(email=email, status="active", role="user")
        s.add(u)
        s.flush()
        return str(u.id)


def _java_dev(sessions: sessionmaker[Session]) -> None:
    career = CareerService(sessions)
    for name in ("Java", "Spring Boot", "Kafka"):
        career.add_skill(ACTOR, name, tier="primary")
    RoleService(sessions).add(ACTOR, "java_backend")
    prefs = SearchPreferenceService(sessions, personal=False)
    prefs.put_locations(ACTOR, [{"country_code": "IN"}])
    prefs.patch_search(ACTOR, {"freshness_max_days": 365})


@pytest.mark.usefixtures("collected")
def test_run_stores_once_per_versions(
    sessions: sessionmaker[Session],
    tmp_path: Path,
) -> None:  # TC-MATCH-06
    svc = MatchService(sessions, tmp_path)
    a = _user(sessions, "a@x.test")
    with user_scope(a):
        _java_dev(sessions)
        first = svc.run()
        assert first.jobs == 3 and first.written == 3
        assert sum(first.eligibility.values()) == 3
        assert svc.run().written == 0  # nothing changed: no new or rewritten row
        with sessions.begin() as s:
            java = _job(s, 1).id
        view = svc.show(java)
        assert view is not None and view["scoring_version"] == matching.SCORING_VERSION
        assert "java_backend" in view["role_families"]
        assert view["components"]["role_alignment"] == 1.0
        assert any("one of your role families" in line for line in view["explanation"])
        assert view["eligibility"] in ("unknown", "eligible", "likely_eligible")
        # A profile change is a new version: new rows, the old ones kept as history.
        CareerService(sessions).add_skill(ACTOR, "Microservices")
        assert svc.run().written == 3
        with sessions.begin() as s:
            assert s.scalar(select(func.count()).select_from(JobMatchScore)) == 6
        # Only the given jobs.
        assert svc.run([java]).jobs == 1


@pytest.mark.usefixtures("collected")
def test_closed_jobs_are_not_matched(
    sessions: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    a = _user(sessions, "a@x.test")
    with sessions.begin() as s:
        _job(s, 2).lifecycle_status = "closed"
    with user_scope(a):
        _java_dev(sessions)
        assert MatchService(sessions, tmp_path).run().jobs == 2


@pytest.mark.usefixtures("collected")
def test_matches_are_per_user(
    sessions: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    svc = MatchService(sessions, tmp_path)
    a, b = _user(sessions, "a@x.test"), _user(sessions, "b@x.test")
    with sessions.begin() as s:
        java = _job(s, 1).id
    with user_scope(a):
        _java_dev(sessions)
        svc.run()
    with user_scope(b):
        assert svc.show(java) is None
        assert svc.compare().jobs == 0
        svc.run()  # no profile: still evaluated, with unknown evidence
        view = svc.show(java)
        assert view is not None and view["components"]["role_alignment"] == 0.0
    with user_scope(a):
        assert svc.show(java)["components"]["role_alignment"] == 1.0  # type: ignore[index]


@pytest.mark.usefixtures("collected")
def test_compare_with_v1(
    sessions: sessionmaker[Session],
    tmp_path: Path,
) -> None:
    svc = MatchService(sessions, tmp_path)
    a = _user(sessions, "a@x.test")
    with user_scope(a):
        _java_dev(sessions)
        svc.run()
        report = svc.compare(record=True)
    assert report.jobs == 3 and sum(report.eligibility.values()) == 3
    assert report.eligibility_agreement is not None and 0 <= report.eligibility_agreement <= 1
    assert sum(report.bands.values()) == 3
    assert [h["jobs"] for h in svc.history()] == [3]


def test_roles_from_v1_targets_once(sessions: sessionmaker[Session]) -> None:
    roles = RoleService(sessions)
    a = _user(sessions, "a@x.test")
    with user_scope(a):
        assert roles.backfill_from_preferences() > 0  # the default targets
        slugs = [r["role_family"]["slug"] for r in roles.list_roles()]
        assert slugs[:2] == ["java_backend", "tech_lead"]  # document order: java_lead first
        assert "engineering_manager" in slugs and "staff_principal" in slugs
        assert all(r["state"] == "approved" for r in roles.list_roles())
        assert roles.backfill_from_preferences() == 0


def test_scoring_config_matches_the_code(sessions: sessionmaker[Session]) -> None:
    with sessions.begin() as s:
        row = s.get(ScoringConfig, matching.SCORING_VERSION)
        assert row is not None and row.status == "active"
        assert row.weights == matching.WEIGHTS
        assert row.thresholds["importance"] == matching.IMPORTANCE
        assert row.thresholds["preference"] == matching.PREF_WEIGHTS
    checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None)
    assert next(c for c in checks.run() if c.name == "Matching").result == PASS


def test_spearman() -> None:
    assert _spearman([(1, 1), (2, 2), (3, 3)]) == 1.0
    assert _spearman([(1, 3), (2, 2), (3, 1)]) == -1.0
    assert _spearman([(1, 1), (2, 2)]) is None
    assert _spearman([(1, 5), (1, 5), (1, 5)]) is None  # no spread


def test_migration_seed_is_the_code() -> None:
    path = next(Path(__file__).parents[2].glob("migrations/versions/*_0018d_*.py"))
    spec = importlib.util.spec_from_file_location("m0018d", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.WEIGHTS == matching.WEIGHTS
    assert module.THRESHOLDS["low_evidence_coverage"] == matching.LOW_EVIDENCE
