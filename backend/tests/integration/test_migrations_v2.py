"""v2 migrations 0011-0012 on a realistic self-hosted database (TC-MIG-01..03, 05, 06).

The suite's database is taken back to 0010, filled the way a personal install is (owner,
sessions, decisions, audit), then upgraded. Afterwards every test leaves it at head again.
"""

from __future__ import annotations

import base64
import hashlib
import shutil
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from jobradar import bootstrap
from jobradar.application.actor import Actor
from jobradar.application.auth import AuthService, hash_password, owner_user_id
from jobradar.application.backups import BackupInfo, BackupService
from jobradar.application.upgrade_checks import UpgradeChecks
from jobradar.config.settings import Settings
from jobradar.infrastructure.crypto import DataKey
from jobradar.infrastructure.pgtools import PgTools
from jobradar.interfaces.cli import main as cli_main

pytestmark = pytest.mark.integration
CLI = Actor.cli()
HEAD = "0030"
PASSWORD = "correct horse battery"
USER_OWNED = (  # at head (0014 names)
    "preference_revision", "profile_revision", "claim", "material", "material_claim_ref",
    "artifact", "export", "employer_score", "application", "application_event",
    "notification", "telegram_link_token", "telegram_account", "gmail_account",
    "email_message", "apply_assist_run",
)  # fmt: skip
# ADR-V2-019 renames (0014) of the checked tables.
AT_HEAD = {"web_session": "user_session", "company": "employer",
           "company_decision": "employer_decision", "source": "source_provider"}  # fmt: skip
# Tables that exist at 0010 and whose content must survive an upgrade and a downgrade.
CHECKED = ("owner_account", "web_session", "company", "company_decision", "audit_event",
           "schedule", "source")  # fmt: skip


@pytest.fixture
def at_0010(alembic_config: Config, sessions: sessionmaker[Session]) -> Iterator[Config]:
    command.downgrade(alembic_config, "0010")
    yield alembic_config
    command.upgrade(alembic_config, "head")


def _seed_0010(sessions: sessionmaker[Session], hashed: str) -> None:
    now = datetime.now(UTC)
    with sessions.begin() as s:
        s.execute(
            text("INSERT INTO owner_account (id, username, password_hash) VALUES (1, 'amit', :h)"),
            {"h": hashed},
        )
        for i in range(3):
            s.execute(
                text(
                    "INSERT INTO web_session (id, token_sha256, expires_at) "
                    "VALUES (gen_random_uuid(), :t, :e)"
                ),
                {"t": f"{i:064d}", "e": now + timedelta(days=1)},
            )
        s.execute(
            text(
                "INSERT INTO schedule (id, name, kind, cron, timezone, params, enabled) VALUES "
                "(gen_random_uuid(), 'Job search', 'pipeline', '0 */6 * * *', 'Europe/Berlin', "
                "'{}', true)"
            )
        )
        company = s.scalar(text("SELECT id FROM company LIMIT 1"))
        for kind in ("web", "system"):
            s.execute(
                text(
                    "INSERT INTO company_decision (id, company_id, from_status, to_status, "
                    "actor_kind, idempotency_key) VALUES (gen_random_uuid(), :c, 'suggested', "
                    "'approved', :k, :key)"
                ),
                {"c": company, "k": kind, "key": f"seed-{kind}"},
            )
        for kind in ("cli", "system"):
            s.execute(
                text(
                    "INSERT INTO audit_event (actor_kind, action, details) "
                    "VALUES (:k, 'seed', '{}')"
                ),
                {"k": kind},
            )
        s.execute(
            text(
                "INSERT INTO telegram_link (id, user_id, chat_id, name, delivery) "
                "VALUES (gen_random_uuid(), 7770001, 7770002, 'Amit', 'ok')"
            )
        )


def _checksums(sessions: sessionmaker[Session], *, at_head: bool = False) -> dict[str, str]:
    """Content hashes of the checked tables, keyed by their 0010 names."""
    out = {}
    with sessions() as s:
        for name in CHECKED:
            table = AT_HEAD.get(name, name) if at_head else name
            cols = s.scalars(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = :t "
                    "AND column_name NOT IN ('user_id','actor_user_id','ip_prefix','request_id',"
                    "'tier','tier_evidence','registry_qid') "  # added later, empty by default
                    "ORDER BY column_name"
                ),
                {"t": table},
            ).all()
            select_list = ", ".join(f'"{c}"' for c in cols)
            query = f'SELECT {select_list} FROM "{table}" ORDER BY {select_list}'  # noqa: S608
            rows = s.execute(text(query)).all()
            out[name] = hashlib.sha256(repr([tuple(r) for r in rows]).encode()).hexdigest()
    return out


def test_upgrade_makes_the_owner_user_one_and_keeps_everything(
    at_0010: Config, sessions: sessionmaker[Session]
) -> None:
    hashed = hash_password(PASSWORD)
    _seed_0010(sessions, hashed)
    before = _checksums(sessions)

    command.upgrade(at_0010, "head")

    with sessions() as s:
        users = s.execute(
            text("SELECT id, email, role, status, timezone, email_verified_at FROM app_user")
        ).all()
        assert len(users) == 1
        uid, email, role, status, tz, verified = users[0]
        assert (email, role, status) == ("amit@localhost", "admin", "active")
        assert tz == "Europe/Berlin"  # from the owner's existing schedules, never assumed
        assert verified is not None
        identity = s.execute(
            text("SELECT provider, subject, password_hash FROM user_identity WHERE user_id=:u"),
            {"u": uid},
        ).one()
        assert identity == ("password", "amit@localhost", hashed)  # TC-MIG-02: same hash
        assert (
            s.scalar(text("SELECT count(*) FROM user_session WHERE user_id = :u"), {"u": uid}) == 3
        )
        decisions = dict(s.execute(text("SELECT actor_kind, user_id FROM employer_decision")).all())
        # The linked chat before the upgrade is still the linked chat, now owned by the user.
        link = s.execute(
            text("SELECT telegram_user_id, chat_id, user_id, unlinked_at FROM telegram_account")
        ).one()
        assert link == (7770001, 7770002, uid, None)
        assert decisions == {"web": uid, "system": None}
        audit = dict(s.execute(text("SELECT actor_kind, actor_user_id FROM audit_event")).all())
        assert audit["cli"] == uid and audit["system"] is None
        for table in USER_OWNED:
            query = f'SELECT count(*) FROM "{table}" WHERE user_id IS NULL'  # noqa: S608
            missing = s.scalar(text(query))
            assert missing == 0, table
    assert _checksums(sessions, at_head=True) == before  # TC-MIG-01: nothing existing changed

    # TC-MIG-03: down to 0010 restores shape and data exactly, and up again works.
    command.downgrade(at_0010, "0010")
    with sessions() as s:
        assert s.scalar(text("SELECT to_regclass('public.app_user')")) is None
    assert _checksums(sessions) == before
    command.upgrade(at_0010, "head")
    assert _checksums(sessions, at_head=True) == before


def test_owner_signs_in_as_before_and_sessions_carry_the_user(
    at_0010: Config, sessions: sessionmaker[Session]
) -> None:
    _seed_0010(sessions, hash_password(PASSWORD))
    command.upgrade(at_0010, "head")
    auth = AuthService(sessions)
    result = auth.login("amit", PASSWORD, client_key="t")
    with sessions() as s:
        uid = owner_user_id(s)
        last_login = s.scalar(text("SELECT last_login_at FROM app_user"))
    assert uid is not None and last_login is not None
    assert result.session.user_id == str(uid)
    assert auth.authenticate(result.token).user_id == str(uid)


def test_empty_database_gets_no_user_until_a_password_is_set(
    at_0010: Config, sessions: sessionmaker[Session]
) -> None:  # TC-MIG-05
    command.upgrade(at_0010, "head")
    with sessions() as s:
        assert s.scalar(text("SELECT count(*) FROM app_user")) == 0
    auth = AuthService(sessions)
    auth.set_password(CLI, "owner", PASSWORD)
    with sessions() as s:
        row = s.execute(text("SELECT email, role FROM app_user")).one()
        stored = s.scalar(text("SELECT password_hash FROM owner_account"))
        mirrored = s.scalar(text("SELECT password_hash FROM user_identity"))
    assert tuple(row) == ("owner@localhost", "admin")
    assert mirrored == stored


def test_password_changes_and_upgrades_stay_mirrored(sessions: sessionmaker[Session]) -> None:
    auth = AuthService(sessions)
    auth.set_password(CLI, "owner", PASSWORD)
    auth.set_password(CLI, "amit", PASSWORD + "!")  # rename and new password
    with sessions() as s:
        assert s.scalars(text("SELECT email FROM app_user")).all() == ["amit@localhost"]
        identity = s.execute(text("SELECT subject, password_hash FROM user_identity")).one()
        stored = s.scalar(text("SELECT password_hash FROM owner_account"))
    assert identity == ("amit@localhost", stored)
    # A weaker (older) hash is upgraded at sign-in in both places.
    salt = b"0123456789abcdef"
    digest = hashlib.scrypt((PASSWORD + "!").encode(), salt=salt, n=2**16, r=8, p=1, maxmem=2**27)
    b64 = base64.urlsafe_b64encode
    weak = f"scrypt$65536$8$1${b64(salt).decode()}${b64(digest).decode()}"
    with sessions.begin() as s:
        s.execute(text("UPDATE owner_account SET password_hash = :h"), {"h": weak})
        s.execute(text("UPDATE user_identity SET password_hash = :h"), {"h": weak})
    auth.login("amit", PASSWORD + "!", client_key="t")
    with sessions() as s:
        stored = s.scalar(text("SELECT password_hash FROM owner_account"))
        mirrored = s.scalar(text("SELECT password_hash FROM user_identity"))
    assert stored.startswith("scrypt$131072$") and mirrored == stored


# ------------------------------------------------------------------ backup guard


runner = CliRunner()


@pytest.fixture
def guarded_cli(
    at_0010: Config, monkeypatch: pytest.MonkeyPatch, migrated: str, tmp_path: Path
) -> Iterator[Settings]:
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data")  # type: ignore[arg-type]
    bootstrap.services.cache_clear()
    monkeypatch.setattr(cli_main, "services", lambda: bootstrap.build_services(settings))
    monkeypatch.setattr(cli_main, "_alembic_config", lambda: at_0010)
    yield settings


def test_upgrade_refuses_without_a_fresh_verified_backup(
    guarded_cli: Settings, sessions: sessionmaker[Session]
) -> None:  # TC-MIG-06
    result = runner.invoke(cli_main.app, ["db", "upgrade"])
    assert result.exit_code == 1
    assert "need a backup from the last 24 hours" in result.output
    with sessions() as s:
        assert s.scalar(text("SELECT version_num FROM alembic_version")) == "0010"


def test_upgrade_proceeds_with_a_fresh_verified_backup(
    guarded_cli: Settings, monkeypatch: pytest.MonkeyPatch, sessions: sessionmaker[Session]
) -> None:
    info = BackupInfo("jobradar-20261207T000000Z.jrbak", datetime.now(UTC), 1)
    monkeypatch.setattr(BackupService, "fresh_verified", lambda self, max_age=None: info)
    result = runner.invoke(cli_main.app, ["db", "upgrade"])
    assert result.exit_code == 0, result.output
    assert "Verified backup jobradar-20261207T000000Z.jrbak found" in result.output
    with sessions() as s:
        assert s.scalar(text("SELECT version_num FROM alembic_version")) == HEAD


def test_upgrade_can_be_forced_by_the_operator(
    guarded_cli: Settings, sessions: sessionmaker[Session]
) -> None:
    result = runner.invoke(cli_main.app, ["db", "upgrade", "--i-have-a-backup"])
    assert result.exit_code == 0, result.output
    with sessions() as s:
        assert s.scalar(text("SELECT version_num FROM alembic_version")) == HEAD


def test_fresh_verified_checks_age_and_verification(
    sessions: sessionmaker[Session], tmp_path: Path
) -> None:
    now = datetime(2026, 12, 7, 12, tzinfo=UTC)
    svc = BackupService(
        sessions,
        "",
        tmp_path,
        lambda: None,
        None,
        clock=lambda: now,  # type: ignore[arg-type]
    )
    old = BackupInfo("old", now - timedelta(hours=25), 1)
    new = BackupInfo("new", now - timedelta(hours=1), 1)
    svc.all = lambda: [new, old]  # type: ignore[method-assign]
    svc.last_verified = lambda: None  # type: ignore[method-assign]
    assert svc.fresh_verified() is None  # nothing verified
    svc.last_verified = lambda: ("old", now)  # type: ignore[method-assign]
    assert svc.fresh_verified() is None  # verified, but too old
    svc.last_verified = lambda: ("new", now)  # type: ignore[method-assign]
    assert svc.fresh_verified() == new


def test_backup_audit_works_on_the_previous_schema(
    at_0010: Config, sessions: sessionmaker[Session]
) -> None:
    """The upgrade needs a backup first, made by the *new* code on the *old* schema."""
    from jobradar.application import audit

    with sessions.begin() as s:
        audit.record_any_schema(s, CLI, "backup.verified", "backup", "b1", problems=0)
    with sessions() as s:
        assert s.scalar(text("SELECT target_id FROM audit_event WHERE action='backup.verified'"))


@pytest.mark.skipif(shutil.which("pg_dump") is None, reason="pg_dump not installed")
def test_verify_v2_passes_after_the_upgrade_and_catches_lost_rows(
    at_0010: Config, sessions: sessionmaker[Session], migrated: str, tmp_path: Path
) -> None:  # TC-MIG-04: DATABASE_MIGRATIONS §6
    hashed = hash_password(PASSWORD)
    _seed_0010(sessions, hashed)
    backups = BackupService(sessions, migrated, tmp_path, lambda: DataKey(b"v" * 32), PgTools())
    before = backups.create(CLI)  # the backup the upgrade insists on, at 0010
    assert before.tables["company"] >= 1
    command.upgrade(at_0010, "head")

    checks = UpgradeChecks(
        sessions, expected_head=lambda: HEAD, baseline=lambda: backups.counts_before(HEAD)
    )
    results = {c.name: c for c in checks.run()}
    failed = [c for c in results.values() if c.result == "fail"]
    assert failed == []
    assert results["Row conservation"].result == "pass"
    assert before.name in results["Row conservation"].detail
    assert "owned by the owner" in results["Telegram"].detail
    assert results["Sign-in"].detail == "owner password hash identical"
    assert results["Job and match"].result == "pass"
    assert results["Lifecycle"].result == "pass"

    with sessions.begin() as s:  # a lost row and a changed hash are caught
        s.execute(text("DELETE FROM schedule"))
        s.execute(text("UPDATE user_identity SET password_hash = 'x'"))
    results = {c.name: c for c in checks.run()}
    assert results["Row conservation"].result == "fail"
    assert "schedule" in results["Row conservation"].detail
    assert results["Sign-in"].result == "fail"


def test_verify_v2_without_a_baseline_backup_fails(sessions: sessionmaker[Session]) -> None:
    checks = UpgradeChecks(sessions, expected_head=lambda: HEAD, baseline=lambda: None)
    rows = {c.name: c for c in checks.run()}
    assert rows["Row conservation"].result == "fail"
    assert rows["Schema"].result == "pass"
    assert rows["Ownership"].result == "pass"
