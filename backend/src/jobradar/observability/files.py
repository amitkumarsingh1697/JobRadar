"""Open-file headroom for the long-running server (M3.4e, KI-16).

macOS gives a launchd agent a soft limit of 256 open files. When a long-running server
reaches it, every new socket fails, and the first thing to break is the name lookup
(``getaddrinfo``): Telegram, Gmail and job sources all report "nodename nor servname".

* :func:`raise_limit` lifts the soft limit towards :data:`TARGET` (never above the hard
  limit) when the server starts.
* :class:`FileWatch` samples how many files the process holds every few minutes, writes
  the numbers to ``data/open_files.json`` for ``jobradar doctor``, and logs a warning
  when usage passes :data:`WARN_SHARE` of the limit.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog

TARGET = 4096
WARN_SHARE = 0.8
INTERVAL_S = 300.0
STATUS_FILE = "open_files.json"

log = structlog.get_logger(__name__)


def raise_limit(target: int = TARGET) -> tuple[int, int] | None:
    """Raise the soft open-file limit to ``target`` (capped by the hard limit).

    Returns the (soft, hard) limits now in force, or None where the platform has no
    ``resource`` module.
    """
    try:
        import resource  # noqa: PLC0415 (POSIX only)
    except ImportError:  # pragma: no cover - Windows
        return None
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    cap = target if hard == resource.RLIM_INFINITY else min(target, hard)
    if soft != resource.RLIM_INFINITY and soft < cap:
        try:
            resource.setrlimit(resource.RLIMIT_NOFILE, (cap, hard))
            soft = cap
        except (ValueError, OSError) as exc:
            log.warning("files.limit_not_raised", error=str(exc), soft=soft, hard=hard)
    return soft, hard


def soft_limit() -> int | None:
    try:
        import resource  # noqa: PLC0415
    except ImportError:  # pragma: no cover
        return None
    soft = resource.getrlimit(resource.RLIMIT_NOFILE)[0]
    return None if soft == resource.RLIM_INFINITY else int(soft)


def open_files() -> int | None:
    """How many file descriptors this process holds (sockets included)."""
    for folder in ("/dev/fd", "/proc/self/fd"):
        try:
            return max(0, len(os.listdir(folder)) - 1)  # minus the listing's own handle
        except OSError:
            continue
    return None


def sample(now: datetime | None = None) -> dict[str, Any]:
    count, limit = open_files(), soft_limit()
    return {
        "at": (now or datetime.now(UTC)).isoformat(),
        "pid": os.getpid(),
        "open": count,
        "limit": limit,
    }


def read_status(data_dir: Path) -> dict[str, Any] | None:
    try:
        body = json.loads((data_dir / STATUS_FILE).read_text())
    except (OSError, ValueError):
        return None
    return body if isinstance(body, dict) else None


class FileWatch:
    """Background sampler for the server process."""

    def __init__(self, data_dir: Path, interval_s: float = INTERVAL_S) -> None:
        self._path = data_dir / STATUS_FILE
        self._interval = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="jr-files", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def check(self) -> dict[str, Any]:
        body = sample()
        count, limit = body["open"], body["limit"]
        if count is not None and limit and count >= WARN_SHARE * limit:
            log.warning("files.headroom_low", open=count, limit=limit)
        try:
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(body))
            tmp.replace(self._path)
        except OSError as exc:
            log.warning("files.status_not_written", error=str(exc))
        return body

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.check()
            except Exception as exc:  # the sampler must never take the server down
                log.warning("files.check_failed", error=type(exc).__name__)
            self._stop.wait(self._interval)
