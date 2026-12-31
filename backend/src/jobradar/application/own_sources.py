"""Add your own job sources (JR-P2-08): check a link, say plainly what can be read, add it.

``check`` answers with one of five levels:

* ``fully``       a company board on a supported system: every open job, with all details;
* ``partly``      an RSS or Atom job feed: the newest jobs, with what the feed publishes;
* ``already``     a site JobRadar reads anyway;
* ``manual``      a site apps may not read, or one job page: alert emails or single jobs;
* ``unsupported`` nothing to read there.

Only public pages, through ``SafeFetcher``, and only where robots.txt allows it. No login,
no scraping of listings: a page is read just to find a board or a feed it links to.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.catalog import CatalogService, validate_company_name
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.application.probe import ProbeService
from jobradar.application.runs import FetcherFactory
from jobradar.application.sources import SourceService
from jobradar.domain.companies import inspect_page
from jobradar.domain.feeds import NotAFeedError, feed_links, looks_like_feed, read_feed
from jobradar.domain.intake import has_job_posting, restricted_domain
from jobradar.domain.jobs import NormalizedJob
from jobradar.domain.urls import AtsBoard, canonical_url, detect_ats, url_hash
from jobradar.infrastructure.db.models import AuditEvent, Company, CompanyBoard, OwnFeed, Source
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.enrich.robots import RobotsCache
from jobradar.infrastructure.net.safe_fetch import (
    BlockedURLError,
    FetchError,
    SafeFetcher,
    validate_url,
)
from jobradar.infrastructure.sources.base import BoardRef, SourceAdapter
from jobradar.infrastructure.sources.own_feeds import FeedRef, explain, get_feed, to_jobs

MAX_FEEDS = 30
FEED_SPACING = timedelta(minutes=55)  # a feed is asked at most about once an hour
FOLLOWED = ("approved", "priority", "watch")
SYSTEMS = {
    "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "workable": "Workable",
    "workday": "Workday", "smartrecruiters": "SmartRecruiters",
}  # fmt: skip
BY_HAND = (
    "Set up its job alert emails to your connected Gmail and JobRadar reads those, or add "
    "single jobs yourself."
)


@dataclass(frozen=True, slots=True)
class SampleJob:
    title: str
    company: str
    location: str | None


@dataclass(frozen=True, slots=True)
class SourceCheck:
    level: str  # fully | partly | already | manual | unsupported
    kind: str  # board | feed | job | site
    message: str
    url: str  # what would be added: the board or the feed, not always the link typed
    name: str = ""  # a suggestion the user can change
    jobs: int = 0
    unreadable: int = 0
    needs_company: bool = False  # the feed doesn't say which company its jobs are at
    sample: tuple[SampleJob, ...] = ()
    note: str = ""  # after adding: what still stands in the way
    style: str | None = None  # how a feed names the company (domain/feeds.py)


@dataclass(frozen=True, slots=True)
class FeedView:
    id: str
    name: str
    url: str
    company: str | None
    paused: bool
    last_checked_at: datetime | None
    last_job_count: int | None
    last_error: str | None
    created_at: datetime


class FeedCatalog:
    """The stored feeds, as the source adapter needs them."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def active(self) -> bool:
        with self._sessions() as s:
            return bool(s.scalar(select(func.count()).where(OwnFeed.paused.is_(False))))

    def due(self) -> list[FeedRef]:
        cutoff = datetime.now(UTC) - FEED_SPACING
        with self._sessions() as s:
            rows = s.scalars(
                select(OwnFeed)
                .where(
                    OwnFeed.paused.is_(False),
                    (OwnFeed.last_checked_at.is_(None)) | (OwnFeed.last_checked_at < cutoff),
                )
                .order_by(OwnFeed.created_at)
            )
            return [_ref(f) for f in rows]

    def record(self, feed_id: str, *, jobs: int | None, error: str | None) -> None:
        with transaction(self._sessions) as s:
            feed = s.get(OwnFeed, uuid.UUID(feed_id))
            if feed is not None:
                feed.last_checked_at = datetime.now(UTC)
                feed.last_error = error[:300] if error else None
                if jobs is not None:
                    feed.last_job_count = jobs

    def get(self, feed_id: str) -> FeedRef | None:
        with self._sessions() as s:
            feed = s.get(OwnFeed, uuid.UUID(feed_id))
            return _ref(feed) if feed is not None else None


class OwnSourceService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        adapters: dict[str, SourceAdapter],
        fetcher_factory: FetcherFactory,
        catalog: CatalogService,
        probe: ProbeService,
        sources: SourceService,
        user_agent: str,
    ) -> None:
        self._sessions = sessions
        self._adapters = adapters
        self._fetcher_factory = fetcher_factory
        self._catalog = catalog
        self._probe = probe
        self._sources = sources
        self._agent = user_agent

    # ----------------------------------------------------------------- check

    def check(self, url: str, *, company: str | None = None) -> SourceCheck:
        url = _link(url)
        company = validate_company_name(company) if company and company.strip() else None
        return asyncio.run(self._check(url, company))

    async def _check(self, url: str, company: str | None) -> SourceCheck:
        if known := self._without_asking(url):
            return known
        if board := detect_ats(url):
            async with self._fetcher_factory() as fetcher:
                return await self._board(fetcher, board, url, company)
        async with self._fetcher_factory() as fetcher:
            robots = RobotsCache(fetcher, self._agent)
            seen: SourceCheck | None = None
            queue, hops = [url], 0
            while queue:
                here = queue.pop(0)
                try:
                    found = await self._page(fetcher, robots, here, company)
                except FetchError as exc:
                    if hops:  # the careers link failed: the first page's answer stands
                        break
                    refused = exc.kind == "robots" or getattr(exc, "status", 0) in (401, 403)
                    return SourceCheck(
                        "manual" if refused else "unsupported", "site",
                        f"{explain(exc)} {BY_HAND if refused else 'Check the link.'}", url,
                    )  # fmt: skip
                if isinstance(found, SourceCheck):
                    if found.level in ("fully", "partly", "already") or found.kind == "job":
                        return found
                    seen = seen or found
                elif not hops:
                    queue += [u for u in found if detect_ats(u) or not restricted_domain(u)][:1]
                hops += 1
            return seen or SourceCheck(
                "unsupported", "site",
                "No job board or job feed that JobRadar can read was found there. " + BY_HAND, url,
            )  # fmt: skip

    def _without_asking(self, url: str) -> SourceCheck | None:
        """Sites whose answer is known without a request."""
        if domain := restricted_domain(url):
            return SourceCheck(
                "manual", "site", f"{domain} doesn't let apps read its jobs. {BY_HAND}", url
            )
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
        for adapter in self._adapters.values():
            # Board systems serve many companies, so their host alone says nothing.
            if adapter.kind.value == "board" and any(
                host == h.removeprefix("www.") for h in adapter.hosts
            ):
                return SourceCheck(
                    "already", "site",
                    f"JobRadar has its own reader for {adapter.display_name}. You can see "
                    "whether it is on under Operations, Sources.", url, adapter.display_name,
                )  # fmt: skip
        return None

    async def _page(
        self, fetcher: SafeFetcher, robots: RobotsCache, url: str, company: str | None
    ) -> SourceCheck | list[str]:
        """A verdict, or the careers pages to look at next."""
        body, _ = await get_feed(fetcher, robots, url)
        if looks_like_feed(body):
            return _feed_verdict(body, url, company)
        markup = body[:2_000_000].decode("utf-8", errors="replace")
        facts = inspect_page(markup, url)
        name = company or facts.org_name or _site_name(url)
        boards = sorted(facts.ats_boards, key=lambda b: not b.fetchable)
        if boards:
            return await self._board(fetcher, boards[0], url, name)
        fallback: SourceCheck | None = None
        for link in feed_links(markup, url):
            if self._without_asking(link):
                continue
            try:
                feed, _ = await get_feed(fetcher, robots, link)
                verdict = _feed_verdict(feed, link, company)
            except FetchError:
                continue
            if verdict.level == "partly":
                return verdict
            fallback = fallback or (verdict if verdict.needs_company else None)
        if has_job_posting(markup):
            return SourceCheck(
                "manual", "job", "This is one job, not a list. You can add this job.", url, name
            )
        if fallback:
            return fallback
        return list(facts.careers_links)

    async def _board(
        self, fetcher: SafeFetcher, board: AtsBoard, url: str, company: str | None
    ) -> SourceCheck:
        system = SYSTEMS.get(board.ats, board.ats.title())
        adapter = self._adapters.get(board.ats)
        if not board.fetchable or adapter is None:
            return SourceCheck(
                "manual", "board",
                f"This company's jobs are on {system}, which JobRadar doesn't read. {BY_HAND}",
                url, company or "",
            )  # fmt: skip
        where = f"{board.ats}:{board.board_token}"
        link = _board_url(board)
        if followed := self._followed(board):
            return SourceCheck(
                "already", "board", f"JobRadar already reads {followed}'s {system} board.",
                link, followed,
            )  # fmt: skip
        name = company or board.board_token.replace("-", " ").title()
        try:
            payloads = await adapter.fetch(fetcher, [BoardRef("check", name, board.board_token)])
        except FetchError as exc:
            return SourceCheck(
                "unsupported", "board", f"The {system} board {where} didn't open. {explain(exc)}",
                link, name,
            )  # fmt: skip
        jobs: list[NormalizedJob] = []
        for payload in payloads:
            jobs += adapter.parse(payload).jobs
        if not jobs:
            return SourceCheck(
                "unsupported", "board",
                f"The {system} board opened but lists no jobs now. Try again when it does.",
                link, name,
            )  # fmt: skip
        return SourceCheck(
            "fully", "board",
            f"A {system} board. JobRadar reads every open job on it, with full details.",
            link, name, len(jobs), sample=_sample(jobs),
        )  # fmt: skip

    def _followed(self, board: AtsBoard) -> str | None:
        with self._sessions() as s:
            return s.scalar(
                select(Company.name)
                .join(CompanyBoard, CompanyBoard.company_id == Company.id)
                .where(
                    CompanyBoard.ats == board.ats,
                    CompanyBoard.board_token == board.board_token,
                    CompanyBoard.verification_status == "verified",
                    Company.status.in_(FOLLOWED),
                )
            )

    # ------------------------------------------------------------------- add

    def add(
        self, actor: Actor, url: str, *, name: str | None = None, company: str | None = None
    ) -> SourceCheck:
        """Check the link again and add what it found. ``company`` is for a feed that doesn't
        say which company its jobs are at; ``name`` is what to call the source."""
        found = self.check(url, company=company)
        if found.needs_company:
            raise ValidationFailedError(found.message)
        if found.level == "already":
            raise ConflictError(found.message)
        if found.level == "fully":
            if note := self._add_board(actor, found, name):
                found = replace(found, note=note)
        elif found.level == "partly":
            self._add_feed(actor, found, name, company)
        else:
            raise ValidationFailedError(found.message)
        return found

    def _add_board(self, actor: Actor, found: SourceCheck, name: str | None) -> str:
        board = detect_ats(found.url)
        if board is None:  # pragma: no cover - built by _board_url
            raise ValidationFailedError("that board link can't be used")
        with self._sessions() as s:  # known from discovery but not followed: keep its name
            owner = s.scalar(
                select(Company.name)
                .join(CompanyBoard, CompanyBoard.company_id == Company.id)
                .where(CompanyBoard.ats == board.ats, CompanyBoard.board_token == board.board_token)
            )
        self._catalog.add_company(
            actor, owner or name or found.name, ats=board.ats, board_token=board.board_token
        )
        (result,) = self._probe.probe(
            actor, sources=[board.ats], boards=[f"{board.ats}:{board.board_token}"]
        )
        if not result.ok:
            return "The board didn't open just now. The next company search tries it again."
        return self._switch_on(actor, board.ats)

    def _switch_on(self, actor: Actor, ats: str) -> str:
        """Some systems start off until a first board opens. That just happened, so turn it
        on, unless the owner turned it off themselves. Returns what is left to do."""
        with self._sessions() as s:
            source = s.get(Source, ats)
            if source is None or source.enabled:
                return ""
            by_hand = s.scalar(
                select(func.count()).where(
                    AuditEvent.action == "source.disabled", AuditEvent.target_id == ats
                )
            )
        if by_hand:
            return (
                f"You turned {SYSTEMS[ats]} off, so nothing is read from it until you run "
                f"`jobradar sources enable {ats}`."
            )
        self._sources.set_enabled(actor, ats, True)
        return ""

    def _add_feed(
        self, actor: Actor, found: SourceCheck, name: str | None, company: str | None
    ) -> None:
        company = validate_company_name(company) if company and company.strip() else None
        label = " ".join((name or found.name).split())[:100] or _site_name(found.url)
        with transaction(self._sessions) as s:
            if (s.scalar(select(func.count()).select_from(OwnFeed)) or 0) >= MAX_FEEDS:
                raise ConflictError(f"You can add up to {MAX_FEEDS} feeds. Remove one first.")
            digest = url_hash(found.url)
            if s.scalar(select(OwnFeed.id).where(OwnFeed.url_hash == digest)) is not None:
                raise ConflictError("You already added this feed.")
            feed = OwnFeed(
                name=label, url=found.url, url_hash=digest, style=found.style,
                company_name=company,
            )  # fmt: skip
            s.add(feed)
            s.flush()
            audit.record(s, actor, "own_feed.added", "own_feed", str(feed.id), name=label)

    # ---------------------------------------------------------------- manage

    def list_feeds(self) -> list[FeedView]:
        with self._sessions() as s:
            return [_view(f) for f in s.scalars(select(OwnFeed).order_by(OwnFeed.created_at))]

    def set_paused(self, actor: Actor, feed_id: str, paused: bool) -> FeedView:
        with transaction(self._sessions) as s:
            feed = _find(s, feed_id)
            if feed.paused != paused:
                feed.paused = paused
                audit.record(
                    s, actor, "own_feed.paused" if paused else "own_feed.resumed",
                    "own_feed", str(feed.id),
                )  # fmt: skip
            return _view(feed)

    def remove(self, actor: Actor, feed_id: str) -> str:
        """Stop reading a feed. The jobs it brought stay."""
        with transaction(self._sessions) as s:
            feed = _find(s, feed_id)
            name = feed.name
            audit.record(s, actor, "own_feed.removed", "own_feed", str(feed.id), name=name)
            s.delete(feed)
            return name


def _feed_verdict(body: bytes, url: str, company: str | None) -> SourceCheck:
    try:
        feed = read_feed(body, url, company=company)
    except NotAFeedError:
        return SourceCheck("unsupported", "feed", "That feed is broken or unsafe to read.", url)
    name = feed.title or _site_name(url)
    if not feed.total:
        return SourceCheck(
            "unsupported", "feed", "The feed is empty now. Try again when it has jobs.", url, name
        )
    if not feed.about_jobs:
        return SourceCheck(
            "unsupported", "feed", "This looks like a news feed, not a list of jobs.", url, name
        )
    if feed.style is None:
        return SourceCheck(
            "unsupported", "feed",
            "The feed doesn't say which company each job is at. If all its jobs are at one "
            "company, enter that company's name.", url, name, needs_company=True,
        )  # fmt: skip
    ref = FeedRef("check", name, url, feed.style, company)
    jobs = to_jobs(feed, ref).jobs
    return SourceCheck(
        "partly", "feed",
        "A job feed. JobRadar reads its newest jobs with only the details the feed gives, "
        "often without pay or a full description.",
        url, name, len(jobs), feed.unreadable, sample=_sample(jobs), style=feed.style,
    )  # fmt: skip


def _sample(jobs: Sequence[NormalizedJob]) -> tuple[SampleJob, ...]:
    return tuple(
        SampleJob(j.title, j.company_name, ", ".join(j.locations[:2]) or None) for j in jobs[:5]
    )


def _link(url: str) -> str:
    url = url.strip()
    if url and "://" not in url:
        url = f"https://{url}"
    if len(url) > 1000:
        raise ValidationFailedError("that link is too long")
    try:
        validate_url(url)
    except (BlockedURLError, ValueError) as exc:
        raise ValidationFailedError(f"that link can't be used: {exc}") from exc
    if "." not in (urlsplit(url).hostname or ""):
        raise ValidationFailedError("enter a full link, such as https://example.com/careers")
    return url.split("#")[0]


def _board_url(board: AtsBoard) -> str:
    host = {
        "greenhouse": "boards.greenhouse.io", "lever": "jobs.lever.co",
        "ashby": "jobs.ashbyhq.com", "workable": "apply.workable.com",
    }[board.ats]  # fmt: skip
    return f"https://{host}/{board.board_token}"


def _site_name(url: str) -> str:
    return (urlsplit(canonical_url(url)).hostname or "").removeprefix("jobs.")


def _find(s: Session, feed_id: str) -> OwnFeed:
    try:
        feed = s.get(OwnFeed, uuid.UUID(feed_id), with_for_update=True)
    except ValueError as exc:
        raise ValidationFailedError("invalid id") from exc
    if feed is None:
        raise NotFoundError("feed not found")
    return feed


def _ref(f: OwnFeed) -> FeedRef:
    return FeedRef(str(f.id), f.name, f.url, f.style, f.company_name)


def _view(f: OwnFeed) -> FeedView:
    return FeedView(
        str(f.id), f.name, f.url, f.company_name, f.paused, f.last_checked_at,
        f.last_job_count, f.last_error, f.created_at,
    )  # fmt: skip
