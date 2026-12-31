"""Edition boundary (EDITIONS.md): capability registry, API and bot (TC-MODE-03, TC-MODE-06).

The SaaS edition must never offer Gmail sync, apply assist, tailored materials or the
owner's own bot, whatever interface asks. The registry must also stay complete: every
API route and every bot command belongs to exactly one capability.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Iterator

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from jobradar.application import capabilities as caps
from jobradar.application.capabilities import CAPABILITIES, CORE_API, CORE_TELEGRAM, Layer
from jobradar.application.identity import MultiUserIdentity, OwnerIdentity
from jobradar.bootstrap import Services
from jobradar.config.settings import Mode
from jobradar.domain.tracker import AppStatus
from jobradar.interfaces.api.app import create_app
from jobradar.interfaces.telegram.handlers import COMMANDS, Dispatcher, commands_for, help_text
from tests.integration.test_api import ORIGIN, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_telegram import CLI, _cb, _link, _msg, bots  # noqa: F401 (fixture)
from tests.integration.test_telegram import svc as bot_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
PERSONAL_ONLY = {
    "materials",
    "ai_provider",
    "own_sources",
    "apply_assist",
    "gmail_sync",
    "own_telegram_bot",
}
SAAS_ONLY = {
    "accounts",
    "admin_users",
    "admin_review",
    "contributions",
    "official_bot",
}  # SaaS-only
ID = "00000000-0000-0000-0000-000000000001"


SAAS_ORIGIN = "https://app.jobradar.test"  # SaaS cookies are Secure and __Host- prefixed


def _in(services: Services, mode: Mode) -> Services:
    update: dict[str, object] = {"mode": mode}
    if mode is Mode.SAAS:
        update["api_public_origin"] = SAAS_ORIGIN
    return dataclasses.replace(services, settings=services.settings.model_copy(update=update))


@pytest.fixture
def saas_client(svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(_in(svc, Mode.SAAS)), base_url=SAAS_ORIGIN) as c:
        yield c


@pytest.fixture
def svc(api_svc: Services) -> Services:  # noqa: F811
    return api_svc


# ----------------------------------------------------------------- the registry


def test_personal_only_capabilities_are_exactly_the_edition_boundary() -> None:
    personal = {c.key for c in CAPABILITIES if not c.offered_in(Mode.SAAS)}
    assert personal == PERSONAL_ONLY
    assert {c.key for c in CAPABILITIES if not c.offered_in(Mode.SELF_HOSTED)} == SAAS_ONLY
    assert len({c.key for c in CAPABILITIES}) == len(CAPABILITIES)
    assert all(isinstance(c.layer, Layer) for c in CAPABILITIES)


def test_every_api_route_belongs_to_exactly_one_capability(svc: Services) -> None:
    app = create_app(svc)
    routes = {
        r.path.removeprefix("/api/v1")
        for r in app.routes
        if isinstance(r, APIRoute) and r.path.startswith("/api/v1/")
    } | {
        "/v2" + r.path.removeprefix("/api/v2")
        for r in app.routes
        if isinstance(r, APIRoute) and r.path.startswith("/api/v2/")
    }
    declared = [t for c in CAPABILITIES for t in c.api]
    assert len(declared) == len(set(declared)), "a route is declared twice"
    assert routes - CORE_API - set(declared) == set(), "routes missing from the registry"
    assert set(declared) - routes == set(), "registry names routes that do not exist"


def test_every_bot_command_belongs_to_a_capability_or_the_core() -> None:
    menu = {c for c, _ in COMMANDS}
    owned = {cmd for c in CAPABILITIES for cmd in c.telegram}
    assert menu - owned - CORE_TELEGRAM == set()


@pytest.mark.parametrize(
    ("path", "key"),
    [
        ("/api/v1/jobs", "jobs"),
        (f"/api/v1/jobs/{ID}", "jobs"),
        (f"/api/v1/jobs/{ID}/materials", "materials"),
        (f"/api/v1/jobs/{ID}/apply-assist", "apply_assist"),
        (f"/api/v1/jobs/{ID}/status", "applications"),
        ("/api/v1/integrations/gmail/sync", "gmail_sync"),
        (f"/api/v1/emails/{ID}/accept", "gmail_sync"),
        ("/api/v1/profile", "materials"),
        ("/api/v1/schedules/", "schedules"),
        ("/api/v1/auth/me", None),
        ("/api/v1/nothing", None),
        ("/healthz", None),
        ("/api/v1/jobs/a/b/c", None),
        ("/api/v2/jobs/search", "job_search"),
        (f"/api/v2/jobs/{ID}/save", "job_search"),
        (f"/api/v2/saved-searches/{ID}", "job_search"),
        ("/api/v2/jobs", None),
    ],
)
def test_paths_map_to_capabilities(path: str, key: str | None) -> None:
    cap = caps.for_api_path(path)
    assert (cap.key if cap else None) == key


# ------------------------------------------------------------------------ API


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/v1/materials"),
        ("get", "/api/v1/profile"),
        ("post", f"/api/v1/jobs/{ID}/materials"),
        ("get", f"/api/v1/materials/{ID}/download"),
        ("get", "/api/v1/apply-assist"),
        ("post", f"/api/v1/jobs/{ID}/apply-assist"),
        ("get", "/api/v1/integrations/gmail"),
        ("post", "/api/v1/integrations/gmail/sync"),
        ("get", "/api/v1/emails"),
        ("put", "/api/v1/integrations/telegram/token"),
        ("post", "/api/v1/integrations/telegram/pairing"),
    ],
)
def test_saas_answers_personal_routes_with_not_available_in_mode(
    saas_client: TestClient, method: str, path: str
) -> None:
    """TC-MODE-06: before sign-in, CSRF or validation, so nothing about them leaks."""
    r = getattr(saas_client, method)(path)
    assert r.status_code == 404, r.text
    error = r.json()["error"]
    assert error["code"] == "not_available_in_mode" and error["request_id"]


def test_saas_keeps_shared_routes_and_lists_only_its_capabilities(
    saas_client: TestClient, svc: Services
) -> None:
    assert saas_client.get("/api/v1/jobs").status_code == 401  # exists; needs a session
    _login(saas_client, svc)
    assert saas_client.get("/api/v1/jobs").status_code == 200
    me = saas_client.get("/api/v1/auth/me").json()
    keys = {c["key"] for c in me["capabilities"]}
    assert me["mode"] == "saas" and keys and not keys & PERSONAL_ONLY
    assert {c["layer"] for c in me["capabilities"]} <= {"everyday", "operations", "advanced"}


def test_self_hosted_lists_every_capability(svc: Services) -> None:
    with TestClient(create_app(_in(svc, Mode.SELF_HOSTED)), base_url=ORIGIN) as client:
        _login(client, svc)
        me = client.get("/api/v1/auth/me").json()
        assert me["mode"] == "self_hosted"
        assert {c["key"] for c in me["capabilities"]} == {c.key for c in CAPABILITIES} - SAAS_ONLY
        assert client.get("/api/v1/materials").status_code == 200


# ------------------------------------------------------------------------ bot


def test_saas_bot_menu_and_help_omit_personal_commands() -> None:
    saas = {c for c, _ in commands_for(Mode.SAAS)}
    assert not saas & {"gmail", "emails", "email", "assist", "materials", "docs", "reviewed"}
    assert {"jobs", "applications", "companies"} <= saas
    assert "/gmail" not in help_text(Mode.SAAS) and "/assist" not in help_text(Mode.SAAS)
    assert {c for c, _ in commands_for(Mode.SELF_HOSTED)} == {c for c, _ in COMMANDS}


@pytest.mark.parametrize("command", ["/gmail", "/emails", "/assist x", "/materials x", "/docs x"])
def test_saas_bot_refuses_personal_commands(bot_svc: Services, command: str) -> None:  # noqa: F811
    _link(bot_svc)
    actions = Dispatcher(_in(bot_svc, Mode.SAAS)).handle(_msg(command))
    assert [a.text for a in actions] == ["I don't know that command. Send /help for the list."]


@pytest.mark.parametrize("data", ["mat:" + "a" * 32, "em:" + "a" * 32 + ":a"])
def test_saas_bot_refuses_personal_buttons(bot_svc: Services, data: str) -> None:  # noqa: F811
    _link(bot_svc)
    actions = Dispatcher(_in(bot_svc, Mode.SAAS)).handle(_cb(data))
    assert actions[0].kind == "answer" and "not available" in actions[0].text


def test_saas_bot_still_handles_shared_commands(bot_svc: Services) -> None:  # noqa: F811
    _link(bot_svc)
    d = Dispatcher(_in(bot_svc, Mode.SAAS))
    assert "I don't know" not in d.handle(_msg("/applications"))[0].text
    assert "I don't know" not in d.handle(_msg(f"/{AppStatus.APPLIED.value} abc"))[0].text


# ------------------------------------------------------------------- identity


def test_identity_never_creates_accounts_outside_sign_up(svc: Services) -> None:
    identity = svc.identity
    expected = MultiUserIdentity if svc.settings.mode is Mode.SAAS else OwnerIdentity
    assert isinstance(identity, expected)
    with pytest.raises(caps.NotAvailableInModeError):
        identity.create_identity(CLI, email="a@example.com", password="x" * 12)
    with pytest.raises(caps.NotAvailableInModeError):
        identity.link_identity(CLI, provider="google", subject="1")
