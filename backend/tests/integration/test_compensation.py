"""Job compensation and FX rates (M2.4a, migration 0017a, EB-024; PRD-SALARY-009/010).

* Collection writes one compensation row per job, rewritten when the posting changes;
  a posting that says nothing gets a ``not_disclosed`` row.
* USD equivalents exist only when a rate is stored, and carry the rate used; a new
  rate re-converts them.
* ``fx refresh`` stores ECB rates and the pegs; a failed fetch stores nothing.
* The upgrade backfill reads every job once; ``verify-v2`` checks it.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.compensation import CompensationService, FxService
from jobradar.application.errors import ValidationFailedError
from jobradar.application.upgrade_checks import UpgradeChecks
from jobradar.infrastructure.db.models import FxRate, Job, JobCompensation
from tests.integration.ecb_sample import ECB
from tests.integration.helpers import ACTOR, services
from tests.integration.test_pipeline import _add_board

pytestmark = pytest.mark.integration


class Board:
    def __init__(self) -> None:
        self.contents = {
            1: "&lt;p&gt;Compensation: US$120k–150k annually.&lt;/p&gt;",
            2: "&lt;p&gt;Great team.&lt;/p&gt;",
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.headers["host"] != "boards-api.greenhouse.io":
            return httpx.Response(503)
        jobs = [
            {
                "id": i,
                "title": f"Backend Engineer {i}",
                "updated_at": "2026-11-29T00:00:00Z",
                "location": {"name": "Remote"},
                "absolute_url": f"https://boards.greenhouse.io/stripe/jobs/{i}",
                "content": content,
            }
            for i, content in self.contents.items()
        ]
        return httpx.Response(
            200, text=json.dumps({"jobs": jobs}), headers={"content-type": "application/json"}
        )


@pytest.fixture
def board(sessions: sessionmaker[Session]) -> Board:
    _add_board(sessions, "Stripe", "stripe")
    return Board()


def _collect(sessions: sessionmaker[Session], fake: Board) -> None:
    _, _, runs, _ = services(sessions, fake)
    runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))


def _comp(s: Session, n: int) -> list[JobCompensation]:
    job = s.scalars(select(Job).where(Job.canonical_url.like(f"%/jobs/{n}"))).one()
    return list(s.scalars(select(JobCompensation).where(JobCompensation.job_id == job.id)))


def test_collection_writes_one_row_per_job(
    sessions: sessionmaker[Session], board: Board
) -> None:  # TC-SAL-01
    _collect(sessions, board)
    with sessions() as s:
        (paid,) = _comp(s, 1)
        assert (paid.amount_min, paid.amount_max, paid.currency, paid.period) == (
            Decimal(120000),
            Decimal(150000),
            "USD",
            "year",
        )
        assert (paid.currency_basis, paid.confidence) == ("symbol", "medium")
        assert paid.usd_annual_max == Decimal(150000) and paid.fx_quote == "USD"
        (silent,) = _comp(s, 2)
        assert (silent.disclosure_type, silent.amount_kind, silent.currency) == (
            "not_disclosed",
            "unspecified",
            None,
        )
    board.contents[1] = "&lt;p&gt;Salary €60k to €80k a year.&lt;/p&gt;"
    _collect(sessions, board)
    with sessions() as s:
        (changed,) = _comp(s, 1)
        assert (changed.currency, changed.usd_annual_max) == ("EUR", None)  # no EUR rate yet


def test_rates_convert_and_reconvert(sessions: sessionmaker[Session], board: Board) -> None:
    board.contents[1] = "&lt;p&gt;CTC ₹30-40 LPA&lt;/p&gt;"
    _collect(sessions, board)
    with sessions() as s:
        assert _comp(s, 1)[0].usd_annual_max is None  # PRD-SALARY-010: no rate, no number
    fxs, comp = FxService(sessions), CompensationService(sessions)
    fxs.set_rate(ACTOR, "inr", Decimal(80))
    assert comp.reconvert() == 1
    with sessions() as s:
        row = _comp(s, 1)[0]
        assert (row.usd_annual_min, row.usd_annual_max) == (Decimal(37500), Decimal(50000))
        assert (row.fx_quote, row.fx_rate, row.fx_source) == ("INR", Decimal(80), "owner")
        assert row.fx_as_of is not None and row.fx_converted_at is not None
    assert comp.reconvert() == 0  # nothing new
    with pytest.raises(ValidationFailedError):
        fxs.set_rate(ACTOR, "USD", Decimal(1))
    with pytest.raises(ValidationFailedError):
        fxs.set_rate(ACTOR, "INR", Decimal(-3))


def test_refresh_stores_ecb_and_pegs_and_owner_rate_wins(sessions: sessionmaker[Session]) -> None:
    fxs = FxService(sessions, fetch_ecb=lambda: ECB)
    rates = fxs.refresh(ACTOR)
    assert {"EUR", "INR", "AED"} <= {r.quote for r in rates}
    with sessions.begin() as s:
        s.add(FxRate(quote="INR", rate=Decimal(83), as_of=date(2026, 12, 8), source="owner"))
    latest = {r.quote: r for r in fxs.latest()}
    assert (latest["INR"].rate, latest["INR"].source) == (Decimal(83), "owner")


def test_a_failed_fetch_stores_nothing(sessions: sessionmaker[Session]) -> None:
    def down() -> str:
        raise httpx.ConnectError("offline")

    with pytest.raises(ValidationFailedError, match="nothing changed"):
        FxService(sessions, fetch_ecb=down).refresh(ACTOR)
    with pytest.raises(ValidationFailedError, match="not read"):
        FxService(sessions, fetch_ecb=lambda: "<html/>").refresh(ACTOR)
    with sessions() as s:
        assert s.scalars(select(FxRate)).first() is None


def test_backfill_and_verify(sessions: sessionmaker[Session], board: Board) -> None:
    board.contents[3] = "&lt;p&gt;Nothing about pay&lt;/p&gt;"
    _collect(sessions, board)
    with sessions.begin() as s:
        s.execute(delete(JobCompensation))
        s.execute(
            update(Job)
            .where(Job.canonical_url.like("%/jobs/3"))
            .values(salary={"min": "100", "max": "200", "currency": "GBP", "period": "day"})
        )

    def check() -> tuple[str, str]:
        checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None)
        found = next(c for c in checks.run() if c.name == "Compensation")
        return found.result, found.detail

    assert check()[0] == "fail" and "3 jobs not read" in check()[1]
    comp = CompensationService(sessions)
    assert comp.backfill(batch=2) == 3
    assert comp.backfill() == 0
    assert check() == ("pass", "every job read; every stated salary kept")
    with sessions() as s:
        (row,) = _comp(s, 3)
        assert (row.annual_min, row.annual_max, row.confidence) == (
            Decimal(26000),
            Decimal(52000),
            "high",
        )
