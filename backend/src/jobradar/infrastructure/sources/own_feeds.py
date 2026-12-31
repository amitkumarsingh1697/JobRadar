"""The feeds the owner added themselves (JR-P2-08), read together as one source.

Each feed is asked at most once an hour, only while its site's robots.txt allows it, and one
that fails never stops the others. What a feed no longer lists is not closed: feeds show
only their newest items.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import ClassVar, Protocol

from jobradar.domain.feeds import Feed, FeedItem, NotAFeedError, read_feed
from jobradar.domain.jobs import NormalizedJob, PostedAtKind, RejectedRecord
from jobradar.infrastructure.enrich.robots import RobotsCache
from jobradar.infrastructure.net.safe_fetch import FetchError, SafeFetcher
from jobradar.infrastructure.sources.base import (
    BoardRef,
    Capability,
    Feasibility,
    ParseResult,
    RatePolicy,
    RawPayload,
    SourceKind,
    now_utc,
)
from jobradar.infrastructure.sources.common import remote_type_from_text

KEY = "own_feed"


@dataclass(frozen=True, slots=True)
class FeedRef:
    id: str
    name: str
    url: str
    style: str | None
    company: str | None


class FeedStore(Protocol):
    def active(self) -> bool: ...

    def due(self) -> list[FeedRef]: ...

    def record(self, feed_id: str, *, jobs: int | None, error: str | None) -> None: ...

    def get(self, feed_id: str) -> FeedRef | None: ...


class RobotsRefusedError(FetchError):
    kind = "robots"


class OwnFeedsAdapter:
    key: ClassVar[str] = KEY
    display_name: ClassVar[str] = "Your job feeds"
    version: ClassVar[str] = "1.0.0"
    kind: ClassVar[SourceKind] = SourceKind.BOARD
    feasibility: ClassVar[Feasibility] = Feasibility.GO
    capability: ClassVar[Capability] = Capability(
        structured_remote=False,
        structured_regions=False,
        salary=False,
        posted_at_meaning="the date the feed gives",
        full_description=False,
        notes="RSS and Atom feeds the owner added. Each has only what it publishes.",
    )
    rate_policy: ClassVar[RatePolicy] = RatePolicy(min_interval_s=2.0)
    attribution: ClassVar[str] = "A job feed you added"
    hosts: ClassVar[tuple[str, ...]] = ()

    def __init__(self, store: FeedStore, user_agent: str) -> None:
        self._store = store
        self._agent = user_agent

    def idle(self) -> str | None:
        """Why there is nothing to read, or None."""
        return None if self._store.active() else "no feeds added"

    async def fetch(self, fetcher: SafeFetcher, boards: Sequence[BoardRef]) -> list[RawPayload]:
        robots = RobotsCache(fetcher, self._agent)
        payloads: list[RawPayload] = []
        failed: FetchError | None = None
        for feed in self._store.due():
            try:
                body, content_type = await get_feed(fetcher, robots, feed.url)
                jobs = len(read_feed(body, feed.url, style=feed.style, company=feed.company).items)
            except FetchError as exc:
                failed = exc
                self._store.record(feed.id, jobs=None, error=explain(exc))
                continue
            except NotAFeedError:
                self._store.record(feed.id, jobs=None, error="The link no longer gives a feed.")
                continue
            self._store.record(feed.id, jobs=jobs, error=None)
            payloads.append(
                RawPayload(
                    self.key, feed.url, content_type, body, now_utc(),
                    board=BoardRef("", feed.name, feed.id),
                )
            )  # fmt: skip
        if failed is not None and not payloads:
            raise failed
        return payloads

    def parse(self, payload: RawPayload) -> ParseResult:
        feed = self._store.get(payload.board.board_token) if payload.board else None
        if feed is None:
            return ParseResult()  # removed while the search ran
        read = read_feed(payload.body, feed.url, style=feed.style, company=feed.company)
        return to_jobs(read, feed)


def to_jobs(read: Feed, feed: FeedRef) -> ParseResult:
    result = ParseResult([_job(item, feed) for item in read.items])
    result.rejected = [
        RejectedRecord(KEY, None, "no link, title or company") for _ in range(read.unreadable)
    ]
    return result


def _job(item: FeedItem, feed: FeedRef) -> NormalizedJob:
    return NormalizedJob(
        source_key=KEY,
        source_job_id=hashlib.sha256(f"{feed.url}\n{item.guid}".encode()).hexdigest()[:32],
        company_name=item.company,
        title=item.title,
        url=item.url,
        apply_url=item.url,
        locations=[item.location] if item.location else [],
        remote_type=remote_type_from_text(f"{item.title} {item.location or ''}"),
        posted_at=item.posted_at,
        posted_at_kind=PostedAtKind.ORIGINAL if item.posted_at else PostedAtKind.UNKNOWN,
        description_text=item.text,
        employment_type=item.job_type,
        attribution=f"{feed.name} (a feed you added)",
    )


async def get_feed(fetcher: SafeFetcher, robots: RobotsCache, url: str) -> tuple[bytes, str]:
    if not await robots.allowed(url):
        raise RobotsRefusedError("robots.txt does not allow it")
    response = await fetcher.get(url)
    if response.final_url != url and not await robots.allowed(response.final_url):
        raise RobotsRefusedError("robots.txt does not allow it")
    return response.body, response.content_type


def explain(exc: FetchError) -> str:
    """A failure in words the owner can act on."""
    status = getattr(exc, "status", None)
    if exc.kind == "robots":
        return "The site asks apps not to read this page (robots.txt)."
    if status in (401, 403):
        return f"The site refused the request ({status}). It may not allow apps."
    if status in (404, 410):
        return f"The page is gone ({status})."
    if status is not None:
        return f"The site answered with an error ({status})."
    return {
        "timeout": "The site took too long to answer.",
        "dns": "No website was found at that address.",
        "too_large": "The page is too large to read.",
        "blocked_url": "That address isn't allowed.",
        "redirects": "The link goes round in circles.",
    }.get(exc.kind, "The site couldn't be reached.")
