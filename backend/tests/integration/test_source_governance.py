"""Source governance (M2.1, migration 0015, EB-020, EB-021): TC-SRC-01..03.

* The backfill invents no permission: every provider is flagged for legal review with
  a record, and each board's status comes from its v1 verification.
* The personal edition collects exactly what it collected before.
* SaaS collects nothing until both the provider and the board have a positive review.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.runs import RunService
from jobradar.application.source_admin import SourceAdminService
from jobradar.application.tasks import TaskQueue
from jobradar.application.upgrade_checks import UpgradeChecks
from jobradar.infrastructure.db.models import CompanyBoard, PermissionReview, Source
from jobradar.infrastructure.sources.registry import all_adapters
from tests.integration.helpers import ACTOR, fake_fetcher_factory, fixture_loader, services
from tests.integration.test_pipeline import _add_board, _gh_handler

pytestmark = pytest.mark.integration
VERIFICATION_TO_STATUS = {
    "verified": "active",
    "unverified": "proposed",
    "failed": "paused",
    "unsupported": "rejected",
}


# ------------------------------------------------------------------ the migration


@pytest.fixture
def at_0014a(alembic_config: Config, sessions: sessionmaker[Session]) -> Iterator[Config]:
    command.downgrade(alembic_config, "0014a")
    yield alembic_config
    command.upgrade(alembic_config, "head")


def test_backfill_flags_every_provider_and_derives_board_status(
    at_0014a: Config, sessions: sessionmaker[Session]
) -> None:  # TC-SRC-01, DATABASE_MIGRATIONS §4
    with sessions.begin() as s:
        for key, feasibility in (
            ("greenhouse", "go"),
            ("lever", "go_verify"),
            ("manual", "manual"),
        ):
            s.execute(
                text(
                    "INSERT INTO source_provider (key, display_name, enabled, feasibility, "
                    "adapter_version, capability, rate_policy, attribution_text, health, "
                    "consecutive_failures) VALUES (:k, :k, true, :f, '1', '{}', '{}', '', "
                    "'unknown', 0)"
                ),
                {"k": key, "f": feasibility},
            )
        company = s.scalar(
            text(
                "INSERT INTO employer (id, name, normalized_name, status) VALUES "
                "(gen_random_uuid(), 'Acme', 'acme', 'approved') RETURNING id"
            )
        )
        for v in VERIFICATION_TO_STATUS:
            s.execute(
                text(
                    "INSERT INTO employer_source (id, company_id, ats, board_token, "
                    "verification_status) VALUES (gen_random_uuid(), :c, 'greenhouse', :t, :v)"
                ),
                {"c": company, "t": f"acme-{v}", "v": v},
            )
    command.upgrade(at_0014a, "head")
    with sessions() as s:
        perms = dict(s.execute(select(Source.key, Source.permission_status)).all())
        reviews = {r.provider_key: r for r in s.scalars(select(PermissionReview))}
        boards = {
            b.board_token: (b.status, b.permission_status, b.refresh_minutes)
            for b in s.scalars(select(CompanyBoard))
        }
    assert perms == {
        "greenhouse": "needs_legal_review",
        "lever": "needs_legal_review",
        "manual": "manual_only",
    }
    assert set(reviews) == set(perms)
    assert "go_verify" in reviews["lever"].notes and "DEC-11.3" in reviews["lever"].notes
    assert all(r.decision == perms[k] and r.reviewer_id is None for k, r in reviews.items())
    assert boards == {f"acme-{v}": (st, "unknown", 360) for v, st in VERIFICATION_TO_STATUS.items()}


def test_downgrade_removes_only_what_0015_added(
    at_0014a: Config, sessions: sessionmaker[Session]
) -> None:
    command.upgrade(at_0014a, "head")
    command.downgrade(at_0014a, "0014a")
    with sessions() as s:
        cols = set(
            s.scalars(
                text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_name = 'employer_source'"
                )
            )
        )
        gone = s.scalar(text("SELECT to_regclass('public.source_permission_review')"))
    assert "verification_status" in cols and not {"status", "permission_status"} & cols
    assert gone is None


def test_status_follows_verification_until_someone_sets_it(
    sessions: sessionmaker[Session],
) -> None:
    _add_board(sessions, "Stripe", "stripe", verified=False)
    with sessions.begin() as s:  # Core update, as v1 code and tests do
        s.execute(update(CompanyBoard).values(verification_status="verified"))
    with sessions() as s:
        assert s.scalar(select(CompanyBoard.status)) == "active"
    with sessions.begin() as s:
        s.execute(update(CompanyBoard).values(status="under_review"))
        s.execute(update(CompanyBoard).values(verification_status="failed"))
    with sessions() as s:
        assert s.scalar(select(CompanyBoard.status)) == "under_review"  # a review is kept


def test_verify_v2_checks_sources(sessions: sessionmaker[Session]) -> None:
    services(sessions)  # registers the providers
    _add_board(sessions, "Stripe", "stripe")
    checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None).run()
    sources = next(c for c in checks if c.name == "Sources")
    assert sources.result == "pass" and "1 collected boards" in sources.detail


def test_verify_v2_accepts_a_board_paused_by_hand_only(sessions: sessionmaker[Session]) -> None:
    services(sessions)
    _add_board(sessions, "Stripe", "stripe")

    def result() -> str:
        checks = UpgradeChecks(sessions, expected_head=lambda: None, baseline=lambda: None).run()
        return next(c.result for c in checks if c.name == "Sources")

    with sessions() as s:
        board = str(s.scalar(select(CompanyBoard.id)))
    admin = SourceAdminService(sessions, TaskQueue(sessions))
    admin.update(ACTOR, board, status="paused")
    assert result() == "pass"
    admin.update(ACTOR, board, status="active")
    with sessions.begin() as s:  # nobody asked for this one
        s.execute(update(CompanyBoard).values(status="retired"))
    assert result() == "fail"


# ------------------------------------------------------------------ the policy


def _saas_runs(sessions: sessionmaker[Session]) -> RunService:
    return RunService(sessions, all_adapters(), fake_fetcher_factory(_gh_handler), saas=True)


def test_personal_edition_collects_as_before(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Stripe", "stripe")  # provider flagged needs_legal_review
    _, _, runs, _ = services(sessions, _gh_handler)
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
    assert view.sources[0].status == "succeeded" and view.sources[0].retained == 1


def test_saas_collects_nothing_without_reviews(sessions: sessionmaker[Session]) -> None:
    _add_board(sessions, "Stripe", "stripe")
    runs = _saas_runs(sessions)
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse", "remoteok"]))
    for source in view.sources:
        assert source.status == "skipped"
        assert "needs_legal_review" in (source.skip_reason or "")


def test_saas_collects_a_board_once_both_levels_are_permitted(
    sessions: sessionmaker[Session],
) -> None:  # TC-SRC-02
    src, _, _, _ = services(sessions)
    _add_board(sessions, "Stripe", "stripe")
    view = src.record_review(
        ACTOR,
        "greenhouse",
        "documented_public_api",
        "Greenhouse Job Board API is published for public job boards.",
        ["https://developers.greenhouse.io/job-board.html"],
    )
    assert view.permission_status == "documented_public_api" and view.saas_collectable
    runs = _saas_runs(sessions)
    skipped = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"])).sources[0]
    assert skipped.status == "skipped"  # the board itself has no review yet
    with sessions.begin() as s:
        s.execute(update(CompanyBoard).values(permission_status="permitted_by_employer"))
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
    assert view.sources[0].status == "succeeded" and view.sources[0].retained == 1
    history = src.reviews("greenhouse")
    assert [r.decision for r in history] == ["documented_public_api", "needs_legal_review"]


def test_prohibited_stops_the_personal_edition_too(sessions: sessionmaker[Session]) -> None:
    src, _, runs, _ = services(sessions, _gh_handler)
    _add_board(sessions, "Stripe", "stripe")
    src.record_review(ACTOR, "greenhouse", "prohibited", "Terms changed to forbid it.")
    view = runs.execute(runs.start_run(ACTOR, "cli", sources=["greenhouse"]))
    assert view.sources[0].status == "skipped"
    assert "prohibited" in (view.sources[0].skip_reason or "")


@pytest.mark.parametrize(
    ("decision", "note", "urls"),
    [
        ("approved", "x", None),  # not a permission value
        ("licensed", "   ", None),  # no reason
        ("licensed", "Contract 12", ["http://example.com/contract"]),  # not https
    ],
)
def test_reviews_are_validated(
    sessions: sessionmaker[Session], decision: str, note: str, urls: list[str] | None
) -> None:
    src, _, _, _ = services(sessions)
    with pytest.raises(ValidationFailedError):
        src.record_review(ACTOR, "greenhouse", decision, note, urls)


def test_review_of_an_unknown_provider(sessions: sessionmaker[Session]) -> None:
    src, _, _, _ = services(sessions)
    with pytest.raises(NotFoundError):
        src.record_review(ACTOR, "nope", "licensed", "x")


def test_new_providers_start_flagged_with_a_record(sessions: sessionmaker[Session]) -> None:
    src, _, _, _ = services(sessions)  # sync_registry on an empty table
    views = {v.key: v for v in src.list_sources()}
    assert views and all(v.permission_status == "needs_legal_review" for v in views.values())
    assert not any(v.saas_collectable for v in views.values())
    assert [r.decision for r in src.reviews("greenhouse")] == ["needs_legal_review"]
    src.sync_registry()  # running again adds no second record
    assert len(src.reviews("greenhouse")) == 1


def test_fixture_runs_ignore_permissions(
    sessions: sessionmaker[Session], fixtures_dir: Path
) -> None:
    """Fixtures fetch nothing, so a SaaS demo or test run still works."""
    services(sessions)
    runs = _saas_runs(sessions)
    view = runs.execute(
        runs.start_run(ACTOR, "cli", sources=["remoteok"], is_fixture=True),
        fixture_loader=fixture_loader(fixtures_dir),
    )
    assert view.sources[0].status != "skipped"
