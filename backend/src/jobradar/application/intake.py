"""Manual intake (spec §5.8): the owner adds one job by URL or by pasting its text.

URLs are fetched only through SafeFetcher (SSRF checks, size and type limits). Restricted
sites (LinkedIn, Naukri, Indeed, Glassdoor, ...) are never fetched; the owner is asked to
paste the text instead. The job is stored, de-duplicated and evaluated like any other.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import AppError, ValidationFailedError
from jobradar.application.evaluation import EvaluationService
from jobradar.application.runs import FetcherFactory, _persist_job
from jobradar.domain.intake import (
    MANUAL_SOURCE,
    from_pasted_text,
    parse_job_page,
    restricted_domain,
)
from jobradar.domain.jobs import NormalizedJob
from jobradar.infrastructure.db.models import Source
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.net.safe_fetch import BlockedURLError, FetchError, validate_url

HTML_TYPES = ("text/html", "application/xhtml+xml")


class IntakeRefusedError(AppError):
    code = "intake_refused"


@dataclass(frozen=True, slots=True)
class IntakeResult:
    job_id: str
    is_new: bool
    method: str
    eligibility: str
    warnings: list[str]


class IntakeService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        fetcher_factory: FetcherFactory,
        evaluation: EvaluationService,
    ) -> None:
        self._sessions = sessions
        self._fetcher_factory = fetcher_factory
        self._evaluation = evaluation

    def from_url(self, actor: Actor, url: str, *, company: str | None = None) -> IntakeResult:
        url = url.strip()
        if len(url) > 2000:
            raise ValidationFailedError("URL is too long")
        try:
            validate_url(url)
        except BlockedURLError as exc:
            raise ValidationFailedError(f"URL not allowed: {exc}") from exc
        if domain := restricted_domain(url):
            raise IntakeRefusedError(
                f"{domain} does not allow automated access, so it will not be fetched. "
                "Paste the posting text instead (jobradar intake text ...)."
            )
        try:
            response = asyncio.run(self._fetch(url))
        except FetchError as exc:
            raise ValidationFailedError(f"could not fetch the page: {exc.kind}") from exc
        if domain := restricted_domain(response.final_url):
            raise IntakeRefusedError(
                f"the link redirects to {domain}, which does not allow automated access. "
                "Paste the posting text instead."
            )
        try:
            parsed = parse_job_page(response.text(), response.final_url, company_hint=company)
        except ValueError as exc:
            raise ValidationFailedError(str(exc)) from exc
        return self._store(actor, parsed.job, parsed.method, parsed.warnings)

    def from_text(
        self,
        actor: Actor,
        *,
        title: str,
        company: str,
        text: str,
        url: str | None = None,
        location: str | None = None,
    ) -> IntakeResult:
        if url:
            url = url.strip()
            try:
                validate_url(url)
            except BlockedURLError as exc:
                raise ValidationFailedError(f"URL not allowed: {exc}") from exc
        try:
            job = from_pasted_text(title, company, text, url, location)
        except ValueError as exc:
            raise ValidationFailedError(str(exc)) from exc
        warnings = (
            []
            if len(job.description_text) >= 300
            else ["very short text: scores will be low-evidence"]
        )
        return self._store(actor, job, "pasted-text", warnings)

    async def _fetch(self, url: str):  # type: ignore[no-untyped-def]
        async with self._fetcher_factory() as fetcher:
            return await fetcher.get(url, allowed_content_types=HTML_TYPES)

    def _store(
        self, actor: Actor, job: NormalizedJob, method: str, warnings: list[str]
    ) -> IntakeResult:
        with transaction(self._sessions) as session:
            ensure_manual_source(session)
            result = _persist_job(session, None, job, is_fixture=False)
            if result.job_id is None:  # pragma: no cover - persist always sets it
                raise RuntimeError("job id missing after persist")
            audit.record(
                session,
                actor,
                "job.intake",
                "job",
                str(result.job_id),
                method=method,
                new=result.is_new,
            )
        counts = self._evaluation.evaluate_ids([result.job_id], datetime.now(UTC))
        eligibility = next(iter(counts), "unevaluated")
        return IntakeResult(str(result.job_id), result.is_new, method, eligibility, warnings)


def ensure_manual_source(session: Session) -> None:
    session.execute(
        pg_insert(Source)
        .values(
            key=MANUAL_SOURCE,
            display_name="Manual intake",
            enabled=True,
            feasibility="manual",
            permission_status="manual_only",
            adapter_version="1",
            capability={},
            rate_policy={},
            attribution_text="Added by the owner",
            health="ok",
            consecutive_failures=0,
        )
        .on_conflict_do_nothing(index_elements=["key"])
    )
