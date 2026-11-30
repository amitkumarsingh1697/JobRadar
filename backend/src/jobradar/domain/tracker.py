"""Application tracker statuses (spec §9)."""

from __future__ import annotations

from enum import StrEnum


class AppStatus(StrEnum):
    NEW = "new"
    SHORTLISTED = "shortlisted"
    APPLIED = "applied"
    ASSESSMENT = "assessment"
    INTERVIEW = "interview"
    OFFER = "offer"
    REJECTED = "rejected"
    SKIPPED = "skipped"
    WITHDRAWN = "withdrawn"
    CLOSED = "closed"
    FOLLOW_UP_DUE = "follow_up_due"
    NO_RESPONSE = "no_response"


ACTIVE = frozenset(
    {AppStatus.APPLIED, AppStatus.ASSESSMENT, AppStatus.INTERVIEW, AppStatus.FOLLOW_UP_DUE}
)
TERMINAL = frozenset({AppStatus.OFFER, AppStatus.REJECTED, AppStatus.WITHDRAWN, AppStatus.CLOSED})
