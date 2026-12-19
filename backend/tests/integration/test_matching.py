"""Per-user matching on stored facts (M3.4b, migration 0018d; TC-MATCH-01/06, PRD-MATCH-005)."""

from __future__ import annotations

import importlib.util
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.career import CareerService
from jobradar.application.matching import JOBS, RESCORE, MatchService, _spearman
from jobradar.application.roles import RoleService
from jobradar.application.schedules import ScheduleService
from jobradar.application.search_prefs import SearchPreferenceService
from jobradar.application.upgrade_checks import PASS, UpgradeChecks
from jobradar.application.worker import Worker
from jobradar.domain import matching
from jobradar.domain import taxonomy as tax
from jobradar.infrastructure.db.models import AppUser, JobMatch, JobMatchScore, ScoringConfig, Task
from jobradar.infrastructure.db.scope import user_scope
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns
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


@pytest.mark.usefixtures("collected")
def test_review_lists_both_sides(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    svc = MatchService(sessions, tmp_path)
    a = _user(sessions, "a@x.test")
    with user_scope(a):
        assert svc.review() == {"new": [], "today": []}
        _java_dev(sessions)
        svc.run()
        lists = svc.review(2)
    assert len(lists["new"]) <= 2 and len(lists["today"]) <= 2
    first = (lists["new"] or lists["today"])[0]
    assert set(first) == {"job_id", "title", "company", "new", "today", "why"}
    assert first["company"] and first["title"]
    ranks = [i["new"]["rank"] for i in lists["new"]]
    assert ranks == sorted(ranks, reverse=True)
    assert all(i["new"]["eligibility"] != "ineligible" for i in lists["new"])
    assert all(isinstance(w, str) and w for i in lists["new"] for w in i["why"])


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


# ------------------------------------------------------------------ M3.4c triggers


def _tasks(sessions: sessionmaker[Session], kind: str) -> list[Task]:
    with sessions() as s:
        return list(s.scalars(select(Task).where(Task.kind == kind).order_by(Task.created_at)))


def test_profile_role_and_preference_edits_queue_one_rescore(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:  # TC-MATCH-08/09: a burst of edits is one rescore task per user
    hook = MatchService(sessions, tmp_path).request_rescore_in
    career = CareerService(sessions, on_change=hook)
    roles = RoleService(sessions, on_change=hook)
    prefs = SearchPreferenceService(sessions, personal=False, on_change=hook)
    a, b = _user(sessions, "a@x.test"), _user(sessions, "b@x.test")
    with user_scope(a):
        career.add_skill(ACTOR, "Java")
        roles.add(ACTOR, "java_backend")
        prefs.put_locations(ACTOR, [{"country_code": "IN"}])
        prefs.patch_search(ACTOR, {"min_relevance": 60})
    with user_scope(b):
        career.add_skill(ACTOR, "Go")
    tasks = _tasks(sessions, RESCORE)
    assert sorted(str(t.user_id) for t in tasks) == sorted([a, b])
    assert all(t.queue == "match" and t.status == "queued" for t in tasks)
    assert all(t.run_after > t.created_at for t in tasks)  # waits for more edits


@pytest.mark.usefixtures("collected")
def test_candidate_selection(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    # TC-MATCH-01: approved family (or its parent), location or remote, not excluded.
    svc = MatchService(sessions, tmp_path)
    with sessions.begin() as s:
        java, sales, llm = (_job(s, n) for n in (1, 2, 3))
        ids = [java.id, sales.id, llm.id]
        employer = java.company_id
    users = {k: _user(sessions, f"{k}@x.test") for k in ("java", "parent", "front", "blocked")}
    roles = RoleService(sessions)
    prefs = SearchPreferenceService(sessions, personal=False)
    for key, family in (("java", "java_backend"), ("parent", "backend_engineering"),
                        ("front", "frontend"), ("blocked", "java_backend")):  # fmt: skip
        with user_scope(users[key]):
            roles.add(ACTOR, family)
    with user_scope(users["blocked"]):
        prefs.set_employer(ACTOR, str(employer), "exclude")
    found = {str(u): set(j) for u, j in svc.candidates(ids).items()}
    assert java.id in found[users["java"]] and java.id in found[users["parent"]]
    assert users["front"] not in found and users["blocked"] not in found
    with user_scope(users["java"]):
        tasks = svc.enqueue_jobs(ids)
    assert tasks == len(found)
    assert {str(t.user_id) for t in _tasks(sessions, JOBS)} == set(found)


@pytest.mark.usefixtures("collected")
def test_worker_runs_match_tasks(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    svc = MatchService(sessions, tmp_path)
    a = _user(sessions, "a@x.test")
    with user_scope(a):
        _java_dev(sessions)
    with sessions.begin() as s:
        java = _job(s, 1).id
    svc.enqueue_jobs([java])
    worker = Worker(
        sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), ScheduleService(sessions),
        tick_s=60, matching=svc,
    )  # type: ignore[arg-type]  # fmt: skip
    try:
        worker.tick()
        deadline = datetime.now(UTC) + timedelta(seconds=30)
        while datetime.now(UTC) < deadline:
            states = [t.status for t in _tasks(sessions, JOBS)]
            if states and states[0] in ("succeeded", "failed", "dead"):
                break
            worker._dispatch_all()
            time.sleep(0.1)
    finally:
        worker.stop(wait=True)
    (task,) = _tasks(sessions, JOBS)
    assert task.status == "succeeded" and task.result == {"jobs": 1, "written": 1}
    with user_scope(a):
        assert svc.show(java) is not None


@pytest.mark.usefixtures("collected")
def test_published_matches_are_what_lists_show(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:  # M3.4d: JR_MATCH_SOURCE=new
    svc = MatchService(sessions, tmp_path, publish=True)
    a = _user(sessions, "pub@x.test")
    with user_scope(a):
        _java_dev(sessions)
        with sessions.begin() as s:
            java = _job(s, 1).id
            s.add(JobMatch(user_id=a, job_id=java, user_state="saved"))
        svc.run()
        with sessions() as s:
            shown = s.scalar(select(JobMatch).where(JobMatch.user_id == a, JobMatch.job_id == java))
            stored = s.scalars(select(JobMatchScore).where(JobMatchScore.job_id == java,
                                                           JobMatchScore.user_id == a)).one()  # fmt: skip
            count = s.scalar(
                select(func.count()).select_from(JobMatch).where(JobMatch.user_id == a)
            )
    assert shown is not None and count == 3
    assert shown.scoring_version == matching.SCORING_VERSION
    assert shown.rank_score == stored.rank_score and shown.band == stored.band
    assert shown.eligibility == stored.eligibility
    assert shown.user_state == "saved"  # the person's own state is kept
    # Without publishing, job_match is left to the v1 evaluation.
    b = _user(sessions, "shadow@x.test")
    with user_scope(b):
        _java_dev(sessions)
        MatchService(sessions, tmp_path).run()
        with sessions() as s:
            assert s.scalar(select(func.count()).select_from(JobMatch)
                            .where(JobMatch.user_id == b)) == 0  # fmt: skip


def test_role_priority_step_reaches_the_candidate(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    """JR_ROLE_PRIORITY_STEP: stored family priorities reach matching only when set."""
    a = _user(sessions, "p@x.test")
    with user_scope(a):
        roles = RoleService(sessions)
        roles.add(ACTOR, "java_backend")
        second = roles.add(ACTOR, "full_stack")
        roles.update(ACTOR, second["id"], priority=2)
        with sessions() as s:
            uid = uuid.UUID(a)
            t = tax.load()
            off = MatchService(sessions, tmp_path)._candidate(s, uid, t)
            on = MatchService(
                sessions, tmp_path, priority_step=0.1, require_family=True
            )._candidate(s, uid, t)
    assert off.priority_step == 0.0 and on.priority_step == 0.1
    assert off.require_family is False and on.require_family is True
    assert on.approved["full_stack"].priority == 2


def test_title_gate_follows_the_approved_families(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    """JR_ROLE_FAMILY_GATE: a title check from the user's approved families, else none."""
    a = _user(sessions, "gate@x.test")
    with user_scope(a):
        assert MatchService(sessions, tmp_path).title_gate() is None  # setting off
        gated = MatchService(sessions, tmp_path, family_gate=True, max_required_years=2)
        assert gated.title_gate() is None  # nothing approved yet: keep every title
        RoleService(sessions).add(ACTOR, "java_backend")
        keep = gated.title_gate()
        with sessions() as s:
            c = gated._candidate(s, uuid.UUID(a), tax.load())
    assert keep is not None
    assert keep("Senior Java Developer") and not keep("HR Executive")
    assert c.family_gate is True and c.max_required_years == 2
