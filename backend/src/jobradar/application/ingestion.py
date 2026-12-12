"""Collection per employer source as durable tasks (BACKGROUND_WORKFLOWS WF-COLLECT/PROCESS).

SaaS collects each employer source on its own refresh interval instead of one pipeline
run over every board:

* The scheduler leader enqueues ``collect.employer_source`` for each permitted source
  whose ``next_due_at`` has passed (idempotency key ``collect:{source}:{due}``) and moves
  ``next_due_at`` forward at once, so a task that dies never makes the source hot-loop.
* A collect task opens the source's ``source_run`` (one active per source), fetches every
  page, stores the raw payloads and, in the same transaction, enqueues
  ``process.source_run`` with the payload digests. A failed fetch settles the run there.
* A process task parses the stored payloads, settles the run (J-1/J-2), persists jobs
  with per-board new/updated/unchanged counts, verifies listing and absence for that
  board only, sweeps stale jobs, and evaluates the jobs it touched.

Self-hosted keeps today's pipeline runs (``run``/``run_stage``); both paths share the
stage code in :mod:`jobradar.application.runs` and the ``ux_source_run_active`` index, so
a pipeline run and a collect task never fetch the same board at once.
"""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.evaluation import EvaluationService
from jobradar.application.matching import MatchService
from jobradar.application.runs import (
    FetcherFactory,
    RunService,
    _BoardFetch,
    _count_job,
    _persist_job,
    _SourceOutcome,
    write_job_counts,
)
from jobradar.application.tasks import TaskQueue
from jobradar.domain.jobs import RejectedRecord
from jobradar.domain.source_policy import provider_verdict, source_verdict
from jobradar.domain.source_runs import RunStatus, fetch_failure
from jobradar.infrastructure.db.models import (
    SOURCE_RUN_ACTIVE_PREDICATE,
    TASK_OPEN,
    Company,
    CompanyBoard,
    RawPayloadRow,
    Source,
    SourceRun,
    Task,
)
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.net.safe_fetch import FetchError, HTTPStatusError
from jobradar.infrastructure.sources.base import BoardRef, RawPayload, SourceAdapter, SourceKind
from jobradar.observability.logging import redact

log = structlog.get_logger(__name__)
COLLECT = "collect.employer_source"
PROCESS = "process.source_run"
ENQUEUE_LIMIT = 100  # per scheduler tick; the rest are due on the next tick
ORPHAN_AFTER = timedelta(hours=1)  # a source run left open with no live task


def _now() -> datetime:
    return datetime.now(UTC)


class IngestionService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        runs: RunService,
        adapters: dict[str, SourceAdapter],
        fetcher_factory: FetcherFactory,
        *,
        queue: TaskQueue | None = None,
        evaluation: EvaluationService | None = None,
        matching: MatchService | None = None,
        saas: bool = False,
        raw_ttl_days: int = 30,
    ) -> None:
        self._sessions = sessions
        self._runs = runs
        self._adapters = adapters
        self._fetcher_factory = fetcher_factory
        self._queue = queue or TaskQueue(sessions)
        self._evaluation = evaluation
        self._matching = matching
        self._saas = saas
        self._raw_ttl = timedelta(days=raw_ttl_days)

    # ------------------------------------------------------------ scheduling

    def enqueue_due(self, now: datetime | None = None, *, limit: int = ENQUEUE_LIMIT) -> int:
        """Queue a collect task for every permitted source that is due. Returns how many."""
        now = now or _now()
        queued = 0
        with transaction(self._sessions) as session:
            self._close_orphans(session, now)
            providers = {s.key: s for s in session.scalars(select(Source))}
            allowed = {
                key
                for key, row in providers.items()
                if row.enabled
                and key in self._adapters
                and self._adapters[key].kind == SourceKind.ATS
                and provider_verdict(row.permission_status, saas=self._saas).allowed
            }
            boards = {
                uuid.UUID(ref.source_id)
                for key, refs in self._runs._verified_boards(session).items()
                if key in allowed
                for ref in refs
                if ref.source_id
            }
            if not boards:
                return 0
            due = session.scalars(
                select(CompanyBoard)
                .where(
                    CompanyBoard.id.in_(boards),
                    (CompanyBoard.next_due_at.is_(None)) | (CompanyBoard.next_due_at <= now),
                )
                .order_by(CompanyBoard.next_due_at.asc().nulls_first())
                .limit(limit)
                .with_for_update(skip_locked=True)
            ).all()
            for board in due:
                slot = (board.next_due_at or now).strftime("%Y%m%dT%H%M")
                self._queue.enqueue_in(
                    session, "collect", COLLECT, {"employer_source_id": str(board.id)},
                    idempotency_key=f"collect:{board.id}:{slot}", max_attempts=3,
                )  # fmt: skip
                board.next_due_at = now + timedelta(minutes=board.refresh_minutes)
                queued += 1
        return queued

    def _close_orphans(self, session: Session, now: datetime) -> None:
        """Close task-owned source runs whose task is gone, so the source can run again."""
        live = select(Task.id).where(Task.status.in_(TASK_OPEN))
        session.execute(
            update(SourceRun)
            .where(
                SourceRun.run_id.is_(None),
                SourceRun.status.in_(("queued", "running")),
                SourceRun.started_at < now - ORPHAN_AFTER,
                SourceRun.task_id.is_(None) | SourceRun.task_id.not_in(live),
            )
            .values(
                status=RunStatus.FAILED.value,
                finished_at=now,
                error_kind="internal",
                error_detail="collection task ended without settling the run",
            )
        )

    # --------------------------------------------------------------- collect

    def collect(self, employer_source_id: str, task_id: uuid.UUID | None = None) -> dict[str, Any]:
        """Fetch one source and hand its payloads to a process task."""
        ref, adapter, skip = self._board(employer_source_id)
        if ref is None or adapter is None:
            return {"skipped": skip or "employer source not found"}
        with transaction(self._sessions) as session:
            run_id = session.scalar(
                pg_insert(SourceRun)
                .values(
                    employer_source_id=uuid.UUID(employer_source_id),
                    task_id=task_id,
                    status=RunStatus.RUNNING.value,
                    adapter_version=adapter.version[:20],
                )
                .on_conflict_do_nothing(
                    index_elements=["employer_source_id"],
                    index_where=text(SOURCE_RUN_ACTIVE_PREDICATE),
                )
                .returning(SourceRun.id)
            )
        if run_id is None:
            return {"skipped": "already being collected"}
        fetch = _BoardFetch(run_id)
        pages: list[RawPayload] = []
        t0 = time.monotonic()
        try:
            pages = asyncio.run(self._fetch(adapter, ref))
            fetch.ok, fetch.pages, fetch.http_status = True, len(pages), 200
        except FetchError as exc:
            status = exc.status if isinstance(exc, HTTPStatusError) else None
            failure = fetch_failure(exc.kind, status)
            fetch.status, fetch.error_kind = failure.status, failure.error_kind
            fetch.http_status, fetch.error_detail = status, redact(str(exc))[:500]
        fetch.requests = 1
        fetch.duration_ms = int((time.monotonic() - t0) * 1000)
        if not fetch.ok:
            self._settle(adapter, ref, fetch)
            return {"source_run_id": str(run_id), "status": fetch.status.value}
        with transaction(self._sessions) as session:
            digests = self._store(session, pages)
            session.execute(
                update(SourceRun)
                .where(SourceRun.id == run_id)
                .values(
                    pages_fetched=fetch.pages,
                    requests=fetch.requests,
                    http_status_last=fetch.http_status,
                    duration_ms=fetch.duration_ms,
                )
            )
            process_id = self._queue.enqueue_in(
                session, "process", PROCESS,
                {"source_run_id": str(run_id), "employer_source_id": employer_source_id,
                 "payloads": digests, "duration_ms": fetch.duration_ms},
                idempotency_key=f"process:{run_id}", max_attempts=1,
            )  # fmt: skip
            session.execute(  # the run now belongs to the process task (orphan check)
                update(SourceRun).where(SourceRun.id == run_id).values(task_id=process_id)
            )
        return {"source_run_id": str(run_id), "pages": len(pages)}

    async def _fetch(self, adapter: SourceAdapter, ref: BoardRef) -> list[RawPayload]:
        async with self._fetcher_factory() as fetcher:
            return await adapter.fetch(fetcher, [ref])

    def _store(self, session: Session, pages: list[RawPayload]) -> list[str]:
        expires = _now() + self._raw_ttl
        digests: list[str] = []
        for p in pages:
            digest = hashlib.sha256(p.body).hexdigest()
            digests.append(digest)
            session.execute(
                pg_insert(RawPayloadRow)
                .values(
                    id=uuid.uuid4(),
                    source_key=p.source_key,
                    run_id=None,
                    url=p.url,
                    fetched_at=p.fetched_at,
                    sha256=digest,
                    content_type=p.content_type,
                    body_gzip=gzip.compress(p.body),
                    size=len(p.body),
                    expires_at=expires,
                )
                .on_conflict_do_update(  # an unchanged page: keep it until processed
                    index_elements=["source_key", "sha256"],
                    set_={"expires_at": expires, "fetched_at": p.fetched_at, "url": p.url},
                )
            )
        return digests

    # --------------------------------------------------------------- process

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Parse a collected source run, settle it, persist and verify its jobs."""
        run_id = uuid.UUID(str(payload["source_run_id"]))
        source_id = str(payload["employer_source_id"])
        digests = [str(d) for d in payload.get("payloads") or []]
        with self._sessions() as session:
            run = session.get(SourceRun, run_id)
            if run is None:
                raise NotFoundError("source run not found")
            if run.status not in ("queued", "running"):
                return {"skipped": f"source run is {run.status}"}
        ref, adapter, _ = self._board(source_id, check_policy=False)
        if ref is None or adapter is None:
            raise NotFoundError("employer source not found")
        fetch = _BoardFetch(run_id, ok=True, pages=len(digests), requests=1, http_status=200)
        fetch.duration_ms = int(payload.get("duration_ms") or 0)
        try:
            return self._process(adapter, ref, fetch, digests)
        except Exception as exc:  # close the run so the source is collected again
            fetch.ok, fetch.status, fetch.error_kind = False, RunStatus.FAILED, "internal"
            fetch.error_detail = redact(f"{type(exc).__name__}: {exc}")[:500]
            self._settle(adapter, ref, fetch)
            raise ValidationFailedError(f"processing failed: {fetch.error_detail}") from exc

    def _process(
        self, adapter: SourceAdapter, ref: BoardRef, fetch: _BoardFetch, digests: list[str]
    ) -> dict[str, Any]:
        out = self._outcome(adapter, ref, fetch)
        with self._sessions() as session:
            rows = {
                r.sha256: r
                for r in session.scalars(
                    select(RawPayloadRow).where(
                        RawPayloadRow.source_key == adapter.key, RawPayloadRow.sha256.in_(digests)
                    )
                )
            }
            pages = [
                RawPayload(adapter.key, rows[d].url, rows[d].content_type,
                           gzip.decompress(rows[d].body_gzip), rows[d].fetched_at, ref, i)
                for i, d in enumerate(digests) if d in rows
            ]  # fmt: skip
        if len(pages) != len(digests):  # expired before processing: never absence evidence
            fetch.parse_errors += len(digests) - len(pages)
        for page in pages:
            try:
                parsed = adapter.parse(page)
            except Exception as exc:  # a bad payload must not abort the source run
                reason = f"parse error: {type(exc).__name__}"
                out.rejected.append(RejectedRecord(adapter.key, None, reason))
                out.error_kind = "parse_error"
                fetch.parse_errors += 1
                continue
            out.jobs.extend(parsed.jobs)
            out.job_boards.extend([ref] * len(parsed.jobs))
            out.rejected.extend(parsed.rejected)
            fetch.valid += len(parsed.jobs)
            fetch.rejected += len(parsed.rejected)
            fetch.records += len(parsed.jobs) + len(parsed.rejected)
        self._runs._settle_source_runs([out])
        for job in out.jobs:
            with transaction(self._sessions) as session:
                result = _persist_job(session, None, job, is_fixture=False)
            _count_job(fetch, result)
            if result.job_id is not None:
                out.job_ids.append(result.job_id)
        if fetch.status == RunStatus.SUCCEEDED:
            out.ok_boards.append(ref)  # only a complete, plausible fetch proves absence
        with transaction(self._sessions) as session:
            write_job_counts(session, fetch)
        now = _now()
        verified = self._runs.verify_outcomes(None, [out], now)
        stale = self._runs.sweep_stale(now)
        evaluated = self._evaluation.evaluate_ids(out.job_ids) if self._evaluation else {}
        # WF-MATCH: new and changed jobs, for the users they may suit (M3.4c).
        matched = self._matching.enqueue_jobs(out.job_ids) if self._matching else 0
        return {
            "match_tasks": matched,
            "status": fetch.status.value,
            "new": fetch.new,
            "updated": fetch.updated,
            "unchanged": fetch.unchanged,
            "absent": verified["absent_from_board"],
            "closed": verified["closed"],
            "stale": stale,
            "evaluated": sum(evaluated.values()),
        }

    # --------------------------------------------------------------- helpers

    def _board(
        self, employer_source_id: str, *, check_policy: bool = True
    ) -> tuple[BoardRef | None, SourceAdapter | None, str | None]:
        try:
            sid = uuid.UUID(employer_source_id)
        except ValueError as exc:
            raise ValidationFailedError("invalid employer source id") from exc
        with self._sessions() as session:
            row = session.execute(
                select(CompanyBoard, Company.name)
                .join(Company, Company.id == CompanyBoard.company_id)
                .where(CompanyBoard.id == sid)
            ).first()
            if row is None:
                return None, None, "employer source not found"
            board, name = row
            adapter = self._adapters.get(board.ats)
            if adapter is None:
                return None, None, f"no adapter for {board.ats}"
            ref = BoardRef(str(board.company_id), name, board.board_token, str(board.id))
            if not check_policy:
                return ref, adapter, None
            provider = session.get(Source, board.ats)
            if provider is None or not provider.enabled:
                return None, None, "source disabled"
            verdict = source_verdict(
                provider.permission_status, board.status, board.permission_status,
                saas=self._saas,
            )  # fmt: skip
            if not verdict.allowed:
                return None, None, f"not permitted: {verdict.reason}"
        return ref, adapter, None

    @staticmethod
    def _outcome(adapter: SourceAdapter, ref: BoardRef, fetch: _BoardFetch) -> _SourceOutcome:
        out = _SourceOutcome(adapter.key, adapter.version, kind=adapter.kind.value)
        out.boards[ref] = fetch
        return out

    def _settle(self, adapter: SourceAdapter, ref: BoardRef, fetch: _BoardFetch) -> None:
        self._runs._settle_source_runs([self._outcome(adapter, ref, fetch)])
