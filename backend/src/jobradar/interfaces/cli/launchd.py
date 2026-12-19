"""macOS auto-start: a per-user launchd agent that runs `jobradar api`.

It starts at login, restarts the server if it exits, and needs no admin rights. Only
the owner's own account runs it; it listens on 127.0.0.1 like a manual start.

A second install on the same Mac (``JR_INSTANCE_ID``, e.g. a candidate campaign) gets its
own label, ``com.jobradar.server.<id>``, so installing, removing or restarting one never
touches the other's agent.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import socket
import subprocess
import sys
from pathlib import Path

from jobradar.config.settings import get_settings

LABEL = "com.jobradar.server"  # the owner's install (no instance id)


class ServiceError(Exception):
    pass


def label(instance_id: str | None = None) -> str:
    """The agent label of this install: the owner's, or one per named instance."""
    iid = get_settings().instance_id if instance_id is None else instance_id
    return f"{LABEL}.{iid}" if iid else LABEL


def plist_path(name: str | None = None) -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{name or label()}.plist"


def build_plist(
    backend: Path, uv: str, name: str | None = None, data_dir: Path | None = None
) -> dict[str, object]:
    data = data_dir if data_dir is not None else backend / "data"
    return {
        "Label": name or LABEL,
        "ProgramArguments": [uv, "run", "--project", str(backend), "jobradar", "api"],
        "WorkingDirectory": str(backend),  # so the .env file next to pyproject.toml is read
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 30,  # wait 30 s between restarts (e.g. while Docker starts)
        "ProcessType": "Background",
        # launchd's default soft limit is 256 open files; a busy server ran out and lost
        # name lookups (KI-16). The server also raises its own limit at start.
        "SoftResourceLimits": {"NumberOfFiles": 4096},
        "StandardOutPath": str(data / "server.log"),
        "StandardErrorPath": str(data / "server.log"),
        "EnvironmentVariables": {
            "PATH": os.pathsep.join(
                [str(Path(uv).parent), "/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin"]
            ),
            "PYTHONUNBUFFERED": "1",
        },
    }


def install(backend: Path) -> Path:
    _require_macos()
    backend = backend.resolve()
    if not (backend / "pyproject.toml").is_file() or not (backend / "alembic.ini").is_file():
        raise ServiceError("Run this from the JobRadar backend folder (where pyproject.toml is).")
    uv = shutil.which("uv")
    if uv is None:
        raise ServiceError("uv was not found on PATH.")
    settings = get_settings()
    name = label()
    data = settings.data_dir if settings.data_dir.is_absolute() else backend / settings.data_dir
    if _port_busy(settings.api_host, settings.api_port) and not _loaded(name):
        raise ServiceError(
            f"Port {settings.api_port} is already in use. Stop the server you started by hand "
            "first (for example: kill $(cat data/api.pid)), then run this again."
        )
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = plist_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    if _loaded(name):
        _launchctl("bootout", f"gui/{os.getuid()}/{name}", check=False)
    path.write_bytes(plistlib.dumps(build_plist(backend, uv, name, data)))
    path.chmod(0o600)
    _launchctl("bootstrap", f"gui/{os.getuid()}", str(path))
    return path


def uninstall() -> bool:
    _require_macos()
    name = label()
    path = plist_path(name)
    was = _loaded(name) or path.exists()
    if _loaded(name):
        _launchctl("bootout", f"gui/{os.getuid()}/{name}", check=False)
    path.unlink(missing_ok=True)
    return was


def status() -> str:
    if sys.platform != "darwin":
        return "Auto-start is only available on macOS."
    name = label()
    if not _loaded(name):
        return (
            f"Not installed ({name})."
            if not plist_path(name).exists()
            else f"Installed but not loaded ({name})."
        )
    out = _launchctl("print", f"gui/{os.getuid()}/{name}", check=False)
    keep = ("state =", "pid =", "last exit code", "runs =")
    lines = [line.strip() for line in out.splitlines() if line.strip().startswith(keep)]
    return f"Installed and loaded ({name}).\n" + "\n".join(lines[:6])


def _loaded(name: str) -> bool:
    if sys.platform != "darwin":
        return False
    result = subprocess.run(  # noqa: S603
        ["/bin/launchctl", "print", f"gui/{os.getuid()}/{name}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0


def _launchctl(*args: str, check: bool = True) -> str:
    result = subprocess.run(  # noqa: S603
        ["/bin/launchctl", *args], capture_output=True, text=True, check=False
    )
    if check and result.returncode != 0:
        raise ServiceError(f"launchctl {args[0]} failed: {result.stderr.strip()[:300]}")
    return result.stdout


def _port_busy(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        return sock.connect_ex((host if host != "localhost" else "127.0.0.1", port)) == 0


def _require_macos() -> None:
    if sys.platform != "darwin":
        raise ServiceError("Auto-start is only available on macOS (launchd).")
