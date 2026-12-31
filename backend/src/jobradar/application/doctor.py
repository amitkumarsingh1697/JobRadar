"""`jobradar doctor`: one read-only health report across everything JobRadar depends on.

Every check is independent and never raises: a broken dependency becomes a FAIL or WARN
line with a short hint, so the report always prints in full. Nothing here changes state,
and no check prints a secret (only presence, permissions, ages and counts).
"""

from __future__ import annotations

import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.ai_providers import AiProviderService
from jobradar.application.backups import BackupService
from jobradar.application.gmail import GmailService
from jobradar.application.schedules import ScheduleService
from jobradar.application.telegram import TelegramService
from jobradar.config.settings import get_settings
from jobradar.config.validation import ConfigIssue
from jobradar.infrastructure.crypto import DataKey, DataKeyError, key_file
from jobradar.observability import files

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"
GiB = 1024**3
BACKUP_MAX_AGE = timedelta(hours=36)  # nightly, plus slack for a Mac that slept
VERIFY_MAX_AGE = timedelta(days=8)
GMAIL_MAX_AGE = timedelta(hours=3)  # hourly sync
OVERDUE = timedelta(hours=1)  # an enabled schedule this late means the worker is not running
FAILED_WINDOW = timedelta(hours=24)
FILES_STALE = timedelta(minutes=20)  # the server reports every 5 minutes


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    level: str
    detail: str
    hint: str = ""


class ModelServer(Protocol):
    model: str

    def models(self) -> list[str]: ...


class DoctorService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        data_dir: Path,
        *,
        expected_head: Callable[[], str | None],
        data_key: Callable[[], DataKey],
        server_up: Callable[[], bool],
        schedules: ScheduleService,
        telegram: TelegramService,
        gmail: GmailService,
        backups: BackupService,
        llm: Callable[[], ModelServer] | None,
        ai: AiProviderService | None = None,
        disk_free: Callable[[Path], int] | None = None,
        config_issues: Callable[[], list[ConfigIssue]] = list,
        isolation_required: bool = False,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._data_dir = data_dir
        self._head = expected_head
        self._data_key = data_key
        self._server_up = server_up
        self._schedules = schedules
        self._telegram = telegram
        self._gmail = gmail
        self._backups = backups
        self._llm = llm
        self._ai = ai
        self._disk_free = disk_free or _free_bytes
        self._config_issues = config_issues
        self._isolation_required = isolation_required
        self._now = clock

    def run(self) -> list[Check]:
        checks: list[tuple[str, Callable[[], Check]]] = [
            ("Config", self._config),
            ("Database", self._database),
            ("Data isolation", self._isolation),
            ("Data key", self._key),
            ("Web server", self._server),
            ("Schedules", self._schedule_health),
            ("Backups", self._backup_health),
            ("Telegram", self._telegram_health),
            ("Gmail", self._gmail_health),
            ("Local model", self._model),
            ("Disk space", self._disk),
            ("Open files", self._open_files),
        ]
        out = []
        for name, check in checks:
            try:
                out.append(check())
            except Exception as exc:  # a check must never take the report down
                out.append(Check(name, FAIL, f"check crashed ({type(exc).__name__})"))
        return out

    # ------------------------------------------------------------------ checks

    def _config(self) -> Check:
        issues = self._config_issues()
        if not issues:
            return Check("Config", OK, "valid")
        level = FAIL if any(i.level == "error" for i in issues) else WARN
        first = issues[0]
        more = f" (+{len(issues) - 1} more)" if len(issues) > 1 else ""
        return Check("Config", level, f"{first.env_var}: {first.message}{more}",
                     "Run: jobradar config check")  # fmt: skip

    def schema_state(self) -> str:
        """`current`, `outdated` or `unavailable`, for the readiness probe (no details)."""
        try:
            with self._sessions() as session:
                current = session.scalar(text("SELECT version_num FROM alembic_version"))
        except Exception:
            return "unavailable"
        head = self._head()
        return "outdated" if head and current != head else "current"

    def _database(self) -> Check:
        try:
            with self._sessions() as session:
                current = session.scalar(text("SELECT version_num FROM alembic_version"))
        except Exception:
            return Check(
                "Database",
                FAIL,
                "not reachable",
                "Start PostgreSQL (Docker Desktop) and check JR_DATABASE_URL.",
            )
        head = self._head()
        if head and current != head:
            return Check("Database", WARN, f"schema at {current or 'nothing'}, code expects {head}",
                         "Run: jobradar db upgrade")  # fmt: skip
        return Check("Database", OK, f"reachable, schema at {current}")

    def _isolation(self) -> Check:
        """Row-level security (0013) binds only a role that owns nothing and may not
        bypass it. SaaS needs that; the single-user edition does not."""
        if not self._isolation_required:
            return Check("Data isolation", SKIP, "single-user edition")
        with self._sessions() as session:
            row = session.execute(
                text(
                    "SELECT r.rolsuper, r.rolbypassrls, "
                    "pg_has_role(current_user, c.relowner, 'USAGE') "
                    "FROM pg_roles r, pg_class c "
                    "WHERE r.rolname = current_user AND c.oid = 'public.application'::regclass"
                )
            ).one()
        superuser, bypass, owner = row
        if superuser or bypass or owner:
            why = "a superuser" if superuser else "BYPASSRLS" if bypass else "the tables' owner"
            return Check(
                "Data isolation",
                FAIL,
                f"the app connects as {why}, so row-level security does not apply",
                "Connect JR_DATABASE_URL as a role that owns no tables (DEPLOYMENT_RUNBOOK).",
            )
        return Check("Data isolation", OK, "row-level security applies to the app's role")

    def _key(self) -> Check:
        from_env = bool(os.environ.get("JR_DATA_KEY"))
        try:
            self._data_key()
        except DataKeyError as exc:
            hint = "Run: jobradar secrets init" if "no data key" in str(exc) else ""
            return Check("Data key", FAIL if not hint else WARN, str(exc).split(":")[0], hint)
        if from_env:
            return Check("Data key", OK, "loaded from JR_DATA_KEY")
        path = key_file(self._data_dir)
        loose = [p.name for p, want in ((path, 0o600), (path.parent, 0o700))
                 if stat.S_IMODE(p.stat().st_mode) & ~want]  # fmt: skip
        if loose:
            return Check("Data key", WARN, f"readable by other users: {', '.join(loose)}",
                         f"Run: chmod 600 {path} && chmod 700 {path.parent}")  # fmt: skip
        return Check("Data key", OK, "present, private (keep a copy somewhere safe)")

    def _open_files(self) -> Check:
        return _files_check(files.read_status(self._data_dir), self._now())

    def _server(self) -> Check:
        if self._server_up():
            return Check("Web server", OK, "answering /healthz")
        return Check("Web server", WARN, "not answering",
                     "Start it with `jobradar api` or check the launchd service.")  # fmt: skip

    def _schedule_health(self) -> Check:
        now = self._now()
        enabled = [s for s in self._schedules.all() if s.enabled]
        if not enabled:
            return Check("Schedules", WARN, "none enabled", "Nothing runs on its own.")
        overdue = [s.name for s in enabled if s.next_run_at and now - s.next_run_at > OVERDUE]
        failed = [
            s.name for s in enabled
            if any(e.kind == "failed" and now - e.at < FAILED_WINDOW
                   for e in self._schedules.events(s.id, limit=5))
        ]  # fmt: skip
        if overdue:
            return Check("Schedules", WARN, f"overdue: {', '.join(overdue)}",
                         "The background worker is not running; start the server.")  # fmt: skip
        if failed:
            return Check("Schedules", WARN, f"failed in the last day: {', '.join(failed)}",
                         "See the Schedules page for the error.")  # fmt: skip
        return Check("Schedules", OK, f"{len(enabled)} enabled, all on time")

    def _backup_health(self) -> Check:
        now = self._now()
        backups = self._backups.all()
        if not backups:
            return Check("Backups", WARN, "no backups yet", "Run: jobradar backup create")
        newest = backups[0]
        age = now - newest.created_at
        if age > BACKUP_MAX_AGE:
            return Check(
                "Backups",
                WARN,
                f"newest is {_ago(age)} old",
                "Check the Nightly backup schedule, or run: jobradar backup create",
            )
        verified = self._backups.last_verified()
        if verified is None or now - verified[1] > VERIFY_MAX_AGE:
            when = "never" if verified is None else f"{_ago(now - verified[1])} ago"
            return Check("Backups", WARN, f"newest {_ago(age)} old; restore last tested {when}",
                         "Run: jobradar backup verify")  # fmt: skip
        return Check("Backups", OK, f"{len(backups)} kept, newest {_ago(age)} old, "
                                    f"restore tested {_ago(now - verified[1])} ago")  # fmt: skip

    def _telegram_health(self) -> Check:
        status = self._telegram.status()
        if status.status in ("not_configured", "disconnected"):
            return Check("Telegram", SKIP, "not set up")
        if status.status != "connected":
            return Check("Telegram", WARN, f"bot is {status.status}",
                         "Is the server running? Otherwise re-check the token.")  # fmt: skip
        if status.linked_user_id is None:
            return Check("Telegram", WARN, "bot connected but no account linked",
                         "Run: jobradar telegram pair")  # fmt: skip
        return Check("Telegram", OK, f"@{status.bot_username} connected and linked")

    def _gmail_health(self) -> Check:
        accounts = [a for a in self._gmail.accounts()
                    if a.status not in ("not_configured", "disconnected")]  # fmt: skip
        if not accounts:
            return Check("Gmail", SKIP, "not connected")
        several = len(accounts) > 1
        ages = []
        for a in accounts:
            who = f"{a.email}: " if several else ""
            if a.status != "connected":
                return Check("Gmail", WARN, f"{who}{a.status}: {a.last_error or 'no detail'}",
                             "Reconnect with: jobradar gmail connect")  # fmt: skip
            if a.last_sync_at is None:
                return Check("Gmail", WARN, f"{who}connected, never synced",
                             "Run: jobradar gmail sync")  # fmt: skip
            age = self._now() - a.last_sync_at
            if age > GMAIL_MAX_AGE:
                return Check("Gmail", WARN, f"{who}last sync {_ago(age)} ago",
                             "Is the server running?")  # fmt: skip
            ages.append(age)
        waiting = accounts[0].pending_review
        pending = f", {waiting} to review" if waiting else ""
        count = f"{len(accounts)} accounts, " if several else ""
        return Check("Gmail", OK, f"{count}synced {_ago(max(ages))} ago{pending}")

    def _model(self) -> Check:
        """The AI in use: the outside provider that is switched on, or the local model.
        Reads what is stored; asking the provider could cost money."""
        on = next((p for p in self._ai.view().providers if p.active), None) if self._ai else None
        if on is not None:
            used, limit = on.used.tokens, on.monthly_token_limit
            text_used = f"{on.name} ({on.model}), {used:,} of {limit:,} tokens this month"
            if on.last_error:
                return Check("AI provider", WARN, f"{on.name}: {on.last_error}",
                             "Open Settings, AI and test it again.")  # fmt: skip
            if used >= limit * 0.9:
                return Check("AI provider", WARN, text_used,
                             "At the limit, your approved wording is used as it is.")  # fmt: skip
            return Check("AI provider", OK, text_used)
        if self._llm is None:
            return Check("Local model", SKIP, "LLM features are turned off")
        client = self._llm()
        try:
            models = client.models()
        except Exception:
            return Check(
                "Local model",
                WARN,
                "Ollama is not answering",
                "Open the Ollama app; JobRadar works without it, minus tailoring.",
            )
        if client.model not in models and f"{client.model}:latest" not in models:
            return Check("Local model", WARN, f"{client.model} is not downloaded",
                         f"Run: ollama pull {client.model}")  # fmt: skip
        return Check("Local model", OK, f"Ollama up with {client.model}")

    def _disk(self) -> Check:
        free = self._disk_free(self._data_dir)
        text_free = f"{free / GiB:.1f} GB free"
        if free < 1 * GiB:
            return Check("Disk space", FAIL, text_free, "Backups and exports will start failing.")
        if free < 5 * GiB:
            return Check("Disk space", WARN, text_free, "Free some space soon.")
        return Check("Disk space", OK, text_free)


def _files_check(status: dict[str, Any] | None, now: datetime) -> Check:
    if not status or not isinstance(status.get("at"), str):
        return Check("Open files", SKIP, "the server has not reported yet")
    try:
        at = datetime.fromisoformat(status["at"])
    except ValueError:
        return Check("Open files", SKIP, "the server's report is unreadable")
    count, limit = status.get("open"), status.get("limit")
    if now - at > FILES_STALE:
        return Check("Open files", SKIP, f"last report {_ago(now - at)} old (server not running?)")
    if not isinstance(count, int) or not isinstance(limit, int) or limit <= 0:
        return Check("Open files", OK, f"{count} open, no limit")
    text_ = f"{count} of {limit} in use"
    if count >= files.WARN_SHARE * limit:
        return Check("Open files", WARN, text_,
                     "Restart the server (launchctl kickstart -k gui/$(id -u)/"
                     f"{_agent_label()}) and run `jobradar service install` once.")  # fmt: skip
    if limit <= 256:
        return Check("Open files", WARN, text_,
                     "The limit is launchd's default. Run `jobradar service install` once "
                     "and restart the server.")  # fmt: skip
    return Check("Open files", OK, text_)


def worst(checks: list[Check]) -> str:
    levels = {c.level for c in checks}
    return FAIL if FAIL in levels else WARN if WARN in levels else OK


def _ago(delta: timedelta) -> str:
    seconds = max(0, int(delta.total_seconds()))
    if seconds < 3600:
        return f"{seconds // 60}m"
    if seconds < 2 * 86400:
        return f"{seconds // 3600}h"
    return f"{seconds // 86400}d"


def _free_bytes(path: Path) -> int:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    st = os.statvfs(probe)
    return st.f_bavail * st.f_frsize


def _agent_label() -> str:
    """This install's auto-start label (the owner's, or ``com.jobradar.server.<id>``)."""
    iid = get_settings().instance_id
    return f"com.jobradar.server.{iid}" if iid else "com.jobradar.server"
