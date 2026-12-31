"""Company discovery workflow (COMPANY_DISCOVERY.md, Phase 2B).

A discovery run is separate from job runs: its own run row (``kind='company_discovery'``),
stages, budgets and failures. Stages:

1. ``harvest``  – resolve new hiring signals to companies (board → domain → name/alias);
   conflicting evidence becomes a merge candidate for the owner, never an automatic merge.
2. ``probe``    – official ATS endpoints for discovered companies: open-role snapshots and
   board verification (counts only; jobs are ingested only after approval).
3. ``website``  – homepage and one careers page (robots.txt respected, SafeFetcher only):
   official-site verification, careers link, ATS embeds, category keywords.
4. ``wikidata`` – CC0 facts, accepted only when the entity's website matches a domain
   already known for the company.
5. ``score``    – India evidence ladder, Company Relevance with coverage, snapshots, and
   moves between ``discovered_low``, ``suggested`` and ``dormant``.

Nothing here approves a company. Owner decisions go through :meth:`decide`.
Every failure is recorded on its stage and never turns into "no jobs" or "closed".
"""

from __future__ import annotations

import asyncio
import csv
import io
import time
import uuid
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from rapidfuzz import fuzz, process
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit, refs
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.company_registry import (
    OWNER_ACTORS,
    company_for,
    now,
    record_status,
)
from jobradar.application.dto import BoardView
from jobradar.application.errors import (
    NotFoundError,
    RunAlreadyActiveError,
    ValidationFailedError,
)
from jobradar.application.preferences import PreferenceService
from jobradar.domain.companies import (
    RELEVANCE_VERSION,
    Credibility,
    IndiaLevel,
    PageFacts,
    RoleObs,
    board_token_guesses,
    classify,
    company_domain_from,
    hiring_trend,
    india_ladder,
    inspect_page,
    name_key,
    registrable_domain,
    relevance,
    snapshot_counts,
    website_matches_company,
)
from jobradar.domain.eligibility import (
    Evidence,
    IndiaEligibility,
    JobFacts,
    india_eligibility,
)
from jobradar.domain.intake import restricted_domain
from jobradar.domain.jobs import NormalizedJob
from jobradar.domain.preferences import Preferences
from jobradar.domain.scoring import TECH_TERMS, normalize_pay
from jobradar.domain.text import fold, normalize_company_name, normalize_title
from jobradar.domain.urls import detect_ats
from jobradar.infrastructure.db.models import (
    Company,
    CompanyAlias,
    CompanyBoard,
    CompanyDecision,
    CompanyDomain,
    CompanyFact,
    CompanyMergeCandidate,
    CompanyScore,
    CompanySnapshot,
    DiscoverySignal,
    Job,
    Run,
    RunStage,
)
from jobradar.infrastructure.db.scope import scoped_user_id
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.enrich.robots import RobotsCache
from jobradar.infrastructure.enrich.wikidata import WikidataClient, WikidataEntity
from jobradar.infrastructure.net.safe_fetch import (
    BlockedURLError,
    FetchError,
    HTTPStatusError,
    SafeFetcher,
    validate_url,
)
from jobradar.infrastructure.sources.base import BoardRef, SourceAdapter
from jobradar.observability.logging import redact

STAGES = ("harvest", "lookup", "probe", "website", "wikidata", "score", "complete")
PROBE_ATS = ("greenhouse", "ashby", "lever", "workable")
LOOKUP_ATS = ("greenhouse", "ashby", "lever")
MAX_BULK = 200
HEARTBEAT_EVERY_S = 60
PROBED_STATUSES = ("suggested", "discovered_low", "watch", "dormant")
SCORED_STATUSES = (
    "suggested",
    "discovered_low",
    "watch",
    "dormant",
    "approved",
    "priority",
    "rejected",
)
REJECT_REASONS = ("not_relevant", "no_india", "services", "other")
FUZZY_THRESHOLD = 92
ROLE_FACT_LIMIT = 300
OPEN_JOB_DAYS = 30
RECHECK_DAYS = {
    "suggested": 7,
    "discovered_low": 7,
    "watch": 7,
    "dormant": 30,
    "approved": 30,
    "priority": 30,
    "rejected": 30,
}
_WIKIDATA_CATEGORIES = (
    ("staffing_agency", ("employment agency", "staffing", "recruitment")),
    ("it_services_outsourcing", ("information technology consulting", "outsourcing", "it service")),
    ("consulting", ("consulting", "management consulting")),
    ("banking_financial_services", ("bank", "financial services", "insurance")),
    ("fintech", ("financial technology", "fintech", "payment")),
    ("saas", ("software as a service", "cloud computing")),
    ("enterprise_software", ("enterprise software",)),
    ("product", ("software industry", "software", "internet", "technology company")),
)

FetcherFactory = Callable[[], SafeFetcher]


# ------------------------------------------------------------------ views


@dataclass(frozen=True, slots=True)
class DiscoveryRunView:
    id: str
    status: str
    started_at: datetime | None
    finished_at: datetime | None
    stages: list[tuple[str, str, dict[str, Any], str | None]]
    totals: dict[str, Any]


@dataclass(frozen=True, slots=True)
class CompanyListItem:
    id: str
    name: str
    status: str
    domain: str | None
    website_verified: str | None
    company_type: str | None
    is_staffing: bool
    ats_status: str
    active_vacancies: int | None
    matching_vacancies: int | None
    india_evidence: str
    relevance: float | None
    coverage: float | None
    confidence: str | None
    discovered_via: str | None
    first_discovered_at: datetime | None
    highlighted: bool
    tier: int | None = None
    tier_evidence: dict[str, Any] = field(default_factory=dict)
    registry_qid: str | None = None


@dataclass(frozen=True, slots=True)
class FactView:
    field: str
    value: dict[str, Any]
    source_key: str
    source_url: str | None
    quote: str | None
    confidence: str
    observed_at: datetime
    last_verified_at: datetime | None


@dataclass(frozen=True, slots=True)
class CompanyDetail:
    company: CompanyListItem
    hq_country: str | None
    wikidata_qid: str | None
    domains: list[tuple[str, str, str, datetime | None]]
    aliases: list[str]
    boards: list[BoardView]
    facts: list[FactView]
    snapshots: list[tuple[datetime, int, int, int, int, int, int, str]]
    trend: dict[str, int] | None
    score_parts: list[dict[str, Any]]
    decisions: list[tuple[datetime, str, str, str, str | None]]
    merge_candidates: list[tuple[str, str, str, float, str]]
    parent: tuple[str, str] | None
    subsidiaries: list[tuple[str, str]]


@dataclass(frozen=True, slots=True)
class DecisionResult:
    company: CompanyListItem
    applied: bool
    subsidiaries: list[tuple[str, str]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class BulkItemResult:
    id: str
    ok: bool
    applied: bool = False
    name: str | None = None
    status: str | None = None
    error: str | None = None


@dataclass(frozen=True, slots=True)
class BulkDecisionResult:
    status: str
    results: list[BulkItemResult]
    applied: int
    unchanged: int
    failed: int


@dataclass(frozen=True, slots=True)
class CompanyPage:
    items: list[CompanyListItem]
    total: int
    offset: int
    limit: int


@dataclass(frozen=True, slots=True)
class MergeCandidateView:
    id: str
    a: tuple[str, str, str]
    b: tuple[str, str, str]
    similarity: float
    signals: dict[str, Any]
    status: str


@dataclass(slots=True)
class _RunState:
    run_id: uuid.UUID
    started: datetime
    prefs: Preferences
    prefs_revision: int
    touched: set[uuid.UUID] = field(default_factory=set)
    probed_roles: dict[uuid.UUID, list[RoleObs]] = field(default_factory=dict)


TRIGGER_FOR = {
    ActorKind.CLI: "cli",
    ActorKind.WEB: "manual_web",
    ActorKind.TELEGRAM: "manual_telegram",
    ActorKind.SCHEDULER: "schedule",
}

# ------------------------------------------------------------------ service


class DiscoveryService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        adapters: dict[str, SourceAdapter],
        fetcher_factory: FetcherFactory,
        *,
        user_agent: str,
        preferences: PreferenceService | None = None,
        recognize: Callable[[Actor], dict[str, int]] | None = None,
    ) -> None:
        self._sessions = sessions
        self._recognize = recognize
        self._live_run: uuid.UUID | None = None  # heartbeats while a stage works
        self._last_beat = 0.0
        self._adapters = adapters
        self._fetcher_factory = fetcher_factory
        self._user_agent = user_agent
        self._preferences = preferences or PreferenceService(sessions)

    # ---------------------------------------------------------------- run

    def run(
        self,
        actor: Actor,
        *,
        websites: bool | None = None,
        wikidata: bool | None = None,
        max_probes: int | None = None,
        board_lookup: bool = True,
        schedule_id: str | None = None,
    ) -> DiscoveryRunView:
        prefs_view = self._preferences.current()
        prefs = prefs_view.prefs
        settings = prefs.discovery
        params = {
            "websites": settings.websites if websites is None else websites,
            "wikidata": settings.wikidata if wikidata is None else wikidata,
            "max_probes": settings.max_probes_per_run if max_probes is None else max_probes,
            "board_lookup": board_lookup,
        }
        if not 0 <= int(params["max_probes"]) <= 2000:
            raise ValidationFailedError("max_probes must be between 0 and 2000")
        state = _RunState(uuid.uuid4(), now(), prefs, prefs_view.revision)
        try:
            with transaction(self._sessions) as session:
                session.add(
                    Run(
                        id=state.run_id,
                        kind="company_discovery",
                        trigger=TRIGGER_FOR.get(actor.kind, "schedule"),
                        schedule_id=_uuid(schedule_id) if schedule_id else None,
                        actor_kind=actor.kind.value,
                        params=params,
                        status="running",
                        started_at=state.started,
                        heartbeat_at=state.started,
                        created_at=state.started,
                    )
                )
                for seq, stage in enumerate(STAGES):
                    session.add(RunStage(run_id=state.run_id, stage=stage, seq=seq))
                session.flush()
                audit.record(
                    session, actor, "discovery.run_started", "run", str(state.run_id), **params
                )
        except IntegrityError as exc:
            if "ux_runs_active_per_schedule" in str(exc.orig):
                raise RunAlreadyActiveError("this schedule already has an active run") from exc
            raise RunAlreadyActiveError("a company discovery run is already active") from exc

        failed: list[str] = []
        plan: list[tuple[str, Callable[[], dict[str, Any]], bool]] = [
            ("harvest", lambda: self._harvest(state), True),
            ("lookup", lambda: self._lookup(state), bool(params["board_lookup"])),
            ("probe", lambda: self._probe(state, int(params["max_probes"])), True),
            ("website", lambda: self._websites(state), bool(params["websites"])),
            ("wikidata", lambda: self._wikidata(state), bool(params["wikidata"])),
            ("score", lambda: self._registry_then_score(actor, state), True),
        ]
        totals: dict[str, Any] = {}
        self._live_run, self._last_beat = state.run_id, time.monotonic()
        try:
            self._run_stages(state, plan, totals, failed)
        finally:
            self._live_run = None
        with transaction(self._sessions) as session:
            run = session.get(Run, state.run_id)
            if run is None:  # pragma: no cover - the row was created above
                raise NotFoundError("run not found")
            run.status = "partial" if failed else "succeeded"
            run.finished_at = now()
            run.totals = totals
            run.error_summary = ("failed stages: " + ", ".join(failed)) if failed else None
            session.execute(
                update(RunStage)
                .where(RunStage.run_id == state.run_id, RunStage.stage == "complete")
                .values(status="succeeded", started_at=now(), finished_at=now(), counts={})
            )
            audit.record(
                session,
                actor,
                "discovery.run_finished",
                "run",
                str(state.run_id),
                status=run.status,
            )
        return self.get_run(str(state.run_id))

    def _run_stages(
        self,
        state: _RunState,
        plan: list[tuple[str, Callable[[], dict[str, Any]], bool]],
        totals: dict[str, Any],
        failed: list[str],
    ) -> None:
        for stage, action, enabled in plan:
            if not enabled:
                self._stage(state.run_id, stage, "skipped", {"reason": "disabled in settings"})
                continue
            self._stage(state.run_id, stage, "running", {})
            try:
                counts = action()
            except Exception as exc:  # recorded on the stage; later stages still run
                failed.append(stage)
                self._stage(state.run_id, stage, "failed", {}, error=_safe_error(exc))
                continue
            totals[stage] = counts
            self._stage(state.run_id, stage, "succeeded", counts)

    def _beat(self) -> None:
        """Keep the run's heartbeat fresh during long stages (at most once a minute), so a
        run whose process died is told apart from one still working."""
        rid = self._live_run
        if rid is None or time.monotonic() - self._last_beat < HEARTBEAT_EVERY_S:
            return
        self._last_beat = time.monotonic()
        with transaction(self._sessions) as session:
            session.execute(update(Run).where(Run.id == rid).values(heartbeat_at=now()))

    def get_run(self, run_id: str) -> DiscoveryRunView:
        with self._sessions() as session:
            run = session.get(Run, _uuid(run_id))
            if run is None or run.kind != "company_discovery":
                raise NotFoundError("discovery run not found")
            stages = session.scalars(
                select(RunStage).where(RunStage.run_id == run.id).order_by(RunStage.seq)
            )
            return DiscoveryRunView(
                str(run.id),
                run.status,
                run.started_at,
                run.finished_at,
                [(s.stage, s.status, dict(s.counts or {}), s.error) for s in stages],
                dict(run.totals or {}),
            )

    def list_runs(self, limit: int = 10) -> list[DiscoveryRunView]:
        with self._sessions() as session:
            ids = session.scalars(
                select(Run.id)
                .where(Run.kind == "company_discovery")
                .order_by(Run.created_at.desc())
                .limit(max(1, min(limit, 100)))
            ).all()
        return [self.get_run(str(i)) for i in ids]

    def _stage(
        self,
        run_id: uuid.UUID,
        stage: str,
        status: str,
        counts: dict[str, Any],
        *,
        error: str | None = None,
    ) -> None:
        values: dict[str, Any] = {"status": status, "counts": counts, "error": error}
        if status == "running":
            values["started_at"] = now()
        else:
            values["finished_at"] = now()
        with transaction(self._sessions) as session:
            session.execute(
                update(RunStage)
                .where(RunStage.run_id == run_id, RunStage.stage == stage)
                .values(**values)
            )
            session.execute(update(Run).where(Run.id == run_id).values(heartbeat_at=now()))

    # ---------------------------------------------------------------- harvest

    def _harvest(self, state: _RunState) -> dict[str, Any]:
        counts: dict[str, int] = defaultdict(int)
        limit = state.prefs.discovery.max_signals_per_run
        created_ids: list[uuid.UUID] = []
        while counts["signals"] < limit:
            with transaction(self._sessions) as session:
                batch = session.scalars(
                    select(DiscoverySignal)
                    .where(DiscoverySignal.processed_at.is_(None))
                    .order_by(DiscoverySignal.observed_at)
                    .limit(min(500, limit - counts["signals"]))
                    .with_for_update(skip_locked=True)
                ).all()
                if not batch:
                    break
                for signal in batch:
                    outcome, company_id, created = self._resolve(session, signal, state)
                    signal.processed_at = now()
                    signal.outcome = outcome
                    signal.resolved_company_id = company_id
                    counts["signals"] += 1
                    counts[outcome] += 1
                    if created and company_id:
                        created_ids.append(company_id)
                    if company_id:
                        state.touched.add(company_id)
        with transaction(self._sessions) as session:
            counts["fuzzy_merge_candidates"] = self._fuzzy_candidates(session, created_ids)
        counts["companies_created"] = len(created_ids)
        return dict(counts)

    def _resolve(
        self, session: Session, signal: DiscoverySignal, state: _RunState
    ) -> tuple[str, uuid.UUID | None, bool]:
        name = " ".join((signal.company_name_raw or "").split())
        company: Company | None = None
        if signal.job_id:
            job = session.get(Job, signal.job_id)
            company = session.get(Company, job.company_id) if job else None
        created = False
        if company is None:
            if not normalize_company_name(name):
                return "skipped_invalid", None, False
            before = session.scalar(
                select(func.count())
                .select_from(Company)
                .where(Company.normalized_name == normalize_company_name(name))
            )
            company = company_for(session, name, signal.source_key)
            created = (
                not before
                and company.first_discovered_at is not None
                and (company.first_discovered_at >= state.started)
            )
        if company.first_discovered_at is None:
            company.first_discovered_at = company.created_at
        outcome = "matched_name"
        # 1. ATS board.
        if signal.detected_ats and signal.detected_board_token:
            board = session.scalar(
                select(CompanyBoard).where(
                    CompanyBoard.ats == signal.detected_ats,
                    CompanyBoard.board_token == signal.detected_board_token,
                )
            )
            if board is None:
                if company.status != "blocked":
                    fetchable = signal.detected_ats in PROBE_ATS
                    session.add(
                        CompanyBoard(
                            company_id=company.id,
                            ats=signal.detected_ats,
                            board_token=signal.detected_board_token,
                            verification_status="unverified" if fetchable else "unsupported",
                            detected_via="apply_url",
                        )
                    )
                    session.flush()
                    _refresh_ats_status(session, company)
                    outcome = "board_added"
            elif board.company_id != company.id:
                _merge_candidate(
                    session, company.id, board.company_id, 100.0, {"same_ats_board": True}
                )
                outcome = "merge_candidate"
            else:
                outcome = "matched_board"
        # 2. Domain.
        domain, origin = company_domain_from(
            signal.company_domain, signal.apply_url, signal.careers_url
        )
        if domain:
            owned = session.get(CompanyDomain, domain)
            if owned is None:
                session.add(
                    CompanyDomain(
                        domain=domain,
                        company_id=company.id,
                        role="careers" if origin == "careers_url" else "apply",
                        source=signal.source_key[:40],
                        confidence="medium" if origin == "source_field" else "low",
                    )
                )
                session.flush()
            elif owned.company_id != company.id:
                other = session.get(Company, owned.company_id)
                similar = (
                    other is not None
                    and fuzz.token_set_ratio(name_key(other.name), name_key(company.name)) >= 60
                )
                # An unrelated name on the same apply domain is usually a shared hosting
                # or ATS domain JobRadar does not know yet: not evidence of identity.
                if similar or owned.role == "primary":
                    _merge_candidate(
                        session, company.id, owned.company_id, 90.0, {"same_domain": domain}
                    )
                    outcome = "merge_candidate"
                elif outcome == "matched_name":
                    outcome = "shared_domain"
        return (
            ("created" if created and outcome == "matched_name" else outcome),
            company.id,
            created,
        )

    def _fuzzy_candidates(self, session: Session, created: Sequence[uuid.UUID]) -> int:
        if not created:
            return 0
        rows = session.execute(select(Company.id, Company.name, Company.hq_country)).all()
        keys = {r.id: name_key(r.name) for r in rows}
        hq = {r.id: r.hq_country for r in rows}
        boards: dict[uuid.UUID, set[tuple[str, str]]] = defaultdict(set)
        for b in session.execute(
            select(CompanyBoard.company_id, CompanyBoard.ats, CompanyBoard.board_token)
        ):
            boards[b.company_id].add((b.ats, b.board_token))
        domains: dict[uuid.UUID, set[str]] = defaultdict(set)
        for d in session.execute(select(CompanyDomain.company_id, CompanyDomain.domain)):
            domains[d.company_id].add(d.domain.split(".")[0])
        made = 0
        for cid in created:
            key = keys.get(cid)
            if not key or len(key) < 3:
                continue
            matches = process.extract(
                key,
                {k: v for k, v in keys.items() if k != cid},
                scorer=fuzz.token_set_ratio,
                score_cutoff=FUZZY_THRESHOLD,
                limit=5,
            )
            for _choice, score, other in matches:
                corroboration: dict[str, Any] = {}
                if domains[cid] & domains[other]:
                    corroboration["same_domain_label"] = sorted(domains[cid] & domains[other])[0]
                if hq[cid] and hq[cid] == hq[other]:
                    corroboration["same_hq_country"] = hq[cid]
                for ats, token in boards[cid]:
                    for ats2, token2 in boards[other]:
                        if ats == ats2 and fuzz.ratio(token, token2) >= 80:
                            corroboration["similar_ats_board"] = f"{ats}:{token}/{token2}"
                if corroboration:
                    corroboration["name_similarity"] = round(float(score), 1)
                    made += _merge_candidate(session, cid, other, float(score), corroboration)
        return made

    # ---------------------------------------------------------------- probe

    def _probe(self, state: _RunState, budget: int) -> dict[str, Any]:
        if budget <= 0:
            return {"boards": 0, "reason": "probe budget is 0"}
        with self._sessions() as session:
            rows = session.execute(
                select(CompanyBoard, Company.name)
                .join(Company, Company.id == CompanyBoard.company_id)
                .where(
                    Company.status.in_(PROBED_STATUSES),
                    CompanyBoard.ats.in_(PROBE_ATS),
                    CompanyBoard.verification_status != "unsupported",
                    # A board the lookup stage just fetched is not fetched twice.
                    or_(
                        CompanyBoard.last_probe_at.is_(None),
                        CompanyBoard.last_probe_at < state.started,
                    ),
                    or_(
                        CompanyBoard.last_probe_at.is_(None),
                        Company.next_check_at.is_(None),
                        Company.next_check_at <= state.started,
                    ),
                )
                .order_by(
                    CompanyBoard.last_probe_at.asc().nulls_first(),
                    Company.first_discovered_at.desc().nulls_last(),
                )
                .limit(budget)
            ).all()
            targets = [(b.id, b.company_id, b.ats, b.board_token, name) for b, name in rows]
        results = asyncio.run(self._probe_all(targets))
        counts: dict[str, int] = defaultdict(int)
        by_company: dict[uuid.UUID, list[RoleObs]] = defaultdict(list)
        with transaction(self._sessions) as session:
            for (board_id, company_id, ats, _token, _name), outcome in zip(
                targets, results, strict=True
            ):
                board = session.get(CompanyBoard, board_id)
                company = session.get(Company, company_id)
                if board is None or company is None:
                    continue
                board.last_probe_at = now()
                state.touched.add(company_id)
                if isinstance(outcome, list):
                    roles = [_role_from_job(j, state.prefs) for j in outcome]
                    board.verification_status = "verified"
                    board.verified_at = now()
                    board.last_job_count = len(outcome)
                    board.last_error = None
                    board.last_probe_http = 200
                    by_company[company_id].extend(roles)
                    counts["verified"] += 1
                    counts["roles_seen"] += len(roles)
                else:
                    status, message = outcome
                    board.last_probe_http = status
                    board.last_error = message[:500]
                    if status == 404:
                        board.verification_status = "failed"
                    counts["failed"] += 1
                    counts[f"error_{status or 'network'}"] += 1
                counts[f"ats_{ats}"] += 1
                _refresh_ats_status(session, company)
            for company_id, roles in by_company.items():
                state.probed_roles[company_id] = roles
                _store_roles(session, company_id, roles)
                counts_ = snapshot_counts(roles, state.prefs)
                session.execute(
                    pg_insert(CompanySnapshot)
                    .values(
                        company_id=company_id,
                        taken_at=state.started,
                        source="ats_probe",
                        run_id=state.run_id,
                        **_asdict(counts_),
                    )
                    .on_conflict_do_nothing()
                )
        counts["boards"] = len(targets)
        counts["companies"] = len(by_company)
        return dict(counts)

    async def _probe_all(
        self, targets: Sequence[tuple[uuid.UUID, uuid.UUID, str, str, str]]
    ) -> list[list[NormalizedJob] | tuple[int | None, str]]:
        async with self._fetcher_factory() as fetcher:
            by_ats: dict[str, list[int]] = defaultdict(list)
            for i, target in enumerate(targets):
                by_ats[target[2]].append(i)
            results: list[list[NormalizedJob] | tuple[int | None, str]] = [
                (None, "not probed")
            ] * len(targets)

            async def run_ats(indexes: list[int]) -> None:
                for i in indexes:
                    self._beat()
                    _bid, cid, ats, token, name = targets[i]
                    results[i] = await self._probe_board(
                        fetcher, ats, BoardRef(str(cid), name, token)
                    )

            await asyncio.gather(*(run_ats(ix) for ix in by_ats.values()))
            return results

    async def _probe_board(
        self, fetcher: SafeFetcher, ats: str, board: BoardRef
    ) -> list[NormalizedJob] | tuple[int | None, str]:
        adapter = self._adapters.get(ats)
        if adapter is None:
            return None, f"no adapter for {ats}"
        try:
            payloads = await adapter.fetch(fetcher, [board])
            jobs: list[NormalizedJob] = []
            for payload in payloads:
                jobs.extend(adapter.parse(payload).jobs)
        except HTTPStatusError as exc:
            return exc.status, f"HTTP {exc.status}"
        except FetchError as exc:
            return None, exc.kind
        except (ValueError, KeyError, TypeError) as exc:
            return None, f"parse error: {type(exc).__name__}"
        return jobs

    # ---------------------------------------------------------------- board lookup

    def _lookup(self, state: _RunState) -> dict[str, Any]:
        """Find the public ATS board of companies that came only through job boards.

        Job boards hide the employer's website, so these companies have no board, no
        domain and nothing to verify. The stage guesses board tokens from the name and
        accepts a board only when one of its open roles has exactly the title of a role
        already seen for that company. A name guess alone never attaches a board.
        """
        settings = state.prefs.discovery
        budget = settings.max_board_lookups_per_run
        if budget <= 0:
            return {"companies": 0, "reason": "lookup budget is 0"}
        retry_after = state.started - timedelta(days=settings.board_lookup_retry_days)
        with self._sessions() as session:
            has_board = select(CompanyBoard.id).where(CompanyBoard.company_id == Company.id)
            looked_up = select(CompanyFact.id).where(
                CompanyFact.company_id == Company.id,
                CompanyFact.field == "board_lookup",
                CompanyFact.superseded_at.is_(None),
                CompanyFact.observed_at >= retry_after,
            )
            rows = session.execute(
                select(Company.id, Company.name)
                .where(
                    Company.status.in_(PROBED_STATUSES),
                    ~has_board.exists(),
                    ~looked_up.exists(),
                )
                .order_by(
                    (Company.status == "suggested").desc(),
                    Company.relevance.desc().nulls_last(),
                    Company.first_discovered_at.desc().nulls_last(),
                )
                .limit(budget)
            ).all()
            targets: list[tuple[uuid.UUID, str, list[str], set[str]]] = []
            for row in rows:
                guesses = board_token_guesses(row.name)
                titles = _known_titles(session, row.id)
                targets.append((row.id, row.name, guesses, titles))
        results = asyncio.run(self._lookup_boards(targets)) if targets else []
        counts: dict[str, int] = defaultdict(int)
        with transaction(self._sessions) as session:
            for (company_id, _name, guesses, titles), (tried, hit) in zip(
                targets, results, strict=True
            ):
                company = session.get(Company, company_id)
                if company is None:
                    continue
                counts["companies"] += 1
                counts["requests"] += len(tried)
                found: str | None = None
                if not guesses or not titles:
                    counts["skipped_no_clue" if titles else "skipped_no_titles"] += 1
                elif hit is None:
                    counts["not_found"] += 1
                else:
                    ats, token, jobs, matched = hit
                    if not matched:
                        counts["rejected_no_title_match"] += 1
                    elif _add_board(session, company, ats, token, True, "name_guess") == 0:
                        counts["merge_candidates"] += 1  # the board belongs to another company
                    else:
                        board = session.scalar(
                            select(CompanyBoard).where(
                                CompanyBoard.ats == ats, CompanyBoard.board_token == token
                            )
                        )
                        if board is not None:
                            board.verification_status = "verified"
                            board.verified_at = now()
                            board.last_probe_at = now()
                            board.last_probe_http = 200
                            board.last_job_count = len(jobs)
                        roles = [_role_from_job(j, state.prefs) for j in jobs]
                        state.probed_roles[company_id] = roles
                        state.touched.add(company_id)
                        _store_roles(session, company_id, roles)
                        session.execute(
                            pg_insert(CompanySnapshot)
                            .values(
                                company_id=company_id,
                                taken_at=state.started,
                                source="ats_lookup",
                                run_id=state.run_id,
                                **_asdict(snapshot_counts(roles, state.prefs)),
                            )
                            .on_conflict_do_nothing()
                        )
                        _refresh_ats_status(session, company)
                        found = f"{ats}:{token}"
                        counts["found"] += 1
                        counts[f"found_{ats}"] += 1
                _fact(
                    session,
                    company_id,
                    "board_lookup",
                    {"tried": tried[:20], "found": found},
                    "board_lookup",
                    None,
                    f"title match: {hit[3]}" if hit and hit[3] and found else None,
                    "high" if found else "low",
                )
        return dict(counts)

    async def _lookup_boards(
        self, targets: Sequence[tuple[uuid.UUID, str, list[str], set[str]]]
    ) -> list[tuple[list[str], tuple[str, str, list[NormalizedJob], str | None] | None]]:
        async with self._fetcher_factory() as fetcher:

            async def one(
                company_id: uuid.UUID, name: str, guesses: list[str], titles: set[str]
            ) -> tuple[list[str], tuple[str, str, list[NormalizedJob], str | None] | None]:
                tried: list[str] = []
                fallback: tuple[str, str, list[NormalizedJob], str | None] | None = None
                if not titles:
                    return tried, None
                for token in guesses:
                    self._beat()
                    ref = BoardRef(str(company_id), name, token)
                    tried += [f"{ats}:{token}" for ats in LOOKUP_ATS]
                    outcomes = await asyncio.gather(
                        *(self._probe_board(fetcher, ats, ref) for ats in LOOKUP_ATS)
                    )
                    for ats, outcome in zip(LOOKUP_ATS, outcomes, strict=True):
                        if not isinstance(outcome, list) or not outcome:
                            continue
                        matched = next(
                            (j.title for j in outcome if normalize_title(j.title) in titles),
                            None,
                        )
                        if matched:
                            return tried, (ats, token, outcome, matched)
                        fallback = fallback or (ats, token, outcome, None)
                return tried, fallback

            results = []
            for target in targets:  # one company at a time keeps each ATS host polite
                results.append(await one(*target))
            return results

    # ---------------------------------------------------------------- website

    def _websites(self, state: _RunState) -> dict[str, Any]:
        budget = state.prefs.discovery.max_website_fetches_per_run
        if budget <= 0:
            return {"companies": 0, "reason": "website budget is 0"}
        stale = state.started - timedelta(days=30)
        with self._sessions() as session:
            rows = session.execute(
                select(Company.id, Company.name, Company.domain)
                .where(
                    Company.status.in_(SCORED_STATUSES),
                    Company.status != "rejected",
                    or_(Company.website_checked_at.is_(None), Company.website_checked_at < stale),
                )
                .order_by(
                    (Company.status == "suggested").desc(),
                    Company.relevance.desc().nulls_last(),
                    Company.first_discovered_at.desc().nulls_last(),
                )
                .limit(budget * 3)
            ).all()
            targets: list[tuple[uuid.UUID, str, str]] = []
            for row in rows:
                domain = row.domain or _best_domain(session, row.id)
                if domain:
                    targets.append((row.id, row.name, domain))
                if len(targets) >= budget:
                    break
        results = asyncio.run(self._inspect_sites(targets))
        counts: dict[str, int] = defaultdict(int)
        with transaction(self._sessions) as session:
            for (company_id, name, domain), result in zip(targets, results, strict=True):
                company = session.get(Company, company_id)
                if company is None:
                    continue
                company.website_checked_at = now()
                state.touched.add(company_id)
                counts["companies"] += 1
                if isinstance(result, str):
                    counts[result] += 1
                    continue
                home_url, home, careers_url, careers = result
                quote = website_matches_company(home, name)
                final_domain = registrable_domain(home_url) or domain
                if quote:
                    counts["website_verified"] += 1
                    level = "high" if company.wikidata_qid else "medium"
                    company.website_verified = _stronger(company.website_verified, level)
                    company.domain = company.domain or final_domain
                    _set_domain(session, company_id, final_domain, "primary", "website", level)
                    _fact(
                        session,
                        company_id,
                        "website",
                        {"url": home_url},
                        "website",
                        home_url,
                        quote,
                        level,
                    )
                    if careers_url:
                        _fact(
                            session,
                            company_id,
                            "careers_url",
                            {"url": careers_url},
                            "website",
                            home_url,
                            None,
                            level,
                        )
                        counts["careers_found"] += 1
                    if home.org_country and not company.hq_country:
                        company.hq_country = home.org_country[:100]
                        _fact(
                            session,
                            company_id,
                            "hq",
                            {"country": home.org_country},
                            "website",
                            home_url,
                            f"schema.org address: {home.org_country}",
                            "medium",
                        )
                else:
                    counts["website_not_matched"] += 1
                pages = [p for p in (home, careers) if p is not None]
                for page in pages:
                    for board in page.ats_boards:
                        counts["ats_found"] += _add_board(
                            session,
                            company,
                            board.ats,
                            board.board_token,
                            board.fetchable,
                            "careers_page",
                        )
                if quote and not company.company_type:
                    texts = [
                        (t, "website")
                        for p in pages
                        for t in (p.meta_description or "", p.title or "", p.text_excerpt[:1500])
                        if t
                    ]
                    found = classify(texts)
                    if found.category:
                        company.company_type = found.category
                        company.is_staffing = found.is_staffing
                        _fact(
                            session,
                            company_id,
                            "type",
                            {"category": found.category},
                            "website",
                            home_url,
                            found.quote,
                            "low",
                        )
                        counts["classified"] += 1
                _refresh_ats_status(session, company)
        return dict(counts)

    async def _inspect_sites(
        self, targets: Sequence[tuple[uuid.UUID, str, str]]
    ) -> list[tuple[str, PageFacts, str | None, PageFacts | None] | str]:
        async with self._fetcher_factory() as fetcher:
            robots = RobotsCache(fetcher, self._user_agent)
            results: list[tuple[str, PageFacts, str | None, PageFacts | None] | str] = []
            for _cid, _name, domain in targets:
                self._beat()
                results.append(await self._inspect_site(fetcher, robots, domain))
            return results

    async def _inspect_site(
        self, fetcher: SafeFetcher, robots: RobotsCache, domain: str
    ) -> tuple[str, PageFacts, str | None, PageFacts | None] | str:
        home_url = f"https://{domain}/"
        page = await _fetch_page(fetcher, robots, home_url)
        if isinstance(page, str):
            return page
        final_url, home = page
        careers_url = home.careers_links[0] if home.careers_links else None
        careers: PageFacts | None = None
        if careers_url:
            fetched = await _fetch_page(fetcher, robots, careers_url)
            if not isinstance(fetched, str):
                careers_url, careers = fetched
        return final_url, home, careers_url, careers

    # ---------------------------------------------------------------- wikidata

    def _wikidata(self, state: _RunState) -> dict[str, Any]:
        budget = state.prefs.discovery.max_wikidata_lookups_per_run
        if budget <= 0:
            return {"companies": 0, "reason": "wikidata budget is 0"}
        stale = state.started - timedelta(days=30)
        with self._sessions() as session:
            rows = session.execute(
                select(Company.id, Company.name)
                .where(
                    Company.status.in_(SCORED_STATUSES),
                    Company.status != "rejected",
                    Company.wikidata_qid.is_(None),
                    or_(Company.wikidata_checked_at.is_(None), Company.wikidata_checked_at < stale),
                    or_(
                        Company.domain.is_not(None),
                        Company.id.in_(select(CompanyDomain.company_id)),
                    ),
                )
                .order_by(
                    (Company.status == "suggested").desc(),
                    Company.website_verified.is_(None),
                    Company.relevance.desc().nulls_last(),
                )
                .limit(budget)
            ).all()
            targets = [
                (
                    r.id,
                    r.name,
                    {
                        d
                        for (d,) in session.execute(
                            select(CompanyDomain.domain).where(CompanyDomain.company_id == r.id)
                        )
                    },
                )
                for r in rows
            ]
        results, rate_limited = asyncio.run(self._lookup_all(targets))
        counts: dict[str, int] = defaultdict(int)
        if rate_limited:
            counts["rate_limited"] = 1
        with transaction(self._sessions) as session:
            for (company_id, _name, domains), entity in zip(targets, results, strict=True):
                company = session.get(Company, company_id)
                if company is None or entity == "not_checked":
                    continue
                company.wikidata_checked_at = now()
                state.touched.add(company_id)
                counts["companies"] += 1
                if not isinstance(entity, WikidataEntity):
                    counts[entity] += 1
                    continue
                holder = session.scalar(
                    select(Company.id).where(Company.wikidata_qid == entity.qid)
                )
                if holder is not None and holder != company_id:
                    counts["merge_candidates"] += _merge_candidate(
                        session, company_id, holder, 95.0, {"same_wikidata_qid": entity.qid}
                    )
                    continue
                counts["matched"] += 1
                company.wikidata_qid = entity.qid
                site = next((w for w in entity.websites if registrable_domain(w) in domains), None)
                url = f"https://www.wikidata.org/wiki/{entity.qid}"
                company.website_verified = _stronger(
                    company.website_verified,
                    "high" if company.website_verified in ("medium", "high") else "medium",
                )
                _fact(
                    session,
                    company_id,
                    "wikidata",
                    {"qid": entity.qid},
                    "wikidata",
                    url,
                    f"P856 official website: {site}",
                    "high",
                )
                country = next(
                    (entity.labels[c] for c in entity.country_ids if c in entity.labels), None
                )
                hq = next((entity.labels[c] for c in entity.hq_ids if c in entity.labels), None)
                if country or hq:
                    company.hq_country = country or company.hq_country
                    _fact(
                        session,
                        company_id,
                        "hq",
                        {"country": country, "city": hq},
                        "wikidata",
                        url,
                        f"P17/P159: {country or ''} {hq or ''}".strip(),
                        "high",
                    )
                industries = [entity.labels[i] for i in entity.industry_ids if i in entity.labels]
                if industries:
                    company.industry = industries[0][:100]
                    _fact(
                        session,
                        company_id,
                        "industry",
                        {"labels": industries[:5]},
                        "wikidata",
                        url,
                        "P452: " + ", ".join(industries[:3]),
                        "high",
                    )
                    category = _wikidata_category(industries)
                    if category and not company.company_type:
                        company.company_type = category
                        company.is_staffing = category == "staffing_agency"
                        _fact(
                            session,
                            company_id,
                            "type",
                            {"category": category},
                            "wikidata",
                            url,
                            "P452: " + industries[0],
                            "medium",
                        )
                if entity.parent_ids:
                    _fact(
                        session,
                        company_id,
                        "parent",
                        {"qids": list(entity.parent_ids[:3])},
                        "wikidata",
                        url,
                        "P749 parent organization",
                        "high",
                    )
                    parent = session.scalar(
                        select(Company.id).where(Company.wikidata_qid.in_(entity.parent_ids))
                    )
                    if parent and parent != company_id:
                        company.parent_company_id = parent
        return dict(counts)

    async def _lookup_all(
        self, targets: Sequence[tuple[uuid.UUID, str, set[str]]]
    ) -> tuple[list[WikidataEntity | str], bool]:
        results: list[WikidataEntity | str] = ["not_checked"] * len(targets)
        async with self._fetcher_factory() as fetcher:
            client = WikidataClient(fetcher)
            for i, (_cid, name, domains) in enumerate(targets):
                self._beat()
                try:
                    ids = await client.search(name)
                    entities = await client.entities(ids)
                except HTTPStatusError as exc:
                    if exc.status == 429:
                        return results, True  # Wikidata asks clients to stop for a while
                    results[i] = f"error_{exc.status}"
                    continue
                except FetchError as exc:
                    results[i] = f"error_{exc.kind}"
                    continue
                except (ValueError, KeyError, TypeError):
                    results[i] = "error_parse"
                    continue
                match = next(
                    (
                        e
                        for e in entities
                        if any(registrable_domain(w) in domains for w in e.websites)
                    ),
                    None,
                )
                results[i] = match or "no_entity_with_matching_website"
        return results, False

    # ---------------------------------------------------------------- score

    def _registry_then_score(self, actor: Actor, state: _RunState) -> dict[str, Any]:
        """Link new companies to the open registry (JR-P1-03), then score."""
        registry = self._recognize(actor) if self._recognize is not None else {}
        counts = self._score(state)
        return {**counts, "registry": registry} if registry else counts

    def _score(self, state: _RunState) -> dict[str, Any]:
        prefs = state.prefs
        settings = prefs.discovery
        counts: dict[str, int] = defaultdict(int)
        system = Actor(ActorKind.SYSTEM, "discovery")
        open_since = state.started - timedelta(days=OPEN_JOB_DAYS)
        with transaction(self._sessions) as session:
            companies = session.scalars(
                select(Company).where(Company.status.in_(SCORED_STATUSES))
            ).all()
            job_roles: dict[uuid.UUID, list[RoleObs]] = defaultdict(list)
            for job in session.scalars(
                select(Job).where(
                    Job.closed_at.is_(None),
                    Job.is_fixture.is_(False),
                    Job.last_seen_at >= open_since,
                )
            ):
                job_roles[job.company_id].append(_role_from_row(job, prefs))
            role_facts = _stored_roles(session, state.started - timedelta(days=30))
            verified_boards = set(
                session.scalars(
                    select(CompanyBoard.company_id).where(
                        CompanyBoard.verification_status == "verified"
                    )
                )
            )
            careers = set(
                session.scalars(
                    select(CompanyFact.company_id).where(
                        CompanyFact.field == "careers_url", CompanyFact.superseded_at.is_(None)
                    )
                )
            )
            last_snapshot = dict(
                session.execute(
                    select(CompanySnapshot.company_id, func.max(CompanySnapshot.taken_at)).group_by(
                        CompanySnapshot.company_id
                    )
                ).all()
            )
            for company in companies:
                self._beat()
                roles = (
                    state.probed_roles.get(company.id)
                    or role_facts.get(company.id)
                    or job_roles.get(company.id, [])
                )
                verdict = india_ladder(roles, state.started, settings.india_evidence_max_age_days)
                taken = last_snapshot.get(company.id)
                if (
                    roles
                    and company.id not in state.probed_roles
                    and company.id in job_roles
                    and (company.id not in role_facts)
                ):
                    taken = state.started
                    session.execute(
                        pg_insert(CompanySnapshot)
                        .values(
                            company_id=company.id,
                            taken_at=state.started,
                            source="job_runs",
                            run_id=state.run_id,
                            **_asdict(snapshot_counts(roles, prefs)),
                        )
                        .on_conflict_do_nothing()
                    )
                age = (state.started - taken).total_seconds() / 86400 if taken else None
                result = relevance(
                    roles,
                    verdict,
                    company.company_type,
                    Credibility(
                        company.website_verified,
                        company.id in verified_boards,
                        company.wikidata_qid is not None,
                        company.id in careers,
                    ),
                    prefs,
                    snapshot_age_days=age,
                )
                counted = snapshot_counts(roles, prefs)
                company.active_vacancies = counted.total_open
                company.matching_vacancies = counted.matching
                company.zero_role_checks = 0 if roles else company.zero_role_checks + 1
                if company.india_evidence != verdict.level.value:
                    company.india_evidence = verdict.level.value
                    if verdict.level != IndiaLevel.UNKNOWN:
                        _fact(
                            session,
                            company.id,
                            "india_evidence",
                            {"level": verdict.level.value, "role": verdict.role_title},
                            verdict.source or "roles",
                            None,
                            verdict.quote,
                            "medium",
                        )
                company.relevance = Decimal(str(result.relevance))
                company.relevance_coverage = Decimal(str(result.coverage))
                company.relevance_confidence = result.confidence
                company.last_checked_at = state.started
                if roles:
                    company.last_success_at = state.started
                company.next_check_at = state.started + timedelta(
                    days=RECHECK_DAYS.get(company.status, 7)
                )
                session.execute(
                    pg_insert(CompanyScore)
                    .values(
                        id=uuid.uuid4(),
                        user_id=scoped_user_id(session),
                        company_id=company.id,
                        scoring_version=RELEVANCE_VERSION,
                        prefs_revision=state.prefs_revision,
                        relevance=result.relevance,
                        raw_relevance=result.raw,
                        coverage=result.coverage,
                        confidence=result.confidence,
                        components={
                            p.name: {"score": p.score, "weight": round(p.weight, 4), "why": p.why}
                            for p in result.parts
                        },
                    )
                    .on_conflict_do_update(
                        index_elements=[
                            "user_id",
                            "company_id",
                            "scoring_version",
                            "prefs_revision",
                        ],
                        set_={
                            "relevance": result.relevance,
                            "raw_relevance": result.raw,
                            "coverage": result.coverage,
                            "confidence": result.confidence,
                            "components": {
                                p.name: {
                                    "score": p.score,
                                    "weight": round(p.weight, 4),
                                    "why": p.why,
                                }
                                for p in result.parts
                            },
                            "computed_at": now(),
                        },
                    )
                )
                counts["scored"] += 1
                moved = _system_transition(session, system, company, state, result.relevance)
                if moved:
                    counts[f"to_{moved}"] += 1
            counts["suggested_total"] = sum(1 for c in companies if c.status == "suggested")
            counts["highlighted"] = sum(
                1
                for c in companies
                if c.status == "suggested"
                and c.relevance is not None
                and float(c.relevance) >= settings.highlight_threshold
            )
        return dict(counts)

    # ---------------------------------------------------------------- owner actions

    def decide(
        self,
        actor: Actor,
        company_id: str,
        to_status: str,
        *,
        reason: str | None = None,
        note: str | None = None,
        idempotency_key: str | None = None,
    ) -> DecisionResult:
        if actor.kind not in OWNER_ACTORS:
            raise ValidationFailedError("only the owner can approve, reject or block a company")
        if to_status not in ("approved", "priority", "watch", "rejected", "blocked"):
            raise ValidationFailedError(
                "status must be one of approved, priority, watch, rejected, blocked"
            )
        if to_status == "rejected":
            if reason not in REJECT_REASONS:
                raise ValidationFailedError(f"reason must be one of {', '.join(REJECT_REASONS)}")
        elif reason is not None and len(reason) > 40:
            raise ValidationFailedError("reason must be at most 40 characters")
        if note is not None and len(note) > 1000:
            raise ValidationFailedError("note must be at most 1000 characters")
        key = idempotency_key or f"{actor.kind.value}:{uuid.uuid4()}"
        if len(key) > 200:
            raise ValidationFailedError("idempotency key must be at most 200 characters")
        with transaction(self._sessions) as session:
            company = session.get(Company, _uuid(company_id), with_for_update=True)
            if company is None:
                raise NotFoundError("company not found")
            applied = False
            if company.status != to_status:
                applied = record_status(
                    session,
                    actor,
                    company,
                    to_status,
                    idempotency_key=key,
                    reason=reason,
                    note=note,
                )
            subsidiaries = []
            if to_status == "blocked":
                subsidiaries = [
                    (str(c.id), c.name)
                    for c in session.scalars(
                        select(Company).where(
                            Company.parent_company_id == company.id, Company.status != "blocked"
                        )
                    )
                ]
            session.flush()
            return DecisionResult(_item(company, self._settings()), applied, subsidiaries)

    def decide_many(
        self,
        actor: Actor,
        company_ids: Sequence[str],
        to_status: str,
        *,
        reason: str | None = None,
        note: str | None = None,
        idempotency_key: str | None = None,
    ) -> BulkDecisionResult:
        """One decision for up to 200 companies (JR-P1-04). Each company is its own
        transaction, so one failure never undoes the others; failures are reported per id
        and can be retried with the same key without applying anything twice."""
        ids = list(dict.fromkeys(str(i).strip() for i in company_ids if str(i).strip()))
        if not ids:
            raise ValidationFailedError("choose at least one company")
        if len(ids) > MAX_BULK:
            raise ValidationFailedError(f"at most {MAX_BULK} companies at a time")
        if actor.kind not in OWNER_ACTORS:
            raise ValidationFailedError("only the owner can approve, reject or block a company")
        if to_status not in ("approved", "priority", "watch", "rejected", "blocked"):
            raise ValidationFailedError(
                "status must be one of approved, priority, watch, rejected, blocked"
            )
        if to_status == "rejected" and reason not in REJECT_REASONS:
            raise ValidationFailedError(f"reason must be one of {', '.join(REJECT_REASONS)}")
        if idempotency_key is not None and len(idempotency_key) > 120:
            raise ValidationFailedError("idempotency key must be at most 120 characters")
        results: list[BulkItemResult] = []
        for cid in ids:
            try:
                result = self.decide(
                    actor,
                    cid,
                    to_status,
                    reason=reason,
                    note=note,
                    idempotency_key=f"{idempotency_key}:{cid}" if idempotency_key else None,
                )
            except (ValidationFailedError, NotFoundError) as exc:
                results.append(BulkItemResult(cid, False, error=str(exc)))
                continue
            except Exception as exc:  # reported, never hides the other results
                results.append(BulkItemResult(cid, False, error=_safe_error(exc)))
                continue
            results.append(
                BulkItemResult(
                    cid, True, result.applied, result.company.name, result.company.status
                )
            )
        ok = [r for r in results if r.ok]
        applied = sum(1 for r in ok if r.applied)
        with transaction(self._sessions) as session:
            audit.record(
                session, actor, "company.bulk_decision", "company", None,
                status=to_status, requested=len(ids), applied=applied,
                failed=len(results) - len(ok),
            )  # fmt: skip
        return BulkDecisionResult(
            to_status, results, applied, len(ok) - applied, len(results) - len(ok)
        )

    def add_seed(self, actor: Actor, url: str, *, name: str | None = None) -> CompanyListItem:
        """Owner input: a careers or company URL. Recorded as a discovery signal and
        resolved at once; the company is checked by the next discovery run."""
        url = url.strip()
        if len(url) > 2000:
            raise ValidationFailedError("URL is too long")
        try:
            validate_url(url)
        except BlockedURLError as exc:
            raise ValidationFailedError(f"URL not allowed: {exc}") from exc
        if domain := restricted_domain(url):
            raise ValidationFailedError(
                f"{domain} does not allow automated access, so it will not be used"
            )
        board = detect_ats(url)
        domain = registrable_domain(url)
        if board is None and domain is None:
            raise ValidationFailedError(
                "that URL is neither a known ATS board nor a company website"
            )
        label = (name or "").strip() or (
            board.board_token if board else (domain or "").split(".")[0]
        ).replace("-", " ").title()
        if not normalize_company_name(label) or len(label) > 200:
            raise ValidationFailedError("company name must be 1-200 characters with letters")
        state = _RunState(uuid.uuid4(), now(), self._preferences.current().prefs, 0)
        with transaction(self._sessions) as session:
            signal = DiscoverySignal(
                signal_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                source_key="owner",
                company_name_raw=label,
                apply_url=url,
                careers_url=url,
                detected_ats=board.ats if board else None,
                detected_board_token=board.board_token if board else None,
                job_title="",
                locations=[],
            )
            session.add(signal)
            session.flush()
            outcome, company_id, _created = self._resolve(session, signal, state)
            signal.processed_at = now()
            signal.outcome = outcome
            signal.resolved_company_id = company_id
            if company_id is None:
                raise ValidationFailedError("could not record that company")
            company = session.get(Company, company_id)
            if company is None:  # pragma: no cover
                raise NotFoundError("company not found")
            company.next_check_at = None  # checked by the next discovery run
            if domain and company.domain is None:
                _set_domain(session, company.id, domain, "primary", "owner", "medium")
                company.domain = domain
            audit.record(
                session, actor, "discovery.seed_added", "company", str(company.id), outcome=outcome
            )
            session.flush()
            return _item(company, self._settings())

    def import_csv(self, actor: Actor, text: str) -> dict[str, int]:
        """CSV with a header row: name, and url or domain. At most 1,000 rows."""
        if len(text.encode()) > 512 * 1024:
            raise ValidationFailedError("CSV must be at most 512 KB")
        reader = csv.DictReader(io.StringIO(text))
        fields = {f.strip().lower() for f in reader.fieldnames or []}
        if "name" not in fields or not ({"url", "domain"} & fields):
            raise ValidationFailedError("CSV needs a 'name' column and a 'url' or 'domain' column")
        counts: dict[str, int] = defaultdict(int)
        for i, row in enumerate(reader):
            if i >= 1000:
                counts["skipped_over_limit"] += 1
                continue
            clean = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
            target = clean.get("url") or (
                f"https://{clean['domain']}/" if clean.get("domain") else ""
            )
            try:
                self.add_seed(actor, target, name=clean.get("name") or None)
                counts["added"] += 1
            except ValidationFailedError:
                counts["invalid"] += 1
        return dict(counts)

    def resolve_company(self, ref: str) -> str:
        return refs.resolve(self._sessions, Company, ref, "company")

    def list_companies(
        self, status: str | None = "suggested", limit: int = 50, min_relevance: float | None = None
    ) -> list[CompanyListItem]:
        settings = self._settings()
        with self._sessions() as session:
            query = select(Company)
            if status:
                query = query.where(Company.status == status)
            if min_relevance is not None:
                query = query.where(Company.relevance >= min_relevance)
            query = query.order_by(Company.relevance.desc().nulls_last(), Company.name).limit(
                max(1, min(limit, 500))
            )
            return [_item(c, settings) for c in session.scalars(query)]

    def page_companies(
        self,
        statuses: Sequence[str],
        *,
        q: str | None = None,
        tier: int | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> CompanyPage:
        """Server-side filtered, paged list with the total (JR-P1-04)."""
        settings = self._settings()
        limit = max(1, min(limit, 500))
        offset = max(0, min(offset, 1_000_000))
        query = select(Company)
        if statuses:
            query = query.where(Company.status.in_(list(statuses)))
        if q and (term := " ".join(q.split())[:100]):
            key = normalize_company_name(term) or term.lower()
            query = query.where(
                or_(
                    Company.normalized_name.like(_like(key), escape="\\"),
                    Company.domain.like(_like(term.lower()), escape="\\"),
                )
            )
        if tier is not None:
            query = query.where(Company.tier == tier)
        with self._sessions() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = session.scalars(
                query.order_by(
                    Company.relevance.desc().nulls_last(),
                    Company.tier.asc().nulls_last(),
                    Company.name,
                    Company.id,
                )
                .offset(offset)
                .limit(limit)
            )
            return CompanyPage([_item(c, settings) for c in rows], int(total), offset, limit)

    def counts_by_status(self) -> dict[str, int]:
        with self._sessions() as session:
            return dict(
                session.execute(select(Company.status, func.count()).group_by(Company.status)).all()
            )

    def show(self, company_id: str) -> CompanyDetail:
        settings = self._settings()
        with self._sessions() as session:
            company = session.get(Company, _uuid(company_id))
            if company is None:
                raise NotFoundError("company not found")
            facts = [
                FactView(
                    f.field,
                    dict(f.value),
                    f.source_key,
                    f.source_url,
                    f.quote,
                    f.confidence,
                    f.observed_at,
                    f.last_verified_at,
                )
                for f in session.scalars(
                    select(CompanyFact)
                    .where(
                        CompanyFact.company_id == company.id,
                        CompanyFact.superseded_at.is_(None),
                        CompanyFact.field != "open_roles",
                    )
                    .order_by(CompanyFact.field)
                )
            ]
            snaps = session.scalars(
                select(CompanySnapshot)
                .where(CompanySnapshot.company_id == company.id)
                .order_by(CompanySnapshot.taken_at.desc())
                .limit(20)
            ).all()
            score = session.scalar(
                select(CompanyScore)
                .where(CompanyScore.company_id == company.id)
                .order_by(CompanyScore.computed_at.desc())
                .limit(1)
            )
            decisions = session.scalars(
                select(CompanyDecision)
                .where(CompanyDecision.company_id == company.id)
                .order_by(CompanyDecision.at.desc())
                .limit(20)
            ).all()
            candidates = session.scalars(
                select(CompanyMergeCandidate).where(
                    or_(
                        CompanyMergeCandidate.company_a == company.id,
                        CompanyMergeCandidate.company_b == company.id,
                    )
                )
            ).all()
            names = _names(
                session, {c.company_a for c in candidates} | {c.company_b for c in candidates}
            )
            parent = (
                session.get(Company, company.parent_company_id)
                if company.parent_company_id
                else None
            )
            return CompanyDetail(
                company=_item(company, settings),
                hq_country=company.hq_country,
                wikidata_qid=company.wikidata_qid,
                domains=[
                    (d.domain, d.role, d.confidence, d.verified_at)
                    for d in session.scalars(
                        select(CompanyDomain).where(CompanyDomain.company_id == company.id)
                    )
                ],
                aliases=list(
                    session.scalars(
                        select(CompanyAlias.alias_normalized).where(
                            CompanyAlias.company_id == company.id
                        )
                    )
                ),
                boards=[
                    BoardView(
                        b.ats,
                        b.board_token,
                        b.verification_status,
                        b.verified_at,
                        b.last_job_count,
                        b.last_error,
                    )
                    for b in session.scalars(
                        select(CompanyBoard).where(CompanyBoard.company_id == company.id)
                    )
                ],
                facts=facts,
                snapshots=[
                    (
                        s.taken_at,
                        s.total_open,
                        s.matching,
                        s.senior_matching,
                        s.remote_matching,
                        s.india_matching,
                        s.pay_published,
                        s.source,
                    )
                    for s in snaps
                ],
                trend=hiring_trend([(s.taken_at, s.matching) for s in snaps], now()),
                score_parts=[
                    {"name": k, **v} for k, v in (score.components if score else {}).items()
                ],
                decisions=[
                    (d.at, d.from_status, d.to_status, d.actor_kind, d.reason) for d in decisions
                ],
                merge_candidates=[
                    (
                        str(c.id),
                        names.get(c.company_b if c.company_a == company.id else c.company_a, "?"),
                        str(c.company_b if c.company_a == company.id else c.company_a),
                        float(c.similarity),
                        c.status,
                    )
                    for c in candidates
                ],
                parent=(str(parent.id), parent.name) if parent else None,
                subsidiaries=[
                    (str(c.id), c.name)
                    for c in session.scalars(
                        select(Company).where(Company.parent_company_id == company.id)
                    )
                ],
            )

    def merge_candidates(self, status: str = "pending") -> list[MergeCandidateView]:
        with self._sessions() as session:
            rows = session.scalars(
                select(CompanyMergeCandidate)
                .where(CompanyMergeCandidate.status == status)
                .order_by(CompanyMergeCandidate.similarity.desc())
                .limit(200)
            ).all()
            companies = {
                c.id: c
                for c in session.scalars(
                    select(Company).where(
                        Company.id.in_({r.company_a for r in rows} | {r.company_b for r in rows})
                    )
                )
            }
            return [
                MergeCandidateView(
                    str(r.id),
                    _triple(companies.get(r.company_a), r.company_a),
                    _triple(companies.get(r.company_b), r.company_b),
                    float(r.similarity),
                    dict(r.signals or {}),
                    r.status,
                )
                for r in rows
            ]

    def resolve_merge(
        self, actor: Actor, candidate_id: str, action: str, *, keep: str | None = None
    ) -> MergeCandidateView:
        if actor.kind not in OWNER_ACTORS:
            raise ValidationFailedError("only the owner can merge companies")
        if action not in ("merge", "keep_separate"):
            raise ValidationFailedError("action must be merge or keep_separate")
        with transaction(self._sessions) as session:
            cand = session.get(CompanyMergeCandidate, _uuid(candidate_id), with_for_update=True)
            if cand is None:
                raise NotFoundError("merge candidate not found")
            if cand.status != "pending":
                raise ValidationFailedError(f"this candidate is already {cand.status}")
            a = session.get(Company, cand.company_a)
            b = session.get(Company, cand.company_b)
            if a is None or b is None:  # pragma: no cover - FK cascade removes candidates
                raise NotFoundError("company not found")
            view = MergeCandidateView(
                str(cand.id),
                _triple(a, a.id),
                _triple(b, b.id),
                float(cand.similarity),
                dict(cand.signals or {}),
                "kept_separate" if action == "keep_separate" else "merged",
            )
            if action == "keep_separate":
                cand.status = "kept_separate"
                cand.resolved_at = now()
                audit.record(
                    session,
                    actor,
                    "company.merge_kept_separate",
                    "company",
                    str(a.id),
                    other=str(b.id),
                )
                return view
            if keep is not None and keep not in (str(a.id), str(b.id)):
                raise ValidationFailedError("keep must be one of the two company ids")
            survivor, loser = _pick_survivor(a, b, keep)
            _merge(session, survivor, loser)
            audit.record(
                session,
                actor,
                "company.merged",
                "company",
                str(survivor.id),
                merged=str(loser.id),
                name=loser.name,
            )
            return view

    def _settings(self) -> Any:
        return self._preferences.current().prefs.discovery


# ------------------------------------------------------------------ helpers


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise ValidationFailedError("invalid id") from exc


def _like(value: str) -> str:
    """A LIKE "contains" pattern with the user's text taken literally."""
    plain = value.replace("\\", "").replace("%", "\\%").replace("_", "\\_")
    return f"%{plain}%"


def _safe_error(exc: Exception) -> str:
    return redact(f"{type(exc).__name__}: {exc}")[:500]


def _asdict(obj: Any) -> dict[str, Any]:
    return {k: getattr(obj, k) for k in obj.__slots__}


def _item(company: Company, settings: Any) -> CompanyListItem:
    rel = float(company.relevance) if company.relevance is not None else None
    return CompanyListItem(
        id=str(company.id),
        name=company.name,
        status=company.status,
        domain=company.domain,
        website_verified=company.website_verified,
        company_type=company.company_type,
        is_staffing=bool(company.is_staffing),
        ats_status=company.ats_status,
        active_vacancies=company.active_vacancies,
        matching_vacancies=company.matching_vacancies,
        india_evidence=company.india_evidence,
        relevance=rel,
        coverage=float(company.relevance_coverage)
        if company.relevance_coverage is not None
        else None,
        confidence=company.relevance_confidence,
        discovered_via=company.discovered_via,
        first_discovered_at=company.first_discovered_at,
        highlighted=rel is not None and rel >= settings.highlight_threshold,
        tier=company.tier,
        tier_evidence=dict(company.tier_evidence or {}),
        registry_qid=company.registry_qid,
    )


def _triple(company: Company | None, cid: uuid.UUID) -> tuple[str, str, str]:
    if company is None:
        return str(cid), "?", "?"
    return str(company.id), company.name, company.status


def _names(session: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    return dict(session.execute(select(Company.id, Company.name).where(Company.id.in_(ids))).all())


def _merge_candidate(
    session: Session, a: uuid.UUID, b: uuid.UUID, similarity: float, signals: dict[str, Any]
) -> int:
    if a == b:
        return 0
    first, second = sorted((a, b))
    result = session.execute(
        pg_insert(CompanyMergeCandidate)
        .values(
            id=uuid.uuid4(),
            company_a=first,
            company_b=second,
            similarity=similarity,
            signals=signals,
            status="pending",
        )
        .on_conflict_do_nothing(index_elements=["company_a", "company_b"])
        .returning(CompanyMergeCandidate.id)
    )
    return len(result.all())


def _refresh_ats_status(session: Session, company: Company) -> None:
    boards = session.scalars(
        select(CompanyBoard).where(CompanyBoard.company_id == company.id)
    ).all()
    if any(b.verification_status == "verified" for b in boards):
        company.ats_status = "detected_supported_verified"
    elif any(b.verification_status == "unverified" for b in boards):
        company.ats_status = "detected_supported_unverified"
    elif any(b.verification_status == "failed" or b.last_error for b in boards):
        company.ats_status = "probe_failed"
    elif any(b.verification_status == "unsupported" for b in boards):
        company.ats_status = "detected_unsupported"
    else:
        company.ats_status = "not_detected"


def _add_board(
    session: Session, company: Company, ats: str, token: str, fetchable: bool, via: str
) -> int:
    existing = session.scalar(
        select(CompanyBoard).where(CompanyBoard.ats == ats, CompanyBoard.board_token == token)
    )
    if existing is not None:
        if existing.company_id != company.id:
            _merge_candidate(
                session,
                company.id,
                existing.company_id,
                100.0,
                {"same_ats_board": f"{ats}:{token}"},
            )
        return 0
    if company.status == "blocked":
        return 0
    session.add(
        CompanyBoard(
            company_id=company.id,
            ats=ats,
            board_token=token,
            verification_status="unverified" if fetchable and ats in PROBE_ATS else "unsupported",
            detected_via=via,
        )
    )
    session.flush()
    return 1


def _best_domain(session: Session, company_id: uuid.UUID) -> str | None:
    rank = {"primary": 0, "careers": 1, "redirect": 2, "apply": 3, "subsidiary": 4}
    conf = {"high": 0, "medium": 1, "low": 2}
    rows = session.scalars(
        select(CompanyDomain).where(CompanyDomain.company_id == company_id)
    ).all()
    if not rows:
        return None
    best = min(rows, key=lambda d: (rank.get(d.role, 9), conf.get(d.confidence, 9)))
    return best.domain


def _set_domain(
    session: Session, company_id: uuid.UUID, domain: str, role: str, source: str, confidence: str
) -> None:
    row = session.get(CompanyDomain, domain)
    if row is None:
        session.add(
            CompanyDomain(
                domain=domain,
                company_id=company_id,
                role=role,
                source=source,
                confidence=confidence,
                verified_at=now() if source in ("website", "wikidata") else None,
            )
        )
    elif row.company_id == company_id:
        row.role = role
        row.confidence = _stronger(row.confidence, confidence) or confidence
        if source in ("website", "wikidata"):
            row.verified_at = now()
    session.flush()


def _stronger(current: str | None, new: str) -> str:
    order = {"low": 0, "medium": 1, "high": 2}
    if current is None or order.get(new, 0) > order.get(current, 0):
        return new
    return current


def _fact(
    session: Session,
    company_id: uuid.UUID,
    field_name: str,
    value: dict[str, Any],
    source_key: str,
    source_url: str | None,
    quote: str | None,
    confidence: str,
) -> None:
    current = session.scalar(
        select(CompanyFact).where(
            CompanyFact.company_id == company_id,
            CompanyFact.field == field_name,
            CompanyFact.superseded_at.is_(None),
        )
    )
    if current is not None and current.value == value and current.source_key == source_key:
        current.last_verified_at = now()
        return
    if current is not None:
        current.superseded_at = now()
    session.add(
        CompanyFact(
            company_id=company_id,
            field=field_name,
            value=value,
            source_key=source_key[:40],
            source_url=source_url,
            quote=quote[:500] if quote else None,
            confidence=confidence,
            last_verified_at=now(),
        )
    )
    session.flush()


def _known_titles(session: Session, company_id: uuid.UUID) -> set[str]:
    """Normalized titles already seen for a company in job runs and hiring signals."""
    titles = set(
        session.scalars(select(Job.normalized_title).where(Job.company_id == company_id).limit(500))
    )
    for title in session.scalars(
        select(DiscoverySignal.job_title)
        .where(DiscoverySignal.resolved_company_id == company_id)
        .limit(500)
    ):
        titles.add(normalize_title(title))
    return {t for t in titles if t}


def _store_roles(session: Session, company_id: uuid.UUID, roles: Sequence[RoleObs]) -> None:
    """Keep a compact copy of the probed roles so later runs can rescore without fetching."""
    compact = [
        {
            "t": r.title[:200],
            "r": r.remote,
            "i": r.india.value,
            "e": [[e.quote[:200], e.source] for e in r.india_evidence[:1]],
            "d": r.description[:600],
            "p": r.pay_floor_ratio,
            "at": r.observed_at.isoformat() if r.observed_at else None,
        }
        for r in roles[:ROLE_FACT_LIMIT]
    ]
    session.execute(
        update(CompanyFact)
        .where(
            CompanyFact.company_id == company_id,
            CompanyFact.field == "open_roles",
            CompanyFact.superseded_at.is_(None),
        )
        .values(superseded_at=now())
    )
    session.execute(
        delete(CompanyFact).where(
            CompanyFact.company_id == company_id,
            CompanyFact.field == "open_roles",
            CompanyFact.superseded_at.is_not(None),
        )
    )
    session.add(
        CompanyFact(
            company_id=company_id,
            field="open_roles",
            value={"roles": compact, "total": len(roles)},
            source_key="ats_probe",
            confidence="high",
            last_verified_at=now(),
        )
    )


def _stored_roles(session: Session, since: datetime) -> dict[uuid.UUID, list[RoleObs]]:
    out: dict[uuid.UUID, list[RoleObs]] = {}
    for fact in session.scalars(
        select(CompanyFact).where(
            CompanyFact.field == "open_roles",
            CompanyFact.superseded_at.is_(None),
            CompanyFact.observed_at >= since,
        )
    ):
        roles = []
        for r in (fact.value or {}).get("roles", []):
            try:
                india = IndiaEligibility(r.get("i", "unknown"))
            except ValueError:
                india = IndiaEligibility.UNKNOWN
            roles.append(
                RoleObs(
                    title=str(r.get("t") or ""),
                    remote=bool(r.get("r")),
                    india=india,
                    india_evidence=tuple(Evidence(str(q), str(s)) for q, s in r.get("e") or []),
                    description=str(r.get("d") or ""),
                    pay_floor_ratio=r.get("p"),
                    observed_at=fact.observed_at,
                )
            )
        out[fact.company_id] = roles
    return out


def _terms(text: str) -> str:
    folded = fold(text)
    found = [t for t in TECH_TERMS if f" {t} " in f" {folded} " or f"{t}," in folded]
    return " ".join(found)


def _pay_ratio(
    lo: Any, hi: Any, currency: str | None, period: str, prefs: Preferences
) -> float | None:
    pay = normalize_pay(_dec(lo), _dec(hi), currency, period, prefs)
    if not pay.known:
        if currency and currency.upper() == "USD" and (hi or lo):
            factor = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}.get(period)
            value = _dec(hi) or _dec(lo)
            if factor and value:
                return float(value * factor) / prefs.compensation.floor_usd_annual
        return None
    if pay.usd_annual_max is not None:
        return float(pay.usd_annual_max) / prefs.compensation.floor_usd_annual
    top = pay.inr_annual_max or pay.inr_annual_min
    return float(top) / prefs.compensation.floor_inr_annual if top is not None else None


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (ArithmeticError, ValueError):
        return None


def _role_from_job(job: NormalizedJob, prefs: Preferences) -> RoleObs:
    facts = JobFacts(
        title=job.title,
        company_status=None,
        remote_type=job.remote_type.value,
        locations=tuple(job.locations),
        allowed_regions=tuple(job.allowed_regions),
        evidence_quotes=tuple(e.quote for e in job.eligibility_evidence),
        description=job.description_text,
        posted_at=job.posted_at,
        salary_currency=job.salary.currency,
    )
    india, evidence = india_eligibility(facts, prefs)
    return RoleObs(
        title=job.title,
        remote=job.remote_type.value == "remote",
        india=india,
        india_evidence=tuple(evidence),
        description=_terms(job.description_text),
        pay_floor_ratio=_pay_ratio(
            job.salary.min, job.salary.max, job.salary.currency, job.salary.period.value, prefs
        ),
        observed_at=now(),
        url=job.url,
    )


def _role_from_row(job: Job, prefs: Preferences) -> RoleObs:
    salary = job.salary or {}
    facts = JobFacts(
        title=job.title,
        company_status=None,
        remote_type=job.remote_type,
        locations=tuple(job.locations or ()),
        allowed_regions=tuple(job.allowed_regions or ()),
        evidence_quotes=tuple(
            str(i.get("quote", "")) for i in (job.eligibility_evidence or {}).get("items", [])
        ),
        description=job.description_text or "",
        posted_at=job.posted_at,
        salary_currency=salary.get("currency"),
    )
    india, evidence = india_eligibility(facts, prefs)
    return RoleObs(
        title=job.title,
        remote=job.remote_type == "remote",
        india=india,
        india_evidence=tuple(evidence),
        description=_terms(job.description_text or ""),
        pay_floor_ratio=_pay_ratio(
            salary.get("min"),
            salary.get("max"),
            salary.get("currency"),
            str(salary.get("period") or "unknown"),
            prefs,
        ),
        observed_at=job.last_seen_at,
        url=job.canonical_url,
    )


def _wikidata_category(labels: Sequence[str]) -> str | None:
    folded = [fold(x) for x in labels]
    for category, words in _WIKIDATA_CATEGORIES:
        if any(w in label for label in folded for w in words):
            return category
    return None


async def _fetch_page(
    fetcher: SafeFetcher, robots: RobotsCache, url: str
) -> tuple[str, PageFacts] | str:
    if restricted_domain(url):
        return "restricted_site"
    if not await robots.allowed(url):
        return "robots_disallowed"
    try:
        response = await fetcher.get(url, allowed_content_types=["text/html"])
    except HTTPStatusError as exc:
        return f"http_{exc.status}"
    except FetchError as exc:
        return f"fetch_{exc.kind}"
    if restricted_domain(response.final_url):
        return "restricted_site"
    text = response.text()[:2_000_000]
    return response.final_url, inspect_page(text, response.final_url)


def _system_transition(
    session: Session, system: Actor, company: Company, state: _RunState, score: float
) -> str | None:
    """Moves only between discovered_low, suggested and dormant (plus re-proposing a
    rejected company after its suppression window). Owner statuses are never touched."""
    settings = state.prefs.discovery
    key = f"discovery:{state.run_id}:{company.id}"
    status = company.status
    if status in ("discovered_low", "dormant", "suggested") and company.zero_role_checks >= 3:
        if status != "dormant":
            record_status(
                session, system, company, "dormant", idempotency_key=key, reason="no_open_roles"
            )
            return "dormant"
        return None
    if status == "dormant" and company.zero_role_checks == 0:
        queue = score >= settings.suggest_threshold and bool(company.matching_vacancies)
        target = "suggested" if queue else "discovered_low"
        record_status(session, system, company, target, idempotency_key=key, reason="roles_back")
        if target == "suggested":
            company.suggested_at = state.started
        return target
    # The review queue needs real hiring evidence: at least one open role that matches the
    # owner's targets, never credibility or category alone.
    hiring = bool(company.matching_vacancies)
    if status == "discovered_low" and score >= settings.suggest_threshold and hiring:
        record_status(
            session, system, company, "suggested", idempotency_key=key, reason="relevance"
        )
        company.suggested_at = state.started
        return "suggested"
    if status == "suggested":
        expired = company.suggested_at is not None and (
            state.started - company.suggested_at
        ) > timedelta(days=settings.suggestion_expiry_days)
        if score < settings.suggest_threshold or expired or not hiring:
            record_status(
                session,
                system,
                company,
                "discovered_low",
                idempotency_key=key,
                reason="expired" if expired else "relevance_dropped",
            )
            return "discovered_low"
    if status == "rejected" and company.decided_at is not None:
        if state.started - company.decided_at < timedelta(days=settings.reject_suppression_days):
            return None
        at_rejection = session.scalar(
            select(CompanyDecision.relevance_at_decision)
            .where(
                CompanyDecision.company_id == company.id, CompanyDecision.to_status == "rejected"
            )
            .order_by(CompanyDecision.at.desc())
            .limit(1)
        )
        newer = session.scalar(
            select(func.count())
            .select_from(CompanySnapshot)
            .where(
                CompanySnapshot.company_id == company.id,
                CompanySnapshot.taken_at > company.decided_at,
                CompanySnapshot.matching > 0,
            )
        )
        baseline = float(at_rejection) if at_rejection is not None else 0.0
        if newer and hiring and score >= settings.suggest_threshold and score >= baseline + 20:
            record_status(
                session, system, company, "suggested", idempotency_key=key, reason="re_proposed"
            )
            company.suggested_at = state.started
            return "suggested"
    return None


def _pick_survivor(a: Company, b: Company, keep: str | None) -> tuple[Company, Company]:
    if keep == str(a.id):
        return a, b
    if keep == str(b.id):
        return b, a
    rank = {
        "priority": 0,
        "approved": 1,
        "watch": 2,
        "blocked": 3,
        "suggested": 4,
        "rejected": 5,
        "discovered_low": 6,
        "dormant": 7,
    }
    return (
        (a, b)
        if (rank.get(a.status, 9), a.created_at) <= (rank.get(b.status, 9), b.created_at)
        else (b, a)
    )


def _merge(session: Session, survivor: Company, loser: Company) -> None:
    """Move everything from ``loser`` to ``survivor`` and keep the loser's names as aliases,
    so job runs route future postings to the survivor."""
    sid, lid = survivor.id, loser.id
    session.execute(update(Job).where(Job.company_id == lid).values(company_id=sid))
    session.execute(
        update(CompanyBoard).where(CompanyBoard.company_id == lid).values(company_id=sid)
    )
    session.execute(
        update(CompanyDomain).where(CompanyDomain.company_id == lid).values(company_id=sid)
    )
    session.execute(
        update(CompanyAlias).where(CompanyAlias.company_id == lid).values(company_id=sid)
    )
    session.execute(update(CompanyFact).where(CompanyFact.company_id == lid).values(company_id=sid))
    session.execute(
        update(CompanyDecision).where(CompanyDecision.company_id == lid).values(company_id=sid)
    )
    session.execute(
        update(DiscoverySignal)
        .where(DiscoverySignal.resolved_company_id == lid)
        .values(resolved_company_id=sid)
    )
    session.execute(
        update(Company).where(Company.parent_company_id == lid).values(parent_company_id=sid)
    )
    session.execute(delete(CompanySnapshot).where(CompanySnapshot.company_id == lid))
    session.execute(delete(CompanyScore).where(CompanyScore.company_id == lid))
    session.execute(
        update(CompanyMergeCandidate)
        .where(
            CompanyMergeCandidate.status == "pending",
            or_(CompanyMergeCandidate.company_a == lid, CompanyMergeCandidate.company_b == lid),
        )
        .values(status="merged", resolved_at=now())
    )
    for key in {loser.normalized_name, normalize_company_name(loser.name)} - {""}:
        session.execute(
            pg_insert(CompanyAlias)
            .values(alias_normalized=key, company_id=sid, source="merge")
            .on_conflict_do_update(index_elements=["alias_normalized"], set_={"company_id": sid})
        )
    if loser.status == "blocked":
        survivor.status = "blocked"  # a block applies to every alias and domain
    survivor.domain = survivor.domain or loser.domain
    qid = loser.wikidata_qid
    # The loser's remaining merge candidates (this one included) are removed with it by the
    # foreign-key cascade; the merge itself is in the audit log.
    session.delete(loser)
    session.flush()
    if qid and not survivor.wikidata_qid:
        survivor.wikidata_qid = qid
    _refresh_ats_status(session, survivor)
