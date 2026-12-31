"""Source run outcome rules (CANONICAL §12/§13, J-1, J-2; TC-SRC-09)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from jobradar.domain.source_runs import (
    FAILING_AFTER,
    GONE,
    Health,
    RunStatus,
    board_is_gone,
    fetch_failure,
    next_health,
    settle,
)


@pytest.mark.parametrize(
    ("kind", "status", "expected", "error_kind"),
    [
        ("http_status", 429, RunStatus.RATE_LIMITED, "http_429"),
        ("http_status", 403, RunStatus.BLOCKED, "blocked_challenge"),
        ("http_status", 401, RunStatus.BLOCKED, "blocked_challenge"),
        ("http_status", 404, RunStatus.FAILED, "http_404_board"),
        ("http_status", 410, RunStatus.FAILED, "http_4xx"),
        ("http_status", 503, RunStatus.FAILED, "http_5xx"),
        ("timeout", None, RunStatus.FAILED, "network_timeout"),
        ("too_large", None, RunStatus.FAILED, "payload_too_large"),
        ("content_type", None, RunStatus.FAILED, "content_type"),
    ],
)
def test_fetch_failures_map_to_canonical_classes(
    kind: str, status: int | None, expected: RunStatus, error_kind: str
) -> None:
    failure = fetch_failure(kind, status)
    assert (failure.status, failure.error_kind) == (expected, error_kind)


def test_a_complete_plausible_fetch_succeeds() -> None:
    assert settle(records=10, rejected=1, parse_errors=0, previous=9).status == RunStatus.SUCCEEDED
    assert settle(records=0, rejected=0, parse_errors=0, previous=None).status == (
        RunStatus.SUCCEEDED
    )
    assert settle(records=0, rejected=0, parse_errors=0, previous=4).status == RunStatus.SUCCEEDED


@pytest.mark.parametrize(("previous", "records"), [(5, 0), (50, 9), (100, 1)])
def test_a_collapsed_count_is_suspect_empty(previous: int, records: int) -> None:  # J-2
    out = settle(records=records, rejected=0, parse_errors=0, previous=previous)
    assert (out.status, out.error_kind) == (RunStatus.SUSPECT_EMPTY, "empty_suspect")


def test_parse_trouble_is_partial_not_absence_evidence() -> None:
    assert settle(records=10, rejected=0, parse_errors=1, previous=10).status == RunStatus.PARTIAL
    out = settle(records=10, rejected=3, parse_errors=0, previous=10)
    assert (out.status, out.error_kind) == (RunStatus.PARTIAL, "schema_changed")
    assert settle(records=10, rejected=2, parse_errors=0, previous=10).status == (
        RunStatus.SUCCEEDED
    )


def test_health_degrades_then_fails_then_recovers() -> None:
    change = next_health("ok", 0, RunStatus.FAILED)
    assert (change.health, change.consecutive_failures, change.event) == (
        Health.DEGRADED,
        1,
        "failure",
    )
    health, failures = change.health.value, change.consecutive_failures
    for _ in range(FAILING_AFTER - 2):
        change = next_health(health, failures, RunStatus.FAILED)
        assert change.event is None
        health, failures = change.health.value, change.consecutive_failures
    change = next_health(health, failures, RunStatus.BLOCKED)
    assert (change.health, change.event) == (Health.FAILING, "failure")
    again = next_health(change.health.value, change.consecutive_failures, RunStatus.FAILED)
    assert again.event is None and again.health == Health.FAILING
    back = next_health(again.health.value, again.consecutive_failures, RunStatus.SUCCEEDED)
    assert (back.health, back.consecutive_failures, back.event) == (Health.OK, 0, "recovered")


def test_first_success_raises_no_event_and_suspect_always_does() -> None:
    assert next_health("unknown", 0, RunStatus.SUCCEEDED).event is None
    assert next_health("ok", 0, RunStatus.SUSPECT_EMPTY).event == "suspect_empty"
    assert next_health("ok", 0, RunStatus.PARTIAL).event == "schema_change_suspected"
    skipped = next_health("degraded", 1, RunStatus.SKIPPED)
    assert (skipped.health, skipped.consecutive_failures, skipped.event) == (
        Health.DEGRADED,
        1,
        None,
    )


def test_a_board_is_gone_only_after_a_full_day_of_404s() -> None:
    now = datetime(2026, 12, 31, 12, tzinfo=UTC)

    def runs(*hours_and_kinds: tuple[int, str | None]) -> list[tuple[str | None, datetime]]:
        return [(kind, now - timedelta(hours=h)) for h, kind in hours_and_kinds]

    assert board_is_gone(runs((0, GONE), (6, GONE), (24, GONE)), now)
    assert not board_is_gone(runs((0, GONE), (6, GONE), (23, GONE)), now)  # not a day yet
    assert not board_is_gone(runs((0, GONE), (30, GONE)), now)  # too few
    assert not board_is_gone(runs((0, GONE), (6, None), (12, GONE), (30, GONE)), now)
    assert not board_is_gone(runs((0, "timeout"), (6, GONE), (12, GONE), (30, GONE)), now)
    assert not board_is_gone([], now)
