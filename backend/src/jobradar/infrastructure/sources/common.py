"""Deterministic helpers shared by adapters. Explicit words only; no guessing."""

from __future__ import annotations

import re

from jobradar.domain.jobs import RemoteType, SalaryPeriod

_REMOTE = re.compile(r"\b(remote|work from home|wfh|anywhere|distributed)\b", re.IGNORECASE)
_HYBRID = re.compile(r"\bhybrid\b", re.IGNORECASE)
_ONSITE = re.compile(r"\b(on-?site|in[- ]office)\b", re.IGNORECASE)


def remote_type_from_text(text: str) -> RemoteType:
    """Only explicit words count. 'Bengaluru' alone stays unknown, not onsite."""
    if not text:
        return RemoteType.UNKNOWN
    if _HYBRID.search(text):
        return RemoteType.HYBRID
    if _REMOTE.search(text):
        return RemoteType.REMOTE
    if _ONSITE.search(text):
        return RemoteType.ONSITE
    return RemoteType.UNKNOWN


_PERIODS = {
    "year": SalaryPeriod.YEAR,
    "yearly": SalaryPeriod.YEAR,
    "annual": SalaryPeriod.YEAR,
    "annually": SalaryPeriod.YEAR,
    "1 year": SalaryPeriod.YEAR,
    "per_year": SalaryPeriod.YEAR,
    "month": SalaryPeriod.MONTH,
    "monthly": SalaryPeriod.MONTH,
    "1 month": SalaryPeriod.MONTH,
    "per_month": SalaryPeriod.MONTH,
    "week": SalaryPeriod.WEEK,
    "weekly": SalaryPeriod.WEEK,
    "1 week": SalaryPeriod.WEEK,
    "day": SalaryPeriod.DAY,
    "daily": SalaryPeriod.DAY,
    "1 day": SalaryPeriod.DAY,
    "hour": SalaryPeriod.HOUR,
    "hourly": SalaryPeriod.HOUR,
    "1 hour": SalaryPeriod.HOUR,
    "per_hour": SalaryPeriod.HOUR,
}


def salary_period(value: object) -> SalaryPeriod:
    if not isinstance(value, str):
        return SalaryPeriod.UNKNOWN
    key = value.strip().lower().replace("-", "_")
    key = key.removesuffix("_salary").removeprefix("per_") if key.startswith("per_") else key
    return _PERIODS.get(key, SalaryPeriod.UNKNOWN)
