"""`jobradar doctor`: every check, healthy and broken, against a real database."""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from jobradar.application.actor import Actor
from jobradar.application.backups import BackupService
from jobradar.application.doctor import (
    FAIL,
    OK,
    SKIP,
    WARN,
    Check,
    DoctorService,
    _free_bytes,
    worst,
)
from jobradar.application.schedules import ScheduleService
from jobradar.infrastructure.crypto import DataKey, DataKeyError, init_data_key, load_data_key
from jobradar.infrastructure.pgtools import PgTools

pytestmark = pytest.mark.integration
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
GiB = 1024**3


@dataclass
class Status:
    status: str = "not_configured"
    bot_username: str | None = None
    linked_user_id: int | None = None
    last_error: str | None = None
    last_sync_at: datetime | None = None
    pending_review: int = 0
    email: str | None = None


class Stub:
    def __init__(self, status: Status) -> None:
        self.value = status

    def status(self) -> Status:
        return self.value

    def accounts(self) -> list[Status]:  # Gmail
        return [self.value]


class Model:
    def __init__(self, model: str, models: list[str] | None) -> None:
        self.model, self._models = model, models

    def models(self) -> list[str]:
        if self._models is None:
            raise ConnectionError("down")
        return self._models


def head(sessions: sessionmaker[Session]) -> str:
    with sessions() as s:
        return str(s.scalar(text("SELECT version_num FROM alembic_version")))


def build(sessions: sessionmaker[Session], data_dir: Path, **kw: Any) -> DoctorService:
    init_data_key(data_dir)
    args: dict[str, Any] = {
        "expected_head": lambda: head(sessions),
        "data_key": lambda: load_data_key(data_dir, ""),
        "server_up": lambda: True,
        "schedules": ScheduleService(sessions),
        "telegram": Stub(Status("connected", "JobRadarTestBot", 42)),
        "gmail": Stub(Status("connected", last_sync_at=NOW - timedelta(minutes=20))),
        "backups": BackupService(
            sessions, "", data_dir, lambda: DataKey(b"k" * 32), PgTools(), clock=lambda: NOW
        ),
        "llm": lambda: Model("llama3.1:8b", ["llama3.1:8b"]),
        "disk_free": lambda p: 50 * GiB,
        "clock": lambda: NOW,
    }
    args.update(kw)
    return DoctorService(sessions, data_dir, **args)


def by_name(checks: list[Check]) -> dict[str, Check]:
    return {c.name: c for c in checks}


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("JR_DATA_KEY", raising=False)
    return tmp_path / "data"


def healthy_extras(sessions: sessionmaker[Session], data_dir: Path) -> None:
    folder = data_dir / "backups"
    folder.mkdir(parents=True)
    (folder / f"jobradar-{NOW - timedelta(hours=9):%Y%m%dT%H%M%SZ}.jrbk").write_bytes(b"x")
    (data_dir / "open_files.json").write_text(
        f'{{"at": "{(NOW - timedelta(minutes=3)).isoformat()}", "open": 40, "limit": 4096}}'
    )
    with sessions.begin() as s:
        s.execute(text("INSERT INTO audit_event (at, actor_kind, actor_ref, action, target_type,"
                       " target_id, details) VALUES (:at, 'system', 'worker', 'backup.verified',"
                       " 'backup', 'b', '{}')"),
                  {"at": NOW - timedelta(hours=9)})  # fmt: skip
    ScheduleService(sessions).create(Actor.cli(), "Hourly", "pipeline", "0 * * * *")
    with sessions.begin() as s:
        s.execute(text("UPDATE schedule SET next_run_at = :t"), {"t": NOW + timedelta(minutes=5)})


def test_everything_healthy(sessions: sessionmaker[Session], data_dir: Path) -> None:
    doctor = build(sessions, data_dir)
    healthy_extras(sessions, data_dir)
    checks = doctor.run()
    assert [c.name for c in checks] == ["Config", "Database", "Data isolation", "Data key",
        "Web server", "Schedules", "Backups", "Telegram", "Gmail", "Local model",
        "Disk space", "Open files"]  # fmt: skip
    isolation = by_name(checks)["Data isolation"]
    assert isolation.level == SKIP and "single-user" in isolation.detail
    assert all(c.level == OK for c in checks if c is not isolation)
    assert worst(checks) == OK


def test_unreachable_database_and_crashing_check_still_report(
    sessions: sessionmaker[Session], data_dir: Path
) -> None:
    def boom() -> bool:
        raise RuntimeError("secret-looking detail")

    broken = sessionmaker(bind=create_engine(
        "postgresql+psycopg://nobody@127.0.0.1:1/none", connect_args={"connect_timeout": 2}))  # fmt: skip
    doctor = build(sessions, data_dir, server_up=boom)
    doctor._sessions = broken  # only the database check reads it directly
    checks = by_name(doctor.run())
    assert checks["Database"].level == FAIL and "not reachable" in checks["Database"].detail
    assert checks["Web server"].level == FAIL
    assert "secret-looking" not in checks["Web server"].detail
    assert worst(list(checks.values())) == FAIL


def test_schema_behind_code(sessions: sessionmaker[Session], data_dir: Path) -> None:
    checks = by_name(build(sessions, data_dir, expected_head=lambda: "9999").run())
    assert checks["Database"].level == WARN and "db upgrade" in checks["Database"].hint


def test_config_issues_are_reported(sessions: sessionmaker[Session], data_dir: Path) -> None:
    from jobradar.config.validation import ConfigIssue

    warn = ConfigIssue("warning", "log_level", "unknown log level 'loud'")
    err = ConfigIssue("error", "mode", "SaaS mode is not available yet")
    checks = by_name(build(sessions, data_dir, config_issues=lambda: [warn]).run())
    assert checks["Config"].level == WARN and "JR_LOG_LEVEL" in checks["Config"].detail
    checks = by_name(build(sessions, data_dir, config_issues=lambda: [err, warn]).run())
    assert checks["Config"].level == FAIL and "(+1 more)" in checks["Config"].detail
    assert "jobradar config check" in checks["Config"].hint


def test_schema_state_for_readiness(sessions: sessionmaker[Session], data_dir: Path) -> None:
    assert build(sessions, data_dir).schema_state() == "current"
    assert build(sessions, data_dir, expected_head=lambda: "9999").schema_state() == "outdated"
    doctor = build(sessions, data_dir)
    doctor._sessions = sessionmaker(bind=create_engine(
        "postgresql+psycopg://nobody@127.0.0.1:1/none", connect_args={"connect_timeout": 2}))  # fmt: skip
    assert doctor.schema_state() == "unavailable"


def test_data_key_missing_loose_and_env(sessions: sessionmaker[Session], data_dir: Path) -> None:
    doctor = build(sessions, data_dir)
    key = data_dir / "secrets" / "data_key"
    key.chmod(0o644)
    check = by_name(doctor.run())["Data key"]
    assert check.level == WARN and "chmod" in check.hint
    assert key.read_text() not in check.detail + check.hint
    key.unlink()
    check = by_name(doctor.run())["Data key"]
    assert check.level == WARN and "secrets init" in check.hint
    key.write_text("!!!not base64")

    def bad() -> DataKey:
        raise DataKeyError("the data key is not valid base64")

    assert by_name(build(sessions, data_dir, data_key=bad).run())["Data key"].level == FAIL
    os.environ["JR_DATA_KEY"] = "x"
    try:
        ok = build(sessions, data_dir, data_key=lambda: DataKey(b"k" * 32)).run()
        assert by_name(ok)["Data key"].detail == "loaded from JR_DATA_KEY"
    finally:
        del os.environ["JR_DATA_KEY"]


def test_server_down_and_schedules(sessions: sessionmaker[Session], data_dir: Path) -> None:
    doctor = build(sessions, data_dir, server_up=lambda: False)
    checks = by_name(doctor.run())
    assert checks["Web server"].level == WARN
    assert checks["Schedules"].level == WARN and "none enabled" in checks["Schedules"].detail
    schedules = ScheduleService(sessions)
    made = schedules.create(Actor.cli(), "Hourly", "pipeline", "0 * * * *")
    with sessions.begin() as s:
        s.execute(text("UPDATE schedule SET next_run_at = :t"), {"t": NOW - timedelta(hours=3)})
    check = by_name(doctor.run())["Schedules"]
    assert check.level == WARN and "overdue: Hourly" in check.detail
    with sessions.begin() as s:
        s.execute(text("UPDATE schedule SET next_run_at = :t"), {"t": NOW + timedelta(minutes=5)})
    schedules.record(made.id, "failed", detail="boom")
    with sessions.begin() as s:
        s.execute(text("UPDATE schedule_event SET at = :t"), {"t": NOW - timedelta(hours=2)})
    check = by_name(doctor.run())["Schedules"]
    assert check.level == WARN and "failed in the last day" in check.detail


def test_backup_ages(sessions: sessionmaker[Session], data_dir: Path) -> None:
    doctor = build(sessions, data_dir)
    assert by_name(doctor.run())["Backups"].detail == "no backups yet"
    folder = data_dir / "backups"
    folder.mkdir()
    old = folder / f"jobradar-{NOW - timedelta(days=3):%Y%m%dT%H%M%SZ}.jrbk"
    old.write_bytes(b"x")
    check = by_name(doctor.run())["Backups"]
    assert check.level == WARN and "3d old" in check.detail
    (folder / f"jobradar-{NOW - timedelta(hours=2):%Y%m%dT%H%M%SZ}.jrbk").write_bytes(b"x")
    check = by_name(doctor.run())["Backups"]
    assert check.level == WARN and "never" in check.detail and "verify" in check.hint


@pytest.mark.parametrize(
    ("tg", "level", "words"),
    [
        (Status(), SKIP, "not set up"),
        (Status("disconnected"), SKIP, "not set up"),
        (Status("error", last_error="Unauthorized"), WARN, "bot is error"),
        (Status("connected", "B"), WARN, "no account linked"),
    ],
)
def test_telegram_states(
    sessions: sessionmaker[Session], data_dir: Path, tg: Status, level: str, words: str
) -> None:
    check = by_name(build(sessions, data_dir, telegram=Stub(tg)).run())["Telegram"]
    assert check.level == level and words in check.detail


@pytest.mark.parametrize(
    ("gm", "level", "words"),
    [
        (Status(), SKIP, "not connected"),
        (Status("needs_reauth", last_error="invalid_grant"), WARN, "invalid_grant"),
        (Status("connected"), WARN, "never synced"),
        (Status("connected", last_sync_at=NOW - timedelta(hours=7)), WARN, "7h ago"),
        (Status("connected", last_sync_at=NOW - timedelta(minutes=5), pending_review=2), OK,
         "2 to review"),
    ],
)  # fmt: skip
def test_gmail_states(
    sessions: sessionmaker[Session], data_dir: Path, gm: Status, level: str, words: str
) -> None:
    check = by_name(build(sessions, data_dir, gmail=Stub(gm)).run())["Gmail"]
    assert check.level == level and words in check.detail


def test_every_gmail_account_is_checked(sessions: sessionmaker[Session], data_dir: Path) -> None:
    fine = Status("connected", last_sync_at=NOW - timedelta(minutes=5), email="one@example.com")
    ended = Status("invalid_grant", email="two@example.com")
    gmail = Stub(fine)
    gmail.accounts = lambda: [fine, ended]  # type: ignore[method-assign]
    check = by_name(build(sessions, data_dir, gmail=gmail).run())["Gmail"]
    assert check.level == WARN and "two@example.com: invalid_grant" in check.detail
    gmail.accounts = lambda: [fine, fine]  # type: ignore[method-assign]
    check = by_name(build(sessions, data_dir, gmail=gmail).run())["Gmail"]
    assert check.level == OK and "2 accounts" in check.detail


def test_model_and_disk(sessions: sessionmaker[Session], data_dir: Path) -> None:
    def run(**kw: Any) -> dict[str, Check]:
        return by_name(build(sessions, data_dir, **kw).run())

    assert run(llm=None)["Local model"].level == SKIP
    assert run(llm=lambda: Model("m", None))["Local model"].level == WARN
    missing = run(llm=lambda: Model("qwen3:8b", ["llama3.1:8b"]))["Local model"]
    assert missing.level == WARN and missing.hint == "Run: ollama pull qwen3:8b"
    assert run(llm=lambda: Model("phi4", ["phi4:latest"]))["Local model"].level == OK
    assert run(disk_free=lambda p: 3 * GiB)["Disk space"].level == WARN
    assert run(disk_free=lambda p: GiB // 2)["Disk space"].level == FAIL


def test_real_disk_probe_handles_missing_folder(
    sessions: sessionmaker[Session], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("JR_DATA_KEY", raising=False)
    doctor = build(sessions, tmp_path / "data")
    doctor._data_dir = tmp_path / "does" / "not" / "exist"
    doctor._disk_free = _free_bytes
    assert by_name(doctor.run())["Disk space"].detail.endswith("GB free")


def test_cli_prints_report_and_exit_code(
    sessions: sessionmaker[Session], migrated: str, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    from jobradar import bootstrap
    from jobradar.config.settings import Mode, Settings
    from jobradar.interfaces.cli import main

    monkeypatch.delenv("JR_DATA_KEY", raising=False)
    # `jobradar doctor` is the personal edition's health report: pin the mode so the
    # suite's SaaS leg (JR_MODE=saas in CI) exercises the same report.
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data", llm_enabled=False,  # type: ignore[arg-type]
                        api_port=1, mode=Mode.SELF_HOSTED)  # fmt: skip
    built = bootstrap.build_services(settings)
    monkeypatch.setattr(main, "services", lambda: built)
    result = CliRunner().invoke(main.app, ["doctor"])
    assert result.exit_code == 0, result.output
    assert "OK    Database" in result.output and "WARN  Web server" in result.output
    assert "--    Local model" in result.output and "Working, with warnings" in result.output
    broken = replace(built, doctor=build(sessions, tmp_path / "d2", disk_free=lambda p: 0))
    monkeypatch.setattr(main, "services", lambda: broken)
    result = CliRunner().invoke(main.app, ["doctor"])
    assert result.exit_code == 1 and "FAIL  Disk space" in result.output


def test_isolation_check_refuses_an_owner_connection_in_saas(
    sessions: sessionmaker[Session], data_dir: Path
) -> None:  # TC-ISO-06
    doctor = build(sessions, data_dir, isolation_required=True)
    check = by_name(doctor.run())["Data isolation"]
    # The suite connects as the tables' owner (or a superuser): RLS would not bind.
    assert check.level == FAIL and "row-level security does not apply" in check.detail


def test_the_outside_ai_in_use_is_reported_without_asking_it(
    sessions: sessionmaker[Session], data_dir: Path
) -> None:  # JR-P2-05
    def ai(**kw: Any) -> Any:
        view = {"active": True, "name": "Claude", "model": "m-1", "monthly_token_limit": 1000,
                "last_error": None, "used": SimpleNamespace(tokens=100)} | kw  # fmt: skip
        return SimpleNamespace(view=lambda: SimpleNamespace(providers=[SimpleNamespace(**view)]))

    def check(service: Any) -> Check:
        return by_name(build(sessions, data_dir, ai=service).run())["AI provider"]

    assert (check(ai()).level, check(ai()).detail) == (
        OK, "Claude (m-1), 100 of 1,000 tokens this month")  # fmt: skip
    assert check(ai(used=SimpleNamespace(tokens=950))).level == WARN
    assert "not accepted" in check(ai(last_error="The key was not accepted.")).detail
    assert "Local model" in by_name(build(sessions, data_dir, ai=ai(active=False)).run())
