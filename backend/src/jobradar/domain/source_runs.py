"""Outcome of one collection of one employer source (CANONICAL §12, §13; J-1, J-2).

Pure rules, so the pipeline today and the collect task later decide the same way:

* :func:`fetch_failure` maps a fetch error to the run status and the error class;
* :func:`settle` decides the status of a fetch that returned pages;
* :func:`next_health` moves the board's health and says which health event to raise;
* :func:`board_is_gone` says when a board that keeps answering 404 is set aside.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from jobradar.domain.lifecycle import suspect_empty

SCHEMA_CHANGE_REJECT_SHARE = 0.2  # > 20 % rejects: the portal probably changed (SOURCE_ADAPTERS)
FAILING_AFTER = 3  # consecutive bad runs before a board is "failing"
GONE = "http_404_board"
GONE_FOR = timedelta(hours=24)  # a board must be missing this long to be set aside


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    SUSPECT_EMPTY = "suspect_empty"
    FAILED = "failed"
    RATE_LIMITED = "rate_limited"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


BAD = frozenset(
    {RunStatus.SUSPECT_EMPTY, RunStatus.FAILED, RunStatus.RATE_LIMITED, RunStatus.BLOCKED}
)


class Health(StrEnum):
    UNKNOWN = "unknown"
    OK = "ok"
    DEGRADED = "degraded"
    FAILING = "failing"
    PAUSED = "paused"


@dataclass(frozen=True, slots=True)
class Failure:
    status: RunStatus
    error_kind: str


# SafeFetcher error kinds → CANONICAL §13. Kinds with no canonical class pass through.
_FETCH_KINDS = {
    "timeout": "network_timeout",
    "too_large": "payload_too_large",
    "dns": "dns_failure",
    "tls": "tls_error",
}


def fetch_failure(kind: str, http_status: int | None = None) -> Failure:
    """The run status and error class (§13) of a fetch that raised."""
    if http_status is not None:
        if http_status == 429:
            return Failure(RunStatus.RATE_LIMITED, "http_429")
        if http_status in (401, 403):
            return Failure(RunStatus.BLOCKED, "blocked_challenge")
        if http_status == 404:
            return Failure(RunStatus.FAILED, GONE)
        if http_status >= 500:
            return Failure(RunStatus.FAILED, "http_5xx")
        return Failure(RunStatus.FAILED, "http_4xx")
    return Failure(RunStatus.FAILED, _FETCH_KINDS.get(kind, kind))


@dataclass(frozen=True, slots=True)
class Settled:
    status: RunStatus
    error_kind: str | None = None


def settle(*, records: int, rejected: int, parse_errors: int, previous: int | None) -> Settled:
    """Status of a fetch that completed.

    ``records`` counts every job record the pages held (valid plus rejected), so a
    portal whose records stop parsing is not mistaken for an empty board.
    """
    if parse_errors or (records and rejected / records > SCHEMA_CHANGE_REJECT_SHARE):
        return Settled(RunStatus.PARTIAL, "parse_error" if parse_errors else "schema_changed")
    if suspect_empty(previous, records):
        return Settled(RunStatus.SUSPECT_EMPTY, "empty_suspect")
    return Settled(RunStatus.SUCCEEDED)


@dataclass(frozen=True, slots=True)
class HealthChange:
    health: Health
    consecutive_failures: int
    event: str | None  # source_health_event.kind to raise, if any


def next_health(health: str, consecutive_failures: int, status: RunStatus) -> HealthChange:
    """Board health after a run, and the event an operator should see."""
    old = Health(health)
    if status == RunStatus.SUCCEEDED:
        recovered = old in (Health.DEGRADED, Health.FAILING)
        return HealthChange(Health.OK, 0, "recovered" if recovered else None)
    if status == RunStatus.PARTIAL:
        return HealthChange(Health.DEGRADED, 0, "schema_change_suspected")
    if status not in BAD:
        return HealthChange(old, consecutive_failures, None)
    failures = consecutive_failures + 1
    new = Health.FAILING if failures >= FAILING_AFTER else Health.DEGRADED
    if status == RunStatus.SUSPECT_EMPTY:
        return HealthChange(new, failures, "suspect_empty")
    return HealthChange(new, failures, "failure" if new != old else None)


def board_is_gone(history: Sequence[tuple[str | None, datetime]], now: datetime) -> bool:
    """True once a board answered 404 in every one of its latest runs, at least
    ``FAILING_AFTER`` of them, for ``GONE_FOR`` or longer. ``history`` is newest first:
    the error class and start of each finished run."""
    streak: list[datetime] = []
    for kind, at in history:
        if kind != GONE:
            break
        streak.append(at)
    return len(streak) >= FAILING_AFTER and now - streak[-1] >= GONE_FOR
