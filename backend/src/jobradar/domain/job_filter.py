"""JobFilterV1: the one filter shape shared by search, the feed, saved searches and the
bot (API_SPECIFICATION §2, API_CONVENTIONS §5).

``parse`` takes flat repeated query parameters (``country=DE&country=NL``) or the JSON
stored in ``saved_search.filters`` and returns a validated :class:`JobFilter`. Every
problem is collected, so a caller can answer one ``400`` that names each bad field.
Unknown fields are refused rather than ignored: a typo must not silently widen a search.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from datetime import UTC, datetime
from typing import Any

from jobradar.domain.career import SENIORITY_LEVELS

ARRANGEMENTS = ("remote", "hybrid", "onsite", "unknown")
REMOTE_SCOPES = ("worldwide", "countries", "region", "timezone_band", "unknown")
GEO = ("eligible", "likely_eligible", "unknown")  # "ineligible" is never listed by default
SALARY_STATUSES = (
    "meets_target",
    "meets_floor",
    "near_floor",
    "below_floor",
    "not_disclosed",
    "not_comparable",
)
SENIORITY = (*SENIORITY_LEVELS, "unknown")
BANDS = ("strong", "good", "partial", "weak")
LIFECYCLE = ("open_verified", "open_unverified", "stale", "restricted")
GROUP_BY = ("none", "country", "city", "remote", "salary_band", "employer", "seniority",
            "employment_type", "industry", "role")  # fmt: skip
SALARY_BANDS = ("<50k", "50-100k", "100-150k", "150-200k", "200-300k", "300k+",
                "not_disclosed", "not_comparable")  # fmt: skip

_COUNTRY = re.compile(r"^[A-Z]{2}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9_]{0,79}$")


class FilterError(ValueError):
    """One or more fields are invalid; ``problems`` maps field name to a message."""

    def __init__(self, problems: dict[str, str]) -> None:
        super().__init__("; ".join(f"{k}: {v}" for k, v in problems.items()))
        self.problems = problems


@dataclass(frozen=True, slots=True)
class JobFilter:
    section: str | None = None  # role family id, or "all"
    q: str | None = None
    country: tuple[str, ...] = ()
    city: tuple[str, ...] = ()
    arrangement: tuple[str, ...] = ()
    remote_scope: tuple[str, ...] = ()
    geo_eligibility: tuple[str, ...] = ()
    salary_usd_min: int | None = None
    salary_usd_max: int | None = None
    salary_status: tuple[str, ...] = ()
    seniority: tuple[str, ...] = ()
    employment_type: tuple[str, ...] = ()
    employer_id: tuple[str, ...] = ()
    industry: tuple[str, ...] = ()
    skill: tuple[str, ...] = ()
    band: tuple[str, ...] = ()
    relevance_min: int | None = None
    posted_within_days: int | None = None
    first_seen_after: datetime | None = None
    verified_within_days: int | None = None
    lifecycle: tuple[str, ...] = ()
    include_dismissed: bool = False
    extra: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def to_json(self) -> dict[str, Any]:
        """The non-default fields, as stored in ``saved_search.filters``."""
        out: dict[str, Any] = {}
        for f in fields(self):
            if f.name == "extra":
                continue
            value = getattr(self, f.name)
            if value in (None, (), False):
                continue
            if isinstance(value, tuple):
                out[f.name] = list(value)
            elif isinstance(value, datetime):
                out[f.name] = value.astimezone(UTC).isoformat().replace("+00:00", "Z")
            else:
                out[f.name] = value
        return out

    @property
    def is_empty(self) -> bool:
        return not self.to_json()


_LISTS: dict[str, tuple[tuple[str, ...] | None, int]] = {
    # name: (allowed values or None for free text, max items)
    "country": (None, 30),
    "city": (None, 20),
    "arrangement": (ARRANGEMENTS, 4),
    "remote_scope": (REMOTE_SCOPES, 5),
    "geo_eligibility": (GEO, 3),
    "salary_status": (SALARY_STATUSES, 6),
    "seniority": (SENIORITY, 10),
    "employment_type": (None, 6),
    "employer_id": (None, 20),
    "industry": (None, 20),
    "skill": (None, 10),
    "band": (BANDS, 4),
    "lifecycle": (LIFECYCLE, 4),
}
_INTS: dict[str, tuple[int, int]] = {
    "salary_usd_min": (0, 10_000_000),
    "salary_usd_max": (0, 10_000_000),
    "relevance_min": (0, 100),
    "posted_within_days": (1, 365),
    "verified_within_days": (1, 90),
}


def _values(raw: Any) -> list[str]:
    if raw is None:
        return []
    items: Iterable[Any] = raw if isinstance(raw, list | tuple) else [raw]
    out: list[str] = []
    for item in items:
        # "country=DE,NL" is accepted as well as repeated parameters
        out.extend(p.strip() for p in str(item).split(",") if p.strip())
    return out


def parse(params: Mapping[str, Any], *, ignore: Iterable[str] = ()) -> JobFilter:
    """Validate filters from query parameters or stored JSON. ``ignore`` names other
    parameters the endpoint owns (``limit``, ``cursor``, ``group_by`` …)."""
    problems: dict[str, str] = {}
    known = {f.name for f in fields(JobFilter)} - {"extra"}
    skip = set(ignore)
    values: dict[str, Any] = {}
    for key in params:
        if key in skip:
            continue
        if key not in known:
            problems[key] = "unknown filter"
    for name, (allowed, cap) in _LISTS.items():
        items = list(dict.fromkeys(_values(params.get(name))))
        if not items:
            continue
        if len(items) > cap:
            problems[name] = f"at most {cap} values"
            continue
        if name == "country":
            items = [i.upper() for i in items]
            bad = [i for i in items if not _COUNTRY.match(i)]
            if bad:
                problems[name] = f"use two-letter country codes ({', '.join(bad[:3])})"
                continue
        elif name == "employer_id":
            try:
                items = [str(uuid.UUID(i)) for i in items]
            except ValueError:
                problems[name] = "use employer ids"
                continue
        elif name == "skill":
            if any(not _SLUG.match(i) for i in items):
                problems[name] = "use skill slugs such as spring_boot"
                continue
        elif allowed is not None:
            bad = [i for i in items if i not in allowed]
            if bad:
                problems[name] = f"not one of {', '.join(allowed)}"
                continue
        elif any(len(i) > 100 for i in items):
            problems[name] = "values are at most 100 characters"
            continue
        values[name] = tuple(items)
    for name, (low, high) in _INTS.items():
        raw = params.get(name)
        if raw in (None, "", []):
            continue
        raw = raw[-1] if isinstance(raw, list | tuple) else raw
        try:
            number = int(str(raw))
        except ValueError:
            problems[name] = "must be a whole number"
            continue
        if not low <= number <= high:
            problems[name] = f"must be between {low} and {high}"
            continue
        values[name] = number
    q = params.get("q")
    if q not in (None, "", []):
        text = " ".join(str(q[-1] if isinstance(q, list | tuple) else q).split())
        if len(text) > 100:
            problems["q"] = "at most 100 characters"
        elif text:
            values["q"] = text
    section = params.get("section")
    if section not in (None, "", []):
        raw_section = str(section[-1] if isinstance(section, list | tuple) else section)
        if raw_section == "all":
            values["section"] = "all"
        else:
            try:
                values["section"] = str(uuid.UUID(raw_section))
            except ValueError:
                problems["section"] = "a role family id, or all"
    after = params.get("first_seen_after")
    if after not in (None, "", []):
        raw_after = str(after[-1] if isinstance(after, list | tuple) else after)
        try:
            when = datetime.fromisoformat(raw_after.replace("Z", "+00:00"))
        except ValueError:
            problems["first_seen_after"] = "an RFC 3339 time such as 2026-12-01T00:00:00Z"
        else:
            values["first_seen_after"] = when if when.tzinfo else when.replace(tzinfo=UTC)
    dismissed = params.get("include_dismissed")
    if dismissed not in (None, "", []):
        raw_flag = str(dismissed[-1] if isinstance(dismissed, list | tuple) else dismissed)
        if raw_flag.lower() not in ("true", "false"):
            problems["include_dismissed"] = "true or false"
        else:
            values["include_dismissed"] = raw_flag.lower() == "true"
    low_pay, high_pay = values.get("salary_usd_min"), values.get("salary_usd_max")
    if low_pay is not None and high_pay is not None and low_pay > high_pay:
        problems["salary_usd_max"] = "must not be below salary_usd_min"
    if problems:
        raise FilterError(problems)
    return JobFilter(**values)


def salary_band(usd_annual: float | None, status: str | None) -> str:
    """The SalaryBand key for a USD annual amount (base when available)."""
    if status == "not_comparable":
        return "not_comparable"
    if usd_annual is None:
        return "not_disclosed"
    for limit, key in ((50_000, "<50k"), (100_000, "50-100k"), (150_000, "100-150k"),
                       (200_000, "150-200k"), (300_000, "200-300k")):  # fmt: skip
        if usd_annual < limit:
            return key
    return "300k+"
