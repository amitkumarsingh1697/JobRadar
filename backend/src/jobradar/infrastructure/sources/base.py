"""Source adapter interface (spec §4: interface, capability metadata, configuration,
health, rate limiting, retries, timeouts, fixture tests, attribution).

An adapter has two halves:
- ``fetch``: network access, only through :class:`SafeFetcher`. Returns raw payloads.
- ``parse``: a pure, deterministic function from one raw payload to normalized jobs and
  rejected records. Fixture tests exercise ``parse`` without any network.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any, ClassVar, Protocol, runtime_checkable

from jobradar.domain.jobs import NormalizedJob, RejectedRecord
from jobradar.domain.text import repair_mojibake
from jobradar.infrastructure.net.safe_fetch import SafeFetcher


class SourceKind(StrEnum):
    ATS = "ats"  # one request per configured company board
    BOARD = "board"  # one feed for the whole source


class Feasibility(StrEnum):
    """Copied from SOURCE_FEASIBILITY.md. GO_VERIFY sources stay off until a live probe passes."""

    GO = "go"
    GO_VERIFY = "go_verify"


@dataclass(frozen=True, slots=True)
class Capability:
    structured_remote: bool
    structured_regions: bool
    salary: bool
    posted_at_meaning: str
    full_description: bool
    notes: str = ""


@dataclass(frozen=True, slots=True)
class RatePolicy:
    min_interval_s: float = 1.0
    max_fetches_per_24h: int | None = None  # e.g. Remotive: at most 4 per day
    max_pages: int = 1


@dataclass(frozen=True, slots=True)
class BoardRef:
    """A company board from the approved catalog."""

    company_id: str
    company_name: str
    board_token: str
    source_id: str | None = None  # employer_source.id, when collected from the catalog


@dataclass(frozen=True, slots=True)
class RawPayload:
    source_key: str
    url: str
    content_type: str
    body: bytes
    fetched_at: datetime
    board: BoardRef | None = None
    page: int = 0


@dataclass(slots=True)
class ParseResult:
    jobs: list[NormalizedJob] = field(default_factory=list)
    rejected: list[RejectedRecord] = field(default_factory=list)


class SourceAdapter(Protocol):
    key: ClassVar[str]
    display_name: ClassVar[str]
    version: ClassVar[str]
    kind: ClassVar[SourceKind]
    feasibility: ClassVar[Feasibility]
    capability: ClassVar[Capability]
    rate_policy: ClassVar[RatePolicy]
    attribution: ClassVar[str]
    hosts: ClassVar[tuple[str, ...]]

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]: ...

    def parse(self, payload: RawPayload) -> ParseResult: ...


@runtime_checkable
class MaybeIdle(Protocol):
    """A source that may have nothing to read; the run then skips it with the reason."""

    def idle(self) -> str | None: ...


# ---- small helpers shared by adapters (pure) ----


def now_utc() -> datetime:
    return datetime.now(UTC)


def load_json(payload: RawPayload) -> Any:
    return json.loads(payload.body.decode("utf-8"))


def parse_iso(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


def parse_epoch(value: Any, *, millis: bool = False) -> datetime | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number <= 0:
        return None
    return datetime.fromtimestamp(number / 1000 if millis else number, tz=UTC)


def to_decimal(value: Any, *, zero_is_unknown: bool = True) -> Decimal | None:
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    if zero_is_unknown and number == 0:
        return None  # several sources send 0 for "not disclosed": never treat as zero pay
    return number


def text_or_none(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return repair_mojibake(value.strip())
    return None
