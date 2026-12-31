"""Company discovery against real PostgreSQL. HTTP is mocked; nothing here is live."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.company_registry import company_for
from jobradar.application.discovery import DiscoveryService
from jobradar.application.errors import NotFoundError, RunAlreadyActiveError, ValidationFailedError
from jobradar.application.preferences import PreferenceService
from jobradar.infrastructure.db.models import (
    AuditEvent,
    Company,
    CompanyAlias,
    CompanyBoard,
    CompanyDecision,
    CompanyDomain,
    CompanyFact,
    CompanyMergeCandidate,
    CompanySnapshot,
    DiscoverySignal,
    Job,
    Run,
)
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.sources.registry import all_adapters
from tests.integration.helpers import ACTOR, fake_fetcher_factory, services

Handler = Callable[[httpx.Request], httpx.Response]
SYSTEM = Actor(ActorKind.SYSTEM, "test")
SKILLS = "profile:\n  skills: [Java, Spring Boot, Kafka]\n"


def gh_board(*jobs: tuple[str, str]) -> dict[str, object]:
    return {
        "jobs": [
            {
                "id": 1000 + i,
                "title": title,
                "absolute_url": f"https://boards.greenhouse.io/x/jobs/{1000 + i}",
                "location": {"name": location},
                "updated_at": "2026-11-28T10:00:00Z",
                "first_published": "2026-11-27T10:00:00Z",
                "content": "&lt;p&gt;Java, Spring Boot and Kafka.&lt;/p&gt;",
            }
            for i, (title, location) in enumerate(jobs)
        ]
    }


STRONG = gh_board(
    ("Senior Java Engineer", "Bengaluru, India"),
    ("Lead Backend Engineer", "Remote - India"),
    ("Engineering Manager", "Pune, India"),
    ("Recruiter", "Bengaluru, India"),
)


class Router:
    """Mock HTTP: route by host and path; record every request."""

    def __init__(
        self, routes: dict[str, httpx.Response | Callable[[httpx.Request], httpx.Response]]
    ):
        self.routes = routes
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        key = request.headers["host"] + request.url.path
        self.calls.append(key)
        for prefix, response in self.routes.items():
            if key.startswith(prefix):
                return response(request) if callable(response) else response
        return httpx.Response(404, text="not found", headers={"content-type": "text/plain"})


def js(data: object, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=data)


def html(body: str) -> httpx.Response:
    return httpx.Response(200, text=body, headers={"content-type": "text/html; charset=utf-8"})


def build(sessions: sessionmaker[Session], handler: Handler | None = None) -> DiscoveryService:
    services(sessions)  # syncs the source registry
    return DiscoveryService(
        sessions,
        all_adapters(),
        fake_fetcher_factory(handler or Router({})),
        user_agent="JobRadar-test",
        preferences=PreferenceService(sessions),
    )


def signal(
    sessions: sessionmaker[Session],
    name: str,
    *,
    apply: str | None = None,
    ats: tuple[str, str] | None = None,
    domain: str | None = None,
    source: str = "himalayas",
) -> None:
    with transaction(sessions) as s:
        s.add(
            DiscoverySignal(
                signal_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                source_key=source,
                company_name_raw=name,
                apply_url=apply,
                detected_ats=ats[0] if ats else None,
                detected_board_token=ats[1] if ats else None,
                company_domain=domain,
                job_title="Senior Java Engineer",
                locations=[],
            )
        )


def company(sessions: sessionmaker[Session], name: str) -> Company:
    with sessions() as s:
        row = s.scalar(select(Company).where(Company.name == name))
        assert row is not None, name
        return row


def no_net(**kw: object) -> dict[str, object]:
    return {"websites": False, "wikidata": False, **kw}


# ------------------------------------------------------------------ harvest and identity


def test_harvest_resolves_signals_and_is_idempotent(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    signal(
        sessions,
        "Acme Inc.",
        apply="https://boards.greenhouse.io/acme/jobs/1",
        ats=("greenhouse", "acme"),
    )
    signal(sessions, "ACME", apply="https://careers.acme.com/jobs/2")  # same name key
    signal(
        sessions,
        "Workday Co",
        apply="https://wdco.wd5.myworkdayjobs.com/x",
        ats=("workday", "wdco"),
    )
    signal(sessions, "   ", apply="https://x.com")  # no usable name
    run = d.run(ACTOR, **no_net(max_probes=0))
    harvest = dict((s[0], s[2]) for s in run.stages)["harvest"]
    assert harvest["signals"] == 4 and harvest["skipped_invalid"] == 1
    acme = company(sessions, "Acme Inc.")
    assert acme.status == "discovered_low"  # never approved, never suggested without roles
    with sessions() as s:
        board = s.scalar(select(CompanyBoard).where(CompanyBoard.board_token == "acme"))
        assert board is not None and board.verification_status == "unverified"
        assert board.detected_via == "apply_url"
        dom = s.get(CompanyDomain, "acme.com")
        assert dom is not None and dom.company_id == acme.id and dom.confidence == "low"
        wd = s.scalar(select(CompanyBoard).where(CompanyBoard.ats == "workday"))
        assert wd is not None and wd.verification_status == "unsupported"
        assert company(sessions, "Workday Co").ats_status == "detected_unsupported"
        companies_before = s.scalar(select(func.count()).select_from(Company))
    again = d.run(ACTOR, **no_net(max_probes=0))
    assert dict((s[0], s[2]) for s in again.stages)["harvest"].get("signals", 0) == 0
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(Company)) == companies_before


def test_conflicts_become_merge_candidates_never_merges(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    signal(sessions, "Globex", apply="https://jobs.lever.co/globex/1", ats=("lever", "globex"))
    signal(
        sessions,
        "Globex Corporation Holdings",
        apply="https://jobs.lever.co/globex/2",
        ats=("lever", "globex"),
    )  # same board, different name → review
    signal(sessions, "Initech", apply="https://careers.initech.io/1")
    signal(sessions, "Initech Software", apply="https://careers.initech.io/2")  # same domain
    signal(sessions, "Umbrella", apply="https://jobs.hostedats.example/u/1")
    signal(sessions, "Wayne Enterprises", apply="https://jobs.hostedats.example/w/1")  # unrelated
    d.run(ACTOR, **no_net(max_probes=0))
    with sessions() as s:
        pairs = s.scalars(select(CompanyMergeCandidate)).all()
        names = {
            frozenset(
                s.scalars(
                    select(Company.name).where(Company.id.in_([p.company_a, p.company_b]))
                ).all()
            ): p.signals
            for p in pairs
        }
    assert frozenset({"Globex", "Globex Corporation Holdings"}) in names
    assert frozenset({"Initech", "Initech Software"}) in names
    assert frozenset({"Umbrella", "Wayne Enterprises"}) not in names  # shared host, not identity
    assert len(pairs) == 2
    with sessions() as s:  # nothing merged automatically
        assert (
            s.scalar(
                select(func.count())
                .select_from(Company)
                .where(Company.name.in_(["Globex", "Globex Corporation Holdings"]))
            )
            == 2
        )


def test_blocked_company_gets_no_new_boards(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    signal(
        sessions,
        "CLOUDSUFI",
        apply="https://boards.greenhouse.io/cloudsufi/jobs/1",
        ats=("greenhouse", "cloudsufi"),
    )
    d.run(ACTOR, **no_net(max_probes=0))
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(CompanyBoard)) == 0
    assert company(sessions, "CLOUDSUFI").status == "blocked"


# ------------------------------------------------------------------ probe, score, suggest


def _seed_board(sessions: sessionmaker[Session], name: str, token: str) -> None:
    signal(
        sessions,
        name,
        apply=f"https://boards.greenhouse.io/{token}/jobs/1",
        ats=("greenhouse", token),
    )


def test_probe_scores_and_suggests_but_never_approves(sessions: sessionmaker[Session]) -> None:
    router = Router(
        {
            "boards-api.greenhouse.io/v1/boards/strongco": js(STRONG),
            "boards-api.greenhouse.io/v1/boards/emptyco": js({"jobs": []}),
        }
    )
    d = build(sessions, router)
    PreferenceService(sessions).import_yaml(ACTOR, SKILLS)
    _seed_board(sessions, "StrongCo", "strongco")
    _seed_board(sessions, "EmptyCo", "emptyco")
    run = d.run(ACTOR, **no_net())
    assert run.status == "succeeded"
    probe = dict((s[0], s[2]) for s in run.stages)["probe"]
    assert probe["verified"] == 2 and probe["roles_seen"] == 4
    strong = company(sessions, "StrongCo")
    assert strong.status == "suggested"
    assert strong.ats_status == "detected_supported_verified"
    assert strong.india_evidence == "india_confirmed"
    assert (strong.active_vacancies, strong.matching_vacancies) == (4, 3)
    assert strong.relevance is not None and float(strong.relevance) >= 60
    empty = company(sessions, "EmptyCo")
    assert empty.status == "discovered_low"  # no matching roles: never in the queue
    with sessions() as s:
        snap = s.scalar(select(CompanySnapshot).where(CompanySnapshot.company_id == strong.id))
        assert snap is not None and (snap.total_open, snap.matching, snap.india_matching) == (
            4,
            3,
            3,
        )
        decision = s.scalar(select(CompanyDecision).where(CompanyDecision.company_id == strong.id))
        assert decision is not None and decision.actor_kind == "system"
        assert decision.to_status == "suggested" and decision.reason == "relevance"
        statuses = set(s.scalars(select(Company.status)))
    assert not statuses & {"approved", "priority", "watch"}
    queue = d.list_companies("suggested")
    assert [c.name for c in queue] == ["StrongCo"]
    detail = d.show(queue[0].id)
    assert {p["name"] for p in detail.score_parts} >= {"tech_stack", "india", "credibility"}
    assert detail.trend is None  # one snapshot is not a trend
    assert any(f.field == "india_evidence" and f.quote for f in detail.facts)


@pytest.mark.parametrize(("status", "board_state"), [(503, "unverified"), (404, "failed")])
def test_probe_failures_are_recorded_not_treated_as_empty(
    sessions: sessionmaker[Session], status: int, board_state: str
) -> None:
    d = build(sessions, Router({"boards-api.greenhouse.io": js({}, status)}))
    _seed_board(sessions, "FlakyCo", "flakyco")
    run = d.run(ACTOR, **no_net())
    assert run.status == "succeeded"  # a failed probe is data, not a crashed run
    flaky = company(sessions, "FlakyCo")
    assert flaky.ats_status == "probe_failed" or board_state == "unverified"
    with sessions() as s:
        board = s.scalar(select(CompanyBoard).where(CompanyBoard.board_token == "flakyco"))
        assert board is not None and board.verification_status == board_state
        assert board.last_probe_http == status and board.last_error
        assert s.scalar(select(func.count()).select_from(CompanySnapshot)) == 0


def test_probe_budget_and_recheck_window(sessions: sessionmaker[Session]) -> None:
    router = Router({"boards-api.greenhouse.io": js(STRONG)})
    d = build(sessions, router)
    for i in range(3):
        _seed_board(sessions, f"Co{i}", f"co{i}")
    d.run(ACTOR, **no_net(max_probes=2))
    assert sum("boards-api" in c for c in router.calls) == 2
    router.calls.clear()
    d.run(ACTOR, **no_net(max_probes=10))
    # Only the board not checked yet is due; the others wait for their weekly re-check.
    assert sum("boards-api" in c for c in router.calls) == 1


def test_dormant_after_three_empty_checks(sessions: sessionmaker[Session]) -> None:
    d = build(sessions, Router({"boards-api.greenhouse.io": js({"jobs": []})}))
    _seed_board(sessions, "QuietCo", "quietco")
    for _ in range(3):
        d.run(ACTOR, **no_net())
        with transaction(sessions) as s:
            s.execute(update(Company).values(next_check_at=None))
    assert company(sessions, "QuietCo").status == "dormant"


# ------------------------------------------------------------------ website and Wikidata

HOME = """<html><head><title>Hooli | Search and cloud</title>
<meta name="description" content="Hooli builds B2B SaaS for search.">
<script type="application/ld+json">{"@type":"Organization","name":"Hooli",
"address":{"addressCountry":"India"}}</script></head>
<body><a href="/careers">Careers</a></body></html>"""
CAREERS = """<html><body><h1>Jobs</h1>
<script src="https://boards.greenhouse.io/embed/job_board/js?for=hooli"></script></body></html>"""


def test_website_verification_with_robots(sessions: sessionmaker[Session]) -> None:
    router = Router(
        {
            "hooli.com/robots.txt": httpx.Response(
                200,
                text="User-agent: *\nDisallow: /admin\n",
                headers={"content-type": "text/plain"},
            ),
            "hooli.com/careers": html(CAREERS),
            "hooli.com/": html(HOME),
            "private-co.io/robots.txt": httpx.Response(
                200, text="User-agent: *\nDisallow: /\n", headers={"content-type": "text/plain"}
            ),
        }
    )
    d = build(sessions, router)
    signal(sessions, "Hooli", apply="https://hooli.com/jobs/1")
    signal(sessions, "Private Co", apply="https://private-co.io/jobs/1")
    run = d.run(ACTOR, wikidata=False, max_probes=0)
    website = dict((s[0], s[2]) for s in run.stages)["website"]
    assert website["website_verified"] == 1 and website["robots_disallowed"] == 1
    assert "private-co.io/" not in router.calls  # never fetched against robots.txt
    hooli = company(sessions, "Hooli")
    assert hooli.website_verified == "medium" and hooli.domain == "hooli.com"
    assert hooli.company_type == "saas" and hooli.hq_country == "India"
    with sessions() as s:
        board = s.scalar(select(CompanyBoard).where(CompanyBoard.board_token == "hooli"))
        assert board is not None and board.detected_via == "careers_page"
        fields = set(s.scalars(select(CompanyFact.field).where(CompanyFact.company_id == hooli.id)))
        assert {"website", "careers_url", "type", "hq"} <= fields
        domain = s.get(CompanyDomain, "hooli.com")
        assert domain is not None and domain.role == "primary" and domain.verified_at


def wikidata_router(website: str, *, search_status: int = 200) -> Router:
    def api(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        if params.get("action") == "wbsearchentities":
            return js({"search": [{"id": "Q42"}]}, search_status)
        if params.get("props") == "labels":
            return js(
                {
                    "entities": {
                        "Q668": {"id": "Q668", "labels": {"en": {"value": "India"}}},
                        "Q11661": {
                            "id": "Q11661",
                            "labels": {"en": {"value": "financial technology"}},
                        },
                    }
                }
            )
        return js(
            {
                "entities": {
                    "Q42": {
                        "id": "Q42",
                        "labels": {"en": {"value": "Paytrail"}},
                        "claims": {
                            "P856": [{"mainsnak": {"datavalue": {"value": website}}}],
                            "P17": [{"mainsnak": {"datavalue": {"value": {"id": "Q668"}}}}],
                            "P452": [{"mainsnak": {"datavalue": {"value": {"id": "Q11661"}}}}],
                        },
                    }
                }
            }
        )

    return Router({"www.wikidata.org/w/api.php": api})


def test_wikidata_accepts_only_a_matching_website(sessions: sessionmaker[Session]) -> None:
    d = build(sessions, wikidata_router("https://www.paytrail.in/"))
    signal(sessions, "Paytrail", apply="https://careers.paytrail.in/1")
    d.run(ACTOR, websites=False, max_probes=0)
    pay = company(sessions, "Paytrail")
    assert pay.wikidata_qid == "Q42" and pay.hq_country == "India"
    assert pay.industry == "financial technology" and pay.company_type == "fintech"
    assert pay.website_verified == "medium"

    d2 = build(sessions, wikidata_router("https://someone-else.com/"))
    signal(sessions, "Paytrailer", apply="https://careers.paytrailer.io/1")
    d2.run(ACTOR, websites=False, max_probes=0)
    assert company(sessions, "Paytrailer").wikidata_qid is None  # name alone is not enough


def test_wikidata_rate_limit_stops_the_stage(sessions: sessionmaker[Session]) -> None:
    router = wikidata_router("https://x.com", search_status=429)
    d = build(sessions, router)
    signal(sessions, "Alpha", apply="https://alpha.io/1")
    signal(sessions, "Beta", apply="https://beta.io/1")
    run = d.run(ACTOR, websites=False, max_probes=0)
    stage = dict((s[0], s[2]) for s in run.stages)["wikidata"]
    assert stage["rate_limited"] == 1
    searches = [c for c in router.calls if "wikidata" in c]
    assert len(searches) <= 3  # stopped after the 429 (with one retry), Beta never asked
    assert company(sessions, "Beta").wikidata_checked_at is None  # will be tried next run


def test_failed_stage_is_recorded_and_scoring_still_runs(
    sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    d = build(sessions)
    signal(sessions, "Zeta", apply="https://zeta.io/1")

    def boom(_state: object) -> dict[str, object]:
        raise RuntimeError("wikidata exploded postgresql://user:secret@host/db")

    monkeypatch.setattr(d, "_wikidata", boom)
    run = d.run(ACTOR, websites=False, max_probes=0)
    stages = {s[0]: (s[1], s[3]) for s in run.stages}
    assert run.status == "partial" and stages["wikidata"][0] == "failed"
    assert "secret" not in (stages["wikidata"][1] or "")
    assert stages["score"][0] == "succeeded"


def test_only_one_discovery_run_at_a_time(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    with transaction(sessions) as s:
        s.add(Run(kind="company_discovery", trigger="cli", actor_kind="cli", status="running"))
    with pytest.raises(RunAlreadyActiveError):
        d.run(ACTOR, **no_net())


# ------------------------------------------------------------------ owner decisions


def _suggested(sessions: sessionmaker[Session]) -> tuple[DiscoveryService, Company]:
    d = build(sessions, Router({"boards-api.greenhouse.io/v1/boards/strongco": js(STRONG)}))
    PreferenceService(sessions).import_yaml(ACTOR, SKILLS)
    _seed_board(sessions, "StrongCo", "strongco")
    d.run(ACTOR, **no_net())
    return d, company(sessions, "StrongCo")


def test_owner_approval_feeds_job_runs(sessions: sessionmaker[Session]) -> None:
    d, strong = _suggested(sessions)
    with pytest.raises(ValidationFailedError, match="only the owner"):
        d.decide(SYSTEM, str(strong.id), "approved")
    result = d.decide(ACTOR, str(strong.id), "priority", idempotency_key="tg:42")
    assert result.applied and result.company.status == "priority"
    again = d.decide(ACTOR, str(strong.id), "priority", idempotency_key="tg:42")
    assert not again.applied
    _src, _cat, runs, _probe = services(sessions)
    with sessions() as s:
        boards = runs._verified_boards(s)
    assert [b.company_name for b in boards["greenhouse"]] == ["StrongCo"]
    # Approved companies are left alone by later discovery runs.
    with transaction(sessions) as s:
        s.execute(update(Company).values(next_check_at=None))
    d.run(ACTOR, **no_net())
    assert company(sessions, "StrongCo").status == "priority"


def test_reject_needs_reason_and_is_suppressed(sessions: sessionmaker[Session]) -> None:
    d, strong = _suggested(sessions)
    with pytest.raises(ValidationFailedError, match="reason"):
        d.decide(ACTOR, str(strong.id), "rejected")
    with pytest.raises(ValidationFailedError, match="status must be"):
        d.decide(ACTOR, str(strong.id), "suggested")
    with pytest.raises(NotFoundError):
        d.decide(ACTOR, str(uuid.uuid4()), "approved")
    with pytest.raises(ValidationFailedError, match="invalid id"):
        d.decide(ACTOR, "'; DROP TABLE company; --", "approved")
    d.decide(ACTOR, str(strong.id), "rejected", reason="services")
    with transaction(sessions) as s:
        s.execute(update(Company).values(next_check_at=None))
    d.run(ACTOR, **no_net())
    assert company(sessions, "StrongCo").status == "rejected"  # inside the 180-day window
    with transaction(sessions) as s:
        s.execute(
            update(Company).values(
                next_check_at=None, decided_at=datetime.now(UTC) - timedelta(days=200)
            )
        )
    d.run(ACTOR, **no_net())
    # Window over, but relevance did not rise by 20 points: still not re-proposed.
    assert company(sessions, "StrongCo").status == "rejected"


def test_block_offers_subsidiaries(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    signal(sessions, "ParentCo", apply="https://parentco.com/1")
    signal(sessions, "ChildCo", apply="https://childco.com/1")
    d.run(ACTOR, **no_net(max_probes=0))
    parent, child = company(sessions, "ParentCo"), company(sessions, "ChildCo")
    with transaction(sessions) as s:
        s.execute(update(Company).where(Company.id == child.id).values(parent_company_id=parent.id))
    result = d.decide(ACTOR, str(parent.id), "blocked")
    assert result.subsidiaries == [(str(child.id), "ChildCo")]
    assert company(sessions, "ChildCo").status == "discovered_low"  # offered, not done


# ------------------------------------------------------------------ merges and seeds


def test_merge_moves_everything_and_routes_future_jobs(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    signal(sessions, "Globex", apply="https://jobs.lever.co/globex/1", ats=("lever", "globex"))
    signal(sessions, "Globex Intl", apply="https://jobs.lever.co/globex/2", ats=("lever", "globex"))
    d.run(ACTOR, **no_net(max_probes=0))
    (candidate,) = d.merge_candidates()
    globex, intl = company(sessions, "Globex"), company(sessions, "Globex Intl")
    with transaction(sessions) as s:
        s.add(
            Job(
                company_id=intl.id,
                title="Engineer",
                normalized_title="engineer",
                canonical_url="https://x/1",
                canonical_url_hash="h" * 64,
                description_sha256="d" * 64,
                sources=["himalayas"],
            )
        )
    with pytest.raises(ValidationFailedError, match="only the owner"):
        d.resolve_merge(SYSTEM, candidate.id, "merge")
    d.resolve_merge(ACTOR, candidate.id, "merge", keep=str(globex.id))
    with sessions() as s:
        assert s.get(Company, intl.id) is None
        assert s.scalar(select(Job.company_id)) == globex.id
        assert s.get(CompanyAlias, "globex intl") is not None
        assert (
            s.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.action == "company.merged")
            )
            == 1
        )
    with transaction(sessions) as s:  # the next job run finds the survivor by alias
        assert company_for(s, "Globex Intl", "himalayas").id == globex.id
    assert d.merge_candidates() == []


def test_keep_separate(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    signal(sessions, "Nova", apply="https://jobs.lever.co/nova/1", ats=("lever", "nova"))
    signal(sessions, "Nova Health", apply="https://jobs.lever.co/nova/2", ats=("lever", "nova"))
    d.run(ACTOR, **no_net(max_probes=0))
    (candidate,) = d.merge_candidates()
    view = d.resolve_merge(ACTOR, candidate.id, "keep_separate")
    assert view.status == "kept_separate"
    with pytest.raises(ValidationFailedError, match="already"):
        d.resolve_merge(ACTOR, candidate.id, "merge")
    assert d.merge_candidates() == []


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("https://www.linkedin.com/company/acme", "does not allow automated access"),
        ("http://127.0.0.1/careers", "not allowed|neither"),
        ("file:///etc/passwd", "not allowed"),
        ("https://bit.ly/x", "neither a known ATS board nor a company website"),
    ],
)
def test_seed_refusals(sessions: sessionmaker[Session], url: str, message: str) -> None:
    with pytest.raises(ValidationFailedError, match=message):
        build(sessions).add_seed(ACTOR, url)


def test_seeds_and_csv_import(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    item = d.add_seed(ACTOR, "https://jobs.ashbyhq.com/acmeai")
    assert item.name == "Acmeai" and item.status == "discovered_low"
    with sessions() as s:
        assert (
            s.scalar(select(CompanyBoard.ats).where(CompanyBoard.board_token == "acmeai"))
            == "ashby"
        )
    named = d.add_seed(ACTOR, "https://www.initrode.in/about", name="Initrode Pvt Ltd")
    assert named.domain == "initrode.in"
    counts = d.import_csv(
        ACTOR,
        "name,domain\nHooli,hooli.com\nBad,not a domain\n=cmd|' /C calc'!A0,evil-corp.com\n",
    )
    assert counts == {"added": 2, "invalid": 1}  # formula text is just a name, never executed
    with pytest.raises(ValidationFailedError, match="name"):
        d.import_csv(ACTOR, "company,site\nx,y\n")


def test_suggested_label_is_only_set_by_discovery(sessions: sessionmaker[Session]) -> None:
    """Job runs create companies as discovered_low; they appear in no review queue."""
    with transaction(sessions) as s:
        created = company_for(s, "Brand New Co", "remoteok")
        assert created.status == "discovered_low" and created.discovered_via == "remoteok"
    assert build(sessions).list_companies("suggested") == []
    assert json.dumps(build(sessions).counts_by_status())  # plain data for interfaces


def test_fuzzy_name_needs_corroboration(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    signal(sessions, "Acme Robotics", apply="https://careers.acmerobotics.com/1")
    signal(sessions, "Acme Robotics Group", apply="https://jobs.acmerobotics.io/1")  # same label
    signal(sessions, "Acme Robotics Holdings", apply="https://unrelated-host.net/1")  # no support
    run = d.run(ACTOR, **no_net(max_probes=0))
    assert dict((s[0], s[2]) for s in run.stages)["harvest"]["fuzzy_merge_candidates"] == 1
    (candidate,) = d.merge_candidates()
    assert {candidate.a[1], candidate.b[1]} == {"Acme Robotics", "Acme Robotics Group"}
    assert candidate.signals["same_domain_label"] == "acmerobotics"


# ------------------------------------------------------------------ board lookup


def _lookup_counts(run: object) -> dict[str, object]:
    return dict((s[0], s[2]) for s in run.stages)["lookup"]  # type: ignore[attr-defined]


def test_lookup_finds_board_by_name_and_verifies_it_by_title(
    sessions: sessionmaker[Session],
) -> None:
    router = Router({"boards-api.greenhouse.io/v1/boards/grafanalabs": js(STRONG)})
    d = build(sessions, router)
    PreferenceService(sessions).import_yaml(ACTOR, SKILLS)
    signal(sessions, "Grafana Labs")  # a job-board signal: no ATS, no domain
    run = d.run(ACTOR, **no_net())
    assert run.status == "succeeded"
    lookup = _lookup_counts(run)
    assert lookup["found"] == 1 and lookup["found_greenhouse"] == 1
    grafana = company(sessions, "Grafana Labs")
    assert grafana.ats_status == "detected_supported_verified"
    assert grafana.matching_vacancies == 3 and grafana.status == "suggested"
    with sessions() as s:
        board = s.scalar(select(CompanyBoard).where(CompanyBoard.company_id == grafana.id))
        assert board is not None and board.board_token == "grafanalabs"
        assert board.verification_status == "verified" and board.detected_via == "name_guess"
        snap = s.scalar(select(CompanySnapshot).where(CompanySnapshot.company_id == grafana.id))
        assert snap is not None and snap.source == "ats_lookup"
        fact = s.scalar(
            select(CompanyFact).where(
                CompanyFact.company_id == grafana.id, CompanyFact.field == "board_lookup"
            )
        )
        assert fact is not None and fact.value["found"] == "greenhouse:grafanalabs"
        assert fact.quote == "title match: Senior Java Engineer"
    # The board was fetched once; the probe stage does not fetch it again in the same run.
    assert sum(c.startswith("boards-api.greenhouse.io") for c in router.calls) == 1


def test_lookup_rejects_a_board_without_a_matching_title(sessions: sessionmaker[Session]) -> None:
    other = gh_board(("Pastry Chef", "Paris, France"))
    router = Router({"boards-api.greenhouse.io/v1/boards/acme": js(other)})
    d = build(sessions, router)
    signal(sessions, "Acme")
    run = d.run(ACTOR, **no_net())
    assert _lookup_counts(run)["rejected_no_title_match"] == 1
    acme = company(sessions, "Acme")
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(CompanyBoard)) == 0
        fact = s.scalar(select(CompanyFact).where(CompanyFact.field == "board_lookup"))
        assert fact is not None and fact.company_id == acme.id and fact.value["found"] is None
        assert "greenhouse:acme" in fact.value["tried"] and "lever:acme" in fact.value["tried"]


def test_lookup_is_not_retried_within_the_window(sessions: sessionmaker[Session]) -> None:
    router = Router({})
    d = build(sessions, router)
    signal(sessions, "Nowhere Corp")
    first = d.run(ACTOR, **no_net())
    assert _lookup_counts(first)["not_found"] == 1
    assert len(router.calls) == 3  # "Corp" is a legal suffix: one token, three ATSs
    router.calls.clear()
    second = d.run(ACTOR, **no_net())
    assert _lookup_counts(second).get("companies", 0) == 0 and not router.calls


def test_lookup_board_owned_by_another_company_is_a_merge_candidate(
    sessions: sessionmaker[Session],
) -> None:
    router = Router({"boards-api.greenhouse.io/v1/boards/globex": js(STRONG)})
    d = build(sessions, router)
    _seed_board(sessions, "Globex Holdings", "globex")
    signal(sessions, "Globex")
    run = d.run(ACTOR, **no_net())
    assert _lookup_counts(run)["merge_candidates"] == 1
    globex = company(sessions, "Globex")
    with sessions() as s:
        assert s.scalar(select(CompanyBoard).where(CompanyBoard.company_id == globex.id)) is None
        assert s.scalar(select(func.count()).select_from(CompanyMergeCandidate)) == 1


def test_lookup_can_be_switched_off(sessions: sessionmaker[Session]) -> None:
    router = Router({"boards-api.greenhouse.io": js(STRONG)})
    d = build(sessions, router)
    signal(sessions, "Grafana Labs")
    run = d.run(ACTOR, **no_net(board_lookup=False))
    assert dict((s[0], s[1]) for s in run.stages)["lookup"] == "skipped"
    PreferenceService(sessions).import_yaml(ACTOR, "discovery:\n  max_board_lookups_per_run: 0\n")
    run = d.run(ACTOR, **no_net())
    assert _lookup_counts(run)["reason"] == "lookup budget is 0"
    assert not router.calls


def test_long_stages_keep_the_heartbeat_fresh(sessions: sessionmaker[Session]) -> None:
    d = build(sessions)
    rid = uuid.uuid4()
    old = datetime.now(UTC) - timedelta(hours=2)
    with transaction(sessions) as s:
        s.add(Run(id=rid, kind="company_discovery", trigger="schedule", actor_kind="cli",
                  params={}, status="running", started_at=old, heartbeat_at=old))  # fmt: skip
    d._live_run, d._last_beat = rid, float("-inf")
    d._beat()
    with sessions() as s:
        beat = s.get(Run, rid).heartbeat_at  # type: ignore[union-attr]
        assert beat is not None and beat > old + timedelta(hours=1)
    with transaction(sessions) as s:
        s.execute(update(Run).where(Run.id == rid).values(heartbeat_at=old))
    d._beat()  # within a minute of the last beat: no write
    with sessions() as s:
        assert s.get(Run, rid).heartbeat_at == old  # type: ignore[union-attr]
    d._live_run = None
