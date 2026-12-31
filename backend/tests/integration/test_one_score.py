"""One match score everywhere (JR-P2 step 1): lists, filters, exports, reports, Telegram
and drafts rank by the per-user matching, never by a mix of it and the old evaluator."""

from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.exports import ExportFilters
from jobradar.application.runs import JobFilters
from jobradar.bootstrap import Services, build_services
from jobradar.config.settings import Settings
from jobradar.domain import matching
from jobradar.infrastructure.db.models import AppUser, Job, JobMatch, Run, RunJob
from jobradar.interfaces.telegram.handlers import Dispatcher
from tests.integration.test_api import _login
from tests.integration.test_api import client as client  # noqa: PLC0414 (fixture)
from tests.integration.test_api import svc as svc  # noqa: PLC0414 (fixture)
from tests.integration.test_search import _jobs

pytestmark = pytest.mark.integration

# The old evaluator's order is the reverse of the matching's.
OLD = {"java": 40, "python": 95, "rust": 85}
NEW = {"java": (88.0, "strong"), "python": (61.0, "partial")}  # "rust": not scored yet


@pytest.fixture
def scored(svc: Services, sessions: sessionmaker[Session]) -> dict[str, str]:
    jobs = _jobs(svc)
    with sessions() as s, s.begin():
        owner = s.scalar(select(AppUser.id).order_by(AppUser.created_at).limit(1))
        s.execute(delete(JobMatch).where(JobMatch.job_id == uuid.UUID(jobs["rust"])))
        for key, old in OLD.items():
            s.execute(update(Job).where(Job.id == jobs[key])
                      .values(priority=old, eligibility="eligible"))  # fmt: skip
        for key, (score, band) in NEW.items():
            values = {"eligibility": "eligible", "scoring_version": "m2.0", "band": band,
                      "rank_score": score, "relevance": score, "coverage": 0.8,
                      "confidence": "medium"}  # fmt: skip
            s.execute(
                pg_insert(JobMatch)
                .values(user_id=owner, job_id=uuid.UUID(jobs[key]), **values)
                .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values)
            )
    return jobs


def _order(rows: list[str], jobs: dict[str, str]) -> list[str]:
    names = {v: k for k, v in jobs.items()}
    return [names[r] for r in rows if r in names]


def test_every_list_ranks_by_the_match_score(
    client: TestClient, svc: Services, scored: dict[str, str], sessions: sessionmaker[Session]
) -> None:
    want = ["java", "python", "rust"]  # the unscored job is last, not above a real match
    listed = svc.runs.list_jobs(50, eligibility=["eligible"], sort="priority")
    assert _order([j.id for j in listed], scored) == want
    by_id = {j.id: j for j in listed}
    assert by_id[scored["java"]].priority == 88.0 and by_id[scored["java"]].band == "strong"
    assert by_id[scored["rust"]].priority is None and by_id[scored["rust"]].band is None

    _login(client, svc)
    top = client.get("/api/v1/dashboard/summary").json()["top_jobs"]
    assert _order([j["id"] for j in top], scored) == want
    assert client.get("/api/v1/auth/me").json()["match_source"] == "new"

    rows = svc.exports.rows(ExportFilters(eligibility=("eligible",)))
    assert _order([r["job_id"] for r in rows], scored) == want
    first = next(r for r in rows if r["job_id"] == scored["java"])
    assert (first["priority"], first["fitness"], first["coverage"]) == (88.0, 88.0, 0.8)
    blank = next(r for r in rows if r["job_id"] == scored["rust"])
    assert (blank["priority"], blank["fitness"], blank["confidence"]) == (None, None, "")

    assert _order(svc.materials.top_jobs(10), scored)[0] == "java"
    assert "Match 88" in Dispatcher(svc).job_card(scored["java"])[0]


def test_the_minimum_reads_the_match_score(svc: Services, scored: dict[str, str]) -> None:
    f = JobFilters(min_priority=70)
    listed = svc.runs.list_jobs(50, eligibility=["eligible"], sort="priority", filters=f)
    assert _order([j.id for j in listed], scored) == ["java"]
    # Telegram alerts pick jobs with this same filter.
    rows = svc.exports.rows(ExportFilters(eligibility=("eligible",), min_priority=70))
    assert _order([r["job_id"] for r in rows], scored) == ["java"]


def test_a_run_report_uses_the_same_score_and_verdict(
    svc: Services, scored: dict[str, str], sessions: sessionmaker[Session]
) -> None:
    run_id = uuid.uuid4()
    with sessions() as s, s.begin():
        s.add(Run(id=run_id, kind="pipeline", trigger="cli", actor_kind="cli", status="succeeded"))
        s.flush()
        s.add_all(
            [RunJob(run_id=run_id, job_id=uuid.UUID(j), is_new=True) for j in scored.values()]
        )
        s.execute(update(JobMatch).where(JobMatch.job_id == uuid.UUID(scored["python"]))
                  .values(eligibility="ineligible",
                          eligibility_reasons={"rules": {"location": "fail"}}))  # fmt: skip
    report = svc.exports.run_report(str(run_id))
    assert "| 1 | 88 | 88 |" in report
    assert "| rejected | 1 |" in report and "- location: 1" in report
    assert report.count("](<") == 2  # the ruled-out job is not in the table


def test_the_old_scores_come_back_with_v1(
    svc: Services, scored: dict[str, str], migrated: str, tmp_path: Path
) -> None:
    old = build_services(
        Settings(database_url=migrated, data_dir=tmp_path / "v1", llm_enabled=False,
                 match_source="v1")  # type: ignore[arg-type]
    )  # fmt: skip
    listed = old.runs.list_jobs(50, eligibility=["eligible"], sort="priority")
    assert _order([j.id for j in listed], scored) == ["python", "rust", "java"]
    assert old.matching.explain(uuid.UUID(scored["java"])) is None


def test_new_jobs_are_scored_with_the_evaluation(
    svc: Services, scored: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    ids = [uuid.UUID(j) for j in scored.values()]
    svc.evaluation.evaluate_ids(ids)
    view = svc.runs.get_job(scored["rust"])
    assert view.priority is not None and view.band is not None
    assert svc.runs.get_job(scored["java"]).priority == 88.0  # already scored: left alone
    assert svc.matching.run_unscored(ids) == 0

    def broken(_ids: list[uuid.UUID]) -> int:
        raise RuntimeError("no database")

    svc.evaluation.use_matching(broken)  # a matching problem never fails the evaluation
    assert sum(svc.evaluation.evaluate_ids(ids).values()) == 3


def test_few_matching_skills_read_as_a_concern() -> None:
    assert matching.tone("core_skills.matched", {"n": 0, "m": 5}) == "concern"
    assert matching.tone("core_skills.matched", {"n": 4, "m": 5}) == "good"
    assert matching.tone("eligibility.location.outside") == "blocker"
    assert matching.tone("salary.not_disclosed") == "info"
    assert matching.tone("salary.below_floor") == "concern"


def test_the_explanation_adds_up(svc: Services, scored: dict[str, str]) -> None:
    svc.intake.from_text(Actor.cli(), title="Senior Java Engineer", company="Sum Ltd",
                         text="Remote in India. 8+ years with Java, Spring Boot and Kafka.",
                         location="India")  # fmt: skip
    job = next(j for j in svc.runs.list_jobs(50) if j.company == "Sum Ltd")
    match = svc.matching.explain(uuid.UUID(job.id))
    assert match is not None
    p = match["score_parts"]
    total = p["role_fit"] * p["role_fit_share"] + p["preferences"] * p["preferences_share"]
    assert total == pytest.approx(job.priority, abs=0.2)
    assert sum(c["weight"] for c in p["components"]) == pytest.approx(1)
    assert {r["tone"] for r in match["reasons"]} <= {"good", "concern", "blocker", "info"}
