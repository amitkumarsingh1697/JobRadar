"""Brand in every interface (PRD-MODE-006, TC-MODE-07): changing `JR_BRAND_*` changes the
name the web app, the bot and the alerts show, with no code change."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from jobradar.bootstrap import Services
from jobradar.interfaces.api.app import create_app
from jobradar.interfaces.telegram.handlers import Dispatcher
from tests.integration.test_api import ORIGIN, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_telegram import _link, _msg, _texts, bots  # noqa: F401 (fixture)
from tests.integration.test_telegram import svc as bot_svc  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def _branded(services: Services, **brand: Any) -> Services:
    return dataclasses.replace(services, settings=services.settings.model_copy(update=brand))


def test_public_brand_endpoint_works_before_sign_in(api_svc: Services) -> None:  # noqa: F811
    svc = _branded(api_svc, brand_name="Hire Lens", brand_support_email="help@hirelens.example")
    with TestClient(create_app(svc), base_url=ORIGIN) as client:
        body = client.get("/api/v1/brand").json()["brand"]
        assert body["name"] == "Hire Lens"
        assert body["support_email"] == "help@hirelens.example"
        assert body["has_logo"] is False
        assert client.get("/api/v1/brand/logo").status_code == 404
        # The tab title of every page carries the brand.
        for path in ("/", "/jobs/abc"):
            page = client.get(path)
            assert page.status_code == 200
            assert "<title>Hire Lens</title>" in page.text
            assert "<title>JobRadar</title>" not in page.text
            assert page.headers["content-security-policy"].startswith("default-src 'self'")


def test_default_brand_is_unchanged(api_svc: Services) -> None:  # noqa: F811
    with TestClient(create_app(api_svc), base_url=ORIGIN) as client:
        assert client.get("/api/v1/brand").json()["brand"]["name"] == "JobRadar"
        assert "<title>JobRadar</title>" in client.get("/").text
        assert client.get("/api/v1/openapi.json").json()["info"]["title"] == "JobRadar"


def test_signed_in_session_carries_the_brand(api_svc: Services) -> None:  # noqa: F811
    svc = _branded(api_svc, brand_name="Hire Lens")
    with TestClient(create_app(svc), base_url=ORIGIN) as client:
        _login(client, svc)
        assert client.get("/api/v1/auth/me").json()["brand"]["name"] == "Hire Lens"


def test_logo_is_served_with_its_type(api_svc: Services, tmp_path: Path) -> None:  # noqa: F811
    logo = tmp_path / "logo.png"
    logo.write_bytes(PNG)
    with TestClient(create_app(_branded(api_svc, brand_logo_path=logo)), base_url=ORIGIN) as c:
        assert c.get("/api/v1/brand").json()["brand"]["has_logo"] is True
        r = c.get("/api/v1/brand/logo")
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/png"
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.content == PNG


def test_invalid_brand_name_never_reaches_the_page(api_svc: Services) -> None:  # noqa: F811
    svc = _branded(api_svc, brand_name="<script>alert(1)</script>")
    with TestClient(create_app(svc), base_url=ORIGIN) as client:
        assert client.get("/api/v1/brand").json()["brand"]["name"] == "JobRadar"
        assert "<script>alert" not in client.get("/").text


@pytest.mark.personal
def test_bot_replies_use_the_brand(bot_svc: Services) -> None:  # noqa: F811
    _link(bot_svc)
    d = Dispatcher(_branded(bot_svc, brand_name="Hire Lens"))
    help_reply = _texts(d.handle(_msg("/help")))
    assert help_reply.startswith("Hire Lens commands:")
    assert "JobRadar" not in help_reply
    assert _texts(d.handle(_msg("/status"))).startswith("Hire Lens")
    assert "Add this job to Hire Lens?" in _texts(
        d.handle(_msg("https://boards.greenhouse.io/acme/jobs/123"))
    )


@pytest.mark.personal
def test_bot_default_brand_is_unchanged(bot_svc: Services) -> None:  # noqa: F811
    _link(bot_svc)
    assert _texts(Dispatcher(bot_svc).handle(_msg("/help"))).startswith("JobRadar commands:")
