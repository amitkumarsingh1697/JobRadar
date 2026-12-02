"""Live source probes (Phase 1 exit evidence; Lever GO-VERIFY gate; board verification).

A probe makes real requests and reports exactly what came back: HTTP outcome, timing,
how many records parsed or were rejected, and field coverage. Nothing is estimated.
Results are stored on the source / board rows and written as a timestamped Markdown report.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.catalog import validate_board
from jobradar.application.errors import ValidationFailedError
from jobradar.application.runs import FetcherFactory
from jobradar.domain.jobs import NormalizedJob
from jobradar.infrastructure.db.models import Company, CompanyBoard, Source
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.net.safe_fetch import FetchError
from jobradar.infrastructure.sources.base import BoardRef, SourceAdapter, SourceKind
from jobradar.observability.logging import redact


@dataclass(slots=True)
class ProbeResult:
    source_key: str
    target: str
    ok: bool
    at: datetime
    duration_ms: int = 0
    payloads: int = 0
    bytes: int = 0
    jobs: int = 0
    rejected: int = 0
    error: str | None = None
    coverage: dict[str, str] = field(default_factory=dict)
    samples: list[str] = field(default_factory=list)


def coverage(jobs: Sequence[NormalizedJob]) -> dict[str, str]:
    if not jobs:
        return {}
    n = len(jobs)

    def pct(count: int) -> str:
        return f"{count}/{n} ({round(100 * count / n)}%)"

    return {
        "posted_at": pct(sum(1 for j in jobs if j.posted_at)),
        "salary": pct(sum(1 for j in jobs if j.salary.is_known)),
        "remote_type_known": pct(sum(1 for j in jobs if j.remote_type.value != "unknown")),
        "eligibility_evidence": pct(sum(1 for j in jobs if j.eligibility_evidence)),
        "description": pct(sum(1 for j in jobs if len(j.description_text) > 200)),
        "locations": pct(sum(1 for j in jobs if j.locations)),
    }


class ProbeService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        adapters: dict[str, SourceAdapter],
        fetcher_factory: FetcherFactory,
    ) -> None:
        self._sessions = sessions
        self._adapters = adapters
        self._fetcher_factory = fetcher_factory

    def probe(
        self,
        actor: Actor,
        *,
        sources: Sequence[str] | None = None,
        boards: Sequence[str] = (),
    ) -> list[ProbeResult]:
        """``boards`` are ``ats:token`` strings, e.g. ``greenhouse:stripe``."""
        targets: list[tuple[SourceAdapter, BoardRef | None]] = []
        parsed_boards: dict[str, list[str]] = {}
        for spec in boards:
            ats, _, token = spec.partition(":")
            ats, token = validate_board(ats, token)
            parsed_boards.setdefault(ats, []).append(token)
        keys = list(sources) if sources else list(self._adapters)
        # Boards always run: ``--source hackernews --board lever:acme`` probes both.
        keys += [ats for ats in parsed_boards if ats not in keys]
        unknown = [k for k in keys if k not in self._adapters]
        if unknown:
            raise ValidationFailedError(f"unknown source(s): {', '.join(unknown)}")
        for key in keys:
            adapter = self._adapters[key]
            if adapter.kind == SourceKind.ATS:
                for token in parsed_boards.get(key, []):
                    targets.append(
                        (adapter, BoardRef("probe", self._company_name(key, token), token))
                    )
            else:
                targets.append((adapter, None))
        results = asyncio.run(self._run(targets))
        self._record(actor, results)
        return results

    def _company_name(self, ats: str, token: str) -> str:
        with self._sessions() as session:
            name = session.scalar(
                select(Company.name)
                .join(CompanyBoard, CompanyBoard.company_id == Company.id)
                .where(CompanyBoard.ats == ats, CompanyBoard.board_token == token)
            )
            return name or token

    async def _run(self, targets: list[tuple[SourceAdapter, BoardRef | None]]) -> list[ProbeResult]:
        results = []
        async with self._fetcher_factory() as fetcher:
            for adapter, board in targets:
                at = datetime.now(UTC)
                label = f"{adapter.key}:{board.board_token}" if board else adapter.key
                t0 = time.monotonic()
                try:
                    payloads = await adapter.fetch(fetcher, [board] if board else [])
                except FetchError as exc:
                    results.append(
                        ProbeResult(
                            adapter.key,
                            label,
                            False,
                            at,
                            int((time.monotonic() - t0) * 1000),
                            error=f"{exc.kind}: {redact(str(exc))}",
                        )
                    )
                    continue
                jobs: list[NormalizedJob] = []
                rejected = 0
                error = None
                for payload in payloads:
                    try:
                        parsed = adapter.parse(payload)
                    except Exception as exc:
                        error = f"parse_error: {type(exc).__name__}: {redact(str(exc))[:300]}"
                        continue
                    jobs.extend(parsed.jobs)
                    rejected += len(parsed.rejected)
                results.append(
                    ProbeResult(
                        source_key=adapter.key,
                        target=label,
                        ok=error is None and bool(jobs),
                        at=at,
                        duration_ms=int((time.monotonic() - t0) * 1000),
                        payloads=len(payloads),
                        bytes=sum(len(p.body) for p in payloads),
                        jobs=len(jobs),
                        rejected=rejected,
                        error=error or (None if jobs else "no jobs parsed"),
                        coverage=coverage(jobs),
                        samples=[f"{j.company_name} — {j.title}" for j in jobs[:3]],
                    )
                )
        return results

    def _record(self, actor: Actor, results: list[ProbeResult]) -> None:
        with transaction(self._sessions) as session:
            for r in results:
                source = session.get(Source, r.source_key)
                if source is not None:
                    previous_ok = bool(
                        source.last_probe_result and source.last_probe_result.get("ok")
                    )
                    source.last_probe_at = r.at
                    # For ATS sources, one passing board is enough to show the API works.
                    source.last_probe_result = {
                        "ok": r.ok or (previous_ok and ":" in r.target),
                        "target": r.target,
                        "jobs": r.jobs,
                        "error": r.error,
                    }
                if ":" in r.target:
                    ats, _, token = r.target.partition(":")
                    board = session.scalar(
                        select(CompanyBoard).where(
                            CompanyBoard.ats == ats, CompanyBoard.board_token == token
                        )
                    )
                    if board is not None:
                        board.verification_status = "verified" if r.ok else "failed"
                        board.verified_at = r.at if r.ok else board.verified_at
                        board.last_job_count = r.jobs
                        board.last_error = r.error
                audit.record(
                    session,
                    actor,
                    "source.probed",
                    "source",
                    r.source_key,
                    target=r.target,
                    ok=r.ok,
                    jobs=r.jobs,
                )


def write_report(results: list[ProbeResult], directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = directory / f"probe-{stamp}.md"
    lines = [
        f"# JobRadar live source probe — {stamp}",
        "",
        "Real requests from this host. Counts are what the APIs returned at the time shown.",
        "",
        "| Target | Result | Time (UTC) | ms | Payloads | Bytes | Jobs | Rejected | Error |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.target} | {'PASS' if r.ok else 'FAIL'} | {r.at:%Y-%m-%d %H:%M:%S} | "
            f"{r.duration_ms} | {r.payloads} | {r.bytes} | {r.jobs} | {r.rejected} | "
            f"{r.error or ''} |"
        )
    lines += ["", "## Field coverage and samples", ""]
    for r in results:
        if r.coverage:
            lines.append(f"**{r.target}**: " + ", ".join(f"{k} {v}" for k, v in r.coverage.items()))
            lines += [f"- {s}" for s in r.samples]
            lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path
