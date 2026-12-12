"""macOS auto-start: a per-user launchd agent that runs `jobradar api`.

It starts at login, restarts the server if it exits, and needs no admin rights. Only
the owner's own account runs it; it listens on 127.0.0.1 like a manual start.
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

LABEL = "com.jobradar.server"


class ServiceError(Exception):
    pass


def plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def build_plist(backend: Path, uv: str) -> dict[str, object]:
    data = backend / "data"
    return {
        "Label": LABEL,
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
    if _port_busy(settings.api_host, settings.api_port) and not _loaded():
        raise ServiceError(
            f"Port {settings.api_port} is already in use. Stop the server you started by hand "
            "first (for example: kill $(cat data/api.pid)), then run this again."
        )
    (backend / "data").mkdir(mode=0o700, exist_ok=True)
    path = plist_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if _loaded():
        _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}", check=False)
    path.write_bytes(plistlib.dumps(build_plist(backend, uv)))
    path.chmod(0o600)
    _launchctl("bootstrap", f"gui/{os.getuid()}", str(path))
    return path


def uninstall() -> bool:
    _require_macos()
    path = plist_path()
    was = _loaded() or path.exists()
    if _loaded():
        _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}", check=False)
    path.unlink(missing_ok=True)
    return was


def status() -> str:
    if sys.platform != "darwin":
        return "Auto-start is only available on macOS."
    if not _loaded():
        return "Not installed." if not plist_path().exists() else "Installed but not loaded."
    out = _launchctl("print", f"gui/{os.getuid()}/{LABEL}", check=False)
    keep = ("state =", "pid =", "last exit code", "runs =")
    lines = [line.strip() for line in out.splitlines() if line.strip().startswith(keep)]
    return "Installed and loaded.\n" + "\n".join(lines[:6])


def _loaded() -> bool:
    if sys.platform != "darwin":
        return False
    result = subprocess.run(  # noqa: S603
        ["/bin/launchctl", "print", f"gui/{os.getuid()}/{LABEL}"],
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
