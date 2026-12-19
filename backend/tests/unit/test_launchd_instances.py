"""Auto-start agents for two installs on one Mac (JR_INSTANCE_ID).

A second install (a candidate campaign) must never replace, restart or remove the owner's
`com.jobradar.server` agent, and its server log follows its own data folder.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import ValidationError

from jobradar import config
from jobradar.application import doctor
from jobradar.interfaces.cli import launchd


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    config.settings.get_settings.cache_clear()
    yield monkeypatch
    config.settings.get_settings.cache_clear()


def test_owner_install_keeps_its_label(env: pytest.MonkeyPatch) -> None:
    env.delenv("JR_INSTANCE_ID", raising=False)
    assert launchd.label() == "com.jobradar.server"
    assert launchd.plist_path().name == "com.jobradar.server.plist"
    assert doctor._agent_label() == "com.jobradar.server"


def test_named_instance_gets_its_own_label(env: pytest.MonkeyPatch) -> None:
    env.setenv("JR_INSTANCE_ID", "candidate-campaign")
    assert launchd.label() == "com.jobradar.server.candidate-campaign"
    assert launchd.plist_path().name == "com.jobradar.server.candidate-campaign.plist"
    assert launchd.plist_path() != launchd.plist_path(launchd.LABEL)
    assert doctor._agent_label() == "com.jobradar.server.candidate-campaign"


@pytest.mark.parametrize("bad", ["Candidate", "-x", "a b", "a.b", "../x", "x" * 41])
def test_instance_id_is_a_safe_name(env: pytest.MonkeyPatch, bad: str) -> None:
    env.setenv("JR_INSTANCE_ID", bad)
    with pytest.raises(ValidationError):
        config.settings.Settings()


def test_plist_of_an_instance_logs_to_its_data_folder(tmp_path: Path) -> None:
    data = tmp_path / "campaign-data"
    plist = launchd.build_plist(tmp_path, "/opt/homebrew/bin/uv", "com.jobradar.server.c1", data)
    assert plist["Label"] == "com.jobradar.server.c1"
    assert plist["StandardOutPath"] == str(data / "server.log")
    assert plist["WorkingDirectory"] == str(tmp_path)


def test_default_plist_is_unchanged(tmp_path: Path) -> None:
    plist = launchd.build_plist(tmp_path, "/opt/homebrew/bin/uv")
    assert plist["Label"] == "com.jobradar.server"
    assert plist["StandardOutPath"] == str(tmp_path / "data" / "server.log")


def test_install_and_uninstall_touch_only_their_own_agent(
    env: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With an instance id, every launchctl call and file names the instance's label."""
    backend = tmp_path / "backend"
    backend.mkdir()
    (backend / "pyproject.toml").write_text("")
    (backend / "alembic.ini").write_text("")
    home = tmp_path / "home"
    env.setenv("JR_INSTANCE_ID", "c1")
    env.setenv("JR_API_PORT", "8766")
    env.setattr(launchd.sys, "platform", "darwin")
    env.setattr(launchd.Path, "home", classmethod(lambda cls: home))
    env.setattr(launchd.shutil, "which", lambda _: "/opt/homebrew/bin/uv")
    env.setattr(launchd, "_port_busy", lambda *_: False)
    calls: list[tuple[str, ...]] = []
    loaded: dict[str, bool] = {}

    def fake_launchctl(*args: str, check: bool = True) -> str:
        calls.append(args)
        return ""

    env.setattr(launchd, "_launchctl", fake_launchctl)
    env.setattr(launchd, "_loaded", lambda name: loaded.get(name, False))
    path = launchd.install(backend)
    assert path == home / "Library" / "LaunchAgents" / "com.jobradar.server.c1.plist"
    assert not (home / "Library" / "LaunchAgents" / "com.jobradar.server.plist").exists()
    assert (backend / "data").is_dir()
    loaded["com.jobradar.server.c1"] = True
    assert launchd.uninstall() is True
    assert not path.exists()
    joined = [" ".join(c) for c in calls]
    assert all("com.jobradar.server.c1" in c or c.startswith("bootstrap") for c in joined)
    assert not any(c.endswith("/com.jobradar.server") for c in joined)
