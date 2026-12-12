"""Open-file headroom for the server (M3.4e, KI-16)."""

from __future__ import annotations

import json
import resource
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from jobradar.application.doctor import OK, SKIP, WARN, _files_check
from jobradar.interfaces.cli.launchd import build_plist
from jobradar.observability import files

NOW = datetime(2026, 12, 12, 12, tzinfo=UTC)


def test_raise_limit_lifts_the_soft_limit_within_the_hard_limit() -> None:
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (min(256, hard), hard))
        got = files.raise_limit(1024)
        assert got is not None
        expected = 1024 if hard == resource.RLIM_INFINITY else min(1024, hard)
        assert got[0] == expected == files.soft_limit()
        # Never lowers a higher limit.
        assert files.raise_limit(300) == (expected, hard)
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def test_open_files_counts_this_process() -> None:
    before = files.open_files()
    assert before is not None and before > 0
    with open(__file__, encoding="utf-8"):
        assert files.open_files() == before + 1


def test_watch_writes_status_and_warns_when_low(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    watch = files.FileWatch(tmp_path)
    body = watch.check()
    stored = files.read_status(tmp_path)
    assert stored == json.loads(json.dumps(body)) and stored["open"] > 0
    warned: list[dict[str, object]] = []
    monkeypatch.setattr(files, "open_files", lambda: 230)
    monkeypatch.setattr(files, "soft_limit", lambda: 256)
    monkeypatch.setattr(files.log, "warning", lambda event, **kw: warned.append(kw))
    watch.check()
    assert warned == [{"open": 230, "limit": 256}]


def test_read_status_tolerates_missing_or_bad_files(tmp_path: Path) -> None:
    assert files.read_status(tmp_path) is None
    (tmp_path / files.STATUS_FILE).write_text("not json")
    assert files.read_status(tmp_path) is None


def _status(
    open_: int | None, limit: int | None, age: timedelta = timedelta()
) -> dict[str, object]:
    return {"at": (NOW - age).isoformat(), "pid": 1, "open": open_, "limit": limit}


@pytest.mark.parametrize(
    ("status", "level", "detail"),
    [
        (None, SKIP, "not reported"),
        (_status(40, 4096), OK, "40 of 4096 in use"),
        (_status(40, 256), WARN, "40 of 256 in use"),  # launchd's default limit
        (_status(3500, 4096), WARN, "3500 of 4096 in use"),
        (_status(40, 4096, timedelta(hours=2)), SKIP, "old"),
        (_status(40, None), OK, "no limit"),
        ({"at": "yesterday"}, SKIP, "unreadable"),
    ],
)
def test_doctor_open_files(status: dict[str, object] | None, level: str, detail: str) -> None:
    check = _files_check(status, NOW)
    assert check.name == "Open files" and check.level == level and detail in check.detail


def test_launchd_agent_gets_a_higher_limit(tmp_path: Path) -> None:
    plist = build_plist(tmp_path, "/opt/homebrew/bin/uv")
    assert plist["SoftResourceLimits"] == {"NumberOfFiles": 4096}
