"""Posting verification states and transitions (spec §7, ARCHITECTURE.md §7). Pure.

A single 403, 429, 5xx or timeout never closes a job. ``closed`` needs explicit evidence:
for ATS boards, absence from two successful complete board fetches at least 12 hours apart
(plus a 404 from the single-job endpoint where one exists), or explicit closure text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum


class VerificationState(StrEnum):
    VERIFIED_OPEN = "verified_open"
    LIKELY_OPEN = "likely_open"
    UNVERIFIED = "unverified"
    TEMPORARILY_UNAVAILABLE = "temporarily_unavailable"
    RESTRICTED = "restricted"
    CLOSED = "closed"


CLOSURE_TEXT = re.compile(
    r"(no longer (accepting|available|open)|position (has been )?(filled|closed)|"
    r"job (is )?(closed|expired)|this (job|role|posting) has (been )?(closed|expired|filled))",
    re.IGNORECASE,
)
ABSENCE_GAP = timedelta(hours=12)


@dataclass(frozen=True, slots=True)
class Verdict:
    state: VerificationState
    method: str
    evidence: str


def from_listing(source_kind: str, source_key: str, seen_at: datetime) -> Verdict:
    """The job appeared in this run's fetch."""
    if source_kind == "ats":
        return Verdict(
            VerificationState.VERIFIED_OPEN,
            "ats_api",
            f"listed by the {source_key} board API at {seen_at:%Y-%m-%d %H:%M} UTC",
        )
    return Verdict(
        VerificationState.LIKELY_OPEN,
        "board_api",
        f"listed by {source_key} at {seen_at:%Y-%m-%d %H:%M} UTC (aggregator listing; not proof)",
    )


def from_absence(absent_since: list[datetime], single_job_status: int | None) -> Verdict:
    """The job's ATS board was fetched successfully but the job was not in it.

    ``absent_since``: times of successful complete board fetches that did not list the job.
    ``single_job_status``: HTTP status from the single-job endpoint, if the ATS has one.
    """
    times = sorted(absent_since)
    two_apart = len(times) >= 2 and times[-1] - times[0] >= ABSENCE_GAP
    if two_apart and single_job_status in (404, 410, None):
        detail = (
            "single-job endpoint returned 404"
            if single_job_status
            else "single-job endpoint not checked"
        )
        return Verdict(
            VerificationState.CLOSED,
            "ats_api",
            f"absent from {len(times)} successful board fetches "
            f"({times[0]:%Y-%m-%d %H:%M} → {times[-1]:%Y-%m-%d %H:%M} UTC); {detail}",
        )
    if single_job_status == 200:
        return Verdict(
            VerificationState.VERIFIED_OPEN, "ats_api", "single-job endpoint returned 200"
        )
    return Verdict(
        VerificationState.UNVERIFIED,
        "ats_api",
        f"absent from {len(times)} board fetch(es); waiting for a second check ≥12 h later",
    )


def from_http(status: int | None, body_text: str | None, error_kind: str | None) -> Verdict:
    """A direct page/endpoint check. Errors are transient or restricted, never closure."""
    if (
        error_kind == "timeout"
        or status in (429, 500, 502, 503, 504)
        or (status is None and error_kind)
    ):
        return Verdict(
            VerificationState.TEMPORARILY_UNAVAILABLE,
            "http_page",
            f"transient failure ({error_kind or status}); not treated as closed",
        )
    if status in (401, 403):
        return Verdict(
            VerificationState.RESTRICTED, "http_page", f"HTTP {status}: access restricted"
        )
    if status in (404, 410):
        return Verdict(
            VerificationState.UNVERIFIED,
            "http_page",
            f"HTTP {status} once; closure needs a second, independent signal",
        )
    if status == 200 and body_text and (m := CLOSURE_TEXT.search(body_text)):
        return Verdict(VerificationState.CLOSED, "http_page", f"page says: '{m.group(0)}'")
    if status == 200:
        return Verdict(
            VerificationState.LIKELY_OPEN,
            "http_page",
            "page reachable; 200 is not proof of openness",
        )
    return Verdict(VerificationState.UNVERIFIED, "http_page", f"HTTP {status}")
