"""Encrypted backups, restore tests and restore, against real PostgreSQL and pg_dump."""

from __future__ import annotations

import os
import shutil
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.backups import (
    MAGIC,
    BackupError,
    BackupService,
    _pack,
)
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.infrastructure.crypto import DataKey
from jobradar.infrastructure.pgtools import PgToolError, PgTools, Target

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("pg_dump") is None, reason="pg_dump not installed"),
]
CLI = Actor.cli()
KEY = DataKey(b"b" * 32)
NOW = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    d = tmp_path / "data"
    (d / "materials" / "job1").mkdir(parents=True)
    (d / "materials" / "job1" / "resume.docx").write_bytes(b"PK\x03\x04 resume")
    (d / "profile").mkdir()
    (d / "profile" / "profile.yaml").write_text("claims: []\n")
    (d / "secrets").mkdir()
    (d / "secrets" / "data_key").write_text("never-in-a-backup")
    (d / "exports").mkdir()
    (d / "exports" / "big.xlsx").write_bytes(b"x")
    return d


def make(sessions: sessionmaker[Session], migrated: str, data_dir: Path,
         key: DataKey = KEY, clock: datetime = NOW) -> BackupService:  # fmt: skip
    return BackupService(sessions, migrated, data_dir, lambda: key, PgTools(), clock=lambda: clock)


def _job_count(sessions: sessionmaker[Session]) -> int:
    with sessions() as s:
        return int(s.scalar(text("SELECT count(*) FROM employer")) or 0)


def test_create_is_encrypted_private_and_verifiable(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    svc = make(sessions, migrated, data_dir)
    made = svc.create(CLI)
    path = data_dir / "backups" / made.name
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    blob = path.read_bytes()
    assert blob.startswith(MAGIC)
    for plain in (b"PGDMP", b"CLOUDSUFI", b"claims:", b"never-in-a-backup", b"resume"):
        assert plain not in blob
    assert made.files == 2 and made.tables["employer"] == 1  # secrets/exports are excluded
    result = svc.verify(CLI)
    assert result.ok, result.problems
    assert result.tables == made.tables and result.revision
    assert svc.last_verified() is not None and svc.last_verified()[0] == made.name  # type: ignore[index]
    with sessions() as s:  # the throwaway database is gone
        left = s.scalar(text("SELECT count(*) FROM pg_database WHERE datname LIKE "
                             "'jobradar_verify_%'"))  # fmt: skip
    assert left == 0


class BusyTools(PgTools):
    """pg_dump while a search is running: a new row is committed right after the dump."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        super().__init__()
        self._sessions = sessions

    def _add(self, name: str) -> None:
        with self._sessions.begin() as s:
            s.execute(text("INSERT INTO employer (id, name, normalized_name, status) VALUES "
                           "(gen_random_uuid(), :n, :n, 'approved')"), {"n": name})  # fmt: skip

    def dump(
        self, target: Target, *, snapshot: str | None = None, without_rows: tuple[str, ...] = ()
    ) -> bytes:
        self._add("just before")
        data = super().dump(target, snapshot=snapshot, without_rows=without_rows)
        self._add("just after")
        return data


def test_backup_taken_while_jobs_are_being_saved_still_restores(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    svc = BackupService(sessions, migrated, data_dir, lambda: KEY, BusyTools(sessions),
                        clock=lambda: NOW)  # fmt: skip
    made = svc.create(CLI)
    result = svc.verify(CLI, made.name)
    assert result.ok, result.problems
    assert result.tables == made.tables and made.tables["employer"] == 1  # one moment in time
    assert _job_count(sessions) == 3


def test_a_backup_missing_rows_still_fails_and_names_the_table(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    svc = make(sessions, migrated, data_dir)
    made = svc.create(CLI)
    dump, files, manifest = svc._open(svc.all()[0])
    manifest["tables"]["employer"] = 5
    sealed = KEY.seal_bytes(_pack(dump, files, manifest), "jobradar-backup-v1")
    (data_dir / "backups" / made.name).write_bytes(
        MAGIC + sealed.key_id.encode() + sealed.nonce + sealed.ciphertext
    )
    result = svc.verify(CLI, made.name)
    assert not result.ok
    assert result.problems == ["row counts differ from the manifest (employer 1 instead of 5)"]


def test_cached_source_pages_are_left_out_but_the_table_is_restored(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    pages = text("SELECT count(*) FROM raw_payload")
    with sessions.begin() as s:
        s.execute(text(
            "INSERT INTO source_provider (key, display_name, enabled, feasibility, "
            "adapter_version, capability, rate_policy, attribution_text, health, "
            "consecutive_failures) VALUES ('pages_test', 'Pages', false, 'go', '1', '{}', '{}', "
            "'', 'unknown', 0)"
        ))  # fmt: skip
        s.execute(text(
            "INSERT INTO raw_payload (id, source_key, url, fetched_at, sha256, content_type, "
            "body_gzip, size, expires_at) SELECT gen_random_uuid(), key, 'https://x.test', now(), "
            "'abc', 'text/html', decode(repeat('ab', 10), 'hex'), 10, now() + interval '1 day' "
            "FROM source_provider WHERE key = 'pages_test'"
        ))  # fmt: skip
    svc = make(sessions, migrated, data_dir)
    made = svc.create(CLI)
    assert svc.verify(CLI, made.name).ok
    with sessions() as s:
        assert s.scalar(pages) == 1  # the live cache is untouched
    svc.restore(CLI, made.name)
    with sessions() as s:
        assert s.scalar(pages) == 0  # the table is there, empty


def test_snapshot_names_are_checked() -> None:
    target = Target.from_url("postgresql://jr@127.0.0.1:1/db")
    for bad in ("", "x; rm -rf /", "--file=/tmp/x"):
        with pytest.raises(PgToolError, match="bad snapshot name"):
            PgTools().dump(target, snapshot=bad)


def test_wrong_key_damage_and_foreign_files_fail_cleanly(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    svc = make(sessions, migrated, data_dir)
    made = svc.create(CLI)
    with pytest.raises(BackupError, match="different data key"):
        make(sessions, migrated, data_dir, key=DataKey(b"z" * 32)).verify(CLI, made.name)
    path = data_dir / "backups" / made.name
    blob = bytearray(path.read_bytes())
    blob[-5] ^= 0xFF
    path.write_bytes(bytes(blob))
    with pytest.raises(BackupError, match="damaged"):
        svc.verify(CLI, made.name)
    path.write_bytes(b"not a backup at all")
    with pytest.raises(BackupError, match="not a JobRadar backup"):
        svc.verify(CLI, made.name)


def test_names_are_validated(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    svc = make(sessions, migrated, data_dir)
    with pytest.raises(NotFoundError, match="No backups yet"):
        svc.verify(CLI)
    svc.create(CLI)
    for bad in ("../../etc/passwd", "x.jrbk", "jobradar-2026.jrbk; rm -rf /"):
        with pytest.raises(ValidationFailedError):
            svc.verify(CLI, bad)
    with pytest.raises(NotFoundError):
        svc.verify(CLI, "jobradar-20200101T000000Z.jrbk")


def test_restore_round_trip_brings_back_rows_and_files(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    svc = make(sessions, migrated, data_dir)
    made = svc.create(CLI)
    with sessions.begin() as s:
        s.execute(text("INSERT INTO employer (id, name, normalized_name, status) VALUES "
                       "(gen_random_uuid(), 'Later', 'later', 'approved')"))  # fmt: skip
    (data_dir / "materials" / "job1" / "resume.docx").unlink()
    assert _job_count(sessions) == 2
    result = svc.restore(CLI, made.name)
    assert _job_count(sessions) == 1 and result.tables["employer"] == 1
    assert (data_dir / "materials" / "job1" / "resume.docx").read_bytes() == b"PK\x03\x04 resume"


def test_restore_never_writes_outside_owner_folders(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    svc = make(sessions, migrated, data_dir)
    made = svc.create(CLI)
    dump, _files, manifest = svc._open(svc.all()[0])
    evil = {"../escaped.txt": b"x", "secrets/data_key": b"stolen", "materials/ok.txt": b"ok"}
    payload = _pack(dump, evil, manifest)
    sealed = KEY.seal_bytes(payload, "jobradar-backup-v1")
    (data_dir / "backups" / made.name).write_bytes(
        MAGIC + sealed.key_id.encode() + sealed.nonce + sealed.ciphertext
    )
    svc.restore(CLI, made.name)
    assert not (data_dir.parent / "escaped.txt").exists()
    assert (data_dir / "secrets" / "data_key").read_text() == "never-in-a-backup"
    assert (data_dir / "materials" / "ok.txt").read_bytes() == b"ok"


def test_prune_keeps_seven_daily_four_weekly_six_monthly(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    svc = make(sessions, migrated, data_dir)
    folder = data_dir / "backups"
    folder.mkdir()
    start = NOW
    for i in range(400):  # one backup a day for 400 days, two on the newest day
        at = start - timedelta(days=i)
        (folder / f"jobradar-{at:%Y%m%dT%H%M%SZ}.jrbk").write_bytes(b"x")
    (folder / f"jobradar-{start - timedelta(hours=1):%Y%m%dT%H%M%SZ}.jrbk").write_bytes(b"x")
    (folder / "notes.txt").write_text("not mine")
    removed = svc.prune()
    kept = svc.all()
    assert 7 <= len(kept) <= 7 + 4 + 6
    assert kept[0].created_at == start  # the newest is always kept
    assert (folder / "notes.txt").exists() and "notes.txt" not in removed
    ages = sorted((start - b.created_at).days for b in kept)
    assert ages[:7] == list(range(7)) and max(ages) < 200


def test_pgtools_missing_and_docker_command_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    target = Target.from_url("postgresql://jr:s3cret@127.0.0.1:5544/jobradar")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(PgToolError, match="JR_DB_CONTAINER"):
        PgTools().dump(target)
    monkeypatch.setattr(
        shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None
    )
    tools = PgTools(container="jobradar-postgres")
    cmd, env = tools._command("pg_dump", target, ["-Fc", "-d", target.database])
    assert cmd[:5] == ["docker", "exec", "-i", "-e", "PGPASSWORD"]
    assert "s3cret" not in " ".join(cmd) and env["PGPASSWORD"] == "s3cret"
    with pytest.raises(PgToolError):
        PgTools(container="bad name; rm")
    with pytest.raises(PgToolError):
        Target.from_url("postgresql://u@h/db;drop")
    os.environ.pop("PGPASSWORD", None)


def test_pg_errors_never_show_the_password() -> None:
    target = Target.from_url("postgresql://nobody:hunter2pw@127.0.0.1:1/nothing")
    with pytest.raises(PgToolError) as info:
        PgTools(timeout_s=20).dump(target)
    assert "hunter2pw" not in str(info.value)


def test_nightly_schedule_backs_up_tests_and_alerts_on_failure(
    sessions: sessionmaker[Session], migrated: str, data_dir: Path
) -> None:
    import time

    from jobradar.application.schedules import ScheduleService
    from jobradar.application.worker import Worker
    from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns

    schedules = ScheduleService(sessions)
    alerts: list[tuple[str, str]] = []

    def run_once(backups: BackupService) -> str:
        sched = schedules.create(CLI, f"Backup {len(alerts)}{time.time_ns()}", "backup",
                                 "30 2 * * *", params={"verify": True})  # fmt: skip
        with sessions.begin() as s:
            s.execute(text("UPDATE schedule SET enabled = (id = :i), next_run_at = now() - "
                           "interval '1 minute'"), {"i": sched.id})  # fmt: skip
        worker = Worker(sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), schedules,  # type: ignore[arg-type]
                        backups=backups, alert=lambda k, m: alerts.append((k, m)))  # fmt: skip
        try:
            assert worker.tick() == 1
            deadline = time.monotonic() + 30
            while not schedules.events(sched.id) and time.monotonic() < deadline:
                time.sleep(0.05)
        finally:
            worker.stop(wait=True)
        event = schedules.events(sched.id)[0]
        return f"{event.kind}: {event.detail}"

    ok = run_once(make(sessions, migrated, data_dir))
    assert ok.startswith("fired:") and "restore test passed" in ok and alerts == []

    def no_key() -> DataKey:
        from jobradar.infrastructure.crypto import DataKeyError

        raise DataKeyError("no data key yet")

    broken = BackupService(sessions, migrated, data_dir, no_key, PgTools(), clock=lambda: NOW)
    failed = run_once(broken)
    assert failed.startswith("failed:") and alerts and "Nightly backup failed" in alerts[0][1]


def test_client_version_mismatch_prefers_the_container(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/usr/bin/{name}")
    tools = PgTools(container="jobradar-postgres")
    tools._local_major = 17
    assert tools.mode(16) == "docker"  # pg_dump 17 archives do not restore into 16
    assert tools.mode(17) == "local" and tools.mode(None) == "local"
    lone = PgTools()
    lone._local_major = 17
    with pytest.raises(PgToolError, match="version 17 but the database is PostgreSQL 16"):
        lone.mode(16)
    lone._local_major = 15
    assert lone.mode(16) == "local"  # pg_dump itself explains that it is too old
    target = Target.from_url("postgresql://jr@h/db").on_server(16)
    assert target.with_database("other").server_major == 16


def test_local_major_reads_the_installed_client() -> None:
    major = PgTools().local_major()
    assert major is not None and major >= 12
