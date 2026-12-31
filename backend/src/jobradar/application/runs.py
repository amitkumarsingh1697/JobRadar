"""Discovery run (ARCHITECTURE.md §3, spec §5).

Stages: create_run → fetch → raw_store → normalize → dedupe → persist → verify →
eligibility → score → export → complete. Stages that belong to later phases are recorded
as ``skipped`` with the reason, so a run report never implies work that did not happen.

The run row in PostgreSQL is authoritative. One pipeline run may be active at a time
(partial unique index). Every per-source failure is recorded; a run with some failed
sources ends ``partial``, never ``succeeded``.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import time
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import (
    ColumnElement,
    CursorResult,
    and_,
    case,
    delete,
    func,
    literal,
    null,
    or_,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit, refs
from jobradar.application.actor import Actor
from jobradar.application.company_registry import company_for
from jobradar.application.compensation import write_compensation
from jobradar.application.dto import (
    JobCounts,
    JobPostingView,
    JobView,
    RunSourceView,
    RunView,
)
from jobradar.application.errors import NotFoundError, RunAlreadyActiveError, ValidationFailedError
from jobradar.application.evaluation import EvaluationService
from jobradar.application.geo import write_geo
from jobradar.application.taxonomy import write_roles
from jobradar.domain.dedupe import JobFingerprint, similarity
from jobradar.domain.jobs import NormalizedJob, RejectedRecord
from jobradar.domain.lifecycle import (
    FROM_VERIFICATION,
    OPEN,
    FetchOutcome,
    InvalidTransitionError,
    Lifecycle,
    transition,
)
from jobradar.domain.source_policy import (
    ALLOWED,
    COLLECTABLE_STATUSES,
    provider_verdict,
    source_verdict,
)
from jobradar.domain.source_runs import (
    GONE,
    RunStatus,
    board_is_gone,
    fetch_failure,
    next_health,
    settle,
)
from jobradar.domain.text import normalize_company_name, normalize_title
from jobradar.domain.urls import canonical_url, detect_ats, url_hash
from jobradar.domain.verification import (
    Verdict,
    VerificationState,
    from_absence,
    from_listing,
)
from jobradar.infrastructure.db.lifecycle_writer import code_writes_lifecycle
from jobradar.infrastructure.db.models import (
    SOURCE_RUN_ACTIVE_PREDICATE,
    Application,
    Company,
    CompanyBoard,
    DedupeCandidate,
    DiscoverySignal,
    Job,
    JobEligibilityOverride,
    JobMatch,
    RawPayloadRow,
    Run,
    RunJob,
    RunSource,
    RunStage,
    Source,
    SourceHealthEvent,
    SourceJobIdentity,
    SourceObservation,
    SourceRun,
    VerificationCheck,
)
from jobradar.infrastructure.db.scope import mine as owned_by_scope
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.net.safe_fetch import FetchError, HTTPStatusError, SafeFetcher
from jobradar.infrastructure.sources.base import (
    BoardRef,
    MaybeIdle,
    RawPayload,
    SourceAdapter,
    SourceKind,
)
from jobradar.observability.logging import redact

STAGES: tuple[tuple[str, str | None], ...] = (
    ("create_run", None),
    ("fetch", None),
    ("raw_store", None),
    ("normalize", None),
    ("dedupe", None),
    ("eligibility", None),
    ("enrich", "Phase 3"),
    ("score", None),
    ("verify", None),
    ("persist", None),
    ("materials", "Phase 3"),
    ("export", None),
    ("notify", "Phase 4"),
    ("complete", None),
)
FUZZY_COMPARE_LIMIT = 300
FAILING_AFTER = 2
OTHERS_ANSWERED = timedelta(hours=12)  # proof that a board system itself works
_LAST_SIGN = func.coalesce(Run.heartbeat_at, Run.started_at, Run.created_at)

FetcherFactory = Callable[[], SafeFetcher]
RunHook = Callable[[str], dict[str, Any]]
FixtureLoader = Callable[[str], list[RawPayload]]


@dataclass(slots=True)
class _BoardFetch:
    """One board's collection inside a run; becomes its ``source_run`` row."""

    source_run_id: uuid.UUID
    ok: bool = False
    pages: int = 0
    requests: int = 0
    http_status: int | None = None
    status: RunStatus = RunStatus.RUNNING
    error_kind: str | None = None
    error_detail: str | None = None
    duration_ms: int = 0
    records: int = 0
    valid: int = 0
    rejected: int = 0
    parse_errors: int = 0
    absent: int = 0
    new: int = 0
    updated: int = 0
    unchanged: int = 0


@dataclass(slots=True)
class _SourceOutcome:
    key: str
    adapter_version: str
    status: str = "attempted"
    payloads: list[RawPayload] = field(default_factory=list)
    jobs: list[NormalizedJob] = field(default_factory=list)
    job_boards: list[BoardRef | None] = field(default_factory=list)  # board of jobs[i]
    rejected: list[RejectedRecord] = field(default_factory=list)
    requests: int = 0
    duration_ms: int = 0
    rate_limited: bool = False
    error_kind: str | None = None
    error_detail: str | None = None
    skip_reason: str | None = None
    deduplicated: int = 0
    retained: int = 0
    kind: str = "board"
    job_ids: list[uuid.UUID] = field(default_factory=list)
    ok_boards: list[BoardRef] = field(default_factory=list)
    boards: dict[BoardRef, _BoardFetch] = field(default_factory=dict)


def _now() -> datetime:
    return datetime.now(UTC)


class RunService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        adapters: dict[str, SourceAdapter],
        fetcher_factory: FetcherFactory,
        *,
        concurrency: int = 4,
        raw_ttl_days: int = 30,
        evaluation: EvaluationService | None = None,
        export_hook: RunHook | None = None,
        saas: bool = False,
        match_source: str = "v1",
    ) -> None:
        self._sessions = sessions
        self._saas = saas
        # "new": lists and counts read the per-user matching (JR-P1-01, M3.4d)
        self._new_match = (
            match_source == "new"
        )  # source permissions (SourcePolicy) are stricter in SaaS
        self._evaluation = evaluation
        self._export_hook = export_hook
        self._adapters = adapters
        self._fetcher_factory = fetcher_factory
        self._concurrency = max(1, concurrency)
        self._raw_ttl = timedelta(days=raw_ttl_days)
        self._title_gate: Callable[[], Callable[[str], bool] | None] | None = None

    def use_title_gate(self, gate: Callable[[], Callable[[str], bool] | None]) -> None:
        """JR_ROLE_FAMILY_GATE (self-hosted): each run asks ``gate`` for a title check and
        does not store a new posting whose title fails it. Known postings still update."""
        self._title_gate = gate

    # ------------------------------------------------------------------ create

    def start_run(
        self,
        actor: Actor,
        trigger: str,
        *,
        sources: Sequence[str] | None = None,
        is_fixture: bool = False,
        schedule_id: str | None = None,
    ) -> str:
        if sources:
            unknown = [s for s in sources if s not in self._adapters]
            if unknown:
                raise ValidationFailedError(f"unknown source(s): {', '.join(unknown)}")
        try:
            with transaction(self._sessions) as session:
                run = Run(
                    trigger=trigger,
                    actor_kind=actor.kind.value,
                    params={"sources": list(sources) if sources else None},
                    is_fixture=is_fixture,
                    status="queued",
                    created_at=_now(),  # one clock: Docker's lags after the Mac slept
                    schedule_id=_uuid(schedule_id) if schedule_id else None,
                )
                session.add(run)
                session.flush()
                for seq, (stage, later) in enumerate(STAGES):
                    session.add(
                        RunStage(
                            run_id=run.id,
                            seq=seq,
                            stage=stage,
                            status="succeeded" if stage == "create_run" else "pending",
                            counts={"note": f"not built yet ({later})"} if later else {},
                        )
                    )
                audit.record(
                    session,
                    actor,
                    "run.created",
                    "run",
                    str(run.id),
                    trigger=trigger,
                    fixture=is_fixture,
                )
                return str(run.id)
        except IntegrityError as exc:
            if "ux_single_active_pipeline" in str(exc.orig):
                raise RunAlreadyActiveError("another job search run is already active") from exc
            if "ux_runs_active_per_schedule" in str(exc.orig):
                raise RunAlreadyActiveError("this schedule already has an active run") from exc
            raise

    def request_cancel(self, actor: Actor, run_id: str) -> None:
        with transaction(self._sessions) as session:
            run = session.get(Run, _uuid(run_id))
            if run is None:
                raise NotFoundError("run not found")
            if run.status == "queued":
                run.status = "cancelled"
                run.finished_at = _now()
            elif run.status == "running":
                run.status = "cancelling"
                run.cancel_requested = True
            audit.record(session, actor, "run.cancel_requested", "run", run_id)

    # ----------------------------------------------------------------- execute

    def execute(self, run_id: str, *, fixture_loader: FixtureLoader | None = None) -> RunView:
        rid = _uuid(run_id)
        with transaction(self._sessions) as session:
            run = session.get(Run, rid, with_for_update=True)
            if run is None:
                raise NotFoundError("run not found")
            if run.status != "queued":
                raise ValidationFailedError(f"run is {run.status}, not queued")
            if run.is_fixture != (fixture_loader is not None):
                raise ValidationFailedError("fixture runs must be executed with fixtures only")
            run.status = "running"
            run.started_at = run.heartbeat_at = _now()
            selected = run.params.get("sources")
        started = time.monotonic()
        try:
            outcomes = self._stage_fetch(rid, selected, fixture_loader)
            if self._cancelled(rid):
                return self._finish(rid, outcomes, started, cancelled=True)
            self._stage_raw_store(rid, outcomes)
            self._stage_normalize(rid, outcomes)
            self._settle_source_runs(outcomes)
            self._stage_dedupe_persist(rid, outcomes, is_fixture=fixture_loader is not None)
            self._stage_verify(rid, outcomes)
            self._stage_evaluate(rid, outcomes)
            self._stage_export(rid)
            for stage, later in STAGES:
                if later:
                    self._set_stage(rid, stage, "skipped", {"reason": f"not built yet ({later})"})
            return self._finish(rid, outcomes, started)
        except Exception as exc:
            with transaction(self._sessions) as session:
                session.execute(
                    update(Run)
                    .where(Run.id == rid)
                    .values(
                        status="failed",
                        finished_at=_now(),
                        error_summary=redact(f"{type(exc).__name__}: {exc}")[:2000],
                    )
                )
                session.execute(
                    update(RunStage)
                    .where(RunStage.run_id == rid, RunStage.status.in_(("pending", "running")))
                    .values(status="failed", error="run aborted")
                )
                _close_open_source_runs(session, rid, RunStatus.FAILED, "run aborted")
            raise

    # ------------------------------------------------------------------ stages

    def _stage_fetch(
        self, rid: uuid.UUID, selected: list[str] | None, fixture_loader: FixtureLoader | None
    ) -> list[_SourceOutcome]:
        self._set_stage(rid, "fetch", "running")
        with self._sessions() as session:
            enabled = {s.key: s for s in session.scalars(select(Source))}
            permissions = {k: s.permission_status for k, s in enabled.items()}
            boards = self._verified_boards(session, permissions)
            plans: list[tuple[SourceAdapter, list[BoardRef]]] = []
            outcomes: list[_SourceOutcome] = []
            for key, adapter in self._adapters.items():
                if selected and key not in selected:
                    continue
                outcome = _SourceOutcome(key, adapter.version, kind=adapter.kind.value)
                row = enabled.get(key)
                verdict = (
                    provider_verdict(row.permission_status, saas=self._saas)
                    if row is not None and fixture_loader is None
                    else ALLOWED  # fixtures fetch nothing, so permissions do not apply
                )
                if row is None or not row.enabled:
                    outcome.status, outcome.skip_reason = "skipped", "source disabled"
                elif not verdict.allowed:
                    outcome.status, outcome.skip_reason = (
                        "skipped",
                        f"not permitted: {verdict.reason}",
                    )
                elif isinstance(adapter, MaybeIdle) and (reason := adapter.idle()):
                    outcome.status, outcome.skip_reason = "skipped", reason
                elif adapter.kind == SourceKind.ATS and not boards.get(key) and not fixture_loader:
                    outcome.status = "skipped"
                    outcome.skip_reason = "no verified company boards in the catalog"
                elif fixture_loader is None and (reason := self._quota_block(session, adapter)):
                    outcome.status, outcome.skip_reason, outcome.rate_limited = (
                        "skipped",
                        reason,
                        True,
                    )
                else:
                    plans.append((adapter, boards.get(key, [])))
                outcomes.append(outcome)

        by_key = {o.key: o for o in outcomes}
        if fixture_loader is not None:
            for adapter, _ in plans:
                out = by_key[adapter.key]
                out.payloads = fixture_loader(adapter.key)
        else:
            plans = self._open_source_runs(rid, plans, by_key)
            asyncio.run(self._fetch_all(plans, by_key, beat=self._throttled_beat(rid)))
        self._heartbeat(rid)
        counts = {o.key: o.status if o.status != "attempted" else len(o.payloads) for o in outcomes}
        self._set_stage(rid, "fetch", "succeeded", {"payloads": counts})
        return outcomes

    async def _fetch_all(
        self,
        plans: list[tuple[SourceAdapter, list[BoardRef]]],
        by_key: dict[str, _SourceOutcome],
        beat: Callable[[], None] | None = None,
    ) -> None:
        semaphore = asyncio.Semaphore(self._concurrency)
        async with self._fetcher_factory() as fetcher:

            async def one(adapter: SourceAdapter, boards: list[BoardRef]) -> None:
                out = by_key[adapter.key]
                async with semaphore:
                    t0 = time.monotonic()
                    errors: list[str] = []
                    targets: list[list[BoardRef]] = (
                        [[b] for b in boards] if adapter.kind == SourceKind.ATS else [[]]
                    )
                    for target in targets:
                        board = out.boards.get(target[0]) if target else None
                        b0 = time.monotonic()
                        try:
                            pages = await adapter.fetch(fetcher, target)
                            out.payloads.extend(pages)
                            out.requests += 1
                            out.ok_boards.extend(target)
                            if board is not None:
                                board.ok, board.pages, board.http_status = True, len(pages), 200
                        except FetchError as exc:
                            out.requests += 1
                            status = exc.status if isinstance(exc, HTTPStatusError) else None
                            if status == 429:
                                out.rate_limited = True
                            label = target[0].board_token if target else adapter.key
                            errors.append(f"{label}: {exc.kind}: {redact(str(exc))}")
                            out.error_kind = exc.kind
                            if board is not None:
                                failure = fetch_failure(exc.kind, status)
                                board.status, board.error_kind = failure.status, failure.error_kind
                                board.http_status = status
                                board.error_detail = redact(str(exc))[:500]
                        if board is not None:
                            board.requests += 1
                            board.duration_ms = int((time.monotonic() - b0) * 1000)
                        if beat is not None:
                            beat()
                    out.duration_ms = int((time.monotonic() - t0) * 1000)
                    if errors:
                        out.error_detail = "; ".join(errors)[:2000]
                        if not out.payloads:
                            out.status = "failed"

            await asyncio.gather(*(one(a, b) for a, b in plans))

    def _stage_raw_store(self, rid: uuid.UUID, outcomes: list[_SourceOutcome]) -> None:
        self._set_stage(rid, "raw_store", "running")
        beat = self._throttled_beat(rid)
        stored = 0
        expires = _now() + self._raw_ttl
        with transaction(self._sessions) as session:
            for out in outcomes:
                for p in out.payloads:
                    beat()
                    digest = hashlib.sha256(p.body).hexdigest()
                    result = session.execute(
                        pg_insert(RawPayloadRow)
                        .values(
                            id=uuid.uuid4(),
                            source_key=p.source_key,
                            run_id=rid,
                            url=p.url,
                            fetched_at=p.fetched_at,
                            sha256=digest,
                            content_type=p.content_type,
                            body_gzip=gzip.compress(p.body),
                            size=len(p.body),
                            expires_at=expires,
                        )
                        .on_conflict_do_nothing(index_elements=["source_key", "sha256"])
                    )
                    stored += _rowcount(result)
            # Retention: drop expired raw payloads (spec §5.3).
            session.execute(delete(RawPayloadRow).where(RawPayloadRow.expires_at < _now()))
        self._set_stage(rid, "raw_store", "succeeded", {"stored_new": stored})

    def _stage_normalize(self, rid: uuid.UUID, outcomes: list[_SourceOutcome]) -> None:
        self._set_stage(rid, "normalize", "running")
        beat = self._throttled_beat(rid)
        for out in outcomes:
            adapter = self._adapters[out.key]
            for payload in out.payloads:
                beat()
                board = out.boards.get(payload.board) if payload.board else None
                try:
                    parsed = adapter.parse(payload)
                except Exception as exc:  # a bad payload must not abort the run
                    out.rejected.append(
                        RejectedRecord(out.key, None, f"parse error: {type(exc).__name__}")
                    )
                    out.error_kind = out.error_kind or "parse_error"
                    if board is not None:
                        board.parse_errors += 1
                    continue
                out.jobs.extend(parsed.jobs)
                out.job_boards.extend([payload.board] * len(parsed.jobs))
                out.rejected.extend(parsed.rejected)
                if board is not None:
                    board.valid += len(parsed.jobs)
                    board.rejected += len(parsed.rejected)
                    board.records += len(parsed.jobs) + len(parsed.rejected)
            if out.status == "attempted":
                out.status = "succeeded" if out.jobs else ("failed" if out.error_kind else "empty")
        counts = {o.key: {"normalized": len(o.jobs), "rejected": len(o.rejected)} for o in outcomes}
        self._set_stage(rid, "normalize", "succeeded", counts)

    def _stage_dedupe_persist(
        self, rid: uuid.UUID, outcomes: list[_SourceOutcome], *, is_fixture: bool
    ) -> None:
        self._set_stage(rid, "dedupe", "running")
        self._set_stage(rid, "persist", "running")
        beat = self._throttled_beat(rid)
        new_jobs = updated = merged = candidates = signals = skipped = 0
        keep = self._title_gate() if self._title_gate is not None else None
        for out in outcomes:
            for i, job in enumerate(out.jobs):
                if self._cancelled(rid):
                    break
                beat()
                with transaction(self._sessions) as session:
                    if keep is not None and not keep(job.title) and not _known(session, job):
                        skipped += 1
                        continue
                    result = _persist_job(session, rid, job, is_fixture=is_fixture)
                ref = out.job_boards[i] if i < len(out.job_boards) else None
                _count_job(out.boards.get(ref) if ref is not None else None, result)
                new_jobs += result.is_new
                updated += result.changed and not result.is_new
                merged += result.merged
                candidates += result.candidates
                signals += result.signal
                out.deduplicated += 0 if result.is_new else 1
                out.retained += 1
                if result.job_id is not None:
                    out.job_ids.append(result.job_id)
            self._heartbeat(rid)
            with transaction(self._sessions) as session:
                for fetch in out.boards.values():
                    write_job_counts(session, fetch)
        self._set_stage(
            rid,
            "dedupe",
            "succeeded",
            {"merged_cross_source": merged, "fuzzy_candidates": candidates},
        )
        self._set_stage(
            rid,
            "persist",
            "succeeded",
            {
                "new": new_jobs,
                "updated": updated,
                "discovery_signals": signals,
                "skipped_outside_roles": skipped,
            },
        )

    def _stage_verify(self, rid: uuid.UUID, outcomes: list[_SourceOutcome]) -> None:
        """Listing-based verification, plus ATS absence checks (spec §7)."""
        self._set_stage(rid, "verify", "running")
        now = _now()
        counts = self.verify_outcomes(rid, outcomes, now)
        self._set_stage(rid, "verify", "succeeded", {**counts, "stale": self._sweep_stale(now)})

    def verify_outcomes(
        self, rid: uuid.UUID | None, outcomes: list[_SourceOutcome], now: datetime
    ) -> dict[str, int]:
        """Mark listed jobs seen; close jobs absent from a complete board fetch (J-1/J-2)."""
        listed: dict[uuid.UUID, Verdict] = {}
        for out in outcomes:
            for jid in out.job_ids:
                verdict = from_listing(out.kind, out.key, now)
                best = listed.get(jid)
                if best is None or (
                    best.state != VerificationState.VERIFIED_OPEN
                    and verdict.state == VerificationState.VERIFIED_OPEN
                ):
                    listed[jid] = verdict
        changed = closed = absent = moved = 0
        with transaction(self._sessions) as session:
            code_writes_lifecycle(session)
            for jid, verdict in listed.items():
                job = session.get(Job, jid)
                if job is None:
                    continue
                job.last_listed_at = job.verification_checked_at = now
                if job.verification_state != verdict.state.value:
                    changed += 1
                    _record_check(session, job, rid, verdict, "listed")
                    job.verification_state = verdict.state.value
                moved += _move(job, FROM_VERIFICATION[verdict.state.value])
        # Absence: only for ATS boards fetched successfully and completely in this run.
        for out in outcomes:
            if out.kind != SourceKind.ATS.value or out.error_kind == "parse_error":
                continue  # a parse problem could make open jobs look absent
            for board in out.ok_boards:
                fetch = out.boards.get(board)
                if fetch is not None and fetch.status != RunStatus.SUCCEEDED:
                    continue  # J-1/J-2: only a complete, plausible fetch is absence evidence
                with transaction(self._sessions) as session:
                    code_writes_lifecycle(session, fetch.source_run_id if fetch else None)
                    missing = session.scalars(
                        select(Job)
                        .join(SourceJobIdentity, SourceJobIdentity.job_id == Job.id)
                        .where(
                            SourceJobIdentity.source_key == out.key,
                            Job.company_id == uuid.UUID(board.company_id),
                            Job.verification_state != "closed",
                            Job.id.not_in(list(listed) or [uuid.uuid4()]),
                        )
                        .with_for_update()
                    ).all()
                    if fetch is not None and missing:
                        fetch.absent = len(missing)
                        session.execute(
                            update(SourceRun)
                            .where(SourceRun.id == fetch.source_run_id)
                            .values(absent_jobs=len(missing))
                        )
                    for job in missing:
                        absent += 1
                        since = job.last_listed_at or job.first_seen_at
                        earlier = list(
                            session.scalars(
                                select(VerificationCheck.at).where(
                                    VerificationCheck.job_id == job.id,
                                    VerificationCheck.signal == "absent",
                                    VerificationCheck.at > since,
                                )
                            )
                        )
                        verdict = from_absence([*earlier, now], None)
                        _record_check(session, job, rid, verdict, "absent")
                        job.verification_checked_at = now
                        if job.verification_state != verdict.state.value:
                            changed += 1
                            job.verification_state = verdict.state.value
                        if verdict.state == VerificationState.CLOSED:
                            job.closed_at = now
                            closed += 1
                            moved += _move(
                                job,
                                Lifecycle.REMOVED_FROM_SOURCE,
                                outcome=FetchOutcome.SUCCEEDED,
                                evidence={
                                    "kind": "absent_from_source",
                                    "at": now.isoformat(),
                                    "source_run_id": str(fetch.source_run_id) if fetch else None,
                                    "detail": verdict.evidence,
                                },
                            )
        return {
            "listed": len(listed),
            "absent_from_board": absent,
            "state_changes": changed,
            "closed": closed,
            "lifecycle_changes": moved,
        }

    def _stage_evaluate(self, rid: uuid.UUID, outcomes: list[_SourceOutcome]) -> None:
        if self._evaluation is None:
            for stage in ("eligibility", "score"):
                self._set_stage(rid, stage, "skipped", {"reason": "evaluation not configured"})
            return
        self._set_stage(rid, "eligibility", "running")
        self._set_stage(rid, "score", "running")
        ids = [jid for out in outcomes for jid in out.job_ids]
        counts = self._evaluation.evaluate_ids(ids, beat=self._throttled_beat(rid))
        self._set_stage(rid, "eligibility", "succeeded", counts)
        self._set_stage(rid, "score", "succeeded", {"scored": sum(counts.values())})
        self._heartbeat(rid)

    def _stage_export(self, rid: uuid.UUID) -> None:
        if self._export_hook is None:
            self._set_stage(rid, "export", "skipped", {"reason": "automatic export disabled"})
            return
        self._set_stage(rid, "export", "running")
        try:
            counts = self._export_hook(str(rid))
        except Exception as exc:  # an export problem must not fail the run
            self._set_stage(
                rid, "export", "failed", {"error": redact(f"{type(exc).__name__}: {exc}")[:500]}
            )
            return
        self._set_stage(rid, "export", "succeeded", counts)

    # ----------------------------------------------------------------- helpers

    def _finish(
        self,
        rid: uuid.UUID,
        outcomes: list[_SourceOutcome],
        started: float,
        *,
        cancelled: bool = False,
    ) -> RunView:
        with transaction(self._sessions) as session:
            for out in outcomes:
                session.add(
                    RunSource(
                        run_id=rid,
                        source_key=out.key,
                        adapter_version=out.adapter_version,
                        status=out.status if out.status != "attempted" else "failed",
                        fetched=len(out.payloads),
                        normalized=len(out.jobs),
                        rejected=len(out.rejected),
                        deduplicated=out.deduplicated,
                        retained=out.retained,
                        duration_ms=out.duration_ms,
                        requests=out.requests,
                        rate_limited=out.rate_limited,
                        error_kind=out.error_kind,
                        error_detail=out.error_detail,
                        skip_reason=out.skip_reason,
                        rejection_reasons=_rejection_summary(out.rejected),
                    )
                )
                source = session.get(Source, out.key)
                if source is not None and out.status in ("succeeded", "empty"):
                    source.last_success_at = _now()
                    source.consecutive_failures = 0
                    source.health = "ok" if not out.error_detail else "degraded"
                elif source is not None and out.status == "failed":
                    source.consecutive_failures += 1
                    source.health = (
                        "failing" if source.consecutive_failures >= FAILING_AFTER else "degraded"
                    )
            run = session.get(Run, rid)
            if run is None:
                raise NotFoundError("run disappeared during execution")
            attempted = [o for o in outcomes if o.status != "skipped"]
            failed = [o for o in attempted if o.status == "failed"]
            degraded = [o for o in attempted if o.status != "failed" and o.error_detail]
            if cancelled or run.cancel_requested:
                run.status = "cancelled"
                _close_open_source_runs(session, rid, RunStatus.CANCELLED, None)
            elif attempted and len(failed) == len(attempted):
                run.status = "failed"
            elif failed or degraded:
                run.status = "partial"
            else:
                run.status = "succeeded"
            run.finished_at = _now()
            run.totals = {
                "sources_attempted": len(attempted),
                "sources_failed": len(failed),
                "sources_degraded": len(degraded),
                "sources_skipped": len(outcomes) - len(attempted),
                "fetched_payloads": sum(len(o.payloads) for o in outcomes),
                "normalized": sum(len(o.jobs) for o in outcomes),
                "rejected": sum(len(o.rejected) for o in outcomes),
                "retained": sum(o.retained for o in outcomes),
                "duration_ms": int((time.monotonic() - started) * 1000),
            }
            if failed or degraded:
                run.error_summary = "; ".join(
                    f"{o.key}: {o.error_kind}" for o in [*failed, *degraded]
                )[:2000]
            session.execute(
                update(RunStage)
                .where(RunStage.run_id == rid, RunStage.stage == "complete")
                .values(
                    status="succeeded", started_at=_now(), finished_at=_now(), counts=run.totals
                )
            )
        return self.get_run(str(rid))

    # ------------------------------------------------------------ source runs

    def _open_source_runs(
        self,
        rid: uuid.UUID,
        plans: list[tuple[SourceAdapter, list[BoardRef]]],
        by_key: dict[str, _SourceOutcome],
    ) -> list[tuple[SourceAdapter, list[BoardRef]]]:
        """Start a ``source_run`` per catalog board; skip a board another run is collecting."""
        kept: list[tuple[SourceAdapter, list[BoardRef]]] = []
        with transaction(self._sessions) as session:
            for adapter, boards in plans:
                out = by_key[adapter.key]
                mine: list[BoardRef] = []
                for board in boards:
                    if board.source_id is None:
                        mine.append(board)
                        continue
                    row_id = session.scalar(
                        pg_insert(SourceRun)
                        .values(
                            employer_source_id=uuid.UUID(board.source_id),
                            run_id=rid,
                            status=RunStatus.RUNNING.value,
                            adapter_version=adapter.version[:20],
                        )
                        .on_conflict_do_nothing(
                            index_elements=["employer_source_id"],
                            index_where=text(SOURCE_RUN_ACTIVE_PREDICATE),
                        )
                        .returning(SourceRun.id)
                    )
                    if row_id is None:  # ux_source_run_active: already being collected
                        continue
                    out.boards[board] = _BoardFetch(row_id)
                    mine.append(board)
                if mine or not boards:
                    kept.append((adapter, mine))
                elif adapter.kind == SourceKind.ATS:
                    out.status = "skipped"
                    out.skip_reason = "every board is already being collected by another run"
        return kept

    def _settle_source_runs(self, outcomes: list[_SourceOutcome]) -> None:
        """Close each board's ``source_run`` (J-1/J-2) and move the board's health."""
        now = _now()
        with transaction(self._sessions) as session:
            for out in outcomes:
                for ref, fetch in out.boards.items():
                    board = session.get(CompanyBoard, uuid.UUID(ref.source_id or ""))
                    if board is None:
                        continue
                    previous = self._previous_count(session, board)
                    if fetch.ok:
                        verdict = settle(
                            records=fetch.records,
                            rejected=fetch.rejected,
                            parse_errors=fetch.parse_errors,
                            previous=previous,
                        )
                        fetch.status, fetch.error_kind = verdict.status, verdict.error_kind
                    session.execute(
                        update(SourceRun)
                        .where(SourceRun.id == fetch.source_run_id)
                        .values(
                            status=fetch.status.value,
                            finished_at=now,
                            pages_fetched=fetch.pages,
                            requests=fetch.requests,
                            fetched=fetch.records,
                            valid=fetch.valid,
                            rejected=fetch.rejected,
                            previous_count=previous,
                            http_status_last=fetch.http_status,
                            error_kind=fetch.error_kind,
                            error_detail=fetch.error_detail,
                            duration_ms=fetch.duration_ms,
                        )
                    )
                    board.last_attempt_at = now
                    board.next_due_at = now + timedelta(minutes=board.refresh_minutes)
                    if fetch.status in (RunStatus.SUCCEEDED, RunStatus.PARTIAL):
                        board.last_success_at = now
                        board.parser_version = out.adapter_version[:20]
                    if fetch.status == RunStatus.SUCCEEDED:
                        board.last_complete_success_at = now
                        board.last_good_run_id = fetch.source_run_id
                        board.last_job_count = fetch.records
                    change = next_health(board.health, board.consecutive_failures, fetch.status)
                    board.health = change.health.value
                    board.consecutive_failures = change.consecutive_failures
                    if fetch.error_kind == GONE:
                        self._set_aside_if_gone(session, board, fetch.source_run_id, now)
                    if change.event is not None:
                        session.add(
                            SourceHealthEvent(
                                employer_source_id=board.id,
                                provider_key=board.ats,
                                kind=change.event,
                                source_run_id=fetch.source_run_id,
                                detail={
                                    "status": fetch.status.value,
                                    "error_kind": fetch.error_kind,
                                    "jobs": fetch.records,
                                    "previous": previous,
                                    "consecutive_failures": change.consecutive_failures,
                                },
                            )
                        )

    @staticmethod
    def _set_aside_if_gone(
        session: Session, board: CompanyBoard, source_run_id: uuid.UUID, now: datetime
    ) -> None:
        """Stop asking for a board its system says no longer exists. Failed verification
        pauses it (trigger of 0015); a company search that finds it again brings it back."""
        history = session.execute(
            select(SourceRun.error_kind, SourceRun.started_at)
            .where(
                SourceRun.employer_source_id == board.id,
                SourceRun.status.not_in(
                    [RunStatus.QUEUED, RunStatus.RUNNING, RunStatus.CANCELLED, RunStatus.SKIPPED]
                ),
            )
            .order_by(SourceRun.started_at.desc())
            .limit(100)
        ).all()
        if not board_is_gone([(kind, at) for kind, at in history], now):
            return
        # When no board of this system answers, the system is in trouble, not this board.
        others = session.scalar(
            select(func.count()).where(
                CompanyBoard.ats == board.ats,
                CompanyBoard.id != board.id,
                CompanyBoard.last_success_at > now - OTHERS_ANSWERED,
            )
        )
        if not others:
            return
        board.verification_status = "failed"
        board.last_error = "The job board no longer exists at this address (HTTP 404)."
        board.last_probe_http = 404
        session.add(
            SourceHealthEvent(
                employer_source_id=board.id,
                provider_key=board.ats,
                kind="paused",
                source_run_id=source_run_id,
                detail={"reason": "board_gone", "error_kind": GONE},
            )
        )

    def sweep_stale(self, now: datetime) -> int:
        return self._sweep_stale(now)

    def _sweep_stale(self, now: datetime) -> int:
        """Open jobs of boards with no complete fetch for 2 × refresh become ``stale``.

        Only collection trouble makes a job stale (CANONICAL §3): a board that fetched
        completely in the window lists or proves absent its jobs itself. A board with no
        source run yet has no evidence either way and is left alone.
        """
        stale = 0
        with transaction(self._sessions) as session:
            code_writes_lifecycle(session)
            first_run = (
                select(func.min(SourceRun.started_at))
                .where(SourceRun.employer_source_id == CompanyBoard.id)
                .scalar_subquery()
            )
            boards = session.execute(
                select(
                    CompanyBoard.ats,
                    CompanyBoard.company_id,
                    CompanyBoard.refresh_minutes,
                    func.coalesce(CompanyBoard.last_complete_success_at, first_run),
                ).where(CompanyBoard.status.in_(COLLECTABLE_STATUSES))
            ).all()
            for ats, company_id, refresh, since in boards:
                window = timedelta(minutes=2 * refresh)
                if since is None or now - since < window:
                    continue
                jobs = session.scalars(
                    select(Job)
                    .join(SourceJobIdentity, SourceJobIdentity.job_id == Job.id)
                    .where(
                        SourceJobIdentity.source_key == ats,
                        Job.company_id == company_id,
                        Job.lifecycle_status.in_([s.value for s in OPEN]),
                        func.coalesce(Job.last_listed_at, Job.first_seen_at) < now - window,
                    )
                    .with_for_update(of=Job)
                ).unique()
                stale += sum(_move(job, Lifecycle.STALE) for job in jobs)
        return stale

    @staticmethod
    def _previous_count(session: Session, board: CompanyBoard) -> int | None:
        """J-2 baseline: the last complete fetch, else the count discovery recorded."""
        last = session.scalar(
            select(SourceRun.fetched)
            .where(
                SourceRun.employer_source_id == board.id,
                SourceRun.status == RunStatus.SUCCEEDED.value,
            )
            .order_by(SourceRun.started_at.desc())
            .limit(1)
        )
        return last if last is not None else board.last_job_count

    def _verified_boards(
        self, session: Session, permissions: dict[str, str] | None = None
    ) -> dict[str, list[BoardRef]]:
        """Boards to collect: an operational source (SourcePolicy) of a followed company."""
        if permissions is None:
            permissions = dict(session.execute(select(Source.key, Source.permission_status)).all())
        rows = session.execute(
            select(
                CompanyBoard.id,
                CompanyBoard.ats,
                CompanyBoard.board_token,
                Company.id,
                Company.name,
                CompanyBoard.status,
                CompanyBoard.permission_status,
            )
            .join(Company, Company.id == CompanyBoard.company_id)
            .where(
                CompanyBoard.status.in_(COLLECTABLE_STATUSES),
                Company.status.in_(("approved", "priority", "watch")),
            )
            .order_by(Company.name)
        )
        boards: dict[str, list[BoardRef]] = {}
        for source_id, ats, token, company_id, name, status, permission in rows:
            provider = permissions.get(ats, "unknown")
            if source_verdict(provider, status, permission, saas=self._saas).allowed:
                boards.setdefault(ats, []).append(
                    BoardRef(str(company_id), name, token, str(source_id))
                )
        return boards

    def _quota_block(self, session: Session, adapter: SourceAdapter) -> str | None:
        cap = adapter.rate_policy.max_fetches_per_24h
        if cap is None:
            return None
        used = (
            session.scalar(
                select(func.count())
                .select_from(RunSource)
                .where(
                    RunSource.source_key == adapter.key,
                    RunSource.requests > 0,
                    RunSource.started_at > _now() - timedelta(hours=24),
                )
            )
            or 0
        )
        if used >= cap:
            return f"daily cap reached ({used}/{cap} fetches in 24 h, source terms)"
        return None

    def _set_stage(
        self, rid: uuid.UUID, stage: str, status: str, counts: dict[str, Any] | None = None
    ) -> None:
        values: dict[str, Any] = {"status": status}
        if status == "running":
            values["started_at"] = _now()
        else:
            values["finished_at"] = _now()
        if counts is not None:
            values["counts"] = counts
        with transaction(self._sessions) as session:
            session.execute(
                update(RunStage)
                .where(RunStage.run_id == rid, RunStage.stage == stage)
                .values(**values)
            )

    def _throttled_beat(self, rid: uuid.UUID, every_s: float = 60.0) -> Callable[[], None]:
        """A heartbeat for long stages, written at most once per ``every_s`` seconds."""
        last = [time.monotonic()]

        def beat() -> None:
            if time.monotonic() - last[0] >= every_s:
                last[0] = time.monotonic()
                self._heartbeat(rid)

        return beat

    def _heartbeat(self, rid: uuid.UUID) -> None:
        with transaction(self._sessions) as session:
            session.execute(update(Run).where(Run.id == rid).values(heartbeat_at=_now()))

    def _cancelled(self, rid: uuid.UUID) -> bool:
        with self._sessions() as session:
            return bool(session.scalar(select(Run.cancel_requested).where(Run.id == rid)))

    # ------------------------------------------------------------------- reads

    def get_run(self, run_id: str) -> RunView:
        with self._sessions() as session:
            run = session.get(Run, _uuid(run_id))
            if run is None:
                raise NotFoundError("run not found")
            stages = session.scalars(
                select(RunStage).where(RunStage.run_id == run.id).order_by(RunStage.seq)
            )
            sources = session.scalars(
                select(RunSource).where(RunSource.run_id == run.id).order_by(RunSource.source_key)
            )
            return RunView(
                id=str(run.id),
                status=run.status,
                trigger=run.trigger,
                is_fixture=run.is_fixture,
                created_at=run.created_at,
                started_at=run.started_at,
                finished_at=run.finished_at,
                totals=dict(run.totals),
                error_summary=run.error_summary,
                kind=run.kind,
                schedule_id=str(run.schedule_id) if run.schedule_id else None,
                stages=[(s.stage, s.status, dict(s.counts)) for s in stages],
                sources=[
                    RunSourceView(
                        s.source_key,
                        s.status,
                        s.fetched,
                        s.normalized,
                        s.rejected,
                        s.deduplicated,
                        s.retained,
                        s.duration_ms,
                        s.requests,
                        s.error_kind,
                        s.error_detail,
                        s.skip_reason,
                    )
                    for s in sources
                ],
            )

    def resolve_job(self, ref: str) -> str:
        return refs.resolve(self._sessions, Job, ref, "job")

    def resolve_run(self, ref: str) -> str:
        return refs.resolve(self._sessions, Run, ref, "run")

    def next_queued(self) -> str | None:
        """The oldest queued live pipeline run (fixture runs are executed by their caller)."""
        with self._sessions() as session:
            rid = session.scalar(
                select(Run.id)
                .where(Run.status == "queued", Run.kind == "pipeline", Run.is_fixture.is_(False))
                .order_by(Run.created_at)
                .limit(1)
            )
            return str(rid) if rid else None

    def last_signs(self) -> dict[str, datetime]:
        """The last sign of life of every active run, searches for companies included."""
        with self._sessions() as session:
            rows = session.execute(
                select(Run.id, _LAST_SIGN).where(Run.status.in_(("running", "cancelling")))
            )
            return {str(rid): at for rid, at in rows}

    def recover_stale(
        self,
        stale_after: timedelta = timedelta(minutes=15),
        *,
        reason: str = "interrupted: the server stopped while this run was active",
        only: Mapping[str, datetime] | None = None,
    ) -> int:
        """Mark runs whose process died (no heartbeat) as failed, so new runs can start.

        ``only`` limits this to these runs, each while its last sign of life is still the
        one given: a run that beat in the meantime is alive."""
        cutoff = _now() - stale_after
        with transaction(self._sessions) as session:
            rows = list(
                session.scalars(
                    select(Run)
                    .where(
                        Run.status.in_(("running", "cancelling")),
                        cutoff > _LAST_SIGN,
                    )
                    .with_for_update(key_share=True)  # a long step may hold a key lock
                )
            )
            if only is not None:
                rows = [
                    r
                    for r in rows
                    if only.get(str(r.id)) == (r.heartbeat_at or r.started_at or r.created_at)
                ]
            for run in rows:
                run.status = "failed"
                run.finished_at = _now()
                run.error_summary = reason
                _close_open_source_runs(session, run.id, RunStatus.FAILED, "run interrupted")
                session.execute(
                    update(RunStage)
                    .where(RunStage.run_id == run.id, RunStage.status.in_(("pending", "running")))
                    .values(status="failed", error="run interrupted")
                )
            return len(rows)

    def list_runs(self, limit: int = 20) -> list[RunView]:
        limit = max(1, min(limit, 200))
        with self._sessions() as session:
            ids = session.scalars(select(Run.id).order_by(Run.created_at.desc()).limit(limit))
            return [self.get_run(str(i)) for i in ids]

    def list_jobs(
        self,
        limit: int = 50,
        *,
        include_fixtures: bool = False,
        eligibility: Sequence[str] | None = None,
        sort: str = "recent",
        filters: JobFilters | None = None,
    ) -> list[JobView]:
        """Jobs, best first. Each job is its own entry: the v1 company-and-title
        grouping is retired (M4.5, TC-DEDUP-08); postings of one job that were merged
        by a deterministic key show as ``also_posted``."""
        limit = max(1, min(limit, 500))
        if sort not in ("recent", "priority"):
            raise ValidationFailedError("sort must be 'recent' or 'priority'")
        allowed = {"eligible", "uncertain", "rejected", "unevaluated"}
        if eligibility and not set(eligibility) <= allowed:
            raise ValidationFailedError(f"eligibility must be from: {', '.join(sorted(allowed))}")
        f = filters or JobFilters()
        f.validate()
        with self._sessions() as session:
            elig, source, salary = _effective(session, self._new_match)
            score, band = effective_score(self._new_match)
            query = _with_verdicts(
                session,
                select(Job, Company.name, Application.status, elig, source, salary, score, band)
                .join(Company, Company.id == Job.company_id)
                .outerjoin(Application, _my_application(session))
                .limit(limit),
                self._new_match,
            )
            if sort == "priority":
                query = query.order_by(score.desc().nulls_last(), Job.first_seen_at.desc())
            else:
                query = query.order_by(Job.first_seen_at.desc())
            if not include_fixtures:
                query = query.where(Job.is_fixture.is_(False))
            # A reviewed duplicate is hidden unless this person tracks it (M5.4c).
            query = query.where(or_(Job.merged_into_id.is_(None), Application.id.is_not(None)))
            if eligibility:
                query = query.where(elig.in_(list(eligibility)))
            query = _apply_filters(query, f, datetime.now(UTC), score)
            rows = list(session.execute(query))
            extra = _also_posted(session, [r[0].id for r in rows])
        return [
            replace(
                _job_view(j, name, status),
                also_posted=extra.get(j.id, 0),
                eligibility=e,
                eligibility_source=src,
                salary_status=sal,
                priority=None if pts is None else float(pts),
                band=band_name,
            )
            for j, name, status, e, src, sal, pts, band_name in rows
        ]

    def job_counts(self, since: datetime | None = None) -> JobCounts:
        """Counts for the Discover quick views (one per job, like the list)."""
        cutoff = since or (datetime.now(UTC) - timedelta(hours=48))
        with self._sessions() as session:
            elig, _source, _salary = _effective(session, self._new_match)
            rows = session.execute(
                _with_verdicts(
                    session,
                    select(
                        Job.company_id,
                        Job.normalized_title,
                        elig,
                        Job.first_seen_at,
                        Application.status,
                    )
                    .outerjoin(Application, _my_application(session))
                    .where(Job.is_fixture.is_(False), elig.in_(["eligible", "uncertain"]))
                    .where(or_(Job.merged_into_id.is_(None), Application.id.is_not(None))),
                    self._new_match,
                )
            ).all()
        top = new = review = saved = total = 0
        for _company_id, _title, verdict, first_seen, status in rows:
            total += 1
            untouched = status in (None, "new")
            if verdict == "eligible" and untouched:
                top += 1
            if verdict == "uncertain" and untouched:
                review += 1
            if status == "shortlisted":
                saved += 1
            if first_seen >= cutoff and status not in ("skipped",):
                new += 1
        return JobCounts(top=top, new=new, review=review, saved=saved, all=total)

    def get_posting(self, job_id: str) -> JobPostingView:
        try:
            key = uuid.UUID(job_id)
        except ValueError as exc:
            raise NotFoundError("job not found") from exc
        with self._sessions() as session:
            j = session.get(Job, key)
            if j is None:
                raise NotFoundError("job not found")
            return JobPostingView(
                description=j.description_text or "",
                tags=list(j.tags or []),
                department=j.department,
                employment_type=j.employment_type,
                seniority=j.seniority,
                experience_min=None if j.experience_min is None else float(j.experience_min),
                experience_max=None if j.experience_max is None else float(j.experience_max),
                experience_evidence=j.experience_evidence,
                last_seen_at=j.last_seen_at,
                closed_at=j.closed_at,
            )

    def get_job(self, job_id: str) -> JobView:
        try:
            key = uuid.UUID(job_id)
        except ValueError as exc:
            raise NotFoundError("job not found") from exc
        with self._sessions() as session:
            elig, source, salary = _effective(session, self._new_match)
            score, band = effective_score(self._new_match)
            row = session.execute(
                _with_verdicts(
                    session,
                    select(Job, Company.name, Application.status, elig, source, salary, score, band)
                    .join(Company, Company.id == Job.company_id)
                    .outerjoin(Application, _my_application(session))
                    .where(Job.id == key),
                    self._new_match,
                )
            ).first()
            if row is None:
                raise NotFoundError("job not found")
            j = row[0]
            return replace(
                _job_view(j, row[1], row[2]),
                also_posted=_also_posted(session, [j.id]).get(j.id, 0),
                eligibility=row[3],
                eligibility_source=row[4],
                salary_status=row[5],
                priority=None if row[6] is None else float(row[6]),
                band=row[7],
            )


# The matching's verdicts as the list's words (JR-P1-01): "likely eligible" (only work
# authorisation unconfirmed) counts as eligible; "unknown" is what needs your review.
MATCH_TO_LIST = {
    "eligible": "eligible",
    "likely_eligible": "eligible",
    "unknown": "uncertain",
    "ineligible": "rejected",
}
OVERRIDE_TO_LIST = {"eligible": "eligible", "ineligible": "rejected"}


def _effective(session: Session, new_match: bool) -> tuple[Any, Any, Any]:
    """SQL expressions for a job's eligibility as lists show it, who decided it, and its
    salary status. Your own verdict wins, then the matching (when it is the source),
    then the old evaluator."""
    mine_override = JobEligibilityOverride.verdict
    has_match = and_(JobMatch.job_id.is_not(None), JobMatch.scoring_version != "none")
    whens: list[Any] = [(mine_override == k, literal(v)) for k, v in OVERRIDE_TO_LIST.items()]
    sources: list[Any] = [(mine_override.is_not(None), literal("you"))]
    if new_match:
        whens += [(and_(has_match, JobMatch.eligibility == k), literal(v))
                  for k, v in MATCH_TO_LIST.items()]  # fmt: skip
        sources.append((has_match, literal("matching")))
    elig = case(*whens, else_=Job.eligibility).label("effective_eligibility")
    source = case(*sources, else_=literal("v1")).label("eligibility_source")
    salary = (case((has_match, JobMatch.salary_status), else_=None) if new_match else null()).label(
        "salary_status"
    )
    return elig, source, salary


def effective_score(new_match: bool) -> tuple[Any, Any]:
    """SQL expressions for a job's match score (0-100) and its band, as every list,
    filter, alert and export shows them (JR-P2-04 step 1: one score everywhere). Use
    with ``_with_verdicts``.

    With the per-user matching as the source, a job it has not scored yet has no score:
    the old evaluator's number is on another scale, so mixing the two in one ranked
    list would misplace the job. For the same reason a ``job_match`` row that the old
    evaluator mirrored (version ``2.x``) does not count; the matching's versions start
    with ``m``. ``JR_MATCH_SOURCE=v1`` brings the old number back."""
    if not new_match:
        return Job.priority.label("match_score"), null().label("match_band")
    has_match = JobMatch.scoring_version.startswith("m")
    return (
        case((has_match, JobMatch.rank_score), else_=None).label("match_score"),
        case((has_match, JobMatch.band), else_=None).label("match_band"),
    )


def _with_verdicts(session: Session, query: Any, new_match: bool) -> Any:
    query = query.outerjoin(
        JobEligibilityOverride,
        and_(
            JobEligibilityOverride.job_id == Job.id,
            owned_by_scope(session, JobEligibilityOverride.user_id),
        ),
    )
    if new_match:
        query = query.outerjoin(
            JobMatch, and_(JobMatch.job_id == Job.id, owned_by_scope(session, JobMatch.user_id))
        )
    return query


def _also_posted(session: Session, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """EB-074: how many more postings were merged into each job by a deterministic key."""
    if not ids:
        return {}
    rows = session.execute(
        select(SourceJobIdentity.job_id, func.count())
        .where(SourceJobIdentity.job_id.in_(list(ids)))
        .group_by(SourceJobIdentity.job_id)
    ).all()
    return {jid: max(0, n - 1) for jid, n in rows}


def _job_view(j: Job, company: str, status: str | None = None) -> JobView:
    return JobView(
        str(j.id),
        j.title,
        company,
        list(j.locations),
        j.remote_type,
        j.posted_at,
        j.posted_at_kind,
        j.first_seen_at,
        list(j.sources),
        j.canonical_url,
        j.apply_url,
        dict(j.salary),
        j.is_fixture,
        j.eligibility,
        None if j.priority is None else float(j.priority),
        j.india_eligibility,
        j.location_tier,
        j.verification_state,
        application_status=status,
        experience_min=None if j.experience_min is None else float(j.experience_min),
        experience_max=None if j.experience_max is None else float(j.experience_max),
        seniority=j.seniority,
        employment_type=j.employment_type,
        lifecycle_status=j.lifecycle_status,
    )


# Location-fit groups shown in the UI, as location tiers (domain/eligibility.py).
LOCATION_GROUPS: dict[str, tuple[int, ...]] = {
    "remote_india": (1, 2),
    "noida": (3,),
    "ncr": (4, 5),
    "india": (6,),
    "abroad": (7,),
}
REMOTE_TYPES = frozenset({"remote", "hybrid", "onsite", "unknown"})
TRACKER_STATUSES = frozenset(
    {
        "new", "shortlisted", "applied", "assessment", "interview", "offer", "rejected",
        "skipped", "withdrawn", "closed", "follow_up_due", "no_response",
    }
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class JobFilters:
    """Optional list filters from the web UI. Every field narrows the list."""

    remote_types: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()  # LOCATION_GROUPS keys, plus "unknown"
    posted_within_days: int | None = None
    first_seen_after: datetime | None = None
    min_priority: float | None = None
    sources: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()  # tracker statuses; "untracked" = no application
    exclude_statuses: tuple[str, ...] = ()
    company_id: str | None = None

    def validate(self) -> None:
        if self.company_id is not None:
            try:
                uuid.UUID(self.company_id)
            except ValueError as exc:
                raise ValidationFailedError("company_id must be a UUID") from exc
        if not set(self.remote_types) <= REMOTE_TYPES:
            raise ValidationFailedError("remote_type must be remote, hybrid, onsite or unknown")
        if not set(self.locations) <= {*LOCATION_GROUPS, "unknown"}:
            groups = ", ".join([*LOCATION_GROUPS, "unknown"])
            raise ValidationFailedError(f"location must be from: {groups}")
        for value in (*self.statuses, *self.exclude_statuses):
            if value != "untracked" and value not in TRACKER_STATUSES:
                raise ValidationFailedError(f"unknown status filter: {value}")
        if self.posted_within_days is not None and not 1 <= self.posted_within_days <= 365:
            raise ValidationFailedError("posted_within_days must be 1 to 365")
        if self.min_priority is not None and not 0 <= self.min_priority <= 100:
            raise ValidationFailedError("min_priority must be 0 to 100")
        if self.first_seen_after is not None and self.first_seen_after.tzinfo is None:
            raise ValidationFailedError("first_seen_after must include a timezone")


def _apply_filters(query: Any, f: JobFilters, now: datetime, score: Any) -> Any:
    if f.company_id:
        query = query.where(Job.company_id == uuid.UUID(f.company_id))
    if f.remote_types:
        query = query.where(Job.remote_type.in_(list(f.remote_types)))
    if f.locations:
        tiers = [t for key in f.locations if key != "unknown" for t in LOCATION_GROUPS[key]]
        clauses: list[ColumnElement[bool]] = [Job.location_tier.in_(tiers)] if tiers else []
        if "unknown" in f.locations:
            clauses.append(Job.location_tier.is_(None))
        query = query.where(or_(*clauses))
    if f.posted_within_days is not None:
        cutoff = now - timedelta(days=f.posted_within_days)
        # A job with no posted date counts from when JobRadar first saw it.
        query = query.where(func.coalesce(Job.posted_at, Job.first_seen_at) >= cutoff)
    if f.first_seen_after is not None:
        query = query.where(Job.first_seen_at >= f.first_seen_after)
    if f.min_priority is not None:
        query = query.where(score >= f.min_priority)
    if f.sources:
        query = query.where(Job.sources.overlap(list(f.sources)))
    if f.statuses:
        named = [s for s in f.statuses if s != "untracked"]
        status_clauses: list[ColumnElement[bool]] = [Application.status.in_(named)] if named else []
        if "untracked" in f.statuses:
            status_clauses.append(Application.status.is_(None))
            status_clauses.append(Application.status == "new")
        query = query.where(or_(*status_clauses))
    if f.exclude_statuses:
        named = [s for s in f.exclude_statuses if s != "untracked"]
        if named:
            query = query.where(or_(Application.status.is_(None), Application.status.not_in(named)))
        if "untracked" in f.exclude_statuses:
            query = query.where(Application.status.is_not(None), Application.status != "new")
    return query


# --------------------------------------------------------------------- persist


@dataclass(slots=True)
class _PersistResult:
    is_new: bool = False
    changed: bool = False
    merged: bool = False
    candidates: int = 0
    signal: bool = False
    job_id: uuid.UUID | None = None


def dedupe_url(job: NormalizedJob) -> str:
    """URL used for the cross-source canonical key.

    An aggregator's apply link is used only when it is a specific job on a known ATS
    (for example a Greenhouse job URL). Generic links such as a company homepage would
    merge unrelated jobs, so in that case the source's own posting URL is used.
    """
    if job.apply_url and job.apply_url != job.url:
        board = detect_ats(job.apply_url)
        path_depth = len([s for s in job.apply_url.split("?")[0].split("/")[3:] if s])
        if board is not None and path_depth >= 2:
            return job.apply_url
    return job.url


def _known(session: Session, nj: NormalizedJob) -> bool:
    """Whether this source posting is already stored (it keeps updating when gated)."""
    return session.get(SourceJobIdentity, (nj.source_key, nj.source_job_id)) is not None


def _persist_job(
    session: Session, rid: uuid.UUID | None, nj: NormalizedJob, *, is_fixture: bool
) -> _PersistResult:
    res = _PersistResult()
    now = _now()
    key_url = dedupe_url(nj)
    c_hash = url_hash(key_url)
    content_hash = nj.content_hash()
    fields = nj.to_fields()

    identity = session.get(SourceJobIdentity, (nj.source_key, nj.source_job_id))
    job: Job | None = session.get(Job, identity.job_id, with_for_update=True) if identity else None
    if job is None:
        job = session.scalar(select(Job).where(Job.canonical_url_hash == c_hash).with_for_update())
        if job is not None:
            res.merged = nj.source_key not in job.sources
    company = company_for(session, nj.company_name, nj.source_key)

    if job is None:
        job = Job(
            company_id=company.id,
            title=nj.title,
            normalized_title=normalize_title(nj.title),
            canonical_url=canonical_url(key_url),
            canonical_url_hash=c_hash,
            sources=[nj.source_key],
            is_fixture=is_fixture,
            **_mutable_fields(nj),
        )
        session.add(job)
        session.flush()
        res.is_new = res.changed = True
        res.candidates = _fuzzy_candidates(session, job, company.normalized_name)
    else:
        job.last_seen_at = now
        if nj.source_key not in job.sources:
            job.sources = [*job.sources, nj.source_key]
        latest = session.scalar(
            select(SourceObservation.content_hash)
            .where(
                SourceObservation.source_key == nj.source_key,
                SourceObservation.source_job_id == nj.source_job_id,
            )
            .order_by(SourceObservation.last_seen_at.desc())
            .limit(1)
        )
        if latest is not None and latest != content_hash and job.sources[0] == nj.source_key:
            for name, value in _mutable_fields(nj).items():
                setattr(job, name, value)
            job.title, job.normalized_title = nj.title, normalize_title(nj.title)
            res.changed = True
        job.closed_at = None

    if identity is None:
        session.execute(
            pg_insert(SourceJobIdentity)
            .values(source_key=nj.source_key, source_job_id=nj.source_job_id, job_id=job.id)
            .on_conflict_do_nothing()
        )
    session.execute(
        pg_insert(SourceObservation)
        .values(
            id=uuid.uuid4(),
            job_id=job.id,
            source_key=nj.source_key,
            source_job_id=nj.source_job_id,
            run_id=rid,
            url=nj.url,
            content_hash=content_hash,
            fields=fields,
        )
        .on_conflict_do_update(
            index_elements=["source_key", "source_job_id", "content_hash"],
            set_={"last_seen_at": now, "run_id": rid},
        )
    )
    if rid is not None:
        session.execute(
            pg_insert(RunJob)
            .values(run_id=rid, job_id=job.id, is_new=res.is_new, changed=res.changed)
            .on_conflict_do_nothing()
        )
    if res.changed:
        session.flush()
        write_compensation(session, job)
        write_geo(session, job)
        write_roles(session, job)
    res.job_id = job.id
    res.signal = _discovery_signal(session, rid, nj, job.id)
    return res


def _mutable_fields(nj: NormalizedJob) -> dict[str, Any]:
    fields = nj.to_fields()
    return {
        "apply_url": nj.apply_url,
        "remote_type": nj.remote_type.value,
        "allowed_regions": list(nj.allowed_regions),
        "eligibility_evidence": {"items": fields["eligibility_evidence"]},
        "locations": list(nj.locations),
        "posted_at": nj.posted_at,
        "posted_at_kind": nj.posted_at_kind.value,
        "salary": fields["salary"],
        "employment_type": (nj.employment_type or "")[:60] or None,
        "department": (nj.department or "")[:200] or None,
        "tags": list(nj.tags),
        "description_text": nj.description_text,
        "description_sha256": hashlib.sha256(nj.description_text.encode()).hexdigest(),
    }


def _fuzzy_candidates(session: Session, job: Job, company_key: str) -> int:
    others = session.scalars(
        select(Job)
        .where(Job.company_id == job.company_id, Job.id != job.id)
        .order_by(Job.first_seen_at.desc())
        .limit(FUZZY_COMPARE_LIMIT)
    )
    mine = JobFingerprint(company_key, job.normalized_title, tuple(job.locations))
    created = 0
    for other in others:
        sim = similarity(
            mine, JobFingerprint(company_key, other.normalized_title, tuple(other.locations))
        )
        if not sim.is_candidate:
            continue
        a, b = sorted((job.id, other.id))
        result = session.execute(
            pg_insert(DedupeCandidate)
            .values(
                id=uuid.uuid4(),
                job_a=a,
                job_b=b,
                similarity=round(sim.score, 2),
                signals={"title": sim.title_score, "location_overlap": sim.location_overlap},
            )
            .on_conflict_do_nothing()
        )
        created += _rowcount(result)
    return created


def _discovery_signal(
    session: Session, rid: uuid.UUID | None, nj: NormalizedJob, job_id: uuid.UUID | None = None
) -> bool:
    apply = nj.apply_url or nj.url
    board = detect_ats(apply) or (detect_ats(nj.careers_url) if nj.careers_url else None)
    basis = "|".join(
        [nj.source_key, normalize_company_name(nj.company_name), canonical_url(apply).split("?")[0]]
    )
    result = session.execute(
        pg_insert(DiscoverySignal)
        .values(
            id=uuid.uuid4(),
            signal_hash=hashlib.sha256(basis.encode()).hexdigest(),
            source_key=nj.source_key,
            company_name_raw=nj.company_name[:500],
            apply_url=apply,
            careers_url=nj.careers_url,
            detected_ats=board.ats if board else None,
            detected_board_token=board.board_token if board else None,
            job_title=nj.title,
            locations=list(nj.locations),
            run_id=rid,
            job_id=job_id,
            company_domain=(nj.company_domain or "")[:253] or None,
        )
        .on_conflict_do_nothing(index_elements=["signal_hash"])
    )
    return _rowcount(result) > 0


def _record_check(
    session: Session, job: Job, rid: uuid.UUID | None, verdict: Verdict, signal: str
) -> None:
    session.add(
        VerificationCheck(
            job_id=job.id,
            run_id=rid,
            method=verdict.method,
            signal=signal,
            result_state=verdict.state.value,
            evidence=verdict.evidence[:1000],
        )
    )


def _move(
    job: Job,
    target: Lifecycle,
    *,
    outcome: FetchOutcome | None = None,
    evidence: dict[str, Any] | None = None,
) -> int:
    """Move a job's lifecycle when the state machine allows it. Returns 1 if it moved."""
    try:
        change = transition(job.lifecycle_status, target, outcome=outcome)
    except InvalidTransitionError:
        return 0  # e.g. an aggregator relisting a removed job: official evidence decides
    if not change.changed:
        return 0
    job.lifecycle_status = change.status.value
    if evidence is not None:
        job.closure_evidence = evidence
    elif change.status in OPEN:
        job.closure_evidence = None
    return 1


def _count_job(fetch: _BoardFetch | None, result: _PersistResult) -> None:
    if fetch is None:
        return
    if result.is_new:
        fetch.new += 1
    elif result.changed:
        fetch.updated += 1
    else:
        fetch.unchanged += 1


def write_job_counts(session: Session, fetch: _BoardFetch) -> None:
    """Per-board new / updated / unchanged job counts on the board's ``source_run``."""
    session.execute(
        update(SourceRun)
        .where(SourceRun.id == fetch.source_run_id)
        .values(new_jobs=fetch.new, updated_jobs=fetch.updated, unchanged_jobs=fetch.unchanged)
    )


def _close_open_source_runs(
    session: Session, rid: uuid.UUID, status: RunStatus, detail: str | None
) -> None:
    session.execute(
        update(SourceRun)
        .where(SourceRun.run_id == rid, SourceRun.status.in_(("queued", "running")))
        .values(status=status.value, finished_at=_now(), error_detail=detail)
    )


def _rejection_summary(rejected: list[RejectedRecord]) -> dict[str, int]:
    reasons: dict[str, int] = {}
    for r in rejected:
        reasons[r.reason] = reasons.get(r.reason, 0) + 1
    return reasons


def _rowcount(result: object) -> int:
    return result.rowcount if isinstance(result, CursorResult) else 0


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationFailedError("invalid run id") from exc


def _my_application(session: Session) -> ColumnElement[bool]:
    """Join a job to the scope's user's application only (one per user and job, 0016a)."""
    return and_(Application.job_id == Job.id, owned_by_scope(session, Application.user_id))
