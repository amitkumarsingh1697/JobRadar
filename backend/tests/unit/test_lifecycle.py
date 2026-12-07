"""Job lifecycle state machine and match vocabulary (CANONICAL §3, §5; TC-LIFE-01..03)."""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest

from jobradar.domain import match
from jobradar.domain.lifecycle import (
    ENDED,
    FROM_VERIFICATION,
    OPEN,
    TRANSITIONS,
    FetchOutcome,
    InvalidTransitionError,
    Lifecycle,
    counts_as_absence,
    is_reopen,
    suspect_empty,
    transition,
)
from jobradar.domain.verification import VerificationState

MIGRATION = (
    Path(__file__).resolve().parents[2]
    / "migrations/versions/20261208_0016b_job_match_lifecycle.py"
)

L = Lifecycle


def test_every_v1_verification_state_has_a_lifecycle() -> None:
    assert set(FROM_VERIFICATION) == {s.value for s in VerificationState}
    assert FROM_VERIFICATION["closed"] == L.CLOSED
    # v1 never closes a job on a failure: a transient failure is "stale", not ended.
    assert FROM_VERIFICATION["temporarily_unavailable"] not in ENDED


def test_the_migration_trigger_uses_the_same_mapping() -> None:
    sql = MIGRATION.read_text()
    block = sql.split('FROM_VERIFICATION = """')[1].split('"""')[0]
    pairs = dict(re.findall(r"WHEN '(\w+)' THEN '(\w+)'", block))
    assert pairs == {k: v.value for k, v in FROM_VERIFICATION.items()}


def test_every_status_has_transitions_and_rejected_is_final() -> None:
    assert set(TRANSITIONS) == set(L)
    assert TRANSITIONS[L.REJECTED_INVALID] == frozenset()


@pytest.mark.parametrize(
    ("old", "new", "kind"),
    [
        (L.DISCOVERED, L.OPEN_VERIFIED, "lifecycle_changed"),
        (L.OPEN_UNVERIFIED, L.OPEN_VERIFIED, "lifecycle_changed"),
        (L.OPEN_VERIFIED, L.STALE, "lifecycle_changed"),
        (L.STALE, L.OPEN_UNVERIFIED, "lifecycle_changed"),
        (L.CLOSED, L.OPEN_VERIFIED, "reopened"),
        (L.EXPIRED, L.OPEN_VERIFIED, "reopened"),
        (L.REMOVED_FROM_SOURCE, L.OPEN_VERIFIED, "reopened"),
        (L.OPEN_VERIFIED, L.OPEN_VERIFIED, "none"),
    ],
)
def test_allowed_moves(old: Lifecycle, new: Lifecycle, kind: str) -> None:
    change = transition(old, new, outcome=FetchOutcome.SUCCEEDED)
    assert (change.status, change.kind) == (new, kind)
    assert change.changed is (kind != "none")


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (L.REJECTED_INVALID, L.OPEN_VERIFIED),
        (L.CLOSED, L.OPEN_UNVERIFIED),  # reopening needs the official source
        (L.STALE, L.CLOSED),
        (L.DISCOVERED, L.CLOSED),
        (L.RESTRICTED, L.CLOSED),
    ],
)
def test_moves_outside_the_diagram_are_refused(old: Lifecycle, new: Lifecycle) -> None:
    with pytest.raises(InvalidTransitionError, match="not a lifecycle move"):
        transition(old, new, outcome=FetchOutcome.SUCCEEDED)


@pytest.mark.parametrize("outcome", [o for o in FetchOutcome if o != FetchOutcome.SUCCEEDED])
@pytest.mark.parametrize("ended", [L.REMOVED_FROM_SOURCE, L.CLOSED, L.EXPIRED])
def test_j1_only_a_successful_complete_fetch_ends_a_job(
    outcome: FetchOutcome, ended: Lifecycle
) -> None:  # TC-LIFE-03, PRD-SOURCE-007
    assert not counts_as_absence(outcome)
    with pytest.raises(InvalidTransitionError, match="J-1"):
        transition(L.OPEN_VERIFIED, ended, outcome=outcome)


def test_removal_needs_a_fetch_but_explicit_closure_does_not() -> None:
    with pytest.raises(InvalidTransitionError, match="successful complete fetch"):
        transition(L.OPEN_VERIFIED, L.REMOVED_FROM_SOURCE)
    assert transition(L.OPEN_VERIFIED, L.CLOSED).kind == "lifecycle_changed"
    assert transition(L.OPEN_VERIFIED, L.EXPIRED).kind == "lifecycle_changed"


@pytest.mark.parametrize(
    ("previous", "current", "suspect"),
    [
        (5, 0, True),
        (4, 0, False),  # too few last time to call an empty board suspicious
        (100, 19, True),  # more than 80 % gone
        (100, 20, False),
        (None, 0, False),
        (0, 0, False),
        (10, 12, False),
        (3, 1, False),
        (10, 1, True),
    ],
)
def test_j2_suspect_empty(previous: int | None, current: int, suspect: bool) -> None:
    assert suspect_empty(previous, current) is suspect


def test_reopen_is_from_ended_to_open() -> None:
    assert all(is_reopen(e, o) for e in ENDED for o in OPEN)
    assert not is_reopen(L.STALE, L.OPEN_VERIFIED)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(None, "weak"), (Decimal("80"), "strong"), (79.9, "good"), (65, "good"), (64.9, "partial"),
     (50, "partial"), (49.9, "weak")],
)  # fmt: skip
def test_band(value: Decimal | float | None, expected: str) -> None:
    assert match.band(value) == expected


def test_v1_eligibility_maps_to_canonical_values() -> None:
    assert [match.eligibility(v) for v in ("eligible", "rejected", "uncertain", "unevaluated")] == [
        "eligible",
        "ineligible",
        "unknown",
        "unknown",
    ]
    assert [match.geo_eligibility(v) for v in ("confirmed", "likely", "unknown", "excluded")] == [
        "eligible",
        "likely_eligible",
        "unknown",
        "ineligible",
    ]
