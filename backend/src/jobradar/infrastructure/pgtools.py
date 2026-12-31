"""pg_dump / pg_restore, run locally or inside the database's Docker container.

On the owner's Mac PostgreSQL runs in Docker and the host usually has no PostgreSQL
client, so the tools fall back to ``docker exec <container>``. Arguments are always
passed as a list (never through a shell), and the password only through the
environment, never on a command line.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass

from sqlalchemy.engine import make_url

_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,62}$")
_SNAPSHOT = re.compile(r"^[0-9A-Fa-f]+(?:-[0-9A-Fa-f]+){1,3}$")  # pg_export_snapshot()


class PgToolError(Exception):
    """A dump or restore failed. The message never contains the password."""


@dataclass(frozen=True, slots=True)
class Target:
    host: str
    port: int
    user: str
    password: str | None
    database: str
    server_major: int | None = None  # the server's major version, when known

    @classmethod
    def from_url(cls, url: str) -> Target:
        parsed = make_url(url)
        database = parsed.database or ""
        user = parsed.username or "postgres"
        for value in (database, user):
            if not _NAME.match(value):
                raise PgToolError("the database URL has an unusual name; refusing to run tools")
        return cls(parsed.host or "localhost", parsed.port or 5432, user, parsed.password,
                   database)  # fmt: skip

    def with_database(self, name: str) -> Target:
        if not _NAME.match(name):
            raise PgToolError("bad database name")
        return Target(self.host, self.port, self.user, self.password, name, self.server_major)

    def on_server(self, major: int | None) -> Target:
        return Target(self.host, self.port, self.user, self.password, self.database, major)


class PgTools:
    def __init__(self, *, container: str = "", timeout_s: float = 900.0) -> None:
        if container and not _NAME.match(container):
            raise PgToolError("bad container name")
        self._container = container
        self._timeout = timeout_s
        self._local_major: int | None = None

    def local_major(self) -> int | None:
        """Major version of the local pg_dump (None when unknown)."""
        if self._local_major is None:
            try:
                out = subprocess.run(
                    ["pg_dump", "--version"],  # noqa: S607 (same lookup as the dump itself)
                    capture_output=True,
                    timeout=10,
                    check=False,
                ).stdout.decode("ascii", "replace")
            except (OSError, subprocess.TimeoutExpired):
                return None
            match = re.search(r"(\d+)(?:\.\d+)?", out)
            self._local_major = int(match.group(1)) if match else None
        return self._local_major

    def mode(self, server_major: int | None = None) -> str:
        """local, docker or missing. A local client of another major version than the
        server is skipped in favour of the container: pg_dump 17 writes settings that a
        PostgreSQL 16 server rejects on restore."""
        local = bool(shutil.which("pg_dump") and shutil.which("pg_restore"))
        docker = bool(self._container and shutil.which("docker"))
        client = self.local_major() if local and server_major else None
        if local and (client is None or client == server_major):
            return "local"
        if docker:
            return "docker"
        if local and client is not None and server_major is not None and client > server_major:
            raise PgToolError(
                f"the local pg_dump is version {client} but the database is PostgreSQL "
                f"{server_major}; install the version {server_major} client or set "
                "JR_DB_CONTAINER so the database's own tools are used"
            )
        return "local" if local else "missing"

    def _command(
        self, tool: str, target: Target, args: list[str]
    ) -> tuple[list[str], dict[str, str]]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        mode = self.mode(target.server_major)
        if mode == "local":
            if target.password:
                env["PGPASSWORD"] = target.password
            return [tool, "-h", target.host, "-p", str(target.port), "-U", target.user, *args], env
        if mode == "docker":
            cmd = ["docker", "exec", "-i"]
            if target.password:
                cmd += ["-e", "PGPASSWORD"]  # value passed through the environment only
                env["PGPASSWORD"] = target.password
            return [*cmd, self._container, tool, "-U", target.user, *args], env
        raise PgToolError(
            "pg_dump was not found, and no database container is configured "
            "(JR_DB_CONTAINER). Install the PostgreSQL client or set the container name."
        )

    def _run(self, cmd: list[str], env: dict[str, str], stdin: bytes | None = None) -> bytes:
        try:
            done = subprocess.run(  # noqa: S603 (fixed argument list, no shell)
                cmd, input=stdin, capture_output=True, env=env, timeout=self._timeout,
                check=False,
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            raise PgToolError(f"{cmd[0]} timed out") from None
        except OSError as exc:
            raise PgToolError(f"could not start {cmd[0]}: {exc.strerror}") from None
        if done.returncode != 0:
            message = done.stderr.decode("utf-8", "replace").strip().splitlines()
            tail = " ".join(message[-2:])[:300] if message else f"exit {done.returncode}"
            raise PgToolError(tail.replace(env.get("PGPASSWORD", "\0") or "\0", "***"))
        return done.stdout

    def dump(
        self, target: Target, *, snapshot: str | None = None, without_rows: tuple[str, ...] = ()
    ) -> bytes:
        """A custom-format dump; with ``snapshot``, of exactly what that snapshot sees.
        Tables in ``without_rows`` are dumped empty (structure only)."""
        args = ["-Fc", "--no-owner", "--no-privileges", "-d", target.database]
        if snapshot is not None:
            if not _SNAPSHOT.match(snapshot):
                raise PgToolError("bad snapshot name")
            args = [f"--snapshot={snapshot}", *args]
        for table in without_rows:
            if not _NAME.match(table):
                raise PgToolError("bad table name")
            args = [f"--exclude-table-data=public.{table}", *args]
        cmd, env = self._command("pg_dump", target, args)
        data = self._run(cmd, env)
        if not data.startswith(b"PGDMP"):
            raise PgToolError("pg_dump did not return a custom-format archive")
        return data

    def restore(self, target: Target, dump: bytes, *, clean: bool) -> None:
        args = ["--no-owner", "--no-privileges", "--exit-on-error", "-d", target.database]
        if clean:
            args = ["--clean", "--if-exists", "--single-transaction", *args]
        cmd, env = self._command("pg_restore", target, args)
        self._run(cmd, env, stdin=dump)
