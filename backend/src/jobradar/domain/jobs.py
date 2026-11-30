"""Normalized job model produced by every source adapter (spec §5 'Normalized job schema').

Phase 1 fills the fields that sources provide directly. Eligibility, scoring and
verification fields are added by later phases. Unknown values stay ``None`` or
``"unknown"``; nothing is invented (for example a missing posting date stays ``None``
with ``posted_at_kind = "unknown"``).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any


class RemoteType(StrEnum):
    ONSITE = "onsite"
    HYBRID = "hybrid"
    REMOTE = "remote"
    UNKNOWN = "unknown"


class PostedAtKind(StrEnum):
    """What a source's date actually means. Sources differ; we never guess."""

    ORIGINAL = "original"
    LAST_PUBLISHED = "last_published"
    LAST_UPDATED = "last_updated"
    UNKNOWN = "unknown"


class SalaryPeriod(StrEnum):
    YEAR = "year"
    MONTH = "month"
    WEEK = "week"
    DAY = "day"
    HOUR = "hour"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Salary:
    raw: str | None = None
    min: Decimal | None = None
    max: Decimal | None = None
    currency: str | None = None
    period: SalaryPeriod = SalaryPeriod.UNKNOWN
    kind: str | None = None  # base / total / hourly / unknown

    @property
    def is_known(self) -> bool:
        return self.min is not None or self.max is not None


@dataclass(frozen=True, slots=True)
class EligibilityEvidence:
    """A verbatim quote from the source that says where the job may be done from."""

    quote: str
    source_key: str
    field: str


@dataclass(slots=True)
class NormalizedJob:
    source_key: str
    source_job_id: str
    company_name: str
    title: str
    url: str
    apply_url: str | None = None
    locations: list[str] = field(default_factory=list)
    remote_type: RemoteType = RemoteType.UNKNOWN
    allowed_regions: list[str] = field(default_factory=list)
    eligibility_evidence: list[EligibilityEvidence] = field(default_factory=list)
    posted_at: datetime | None = None
    posted_at_kind: PostedAtKind = PostedAtKind.UNKNOWN
    description_text: str = ""
    salary: Salary = field(default_factory=Salary)
    employment_type: str | None = None
    department: str | None = None
    tags: list[str] = field(default_factory=list)
    company_domain: str | None = None
    careers_url: str | None = None
    attribution: str | None = None
    raw_fields: dict[str, Any] = field(default_factory=dict)

    def to_fields(self) -> dict[str, Any]:
        """JSON-safe view of the normalized fields (stored per source observation)."""
        data = asdict(self)
        data.pop("raw_fields", None)
        result: dict[str, Any] = json.loads(json.dumps(data, default=_json_default, sort_keys=True))
        return result

    def content_hash(self) -> str:
        """Changes when the posting changes; used to record a new source observation."""
        payload = json.dumps(self.to_fields(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode()).hexdigest()


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    raise TypeError(f"not JSON serializable: {type(value)!r}")


@dataclass(frozen=True, slots=True)
class RejectedRecord:
    """A source record that could not be normalized, with the reason (never silent)."""

    source_key: str
    source_job_id: str | None
    reason: str
