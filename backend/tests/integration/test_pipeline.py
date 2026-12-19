from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import (
    NotFoundError,
    RunAlreadyActiveError,
    ValidationFailedError,
)
from jobradar.infrastructure.db.models import (
    AuditEvent,
    Company,
    CompanyBoard,
    DedupeCandidate,
    DiscoverySignal,
    Job,
    RawPayloadRow,
    Run,
    RunSource,
    SourceJobIdentity,
    SourceObservation,
)
from tests.integration.helpers import ACTOR, fixture_loader, services

pytestmark = pytest.mark.integration


def _count(sessions: sessionmaker[Session], model: type) -> int:
    with sessions() as s:
        return s.scalar(select(func.count()).select_from(model)) or 0


def _fixture_run(sessions: sessionmaker[Session], fixtures_dir: Path):  # type: ignore[no-untyped-def]
    _, _, runs, _ = services(sessions)
    run_id = runs.start_run(ACTOR, "cli", is_fixture=True)
    return runs.execute(run_id, fixture_loader=fixture_loader(fixtures_dir))


def test_fixture_run_end_to_end(sessions: sessionmaker[Session], fixtures_dir: Path) -> None:
    view = _fixture_run(sessions, fixtures_dir)
    assert view.is_fixture and view.status == "succeeded"
    by = {s.source_key: s for s in view.sources}
    assert by["lever"].status == "skipped" and by["lever"].skip_reason == "source disabled"
    assert by["greenhouse"].normalized == 2 and by["greenhouse"].rejected == 1
    assert by["himalayas"].normalized == 2 and by["himalayas"].rejected == 1
    # 2 greenhouse + 2 ashby + 2 himalayas + 2 remoteok + 1 remotive + 1 wwr = 10 normalized
    assert view.totals["normalized"] == 10 and view.totals["rejected"] == 4
    # The Himalayas Acme listing applies via the Greenhouse job: merged, not duplicated.
    assert _count(sessions, Job) == 9
    assert by["himalayas"].deduplicated == 1
    with sessions() as s:
        merged = s.scalar(
            select(Job).where(Job.canonical_url == "https://boards.greenhouse.io/acme/jobs/1001")
        )
        assert merged is not None and merged.sources == ["greenhouse", "himalayas"]
        assert merged.is_fixture
        ids = s.scalars(
            select(SourceJobIdentity.source_key).where(SourceJobIdentity.job_id == merged.id)
        ).all()
        assert sorted(ids) == ["greenhouse", "himalayas"]
    stages = {name: status for name, status, _ in view.stages}
    for done in ("create_run", "fetch", "raw_store", "normalize", "dedupe", "persist", "complete"):
        assert stages[done] == "succeeded", done
    for built in ("eligibility", "score", "verify"):
        assert stages[built] == "succeeded", built
    for later in ("enrich", "materials", "notify"):
        assert stages[later] == "skipped", later
    assert stages["export"] == "skipped"  # no export hook configured in this test


def test_near_duplicates_go_to_review_never_merge(
    sessions: sessionmaker[Session], fixtures_dir: Path
) -> None:
    _fixture_run(sessions, fixtures_dir)
    with sessions() as s:
        cands = s.scalars(select(DedupeCandidate)).all()
        assert len(cands) == 1 and cands[0].status == "pending"
        titles = {s.get(Job, cands[0].job_a).title, s.get(Job, cands[0].job_b).title}  # type: ignore[union-attr]
        assert titles == {"Senior Backend Engineer (Java)", "Sr. Backend Engineer - Java"}


def test_rerun_is_idempotent(sessions: sessionmaker[Session], fixtures_dir: Path) -> None:
    _fixture_run(sessions, fixtures_dir)
    counts = [
        _count(sessions, m)
        for m in (Job, SourceObservation, RawPayloadRow, DiscoverySignal, DedupeCandidate)
    ]
    second = _fixture_run(sessions, fixtures_dir)
    assert [
        _count(sessions, m)
        for m in (Job, SourceObservation, RawPayloadRow, DiscoverySignal, DedupeCandidate)
    ] == counts
    with sessions() as s:
        new = s.scalar(
            text("SELECT count(*) FROM run_job WHERE run_id = :r AND is_new"), {"r": second.id}
        )
    assert new == 0
    assert all(src.deduplicated == src.retained for src in second.sources)


def test_changed_posting_creates_new_observation(
    sessions: sessionmaker[Session], fixtures_dir: Path, tmp_path: Path
) -> None:
    _fixture_run(sessions, fixtures_dir)
    changed = tmp_path / "remotive"
    changed.mkdir()
    data = json.loads((fixtures_dir / "remotive" / "feed.json").read_text())
    data["jobs"][0]["title"] = "Senior Java Architect"
    (changed / "feed.json").write_text(json.dumps(data))
    _, _, runs, _ = services(sessions)
    run_id = runs.start_run(ACTOR, "cli", sources=["remotive"], is_fixture=True)
    runs.execute(run_id, fixture_loader=fixture_loader(tmp_path))
    with sessions() as s:
        job = s.scalar(select(Job).where(Job.sources.contains(["remotive"])))
        assert job is not None and job.title == "Senior Java Architect"
        assert (
            s.scalar(
                select(func.count())
                .select_from(SourceObservation)
                .where(SourceObservation.job_id == job.id)
            )
            == 2
        )


def test_companies_from_boards_are_discovered_not_approved(
    sessions: sessionmaker[Session], fixtures_dir: Path
) -> None:
    _fixture_run(sessions, fixtures_dir)
    with sessions() as s:
        statuses = dict(s.execute(select(Company.normalized_name, Company.status)).all())
    assert statuses["hooli"] == "discovered_low"  # only a discovery run can suggest it
    assert statuses["cloudsufi"] == "blocked"
    assert "approved" not in {v for k, v in statuses.items() if k != "cloudsufi"}


def test_discovery_signals_capture_ats(sessions: sessionmaker[Session], fixtures_dir: Path) -> None:
    _fixture_run(sessions, fixtures_dir)
    with sessions() as s:
        sig = s.scalar(
            select(DiscoverySignal).where(
                DiscoverySignal.source_key == "himalayas",
                DiscoverySignal.company_name_raw == "Acme",
            )
        )
    assert sig is not None and (sig.detected_ats, sig.detected_board_token) == (
        "greenhouse",
        "acme",
    )
    assert sig.processed_at is None


def test_only_one_active_run(sessions: sessionmaker[Session]) -> None:
    _, _, runs, _ = services(sessions)
    runs.start_run(ACTOR, "cli")
    with pytest.raises(RunAlreadyActiveError):
        runs.start_run(ACTOR, "cli")


def test_start_run_rejects_unknown_source(sessions: sessionmaker[Session]) -> None:
    _, _, runs, _ = services(sessions)
    with pytest.raises(ValidationFailedError):
        runs.start_run(ACTOR, "cli", sources=["linkedin"])


def test_execute_guards(sessions: sessionmaker[Session], fixtures_dir: Path) -> None:
    _, _, runs, _ = services(sessions)
    with pytest.raises(ValidationFailedError):
        runs.execute("not-a-uuid")
    with pytest.raises(NotFoundError):
        runs.execute("00000000-0000-0000-0000-000000000000")
    live = runs.start_run(ACTOR, "cli")
    with pytest.raises(ValidationFailedError):  # a live run may not be fed fixtures
        runs.execute(live, fixture_loader=fixture_loader(fixtures_dir))


def test_cancel_queued_run(sessions: sessionmaker[Session]) -> None:
    _, _, runs, _ = services(sessions)
    run_id = runs.start_run(ACTOR, "cli")
    runs.request_cancel(ACTOR, run_id)
    assert runs.get_run(run_id).status == "cancelled"
    runs.start_run(ACTOR, "cli")  # the slot is free again


# ------------------------------------------------------------ live mode (mocked HTTP)

GH_BODY = json.dumps(
    {
        "jobs": [
            {
                "id": 7,
                "title": "Backend Engineer",
                "updated_at": "2026-11-29T00:00:00Z",
                "location": {"name": "Remote"},
                "absolute_url": "https://boards.greenhouse.io/stripe/jobs/7",
                "content": "&lt;p&gt;x&lt;/p&gt;",
            }
        ]
    }
)


def _gh_handler(request: httpx.Request) -> httpx.Response:
    host = request.headers["host"]
    if host == "boards-api.greenhouse.io":
        if "/boards/stripe/" in request.url.path:
            return httpx.Response(200, text=GH_BODY, headers={"content-type": "application/json"})
        return httpx.Response(404)
    return httpx.Response(503)


def _add_board(
    sessions: sessionmaker[Session], name: str, token: str, verified: bool = True
) -> None:
    _, catalog, _, _ = services(sessions)
    catalog.add_company(ACTOR, name, ats="greenhouse", board_token=token)
    if verified:
        with sessions() as s, s.begin():
            s.execute(
                update(CompanyBoard)
                .where(CompanyBoard.board_token == token)
                .values(verification_status="verified")
            )


def test_live_run_partial_when_some_sources_fail(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Stripe", "stripe")
    _, _, runs, _ = services(sessions, _gh_handler)
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse", "remoteok", "ashby"]))
    by = {s.source_key: s for s in view.sources}
    assert by["greenhouse"].status == "succeeded" and by["greenhouse"].retained == 1
    assert by["remoteok"].status == "failed" and by["remoteok"].error_kind == "http_status"
    assert by["ashby"].status == "skipped" and "no verified company boards" in (
        by["ashby"].skip_reason or ""
    )
    assert view.status == "partial" and not view.is_fixture
    with sessions() as s:
        job = s.scalar(select(Job))
        assert job is not None and job.is_fixture is False
        health = dict(s.execute(text("SELECT key, health FROM source_provider")).all())
    assert health["greenhouse"] == "ok" and health["remoteok"] == "degraded"


def test_one_failing_board_does_not_hide_other_boards(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Stripe", "stripe")
    _add_board(sessions, "Gone Corp", "gonecorp")
    _, _, runs, _ = services(sessions, _gh_handler)
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
    gh = view.sources[0]
    assert gh.status == "succeeded" and gh.retained == 1
    assert gh.error_detail is not None and "gonecorp" in gh.error_detail
    assert view.status == "partial"


def test_all_sources_failing_marks_run_failed_and_source_failing(
    sessions: sessionmaker[Session],
) -> None:
    _, _, runs, _ = services(sessions, lambda r: httpx.Response(503))
    for _ in range(2):
        view = runs.execute(runs.start_run(ACTOR, "cli", sources=["remoteok"]))
        assert view.status == "failed"
    with sessions() as s:
        assert (
            s.scalar(text("SELECT health FROM source_provider WHERE key='remoteok'")) == "failing"
        )


def test_unverified_board_is_not_fetched(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Stripe", "stripe", verified=False)
    _, _, runs, _ = services(sessions, _gh_handler)
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
    assert view.sources[0].status == "skipped"


def test_blocked_company_boards_are_not_fetched(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Stripe", "stripe")
    _, catalog, runs, _ = services(sessions, _gh_handler)
    company = catalog.list_companies("approved")[0]
    catalog.set_status(ACTOR, company.id, "blocked")
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
    assert view.sources[0].status == "skipped"


def test_remotive_daily_cap_is_enforced(sessions: sessionmaker[Session]) -> None:
    _, _, runs, _ = services(sessions, lambda r: httpx.Response(200, json={"jobs": []}))
    for _ in range(4):
        view = runs.execute(runs.start_run(ACTOR, "cli", sources=["remotive"]))
        assert view.sources[0].status == "empty"
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["remotive"]))
    src = view.sources[0]
    assert src.status == "skipped" and "daily cap" in (src.skip_reason or "")
    with sessions() as s:
        assert s.scalar(select(RunSource.rate_limited).where(RunSource.run_id == view.id)) is True


def test_disabled_source_is_skipped(sessions: sessionmaker[Session]) -> None:
    src_svc, _, runs, _ = services(sessions, lambda r: httpx.Response(200, json=[]))
    src_svc.set_enabled(ACTOR, "remoteok", False)
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["remoteok"]))
    assert view.sources[0].status == "skipped"


def test_raw_payload_retention(sessions: sessionmaker[Session], fixtures_dir: Path) -> None:
    _fixture_run(sessions, fixtures_dir)
    with sessions() as s, s.begin():
        s.execute(update(RawPayloadRow).values(expires_at=datetime.now(UTC) - timedelta(days=1)))
    _, _, runs, _ = services(sessions, lambda r: httpx.Response(200, json=[]))
    runs.execute(runs.start_run(ACTOR, "cli", sources=["remoteok"]))
    with sessions() as s:
        remaining = s.scalar(
            select(func.count())
            .select_from(RawPayloadRow)
            .where(RawPayloadRow.expires_at < datetime.now(UTC))
        )
    assert remaining == 0


def test_runs_are_audited(sessions: sessionmaker[Session]) -> None:
    _, _, runs, _ = services(sessions)
    run_id = runs.start_run(ACTOR, "cli")
    with sessions() as s:
        event = s.scalar(select(AuditEvent).where(AuditEvent.action == "run.created"))
    assert event is not None and event.target_id == run_id and event.actor_kind == "cli"


def test_run_list_and_job_list_hide_fixtures_by_default(
    sessions: sessionmaker[Session], fixtures_dir: Path
) -> None:
    _fixture_run(sessions, fixtures_dir)
    _, _, runs, _ = services(sessions)
    assert runs.list_jobs() == []
    assert len(runs.list_jobs(include_fixtures=True)) == 9
    assert runs.list_runs(limit=1000)[0].is_fixture
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Run)) == 1


def test_title_gate_skips_new_postings_only(
    sessions: sessionmaker[Session], fixtures_dir: Path
) -> None:
    """JR_ROLE_FAMILY_GATE: a gated run stores no new posting whose title fails the check,
    but postings already stored keep updating (so they are never mistaken for absent)."""
    _, _, runs, _ = services(sessions)
    runs.use_title_gate(lambda: lambda title: False)
    view = runs.execute(
        runs.start_run(ACTOR, "cli", is_fixture=True), fixture_loader=fixture_loader(fixtures_dir)
    )
    assert view.status == "succeeded" and _count(sessions, Job) == 0
    persist = {name: detail for name, _, detail in view.stages}["persist"]
    assert persist["skipped_outside_roles"] == 10 and persist["new"] == 0
    _fixture_run(sessions, fixtures_dir)  # ungated: everything is stored
    assert _count(sessions, Job) == 9
    view = runs.execute(
        runs.start_run(ACTOR, "cli", is_fixture=True), fixture_loader=fixture_loader(fixtures_dir)
    )
    persist = {name: detail for name, _, detail in view.stages}["persist"]
    assert persist["skipped_outside_roles"] == 0 and _count(sessions, Job) == 9
    with sessions() as s:
        assert (
            s.scalar(select(func.count()).select_from(Job).where(Job.closed_at.is_not(None))) == 0
        )
