"""Exports (spec §10): ranked jobs as XLSX and CSV, plus a Markdown run report.

Cells that a spreadsheet would treat as a formula (leading ``= + - @`` or a control
character) are prefixed with an apostrophe, so job text from the internet cannot run
formulas in Excel/Sheets (CSV injection). Files are written under the data directory
with owner-only permissions and recorded in the ``export`` table with a SHA-256.
"""

from __future__ import annotations

import csv
import hashlib
import io
import os
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font
from sqlalchemy import ColumnElement, and_, null, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.runs import _effective, _with_verdicts, effective_score
from jobradar.domain.matching import LOW_EVIDENCE
from jobradar.infrastructure.db.models import (
    Application,
    Company,
    ExportRecord,
    Job,
    JobMatch,
    JobMatchScore,
    JobScore,
    Run,
    RunJob,
)
from jobradar.infrastructure.db.scope import mine as owned_by_scope
from jobradar.infrastructure.db.session import transaction

FORMATS = ("xlsx", "csv")
ELIGIBILITY_VALUES = ("eligible", "uncertain", "rejected", "unevaluated")
MAX_ROWS = 5000
_FORMULA_START = ("=", "+", "-", "@", "\t", "\r", "\n", "\x00")

COLUMNS: tuple[tuple[str, str], ...] = (
    ("rank", "Rank"),
    ("priority", "Match score"),
    ("fitness", "Profile fit"),
    ("coverage", "Evidence known"),
    ("confidence", "Confidence"),
    ("eligibility", "Eligibility"),
    ("why", "Why (rejected / uncertain)"),
    ("india", "India eligibility"),
    ("tier", "Location tier"),
    ("title", "Title"),
    ("company", "Company"),
    ("locations", "Locations"),
    ("remote", "Remote type"),
    ("posted_at", "Posted (UTC)"),
    ("first_seen", "First seen (UTC)"),
    ("salary", "Salary (as posted)"),
    ("experience", "Experience asked"),
    ("verification", "Verification"),
    ("status", "Tracker status"),
    ("gaps", "Gaps"),
    ("sources", "Sources"),
    ("apply_url", "Apply URL"),
    ("url", "Posting URL"),
    ("job_id", "Job ID"),
    ("fixture", "Fixture data"),
)


@dataclass(frozen=True, slots=True)
class ExportFilters:
    eligibility: tuple[str, ...] = ("eligible", "uncertain")
    run_id: str | None = None
    min_priority: float | None = None
    include_fixtures: bool = False
    limit: int = 1000

    def validate(self) -> None:
        bad = [e for e in self.eligibility if e not in ELIGIBILITY_VALUES]
        if bad or not self.eligibility:
            raise ValidationFailedError(
                f"eligibility must be from: {', '.join(ELIGIBILITY_VALUES)}"
            )
        if self.min_priority is not None and not 0 <= self.min_priority <= 100:
            raise ValidationFailedError("min priority must be between 0 and 100")
        if not 1 <= self.limit <= MAX_ROWS:
            raise ValidationFailedError(f"limit must be between 1 and {MAX_ROWS}")
        if self.run_id is not None:
            _uuid(self.run_id, "run")


@dataclass(frozen=True, slots=True)
class ExportResult:
    id: str
    format: str
    path: Path
    rel_path: str
    rows: int
    sha256: str


@dataclass(frozen=True, slots=True)
class _Fit:
    """The profile-fit columns of one job, from whichever engine scored it."""

    fitness: float | None = None
    coverage: float | None = None
    confidence: str = ""
    gaps: tuple[str, ...] = ()


def _fit(
    score: JobScore | None, match: JobMatch | None, gaps: Sequence[str], new_match: bool
) -> _Fit:
    if match is not None and match.scoring_version.startswith("m"):
        relevance = None if match.relevance is None else float(match.relevance)
        coverage = None if match.coverage is None else round(float(match.coverage), 3)
        return _Fit(relevance, coverage, match.confidence or "", tuple(gaps))
    if score is None or new_match:  # never mix the two engines' numbers in one table
        return _Fit()
    return _Fit(
        None if score.fitness is None else float(score.fitness),
        round(float(score.fitness_coverage), 3),
        score.confidence,
        tuple(score.gaps),
    )


def safe_cell(value: Any) -> Any:
    """Neutralize spreadsheet formulas in untrusted text."""
    if isinstance(value, str) and value.startswith(_FORMULA_START):
        return "'" + value
    return value


class ExportService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        data_dir: Path,
        brand_name: str = "JobRadar",
        match_source: str = "v1",
    ) -> None:
        self._sessions = sessions
        self._dir = data_dir
        self._brand = brand_name
        # "new": an export lists jobs by the same verdict as the Jobs list (your own
        # verdict, then the per-user matching, then the old evaluator), not v1 alone.
        self._new_match = match_source == "new"

    def rows(self, filters: ExportFilters) -> list[dict[str, Any]]:
        filters.validate()
        with self._sessions() as session:
            elig, _source, _salary = _effective(session, self._new_match)
            pts, _band = effective_score(self._new_match)
            match: Any = JobMatch if self._new_match else null()
            q = _with_verdicts(
                session,
                select(Job, Company.name, JobScore, Application.status, elig, pts, match)
                .join(Company, Company.id == Job.company_id)
                .outerjoin(JobScore, JobScore.id == Job.current_score_id)
                .outerjoin(Application, _my_application(session))
                .where(elig.in_(filters.eligibility))
                # A reviewed duplicate is left out unless this person tracks it (M5.4c).
                .where(or_(Job.merged_into_id.is_(None), Application.id.is_not(None)))
                .order_by(pts.desc().nulls_last(), Job.first_seen_at.desc())
                .limit(filters.limit),
                self._new_match,
            )
            if not filters.include_fixtures:
                q = q.where(Job.is_fixture.is_(False))
            if filters.min_priority is not None:
                q = q.where(pts >= filters.min_priority)
            if filters.run_id is not None:
                q = q.join(RunJob, RunJob.job_id == Job.id).where(
                    RunJob.run_id == _uuid(filters.run_id, "run")
                )
            out = []
            rows = session.execute(q).all()
            match_gaps = self._match_gaps(session, [r[0].id for r in rows])
            for rank, (job, company, score, status, verdict, points, mine) in enumerate(
                rows, start=1
            ):
                fit = _fit(score, mine, match_gaps.get(job.id, []), self._new_match)
                rules = mine.eligibility_reasons if mine is not None else None
                reasons = job.eligibility_reasons or {}
                why = "; ".join([*reasons.get("rejected", []), *reasons.get("uncertain", [])])
                if rules:
                    failed = {k: v for k, v in (rules.get("rules") or {}).items() if v != "pass"}
                    why = "; ".join(f"{k}: {v}" for k, v in sorted(failed.items()))
                exp = ""
                if job.experience_min is not None:
                    exp = f"{job.experience_min:g}"
                    exp += f"–{job.experience_max:g}" if job.experience_max is not None else "+"
                    exp += " years"
                out.append(
                    {
                        "rank": rank,
                        "priority": None if points is None else float(points),
                        "fitness": fit.fitness,
                        "coverage": fit.coverage,
                        "confidence": fit.confidence,
                        "eligibility": verdict,
                        "why": why,
                        "india": job.india_eligibility,
                        "tier": job.location_tier,
                        "title": job.title,
                        "company": company,
                        "locations": "; ".join(job.locations or []),
                        "remote": job.remote_type,
                        "posted_at": _iso(job.posted_at),
                        "first_seen": _iso(job.first_seen_at),
                        "salary": (job.salary or {}).get("raw") or "",
                        "experience": exp,
                        "verification": job.verification_state,
                        "status": status or "new",
                        "gaps": "; ".join(fit.gaps[:10]),
                        "sources": ", ".join(job.sources or []),
                        "apply_url": job.apply_url or "",
                        "url": job.canonical_url,
                        "job_id": str(job.id),
                        "fixture": "yes" if job.is_fixture else "",
                    }
                )
            return out

    def _match_gaps(self, session: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
        """The gaps the matching found in each job (its newest result)."""
        if not self._new_match or not ids:
            return {}
        rows = session.execute(
            select(JobMatchScore.job_id, JobMatchScore.gaps)
            .ext(distinct_on(JobMatchScore.job_id))
            .where(owned_by_scope(session, JobMatchScore.user_id), JobMatchScore.job_id.in_(ids))
            .order_by(JobMatchScore.job_id, JobMatchScore.computed_at.desc())
        ).all()
        return {job_id: list(gaps) for job_id, gaps in rows}

    def export(self, actor: Actor, fmt: str, filters: ExportFilters | None = None) -> ExportResult:
        fmt = fmt.lower().strip()
        if fmt not in FORMATS:
            raise ValidationFailedError(f"format must be one of: {', '.join(FORMATS)}")
        filters = filters or ExportFilters()
        rows = self.rows(filters)
        data = _xlsx(rows) if fmt == "xlsx" else _csv(rows)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        rel = f"exports/jobradar-{stamp}-{uuid.uuid4().hex[:8]}.{fmt}"
        path = _write_private(self._dir, rel, data)
        digest = hashlib.sha256(data).hexdigest()
        with transaction(self._sessions) as session:
            rec = ExportRecord(
                run_id=_uuid(filters.run_id, "run") if filters.run_id else None,
                format=fmt,
                rel_path=rel,
                rows=len(rows),
                sha256=digest,
                filters={
                    "eligibility": list(filters.eligibility),
                    "run_id": filters.run_id,
                    "min_priority": filters.min_priority,
                    "include_fixtures": filters.include_fixtures,
                    "limit": filters.limit,
                },
            )
            session.add(rec)
            session.flush()
            audit.record(session, actor, "export.created", "export", str(rec.id), rows=len(rows))
            return ExportResult(str(rec.id), fmt, path, rel, len(rows), digest)

    def export_run(self, actor: Actor, run_id: str) -> dict[str, Any]:
        """Automatic per-run export: the run's eligible and uncertain jobs as XLSX."""
        with self._sessions() as session:
            run = session.get(Run, _uuid(run_id, "run"))
            if run is None:
                raise NotFoundError("run not found")
            is_fixture = run.is_fixture
        result = self.export(
            actor,
            "xlsx",
            ExportFilters(run_id=run_id, include_fixtures=is_fixture, limit=MAX_ROWS),
        )
        return {"rows": result.rows, "file": result.rel_path, "sha256": result.sha256[:16]}

    def run_report(self, run_id: str, *, top: int = 25) -> str:
        """Markdown report of one run: sources, stages, eligibility counts and top jobs."""
        rid = _uuid(run_id, "run")
        top = max(1, min(top, 200))
        with self._sessions() as session:
            run = session.get(Run, rid)
            if run is None:
                raise NotFoundError("run not found")
            elig, _source, _salary = _effective(session, self._new_match)
            pts, _band = effective_score(self._new_match)
            match: Any = JobMatch if self._new_match else null()
            jobs = session.execute(
                _with_verdicts(
                    session,
                    select(Job, Company.name, RunJob.is_new, elig, pts, match)
                    .join(RunJob, RunJob.job_id == Job.id)
                    .join(Company, Company.id == Job.company_id)
                    .where(RunJob.run_id == rid)
                    .order_by(pts.desc().nulls_last(), Job.first_seen_at.desc()),
                    self._new_match,
                )
            ).all()
            counts: dict[str, int] = {}
            reject_reasons: dict[str, int] = {}
            for job, _, _, verdict, _, mine in jobs:
                counts[verdict] = counts.get(verdict, 0) + 1
                for key in _rejections(job, mine) if verdict == "rejected" else []:
                    reject_reasons[key] = reject_reasons.get(key, 0) + 1
            lines = [
                f"# {self._brand} run report — {run.created_at:%Y-%m-%d %H:%M} UTC",
                "",
                f"- Run: `{run.id}`",
                f"- Status: **{run.status}**"
                + (" (FIXTURE run, not live data)" if run.is_fixture else ""),
                f"- Trigger: {run.trigger}",
            ]
            if run.error_summary:
                lines.append(f"- Problems: {run.error_summary}")
            totals = run.totals or {}
            lines += [
                f"- Sources attempted / failed / skipped: {totals.get('sources_attempted', 0)} / "
                f"{totals.get('sources_failed', 0)} / {totals.get('sources_skipped', 0)}",
                f"- Jobs seen in this run: {len(jobs)} ({sum(1 for r in jobs if r[2])} new)",
                "",
                "## Eligibility",
                "",
                "| Result | Jobs |",
                "|---|---|",
            ]
            for key in ("eligible", "uncertain", "rejected", "unevaluated"):
                lines.append(f"| {key} | {counts.get(key, 0)} |")
            if reject_reasons:
                lines += ["", "Most common rejection reasons:", ""]
                for reason, n in sorted(reject_reasons.items(), key=lambda x: -x[1])[:10]:
                    lines.append(f"- {_md(reason)}: {n}")
            lines += [
                "",
                f"## Top {top} (eligible and uncertain, best match first)",
                "",
                "| # | Match | Profile fit | Conf. | Title | Company | Where | Why uncertain |",
                "|---|---|---|---|---|---|---|---|",
            ]
            shown = 0
            for job, company, _, verdict, points, mine in jobs:
                if verdict not in ("eligible", "uncertain"):
                    continue
                shown += 1
                if shown > top:
                    break
                score = (
                    session.get(JobScore, job.current_score_id) if job.current_score_id else None
                )
                facts = _fit(score, mine, [], self._new_match)
                fit = "—" if facts.fitness is None else f"{facts.fitness:.0f}"
                if facts.coverage is not None and facts.coverage < LOW_EVIDENCE:
                    fit += " (low evidence)"
                where = job.remote_type + (
                    f", tier {job.location_tier}" if job.location_tier else ""
                )
                why = "; ".join(_unknowns(job, mine))
                link = job.canonical_url.replace(">", "%3E").replace(" ", "%20")
                pts_text = "—" if points is None else f"{float(points):.0f}"
                lines.append(
                    f"| {shown} | {pts_text} | {fit} | "
                    f"{facts.confidence or '—'} | [{_md(job.title)}](<{link}>) | "
                    f"{_md(company)} | {_md(where)} | {_md(why) or '—'} |"
                )
            if shown == 0:
                lines.append("| — | | | | No eligible or uncertain jobs in this run | | | |")
            lines += [
                "",
                "Match, Profile fit and Confidence are explained per job with "
                "`jobradar jobs explain <id>`. Unknown data is never scored as zero.",
            ]
            return "\n".join(lines) + "\n"


def _rejections(job: Job, match: JobMatch | None) -> list[str]:
    """Why a job was ruled out: the matching's failed rules, else the old reasons."""
    if match is not None and match.scoring_version.startswith("m"):
        rules = (match.eligibility_reasons or {}).get("rules") or {}
        return sorted(k.replace("_", " ") for k, v in rules.items() if v == "fail")
    return [r.split(" (")[0] for r in (job.eligibility_reasons or {}).get("rejected", [])]


def _unknowns(job: Job, match: JobMatch | None) -> list[str]:
    if match is not None and match.scoring_version.startswith("m"):
        rules = (match.eligibility_reasons or {}).get("rules") or {}
        return sorted(k.replace("_", " ") for k, v in rules.items() if v == "unknown")
    return list((job.eligibility_reasons or {}).get("uncertain", []))


# ----------------------------------------------------------------------- writers


def _xlsx(rows: Sequence[dict[str, Any]]) -> bytes:
    wb = Workbook()
    ws = wb.active
    if ws is None:  # pragma: no cover - openpyxl always creates one sheet
        raise RuntimeError("workbook has no sheet")
    ws.title = "Jobs"
    ws.append([label for _, label in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([safe_cell(row[key]) for key, _ in COLUMNS])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _csv(rows: Sequence[dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow([label for _, label in COLUMNS])
    for row in rows:
        writer.writerow(["" if row[k] is None else safe_cell(str(row[k])) for k, _ in COLUMNS])
    # BOM so Excel opens UTF-8 (₹, accented names) correctly.
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _write_private(base: Path, rel: str, data: bytes) -> Path:
    path = (base / rel).resolve()
    root = base.resolve()
    if root not in path.parents:
        raise ValidationFailedError("export path escapes the data directory")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    return path


def _iso(value: datetime | None) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M") if value else ""


def _md(text: str) -> str:
    out = " ".join(text.split())[:200]
    for ch in ("\\", "|", "[", "]", "<", ">", "*", "_", "`"):
        out = out.replace(ch, "\\" + ch)
    return out


def _uuid(value: str, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationFailedError(f"invalid {what} id") from exc


def _my_application(session: Session) -> ColumnElement[bool]:
    """Join a job to the scope's user's application only (one per user and job, 0016a)."""
    return and_(Application.job_id == Job.id, owned_by_scope(session, Application.user_id))
