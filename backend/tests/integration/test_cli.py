"""CLI smoke tests: the thin interface really reaches the services and prints honest labels."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from jobradar import bootstrap
from jobradar.config.settings import Settings
from jobradar.interfaces.cli.main import app

pytestmark = pytest.mark.integration
runner = CliRunner()


@pytest.fixture
def cli(
    sessions: sessionmaker[Session], migrated: str, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    bootstrap.services.cache_clear()
    settings = Settings(database_url=migrated)  # type: ignore[arg-type]
    monkeypatch.setattr(bootstrap, "services", lambda: bootstrap.build_services(settings))
    monkeypatch.setattr(
        "jobradar.interfaces.cli.main.services", lambda: bootstrap.build_services(settings)
    )
    yield


def invoke(*args: str) -> str:
    result = runner.invoke(app, list(args))
    assert result.exit_code == 0, result.output
    return result.output


def test_sources_list(cli: None) -> None:
    out = invoke("sources", "list")
    assert "greenhouse  on" in out and "lever       off" in out


def test_fixture_run_is_labelled(cli: None, fixtures_dir: Path) -> None:
    out = invoke("run", "--fixtures", str(fixtures_dir))
    assert "FIXTURE RUN: recorded data, not live" in out and "SUCCEEDED" in out
    assert "lever       skipped" in out
    assert "FIXTURE" in invoke("runs", "list")
    assert invoke("jobs", "list").strip() == ""
    assert "FIXTURE Acme" in invoke("jobs", "list", "--include-fixtures")


def test_companies_and_errors(cli: None) -> None:
    out = invoke("companies", "add", "Stripe", "--ats", "greenhouse", "--board", "stripe")
    assert "Stripe [approved]" in out and "greenhouse:stripe unverified" in out
    assert "greenhouse:stripe(unverified)" in invoke("companies", "list")
    bad = runner.invoke(app, ["companies", "add", "X", "--ats", "workday", "--board", "x"])
    assert bad.exit_code == 2 and "validation_failed" in bad.output
    lever = runner.invoke(app, ["sources", "enable", "lever"])
    assert lever.exit_code == 2 and "live probe" in lever.output
    missing = runner.invoke(app, ["runs", "show", "00000000-0000-0000-0000-000000000000"])
    assert missing.exit_code == 2 and "not_found" in missing.output


def test_run_show_and_disable(cli: None, fixtures_dir: Path) -> None:
    out = invoke("run", "--fixtures", str(fixtures_dir), "--source", "remotive")
    run_id = out.split()[1].rstrip(":")
    assert "remotive" in invoke("runs", "show", run_id)
    assert "remoteok disabled." in invoke("sources", "disable", "remoteok")
