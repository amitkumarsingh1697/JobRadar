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


class PgToolError(Exception):
    """A dump or restore failed. The message never contains the password."""


@dataclass(frozen=True, slots=True)
class Target:
    host: str
    port: int
    user: str
    password: str | None
    database: str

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
        return Target(self.host, self.port, self.user, self.password, name)


class PgTools:
    def __init__(self, *, container: str = "", timeout_s: float = 900.0) -> None:
        if container and not _NAME.match(container):
            raise PgToolError("bad container name")
        self._container = container
        self._timeout = timeout_s

    def mode(self) -> str:
        if shutil.which("pg_dump") and shutil.which("pg_restore"):
            return "local"
        if self._container and shutil.which("docker"):
            return "docker"
        return "missing"

    def _command(
        self, tool: str, target: Target, args: list[str]
    ) -> tuple[list[str], dict[str, str]]:
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        mode = self.mode()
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

    def dump(self, target: Target) -> bytes:
        cmd, env = self._command(
            "pg_dump", target, ["-Fc", "--no-owner", "--no-privileges", "-d", target.database]
        )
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
