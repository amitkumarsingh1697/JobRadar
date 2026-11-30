"""Phase 2 against real PostgreSQL: evaluation in runs, verification, preferences,
tracker, exports, run reports and manual intake. HTTP is mocked; nothing is live."""

from __future__ import annotations

import json
import stat
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from openpyxl import load_workbook
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.evaluation import EvaluationService
from jobradar.application.exports import ExportFilters, ExportService
from jobradar.application.intake import IntakeRefusedError, IntakeService
from jobradar.application.preferences import PreferenceService
from jobradar.application.runs import RunService
from jobradar.application.tracker import TrackerService
from jobradar.domain.preferences import SCORING_VERSION
from jobradar.infrastructure.db.models import (
    Application,
    ApplicationEvent,
    AuditEvent,
    CompanyBoard,
    ExportRecord,
    Job,
    JobScore,
    PreferenceRevision,
    VerificationCheck,
)
from jobradar.infrastructure.sources.registry import all_adapters
from tests.integration.helpers import (
    ACTOR,
    fake_fetcher_factory,
    fixture_loader,
    services,
    source_kinds,
)

NAIVE = datetime.fromisoformat("2026-12-05T10:00")  # no timezone: must be refused
LENIENT = "freshness:\n  allow_stale: true\n"  # fixtures must not go stale as time passes


@dataclass
class P2:
    runs: RunService
    prefs: PreferenceService
    evaluation: EvaluationService
    tracker: TrackerService
    exports: ExportService
    intake: IntakeService


def build(
    sessions: sessionmaker[Session],
    tmp_path: Path,
    handler=None,  # type: ignore[no-untyped-def]
    *,
    export_hook: bool = False,
) -> P2:
    services(sessions)  # syncs the source registry
    factory = fake_fetcher_factory(handler or (lambda r: httpx.Response(500)))
    evaluation = EvaluationService(sessions, source_kinds())
    exports = ExportService(sessions, tmp_path)
    runs = RunService(
        sessions,
        all_adapters(),
        factory,
        evaluation=evaluation,
        export_hook=(lambda rid: exports.export_run(ACTOR, rid)) if export_hook else None,
    )
    prefs = PreferenceService(sessions, on_change=evaluation.reevaluate_open)
    return P2(
        runs,
        prefs,
        evaluation,
        TrackerService(sessions),
        exports,
        IntakeService(sessions, factory, evaluation),
    )


def fixture_run(p: P2, fixtures_dir: Path) -> str:
    rid = p.runs.start_run(ACTOR, "cli", is_fixture=True)
    p.runs.execute(rid, fixture_loader=fixture_loader(fixtures_dir))
    return rid


def first_job(sessions: sessionmaker[Session], **where: object) -> Job:
    with sessions() as s:
        q = select(Job)
        for k, v in where.items():
            q = q.where(getattr(Job, k) == v)
        job = s.scalars(q.order_by(Job.first_seen_at)).first()
        assert job is not None
        return job


# ------------------------------------------------------------------ evaluation in runs


def test_fixture_run_evaluates_and_verifies_every_job(
    sessions: sessionmaker[Session], fixtures_dir: Path, tmp_path: Path
) -> None:
    p = build(sessions, tmp_path)
    p.prefs.import_yaml(ACTOR, LENIENT)
    rid = fixture_run(p, fixtures_dir)
    view = p.runs.get_run(rid)
    stages = {name: (status, counts) for name, status, counts in view.stages}
    assert stages["eligibility"][0] == "succeeded" and stages["score"][0] == "succeeded"
    assert stages["verify"][0] == "succeeded" and stages["verify"][1]["listed"] > 0
    with sessions() as s:
        jobs = s.scalars(select(Job)).all()
        assert jobs and all(j.eligibility != "unevaluated" for j in jobs)
        assert all(j.current_score_id is not None and j.priority is not None for j in jobs)
        scores = s.scalars(select(JobScore)).all()
        assert {sc.prefs_revision for sc in scores} == {1}
        assert {sc.scoring_version for sc in scores} == {SCORING_VERSION}
        gh = s.scalar(
            select(Job).where(Job.canonical_url == "https://boards.greenhouse.io/acme/jobs/1001")
        )
        assert gh is not None
        # Listed by an ATS (and merged with an aggregator): verified, India confirmed.
        assert gh.verification_state == "verified_open" and gh.india_eligibility == "confirmed"
        assert gh.location_tier in (1, 2) and gh.eligibility == "eligible"
        assert gh.experience_min == 7 and gh.seniority == "senior"
        board_only = s.scalars(select(Job).where(Job.sources == ["himalayas"])).first()
        if board_only is not None:
            assert board_only.verification_state == "likely_open"
        assert s.scalar(select(func.count()).select_from(VerificationCheck)) >= len(jobs)


def test_rerun_does_not_duplicate_scores_or_checks(
    sessions: sessionmaker[Session], fixtures_dir: Path, tmp_path: Path
) -> None:
    p = build(sessions, tmp_path)
    fixture_run(p, fixtures_dir)
    with sessions() as s:
        scores = s.scalar(select(func.count()).select_from(JobScore))
        checks = s.scalar(select(func.count()).select_from(VerificationCheck))
    fixture_run(p, fixtures_dir)
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(JobScore)) == scores
        # A check is recorded only when the state changes.
        assert s.scalar(select(func.count()).select_from(VerificationCheck)) == checks


def test_export_hook_runs_and_its_failure_never_fails_the_run(
    sessions: sessionmaker[Session], fixtures_dir: Path, tmp_path: Path
) -> None:
    p = build(sessions, tmp_path, export_hook=True)
    view = p.runs.get_run(fixture_run(p, fixtures_dir))
    export = next(c for n, st, c in view.stages if n == "export" and st == "succeeded")
    assert export["file"].startswith("exports/") and (tmp_path / export["file"]).exists()

    def boom(_rid: str) -> dict[str, object]:
        raise OSError("disk full at /secret/path token=abc")

    broken = RunService(
        sessions,
        all_adapters(),
        fake_fetcher_factory(lambda r: httpx.Response(500)),
        evaluation=p.evaluation,
        export_hook=boom,
    )
    rid = broken.start_run(ACTOR, "cli", is_fixture=True)
    view = broken.execute(rid, fixture_loader=fixture_loader(fixtures_dir))
    assert view.status == "succeeded"
    status, counts = next((st, c) for n, st, c in view.stages if n == "export")
    assert status == "failed" and "OSError" in counts["error"] and "abc" not in counts["error"]


def test_blocked_company_is_rejected_with_reason(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    p = build(sessions, tmp_path)
    r = p.intake.from_text(
        ACTOR,
        title="Senior Java Engineer",
        company="Cloudsufi",
        text="Remote in India. 7+ years of experience.",
    )
    assert r.eligibility == "rejected"
    e = p.evaluation.explain(r.job_id)
    assert any("blocklist" in x for x in e.reasons)


# ------------------------------------------------------------------ verification by absence

GH_JOB = {
    "title": "Senior Java Engineer",
    "updated_at": "2026-11-29T00:00:00Z",
    "location": {"name": "Remote - India"},
    "content": "&lt;p&gt;Java&lt;/p&gt;",
}


def _gh(ids: list[int], *, fail: bool = False):  # type: ignore[no-untyped-def]
    def handler(request: httpx.Request) -> httpx.Response:
        if fail:
            return httpx.Response(503)
        jobs = [
            {**GH_JOB, "id": i, "absolute_url": f"https://boards.greenhouse.io/acme/jobs/{i}"}
            for i in ids
        ]
        return httpx.Response(
            200, text=json.dumps({"jobs": jobs}), headers={"content-type": "application/json"}
        )

    return handler


def _verified_board(sessions: sessionmaker[Session]) -> None:
    _, catalog, _, _ = services(sessions)
    catalog.add_company(ACTOR, "Acme", ats="greenhouse", board_token="acme")
    with sessions() as s, s.begin():
        s.execute(update(CompanyBoard).values(verification_status="verified"))


def _live(sessions: sessionmaker[Session], tmp_path: Path, handler) -> None:  # type: ignore[no-untyped-def]
    p = build(sessions, tmp_path, handler)
    p.runs.execute(p.runs.start_run(ACTOR, "cli", sources=["greenhouse"]))


def _state(sessions: sessionmaker[Session], job_no: int) -> tuple[str, datetime | None]:
    with sessions() as s:
        job = s.scalar(
            select(Job).where(
                Job.canonical_url == f"https://boards.greenhouse.io/acme/jobs/{job_no}"
            )
        )
        assert job is not None
        return job.verification_state, job.closed_at


def test_ats_absence_closes_only_after_two_checks_twelve_hours_apart(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    _verified_board(sessions)
    _live(sessions, tmp_path, _gh([1, 2]))
    assert _state(sessions, 2) == ("verified_open", None)

    _live(sessions, tmp_path, _gh([1]))  # job 2 missing once
    assert _state(sessions, 2) == ("unverified", None)
    assert _state(sessions, 1)[0] == "verified_open"

    _live(sessions, tmp_path, _gh([1], fail=True))  # a failed fetch is never absence
    assert _state(sessions, 2) == ("unverified", None)

    _live(sessions, tmp_path, _gh([1]))  # second absence, but too soon
    assert _state(sessions, 2) == ("unverified", None)

    with sessions() as s, s.begin():  # pretend the earlier checks were 13 hours ago
        s.execute(
            update(VerificationCheck)
            .where(VerificationCheck.signal == "absent")
            .values(at=VerificationCheck.at - timedelta(hours=13))
        )
        s.execute(update(Job).values(last_listed_at=Job.last_listed_at - timedelta(hours=14)))
    _live(sessions, tmp_path, _gh([1]))
    state, closed_at = _state(sessions, 2)
    assert state == "closed" and closed_at is not None
    with sessions() as s:
        last = s.scalars(
            select(VerificationCheck).order_by(VerificationCheck.at.desc()).limit(1)
        ).one()
        assert last.result_state == "closed" and "absent from" in last.evidence

    _live(sessions, tmp_path, _gh([1, 2]))  # it came back: open again
    assert _state(sessions, 2) == ("verified_open", None)


# ------------------------------------------------------------------ preferences


def test_preferences_revisions_merge_and_history(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    p = build(sessions, tmp_path)
    assert p.prefs.current().revision == 0  # defaults, nothing stored
    v1 = p.prefs.set_value(ACTOR, "freshness.flag_days", "21")
    assert v1.revision == 1 and v1.prefs.freshness.flag_days == 21
    v2 = p.prefs.import_yaml(ACTOR, "compensation:\n  floor_inr_annual: 7350000\n")
    assert v2.revision == 2 and v2.prefs.freshness.flag_days == 21  # merged, kept
    assert v2.prefs.compensation.floor_inr_annual == 7_350_000
    v3 = p.prefs.import_yaml(ACTOR, "experience:\n  target_years: 8\n", merge=False)
    assert v3.prefs.freshness.flag_days == 30  # replace: back to defaults elsewhere
    assert [h.revision for h in p.prefs.history()] == [3, 2, 1]
    with sessions() as s:
        assert (
            s.scalar(
                select(func.count())
                .select_from(PreferenceRevision)
                .where(PreferenceRevision.is_current.is_(True))
            )
            == 1
        )
        details = [json.dumps(a.details) for a in s.scalars(select(AuditEvent))]
    assert not any("7350000" in d for d in details)  # personal values never in the audit log
    exported = p.prefs.export_yaml()
    assert "target_years: 8" in exported


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda p: p.prefs.import_yaml(ACTOR, "a: [1,"), "not valid YAML"),
        (lambda p: p.prefs.import_yaml(ACTOR, "- 1\n- 2\n"), "mapping"),
        (lambda p: p.prefs.import_yaml(ACTOR, "x: " + "y" * 70_000), "larger"),
        (lambda p: p.prefs.import_yaml(ACTOR, "unknown_section: 1\n"), "invalid preferences"),
        (
            lambda p: p.prefs.import_yaml(ACTOR, "compensation:\n  floor_inr_annual: -5\n"),
            "compensation.floor_inr_annual",
        ),
        (
            lambda p: p.prefs.import_yaml(ACTOR, "!!python/object/apply:os.system ['id']"),
            "not valid YAML",
        ),
        (lambda p: p.prefs.set_value(ACTOR, "freshness.nope", "1"), "unknown preference path"),
        (lambda p: p.prefs.set_value(ACTOR, "", "1"), "section.field"),
        (
            lambda p: p.prefs.set_value(ACTOR, "freshness.flag_days'; DROP TABLE job;--", "1"),
            "section.field",
        ),
        (lambda p: p.prefs.set_value(ACTOR, "freshness.flag_days", "500"), "invalid preferences"),
        (lambda p: p.prefs.set_value(ACTOR, "experience.lower_bound", "9"), "lower"),
    ],
)
def test_invalid_preferences_are_refused_without_storing(
    sessions: sessionmaker[Session],
    tmp_path: Path,
    call,
    message: str,  # type: ignore[no-untyped-def]
) -> None:
    p = build(sessions, tmp_path)
    with pytest.raises(ValidationFailedError, match=message) as info:
        call(p)
    assert "-5" not in str(info.value)  # submitted values are not echoed
    assert p.prefs.current().revision == 0


def test_open_mapping_accepts_new_keys(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    p = build(sessions, tmp_path)
    v = p.prefs.set_value(ACTOR, "compensation.fx.USD", "{inr_per_unit: 84.2, as_of: 2026-11-01}")
    assert v.prefs.compensation.fx["USD"].inr_per_unit == 84.2


def test_preference_change_rescores_open_jobs(
    sessions: sessionmaker[Session], fixtures_dir: Path, tmp_path: Path
) -> None:
    p = build(sessions, tmp_path)
    p.prefs.import_yaml(ACTOR, LENIENT)
    fixture_run(p, fixtures_dir)
    job = first_job(sessions, canonical_url="https://boards.greenhouse.io/acme/jobs/1001")
    before = p.evaluation.explain(str(job.id))
    p.prefs.import_yaml(ACTOR, "profile:\n  skills: [Java, Spring Boot, Kafka]\n")
    after = p.evaluation.explain(str(job.id))
    assert after.prefs_revision == before.prefs_revision + 1
    skills = next(c for c in after.fitness_components if c["name"] == "skills")
    assert skills["score"] == 100 and after.fitness_coverage > before.fitness_coverage


def test_explain_errors(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    p = build(sessions, tmp_path)
    with pytest.raises(ValidationFailedError):
        p.evaluation.explain("not-a-uuid")
    with pytest.raises(NotFoundError):
        p.evaluation.explain("00000000-0000-0000-0000-000000000000")


# ------------------------------------------------------------------ tracker


def test_tracker_status_history_and_idempotency(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    p = build(sessions, tmp_path)
    jid = p.intake.from_text(
        ACTOR, title="Java Lead", company="Acme", text="Remote in India"
    ).job_id
    assert p.tracker.get(jid).status == "new" and p.tracker.get(jid).history == []
    c1 = p.tracker.set_status(ACTOR, jid, "Shortlisted", idempotency_key="tg:abc")
    assert c1.changed and c1.application.status == "shortlisted"
    dup = p.tracker.set_status(ACTOR, jid, "applied", idempotency_key="tg:abc")
    assert dup.duplicate_request and dup.application.status == "shortlisted"
    same = p.tracker.set_status(ACTOR, jid, "shortlisted")
    assert not same.changed and not same.duplicate_request
    follow = datetime(2026, 12, 5, 4, 30, tzinfo=UTC)
    applied = p.tracker.set_status(
        ACTOR, jid, "applied", note="Referral via Priya", follow_up_at=follow
    )
    first_applied = applied.application.applied_at
    assert first_applied is not None and applied.application.follow_up_at == follow
    p.tracker.set_status(ACTOR, jid, "interview")
    p.tracker.set_status(ACTOR, jid, "applied")  # corrections are allowed and recorded
    a = p.tracker.get(jid)
    assert a.applied_at == first_applied  # first application date is kept
    assert [h.to_status for h in a.history] == ["shortlisted", "applied", "interview", "applied"]
    assert a.history[1].note == "Referral via Priya" and a.history[0].from_status is None
    assert [x.job_id for x in p.tracker.list("applied")] == [jid]
    assert p.tracker.list("offer") == []
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(ApplicationEvent)) == 4
        assert s.scalar(select(func.count()).select_from(Application)) == 1


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"status": "hired"}, ValidationFailedError),
        ({"status": "applied", "note": "x" * 2001}, ValidationFailedError),
        ({"status": "applied", "follow_up_at": NAIVE}, ValidationFailedError),
        ({"status": "applied", "idempotency_key": "k" * 201}, ValidationFailedError),
        ({"status": "applied", "job_id": "nope"}, ValidationFailedError),
        ({"status": "applied", "job_id": "00000000-0000-0000-0000-000000000000"}, NotFoundError),
    ],
)
def test_tracker_rejects_bad_input(
    sessions: sessionmaker[Session], tmp_path: Path, kwargs: dict[str, object], error: type
) -> None:
    p = build(sessions, tmp_path)
    jid = p.intake.from_text(ACTOR, title="Java Lead", company="Acme", text="x").job_id
    job_id = str(kwargs.pop("job_id", jid))
    status = str(kwargs.pop("status"))
    with pytest.raises(error):
        p.tracker.set_status(ACTOR, job_id, status, **kwargs)  # type: ignore[arg-type]
    with pytest.raises(ValidationFailedError):
        p.tracker.list("hired")


# ------------------------------------------------------------------ exports and reports


def test_export_files_are_private_recorded_and_safe(
    sessions: sessionmaker[Session], fixtures_dir: Path, tmp_path: Path
) -> None:
    p = build(sessions, tmp_path)
    p.prefs.import_yaml(ACTOR, LENIENT)
    rid = fixture_run(p, fixtures_dir)
    p.intake.from_text(
        ACTOR,
        title='=HYPERLINK("http://evil.example","x")',
        company="Evil",
        text="Remote in India. Java.",
    )
    live_only = p.exports.export(ACTOR, "csv")
    assert live_only.rows == 1  # fixtures excluded by default
    text = live_only.path.read_text(encoding="utf-8-sig")
    assert "'=HYPERLINK" in text
    assert stat.S_IMODE(live_only.path.stat().st_mode) == 0o600
    xlsx = p.exports.export(ACTOR, "xlsx", ExportFilters(run_id=rid, include_fixtures=True))
    ws = load_workbook(xlsx.path)["Jobs"]
    assert ws.max_row == xlsx.rows + 1 and xlsx.rows >= 2
    assert ws.cell(row=2, column=1).value == 1  # ranked
    everything = p.exports.export(
        ACTOR,
        "csv",
        ExportFilters(eligibility=("eligible", "uncertain", "rejected"), include_fixtures=True),
    )
    assert everything.rows >= xlsx.rows
    with sessions() as s:
        recs = s.scalars(select(ExportRecord)).all()
        assert len(recs) == 3 and all(len(r.sha256) == 64 for r in recs)
        assert {r.rel_path.split("/")[0] for r in recs} == {"exports"}


@pytest.mark.parametrize(
    ("fmt", "filters"),
    [
        ("pdf", ExportFilters()),
        ("csv", ExportFilters(eligibility=("eligible", "hacked"))),
        ("csv", ExportFilters(eligibility=())),
        ("csv", ExportFilters(min_priority=101)),
        ("csv", ExportFilters(limit=0)),
        ("csv", ExportFilters(limit=10_000)),
        ("csv", ExportFilters(run_id="../../etc/passwd")),
    ],
)
def test_export_validation(
    sessions: sessionmaker[Session], tmp_path: Path, fmt: str, filters: ExportFilters
) -> None:
    p = build(sessions, tmp_path)
    with pytest.raises(ValidationFailedError):
        p.exports.export(ACTOR, fmt, filters)
    assert not (tmp_path / "exports").exists() or not any((tmp_path / "exports").iterdir())


def test_run_report(sessions: sessionmaker[Session], fixtures_dir: Path, tmp_path: Path) -> None:
    p = build(sessions, tmp_path)
    p.prefs.import_yaml(ACTOR, LENIENT)
    rid = fixture_run(p, fixtures_dir)
    report = p.exports.run_report(rid, top=5)
    assert "FIXTURE run, not live data" in report and "## Eligibility" in report
    assert "| eligible |" in report and "Senior Backend Engineer \\(Java\\)" not in report
    assert "Senior Backend Engineer (Java)" in report
    with pytest.raises(NotFoundError):
        p.exports.run_report("00000000-0000-0000-0000-000000000000")


def test_list_jobs_ranked_and_filtered(
    sessions: sessionmaker[Session], fixtures_dir: Path, tmp_path: Path
) -> None:
    p = build(sessions, tmp_path)
    p.prefs.import_yaml(ACTOR, LENIENT)
    fixture_run(p, fixtures_dir)
    ranked = p.runs.list_jobs(100, include_fixtures=True, sort="priority")
    pri = [j.priority for j in ranked if j.priority is not None]
    assert pri == sorted(pri, reverse=True) and len(pri) == len(ranked)
    rejected = p.runs.list_jobs(100, include_fixtures=True, eligibility=["rejected"])
    assert all(j.eligibility == "rejected" for j in rejected)
    with pytest.raises(ValidationFailedError):
        p.runs.list_jobs(sort="random")
    with pytest.raises(ValidationFailedError):
        p.runs.list_jobs(eligibility=["eligible'; --"])


# ------------------------------------------------------------------ manual intake

LD_PAGE = (
    '<html><head><title>x</title><script type="application/ld+json">'
    + json.dumps(
        {
            "@type": "JobPosting",
            "title": "Lead Backend Engineer",
            "hiringOrganization": {"name": "Initech"},
            "description": "<p>Java, Kafka. 8+ years of experience.</p>",
            "jobLocationType": "TELECOMMUTE",
            "applicantLocationRequirements": {"@type": "Country", "name": "India"},
        }
    )
    + "</script></head><body></body></html>"
)


def test_intake_url_json_ld(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(
            200, text=LD_PAGE, headers={"content-type": "text/html; charset=utf-8"}
        )

    p = build(sessions, tmp_path, handler)
    r = p.intake.from_url(ACTOR, "https://careers.initech.example/jobs/9")
    assert r.is_new and r.method == "json-ld" and r.eligibility == "eligible"
    again = p.intake.from_url(ACTOR, "https://careers.initech.example/jobs/9")
    assert again.job_id == r.job_id and not again.is_new
    e = p.evaluation.explain(r.job_id)
    assert e.india_eligibility == "confirmed" and e.company == "Initech"
    with sessions() as s:
        job = s.get(Job, e.job_id)
        assert job is not None and job.sources == ["manual"] and not job.is_fixture
    assert len(seen) == 2


@pytest.mark.parametrize(
    ("url", "error", "fetches"),
    [
        ("https://www.linkedin.com/jobs/view/1", IntakeRefusedError, 0),
        ("https://www.naukri.com/job-listings-1", IntakeRefusedError, 0),
        ("javascript:alert(1)", ValidationFailedError, 0),
        ("file:///etc/passwd", ValidationFailedError, 0),
        ("http://user:pw@example.com/job", ValidationFailedError, 0),
        ("http://127.0.0.1:5432/", ValidationFailedError, 0),
        ("https://redirector.example/to-linkedin", IntakeRefusedError, 2),
        ("https://json.example/api", ValidationFailedError, 1),
        ("https://down.example/job", ValidationFailedError, 2),
    ],
)
def test_intake_url_refusals(
    sessions: sessionmaker[Session], tmp_path: Path, url: str, error: type, fetches: int
) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["host"])
        host = request.headers["host"]
        if host == "redirector.example":
            return httpx.Response(302, headers={"location": "https://www.linkedin.com/jobs/view/1"})
        if host.endswith("linkedin.com"):
            return httpx.Response(
                200, text="<title>x</title>", headers={"content-type": "text/html"}
            )
        if host == "json.example":
            return httpx.Response(200, json={"a": 1})
        return httpx.Response(503)

    p = build(sessions, tmp_path, handler)
    with pytest.raises(error):
        p.intake.from_url(ACTOR, url)
    assert len(seen) == fetches
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Job)) == 0


def test_intake_text_validation(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    p = build(sessions, tmp_path)
    with pytest.raises(ValidationFailedError):
        p.intake.from_text(ACTOR, title="", company="Acme", text="x")
    with pytest.raises(ValidationFailedError):
        p.intake.from_text(ACTOR, title="Lead", company="Acme", text="x", url="ftp://x/y")
    r = p.intake.from_text(ACTOR, title="Lead", company="Acme", text="short")
    assert r.warnings and "low-evidence" in r.warnings[0]
