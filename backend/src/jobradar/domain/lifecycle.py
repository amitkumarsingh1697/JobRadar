"""Job lifecycle (CANONICAL_DEFINITIONS §3, PRD-SOURCE-007, EB-023). Pure.

A job's ``lifecycle_status`` says whether the posting is open, from the evidence
collection has. It is global: every user sees the same lifecycle for a job.

* **Invariant J-1:** only a successful, complete fetch is evidence of absence. A failed,
  partial, rate-limited, blocked or suspect-empty fetch never moves a job to
  ``removed_from_source``, ``closed`` or ``expired``.
* **Invariant J-2:** a fetch is *suspect empty* when the source listed at least 5 jobs
  last time and none now, or when the count drops by more than 80 % between two
  successful fetches. It counts as failed for lifecycle purposes.

"Reopened" is an event, not a status: a job that ended and is listed again.

Until the collection pipeline records fetch outcomes per source (M2.3), the database
derives ``lifecycle_status`` from v1 ``verification_state`` (migration 0016b) with
:data:`FROM_VERIFICATION`; v1 verification already keeps J-1
(:mod:`jobradar.domain.verification`). New writers go through :func:`transition`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Lifecycle(StrEnum):
    DISCOVERED = "discovered"
    OPEN_UNVERIFIED = "open_unverified"
    OPEN_VERIFIED = "open_verified"
    STALE = "stale"
    RESTRICTED = "restricted"
    REMOVED_FROM_SOURCE = "removed_from_source"
    CLOSED = "closed"
    EXPIRED = "expired"
    REJECTED_INVALID = "rejected_invalid"


class FetchOutcome(StrEnum):
    """``source_run.status`` (CANONICAL §12)."""

    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    SUSPECT_EMPTY = "suspect_empty"
    FAILED = "failed"
    RATE_LIMITED = "rate_limited"
    BLOCKED = "blocked"
    SKIPPED = "skipped"
    CANCELLED = "cancelled"


L = Lifecycle
OPEN = frozenset({L.OPEN_UNVERIFIED, L.OPEN_VERIFIED})
# Shown in default job lists (with a label for stale and restricted).
SHOWN = frozenset({*OPEN, L.STALE, L.RESTRICTED})
# Absence or closure: reaching one needs evidence from a successful complete fetch (J-1).
ENDED = frozenset({L.REMOVED_FROM_SOURCE, L.CLOSED, L.EXPIRED})
ALL = frozenset(L)

TRANSITIONS: dict[Lifecycle, frozenset[Lifecycle]] = {
    L.DISCOVERED: frozenset({L.OPEN_UNVERIFIED, L.OPEN_VERIFIED, L.REJECTED_INVALID}),
    L.OPEN_UNVERIFIED: frozenset({L.OPEN_VERIFIED, L.STALE, L.REMOVED_FROM_SOURCE}),
    L.OPEN_VERIFIED: frozenset({L.STALE, L.REMOVED_FROM_SOURCE, L.CLOSED, L.EXPIRED, L.RESTRICTED}),
    # A stale job absent from a later complete fetch is removed (added in M2.3c).
    L.STALE: frozenset({L.OPEN_VERIFIED, L.OPEN_UNVERIFIED, L.REMOVED_FROM_SOURCE}),
    L.RESTRICTED: frozenset({L.OPEN_VERIFIED}),
    L.REMOVED_FROM_SOURCE: frozenset({L.CLOSED, L.OPEN_VERIFIED}),
    L.CLOSED: frozenset({L.OPEN_VERIFIED}),
    L.EXPIRED: frozenset({L.OPEN_VERIFIED}),
    L.REJECTED_INVALID: frozenset(),
}

# v1 verification state → lifecycle (DATABASE_MIGRATIONS §5); the 0016b trigger uses
# the same table, and a test keeps the two equal.
FROM_VERIFICATION: dict[str, Lifecycle] = {
    "verified_open": L.OPEN_VERIFIED,
    "likely_open": L.OPEN_UNVERIFIED,
    "unverified": L.OPEN_UNVERIFIED,
    "temporarily_unavailable": L.STALE,
    "restricted": L.RESTRICTED,
    "closed": L.CLOSED,
}

SUSPECT_MIN_PREVIOUS = 5
SUSPECT_MAX_RATIO = 0.2  # a drop of more than 80 %


class InvalidTransitionError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Change:
    """What a lifecycle update records: ``kind`` is the ``job_event`` kind."""

    status: Lifecycle
    kind: str  # "lifecycle_changed", "reopened" or "none"

    @property
    def changed(self) -> bool:
        return self.kind != "none"


def suspect_empty(previous_count: int | None, current_count: int) -> bool:
    """J-2: a successful fetch whose count collapsed is treated as a failed one."""
    if previous_count is None or previous_count <= 0:
        return False
    if current_count == 0:  # a small board emptying out is ordinary (all roles filled)
        return previous_count >= SUSPECT_MIN_PREVIOUS
    return current_count < previous_count * SUSPECT_MAX_RATIO


def counts_as_absence(outcome: FetchOutcome | str) -> bool:
    """J-1: only a successful complete fetch says a job is no longer listed."""
    return FetchOutcome(outcome) == FetchOutcome.SUCCEEDED


def is_reopen(old: Lifecycle | str, new: Lifecycle | str) -> bool:
    return Lifecycle(old) in ENDED and Lifecycle(new) in OPEN


def transition(
    old: Lifecycle | str, new: Lifecycle | str, *, outcome: FetchOutcome | str | None = None
) -> Change:
    """Validate a move from ``old`` to ``new``.

    ``outcome`` is the fetch that produced the evidence. Moving to an ended status
    needs a successful complete fetch, except ``closed`` and ``expired`` from explicit
    evidence (closure text, a 404/410 from the job's own page, ``valid_through``), for
    which the caller passes no fetch outcome.
    """
    before, after = Lifecycle(old), Lifecycle(new)
    if before == after:
        return Change(after, "none")
    if after not in TRANSITIONS[before]:
        raise InvalidTransitionError(f"{before.value} → {after.value} is not a lifecycle move")
    if after in ENDED and outcome is not None and not counts_as_absence(outcome):
        raise InvalidTransitionError(
            f"a {FetchOutcome(outcome).value} fetch is not evidence for {after.value} (J-1)"
        )
    if after == L.REMOVED_FROM_SOURCE and outcome is None:
        raise InvalidTransitionError("removed_from_source needs a successful complete fetch")
    return Change(after, "reopened" if is_reopen(before, after) else "lifecycle_changed")
