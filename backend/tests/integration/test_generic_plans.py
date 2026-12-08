"""ON CONFLICT against partial unique indexes under generic (prepared) plans.

Regression for the 8 Dec 2026 incident: after psycopg prepares a statement, PostgreSQL
may use a generic plan, where a bound-parameter ``WHERE status IN ($1, $2)`` cannot be
matched to a partial unique index and every insert fails with "there is no unique or
exclusion constraint matching the ON CONFLICT specification". The predicates are now SQL
literals; these tests force generic plans from the first execution to prove it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.ingestion import PROCESS, IngestionService
from jobradar.application.tasks import TaskQueue
from jobradar.infrastructure.db.models import CompanyBoard, SourceRun, Task
from jobradar.infrastructure.db.scope import install_scope
from jobradar.infrastructure.sources.registry import all_adapters
from tests.integration.helpers import ACTOR, fake_fetcher_factory, services
from tests.integration.test_pipeline import _add_board
from tests.integration.test_source_runs import Board

pytestmark = pytest.mark.integration


@pytest.fixture
def generic(sessions: sessionmaker[Session], migrated: str) -> sessionmaker[Session]:
    engine = create_engine(
        migrated,
        connect_args={
            "prepare_threshold": 0,  # prepare every statement at once
            "options": "-c plan_cache_mode=force_generic_plan",
        },
    )
    install_scope(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def test_collection_opens_source_runs_with_generic_plans(
    sessions: sessionmaker[Session], generic: sessionmaker[Session]
) -> None:
    _add_board(sessions, "Stripe", "stripe")
    _, _, runs, _ = services(generic, Board())
    for _ in range(3):  # prepared once, executed again
        view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
        assert view.status == "succeeded", view.error_summary
    with sessions() as s:
        statuses = list(s.scalars(select(SourceRun.status)))
    assert statuses == ["succeeded"] * 3


def test_idempotent_enqueue_with_generic_plans(generic: sessionmaker[Session]) -> None:
    queue = TaskQueue(generic)
    first = queue.enqueue("maintenance", "probe", {}, idempotency_key="k1")
    assert queue.enqueue("maintenance", "probe", {}, idempotency_key="k1") == first
    assert queue.enqueue("maintenance", "probe", {}, idempotency_key="k2") != first


def test_collect_tasks_open_source_runs_with_generic_plans(
    sessions: sessionmaker[Session], generic: sessionmaker[Session]
) -> None:
    _add_board(sessions, "Stripe", "stripe")
    fake = Board()
    _, _, runs, _ = services(generic, fake)
    ing = IngestionService(generic, runs, all_adapters(), fake_fetcher_factory(fake))
    with sessions() as s:
        source = str(s.scalars(select(CompanyBoard.id)).one())
    for day in range(3):
        assert ing.enqueue_due(datetime.now(UTC) + timedelta(days=day)) == 1
        assert "pages" in ing.collect(source)
        with sessions() as s:
            task = s.scalars(
                select(Task).where(Task.kind == PROCESS).order_by(Task.created_at.desc())
            ).first()
        assert task is not None
        assert ing.process(dict(task.payload))["status"] == "succeeded"
