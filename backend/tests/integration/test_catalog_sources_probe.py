from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.infrastructure.db.models import Company
from tests.integration.helpers import ACTOR, services

pytestmark = pytest.mark.integration


def test_add_company_with_board_and_careers_url(sessions: sessionmaker[Session]) -> None:
    _, catalog, _, _ = services(sessions)
    view = catalog.add_company(ACTOR, "Stripe, Inc.", ats="greenhouse", board_token="Stripe")
    assert view.status == "approved" and view.boards[0].board_token == "stripe"
    assert view.boards[0].verification_status == "unverified"
    again = catalog.add_company(ACTOR, "Globex", careers_url="https://jobs.ashbyhq.com/globex")
    assert (again.boards[0].ats, again.boards[0].board_token) == ("ashby", "globex")
    # Adding the same company again is idempotent.
    catalog.add_company(ACTOR, "stripe", ats="greenhouse", board_token="stripe")
    assert len(catalog.list_companies()) == 3  # + CLOUDSUFI


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"name": "", "ats": "greenhouse", "board_token": "x"}, "company name"),
        ({"name": "!!!", "ats": "greenhouse", "board_token": "x"}, "letters or digits"),
        ({"name": "X" * 201}, "1-200"),
        ({"name": "Acme", "ats": "workday", "board_token": "acme"}, "not supported"),
        (
            {"name": "Acme", "ats": "greenhouse", "board_token": "acme'; DROP TABLE job;--"},
            "board token",
        ),
        ({"name": "Acme", "ats": "greenhouse", "board_token": "../../etc"}, "board token"),
        ({"name": "Acme", "careers_url": "https://example.com/careers"}, "could not recognize"),
        ({"name": "Acme", "careers_url": "https://acme.wd1.myworkdayjobs.com/x"}, "not fetchable"),
        ({"name": "Acme", "domain": "not a domain"}, "domain"),
        ({"name": "Acme", "status": "superuser"}, "status"),
    ],
)
def test_add_company_validation(
    sessions: sessionmaker[Session], kwargs: dict, message: str
) -> None:  # type: ignore[type-arg]
    _, catalog, _, _ = services(sessions)
    with pytest.raises(ValidationFailedError, match=message):
        catalog.add_company(ACTOR, **kwargs)


def test_sql_metacharacters_in_names_are_stored_as_data(sessions: sessionmaker[Session]) -> None:
    _, catalog, _, _ = services(sessions)
    name = "Robert'); DROP TABLE company;-- Ltd"
    catalog.add_company(ACTOR, name)
    with sessions() as s:
        assert s.scalar(select(Company.name).where(Company.name == name)) == name
        assert s.scalar(text("SELECT to_regclass('public.employer') IS NOT NULL")) is True


def test_board_cannot_be_claimed_by_two_companies(sessions: sessionmaker[Session]) -> None:
    _, catalog, _, _ = services(sessions)
    catalog.add_company(ACTOR, "Acme", ats="greenhouse", board_token="acme")
    with pytest.raises(ValidationFailedError, match="another company"):
        catalog.add_company(ACTOR, "Not Acme", ats="greenhouse", board_token="acme")


def test_set_status_errors(sessions: sessionmaker[Session]) -> None:
    _, catalog, _, _ = services(sessions)
    with pytest.raises(ValidationFailedError):
        catalog.set_status(ACTOR, "bad-id", "approved")
    with pytest.raises(NotFoundError):
        catalog.set_status(ACTOR, "00000000-0000-0000-0000-000000000000", "approved")


def test_sources_seeded_with_feasibility_defaults(sessions: sessionmaker[Session]) -> None:
    src, _, _, _ = services(sessions)
    views = {v.key: v for v in src.list_sources()}
    assert len(views) == 10
    assert views["lever"].enabled is False and views["greenhouse"].enabled is True
    assert views["workable"].enabled is False and views["hackernews"].enabled is False
    assert views["amazon_jobs"].enabled is False  # owner override: off until probed
    with pytest.raises(ValidationFailedError, match="live probe"):
        src.set_enabled(ACTOR, "lever", True)
    with pytest.raises(NotFoundError):
        src.set_enabled(ACTOR, "linkedin", True)


LEVER = json.dumps(
    [
        {
            "id": "1",
            "text": "Engineer",
            "categories": {"location": "Remote"},
            "workplaceType": "remote",
            "hostedUrl": "https://jobs.lever.co/acme/1",
        }
    ]
)


def _probe_handler(request: httpx.Request) -> httpx.Response:
    host = request.headers["host"]
    if host == "api.lever.co" and request.url.path == "/v0/postings/acme":
        return httpx.Response(200, text=LEVER, headers={"content-type": "application/json"})
    if host == "api.lever.co":
        return httpx.Response(404)
    return httpx.Response(200, json={"jobs": []})


def test_probe_unlocks_lever_and_verifies_board(sessions: sessionmaker[Session]) -> None:
    src, catalog, _, probe = services(sessions, _probe_handler)
    catalog.add_company(ACTOR, "Acme", ats="lever", board_token="acme")
    results = probe.probe(ACTOR, sources=["lever"], boards=["lever:acme", "lever:missing"])
    assert [(r.target, r.ok) for r in results] == [("lever:acme", True), ("lever:missing", False)]
    assert results[0].samples == ["Acme — Engineer"]
    # One passing board proves the API; the later failure does not re-lock it.
    assert src.set_enabled(ACTOR, "lever", True).enabled is True
    board = catalog.list_companies("approved")[0].boards[0]
    assert board.verification_status == "verified" and board.last_job_count == 1


def test_probe_reports_empty_board_sources_as_fail(sessions: sessionmaker[Session]) -> None:
    _, _, _, probe = services(sessions, _probe_handler)
    [result] = probe.probe(ACTOR, sources=["remotive"])
    assert not result.ok and result.error == "no jobs parsed"


def test_probe_runs_boards_alongside_named_sources(sessions: sessionmaker[Session]) -> None:
    _, _, _, probe = services(sessions, _probe_handler)
    results = probe.probe(ACTOR, sources=["remotive"], boards=["lever:acme"])
    assert [r.target for r in results] == ["remotive", "lever:acme"]


def test_probe_rejects_bad_input(sessions: sessionmaker[Session]) -> None:
    _, _, _, probe = services(sessions, _probe_handler)
    with pytest.raises(ValidationFailedError):
        probe.probe(ACTOR, sources=["linkedin"])
    with pytest.raises(ValidationFailedError):
        probe.probe(ACTOR, sources=["lever"], boards=["lever:bad token!"])


def test_migration_round_trip(alembic_config, sessions: sessionmaker[Session]) -> None:  # type: ignore[no-untyped-def]
    from alembic import command

    command.downgrade(alembic_config, "base")
    with sessions() as s:
        assert s.scalar(text("SELECT to_regclass('public.job')")) is None
    command.upgrade(alembic_config, "head")
    with sessions() as s:
        assert (
            s.scalar(text("SELECT status FROM employer WHERE normalized_name='cloudsufi'"))
            == "blocked"
        )
        defaults = s.execute(text("SELECT name, kind, cron, enabled FROM schedule ORDER BY name"))
        assert [tuple(r) for r in defaults] == [
            ("Company discovery", "company_discovery", "0 7 * * 0", True),
            ("Gmail sync", "gmail_sync", "20 * * * *", True),
            ("Job search", "pipeline", "0 */6 * * *", True),
            ("Nightly backup", "backup", "30 2 * * *", True),
        ]
