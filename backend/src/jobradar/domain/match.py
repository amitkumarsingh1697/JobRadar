"""Per-user match vocabulary (CANONICAL_DEFINITIONS §5, §7; DATA_MODEL §9). Pure.

Maps v1 evaluation results, which live on the shared ``job`` row, to the per-user
``job_match`` row (migration 0016b). The same mapping backfills existing jobs, so a
test keeps the migration's SQL and these functions equal.
"""

from __future__ import annotations

from decimal import Decimal

ELIGIBILITY = ("eligible", "likely_eligible", "unknown", "ineligible")
GEO_ELIGIBILITY = ELIGIBILITY
BANDS = ("strong", "good", "partial", "weak")
CONFIDENCE = ("high", "medium", "low")
USER_STATES = ("new", "seen", "dismissed", "saved")
SALARY_STATUSES = (
    "meets_target",
    "meets_floor",
    "near_floor",
    "below_floor",
    "not_disclosed",
    "not_comparable",
)

_ELIGIBILITY_V1 = {"eligible": "eligible", "rejected": "ineligible", "uncertain": "unknown"}
_GEO_V1 = {"confirmed": "eligible", "likely": "likely_eligible", "excluded": "ineligible"}


def eligibility(v1: str) -> str:
    """v1 ``job.eligibility`` (``unevaluated`` included) → CANONICAL §5."""
    return _ELIGIBILITY_V1.get(v1, "unknown")


def geo_eligibility(v1_india: str) -> str:
    """v1 ``job.india_eligibility`` → CANONICAL §7 (the owner's country is India)."""
    return _GEO_V1.get(v1_india, "unknown")


def band(relevance: Decimal | float | None) -> str:
    """Display bucket of relevance: strong ≥ 80, good 65–79, partial 50–64, weak < 50."""
    if relevance is None:
        return "weak"
    value = float(relevance)
    if value >= 80:
        return "strong"
    if value >= 65:
        return "good"
    if value >= 50:
        return "partial"
    return "weak"
