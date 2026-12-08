"""Job compensation and FX rates (M2.4a, EB-024, PRD-SALARY-009/010).

* :class:`CompensationService` writes ``job_compensation`` for a job from its
  structured salary and description (``domain/compensation``), converting yearly
  amounts to USD only when a rate is stored, and keeping the rate it used.
* :class:`FxService` stores reference rates: the owner's own, and the ECB daily file
  when asked (``jobradar fx refresh``).
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import case, delete, exists, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import ValidationFailedError
from jobradar.domain import fx
from jobradar.domain.compensation import Compensation, from_posting, to_usd
from jobradar.infrastructure.db.models import FxRate, Job, JobCompensation, SourceHealthEvent
from jobradar.infrastructure.db.session import transaction

BACKFILL_BATCH = 500

STALE_AFTER = timedelta(days=4)  # ECB skips weekends and TARGET holidays


def _now() -> datetime:
    return datetime.now(UTC)


def latest_rate(session: Session, quote: str, on: date | None = None) -> fx.Rate | None:
    """The newest stored rate for ``quote`` on or before ``on`` (USD is always 1)."""
    if quote == "USD":
        return fx.Rate("USD", Decimal(1), on or _now().date(), "peg")
    order = case({s: i for i, s in enumerate(fx.SOURCE_ORDER)}, value=FxRate.source)
    query = select(FxRate).where(FxRate.base == "USD", FxRate.quote == quote)
    if on is not None:
        query = query.where(FxRate.as_of <= on)
    row = session.scalars(query.order_by(FxRate.as_of.desc(), order).limit(1)).first()
    return fx.Rate(row.quote, row.rate, row.as_of, row.source) if row else None


def write_compensation(session: Session, job: Job) -> JobCompensation:
    """Replace the job's compensation rows with what its posting says now."""
    comp = from_posting(job.salary, job.description_text)
    session.execute(delete(JobCompensation).where(JobCompensation.job_id == job.id))
    row = _row(session, job.id, comp)
    session.add(row)
    return row


def _row(session: Session, job_id: uuid.UUID, comp: Compensation) -> JobCompensation:
    annual_min, annual_max = comp.annual
    row = JobCompensation(
        job_id=job_id,
        component=comp.component,
        disclosure_type=comp.disclosure_type,
        amount_min=comp.amount_min,
        amount_max=comp.amount_max,
        currency=comp.currency,
        currency_basis=comp.currency_basis.value if comp.currency_basis else None,
        period=comp.period,
        amount_kind=comp.amount_kind,
        annual_min=annual_min,
        annual_max=annual_max,
        confidence=comp.confidence,
        source_text=comp.source_text,
    )
    if comp.currency and (annual_min is not None or annual_max is not None):
        rate = latest_rate(session, comp.currency)
        if rate is not None:
            row.usd_annual_min = to_usd(annual_min, rate.rate)
            row.usd_annual_max = to_usd(annual_max, rate.rate)
            row.fx_quote, row.fx_rate = rate.quote, rate.rate
            row.fx_as_of, row.fx_source, row.fx_converted_at = rate.as_of, rate.source, _now()
    return row


class CompensationService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def backfill(self, batch: int = BACKFILL_BATCH) -> int:
        """Write compensation for every job that has none yet. Returns jobs written."""
        written = 0
        while True:
            with transaction(self._sessions) as session:
                jobs = list(
                    session.scalars(
                        select(Job)
                        .where(~exists().where(JobCompensation.job_id == Job.id))
                        .limit(batch)
                    )
                )
                for job in jobs:
                    write_compensation(session, job)
            written += len(jobs)
            if len(jobs) < batch:
                return written

    def reconvert(self) -> int:
        """Recompute USD equivalents with the newest rates (after a rate refresh)."""
        changed = 0
        with transaction(self._sessions) as session:
            rows = session.scalars(
                select(JobCompensation).where(JobCompensation.currency.is_not(None))
            )
            for row in rows:
                if row.annual_min is None and row.annual_max is None:
                    continue
                rate = latest_rate(session, row.currency or "")
                if rate is None or (rate.rate == row.fx_rate and rate.as_of == row.fx_as_of):
                    continue
                row.usd_annual_min = to_usd(row.annual_min, rate.rate)
                row.usd_annual_max = to_usd(row.annual_max, rate.rate)
                row.fx_quote, row.fx_rate = rate.quote, rate.rate
                row.fx_as_of, row.fx_source, row.fx_converted_at = (
                    rate.as_of,
                    rate.source,
                    _now(),
                )
                changed += 1
        return changed


class FxService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        fetch_ecb: Callable[[], str] | None = None,
    ) -> None:
        self._sessions = sessions
        self._fetch_ecb = fetch_ecb

    def set_rate(
        self, actor: Actor, quote: str, per_usd: Decimal, as_of: date | None = None
    ) -> fx.Rate:
        code = quote.strip().upper()
        if len(code) != 3 or not code.isalpha() or code == "USD":
            raise ValidationFailedError("currency must be a 3-letter ISO code other than USD")
        if not per_usd.is_finite() or per_usd <= 0:
            raise ValidationFailedError("rate must be a positive number of units per 1 USD")
        rate = fx.Rate(code, per_usd, as_of or _now().date(), "owner")
        with transaction(self._sessions) as session:
            self._store(session, [rate])
            audit.record(session, actor, "fx.set", "fx_rate", code, rate=str(per_usd))
        return rate

    def refresh(self, actor: Actor) -> list[fx.Rate]:
        """Fetch the ECB daily file and store its rates plus the dollar pegs."""
        if self._fetch_ecb is None:
            raise ValidationFailedError("fetching rates is not available in this process")
        try:
            rates = fx.from_ecb(self._fetch_ecb())
        except fx.FxParseError as exc:
            raise ValidationFailedError(f"ECB rates not read: {exc}") from exc
        except Exception as exc:  # network trouble: say so, store nothing
            raise ValidationFailedError(
                f"ECB rates not fetched ({type(exc).__name__}); nothing changed"
            ) from exc
        rates += fx.pegs(rates[0].as_of)
        with transaction(self._sessions) as session:
            self._store(session, rates)
            audit.record(session, actor, "fx.refresh", "fx_rate", "ecb", rates=len(rates))
        return rates

    def daily(
        self, actor: Actor, compensation: CompensationService | None = None
    ) -> dict[str, Any]:
        """WF-FX: fetch today's ECB rates, re-convert pay, and flag a stale rate.

        A failed fetch records a ``failure`` health event for provider ``ecb`` and raises
        so the task retries; a newest ECB rate older than ``STALE_AFTER`` records a
        ``degraded`` event (TC-SAL-08), so the operator sees conversions going old.
        """
        try:
            rates = self.refresh(actor)
        except ValidationFailedError as exc:
            self._health("failure", {"error": str(exc)[:300]})
            raise
        reconverted = compensation.reconvert() if compensation is not None else 0
        as_of = rates[0].as_of if rates else None
        stale = as_of is None or _now().date() - as_of > STALE_AFTER
        if stale:
            self._health("degraded", {"reason": "stale_rate", "as_of": str(as_of)})
        return {"rates": len(rates), "as_of": str(as_of), "reconverted": reconverted,
                "stale": stale}  # fmt: skip

    def _health(self, kind: str, detail: dict[str, Any]) -> None:
        with transaction(self._sessions) as session:
            session.add(SourceHealthEvent(provider_key="ecb", kind=kind, detail=detail))

    def latest(self) -> list[fx.Rate]:
        with self._sessions() as session:
            quotes = session.scalars(select(FxRate.quote).distinct().order_by(FxRate.quote))
            return [r for q in list(quotes) if (r := latest_rate(session, q)) is not None]

    @staticmethod
    def _store(session: Session, rates: list[fx.Rate]) -> None:
        for r in rates:
            session.execute(
                pg_insert(FxRate)
                .values(base="USD", quote=r.quote, rate=r.rate, as_of=r.as_of, source=r.source)
                .on_conflict_do_update(
                    index_elements=["base", "quote", "as_of", "source"],
                    set_={"rate": r.rate, "fetched_at": _now()},
                )
            )
