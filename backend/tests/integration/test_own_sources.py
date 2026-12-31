"""JR-P2-08: check a link, add it, and read it with every job search."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.catalog import CatalogService
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.application.evaluation import EvaluationService
from jobradar.application.own_sources import FeedCatalog, OwnSourceService, SourceCheck
from jobradar.application.probe import ProbeService
from jobradar.application.runs import RunService
from jobradar.application.sources import SourceService
from jobradar.infrastructure.db.models import Job, OwnFeed, Source
from jobradar.infrastructure.sources.own_feeds import OwnFeedsAdapter
from jobradar.infrastructure.sources.registry import all_adapters
from tests.integration.helpers import ACTOR, fake_fetcher_factory, source_kinds
from tests.unit.test_feeds import item, rss

pytestmark = pytest.mark.integration
FEED = rss(item("Java Engineer at Acme", "/1"), item("Data Analyst at Globex", "/2"))
LEVER = json.dumps(
    [{"id": "1", "text": "Engineer", "hostedUrl": "https://jobs.lever.co/acme/1",
      "applyUrl": "https://jobs.lever.co/acme/1/apply", "categories": {"location": "Pune"},
      "createdAt": 1798600000000, "descriptionPlain": "Java"}]
)  # fmt: skip


class Web:
    """A tiny internet: url without scheme -> (status, body)."""

    def __init__(self) -> None:
        self.pages: dict[str, tuple[int, bytes | str]] = {
            "api.lever.co/v0/postings/acme": (200, LEVER),
            "feeds.example/jobs.xml": (200, FEED),
        }
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        where = request.headers["host"] + request.url.path
        self.asked.append(where)
        status, body = self.pages.get(where, (404, ""))
        kind = "text/plain" if where.endswith("robots.txt") else "text/html"
        if where.startswith("api.lever.co"):
            kind = "application/json"
        return httpx.Response(status, content=body, headers={"content-type": kind})


@pytest.fixture
def web() -> Web:
    return Web()


class Kit:
    def __init__(self, sessions: sessionmaker[Session], web: Web) -> None:
        self.sessions = sessions
        self.adapters = all_adapters()
        self.adapters["own_feed"] = OwnFeedsAdapter(FeedCatalog(sessions), "test")
        fetcher = fake_fetcher_factory(web)
        self.sources = SourceService(sessions, self.adapters)
        self.sources.sync_registry()
        self.catalog = CatalogService(sessions)
        probe = ProbeService(sessions, self.adapters, fetcher)
        self.own = OwnSourceService(
            sessions, self.adapters, fetcher, self.catalog, probe, self.sources, "test"
        )
        kinds = source_kinds() | {"own_feed": "board"}
        self.runs = RunService(
            sessions, self.adapters, fetcher, evaluation=EvaluationService(sessions, kinds)
        )

    def search(self) -> str:
        """One job search over own feeds only; returns the source's status."""
        view = self.runs.execute(self.runs.start_run(ACTOR, "cli", sources=["own_feed"]))
        return next(s.status for s in view.sources if s.source_key == "own_feed")


@pytest.fixture
def kit(sessions: sessionmaker[Session], web: Web) -> Kit:
    return Kit(sessions, web)


def test_a_company_board_works_fully_and_is_followed(kit: Kit) -> None:
    found = kit.own.check("jobs.lever.co/acme/some-job")
    assert (found.level, found.kind, found.name, found.jobs) == ("fully", "board", "Acme", 1)
    assert found.sample[0].title == "Engineer"
    kit.own.add(ACTOR, "https://jobs.lever.co/acme", name="Acme Payments")
    (company,) = [c for c in kit.catalog.list_companies("approved") if c.name == "Acme Payments"]
    assert company.boards[0].verification_status == "verified"
    with kit.sessions() as s:
        source = s.get(Source, "lever")
        assert source is not None and source.enabled  # was off until a first board opened
    assert kit.own.check("https://jobs.lever.co/acme").level == "already"
    with pytest.raises(ConflictError, match="already reads Acme Payments"):
        kit.own.add(ACTOR, "https://jobs.lever.co/acme")


def test_a_system_the_owner_turned_off_stays_off(kit: Kit) -> None:
    kit.sources.set_enabled(ACTOR, "lever", False)
    added = kit.own.add(ACTOR, "https://jobs.lever.co/acme")
    assert "You turned Lever off" in added.note
    with kit.sessions() as s:
        source = s.get(Source, "lever")
        assert source is not None and not source.enabled


def test_a_careers_page_leads_to_its_board_or_feed(kit: Kit, web: Web) -> None:
    web.pages["acme.example/"] = (200, '<a href="/careers">Careers</a>')
    web.pages["acme.example/careers"] = (200, '<a href="https://jobs.lever.co/acme">Roles</a>')
    assert kit.own.check("https://acme.example/").level == "fully"
    web.pages["board.example/"] = (
        200,
        '<link rel="alternate" type="application/rss+xml" href="https://feeds.example/jobs.xml">',
    )
    found = kit.own.check("https://board.example/")
    assert (found.level, found.url) == ("partly", "https://feeds.example/jobs.xml")


@pytest.mark.parametrize(
    ("url", "level", "kind", "words"),
    [
        ("https://www.linkedin.com/jobs/", "manual", "site", "linkedin.com doesn't let apps"),
        ("https://www.naukri.com/java-jobs", "manual", "site", "alert emails"),
        ("https://remoteok.com/remote-jobs", "already", "site", "Remote OK"),
        ("https://acme.wd1.myworkdayjobs.com/x", "manual", "board", "Workday"),
        ("https://closed.example/jobs", "manual", "site", "robots.txt"),
        ("https://refuses.example/jobs", "manual", "site", "refused"),
        ("https://gone.example/jobs", "unsupported", "site", "gone (404)"),
        ("https://plain.example/", "unsupported", "site", "No job board or job feed"),
        ("https://single.example/job", "manual", "job", "one job"),
        ("https://news.example/rss", "unsupported", "feed", "news feed"),
        ("https://jobs.lever.co/nobody", "unsupported", "board", "didn't open"),
    ],
)
def test_the_answer_is_plain_when_a_site_cannot_be_read(
    kit: Kit, web: Web, url: str, level: str, kind: str, words: str
) -> None:
    web.pages |= {
        "closed.example/robots.txt": (200, "User-agent: *\nDisallow: /"),
        "closed.example/jobs": (200, FEED),
        "refuses.example/jobs": (403, ""),
        "plain.example/": (200, "<p>Hello</p>"),
        "single.example/job": (
            200,
            '<script type="application/ld+json">{"@type":"JobPosting","title":"Dev"}</script>',
        ),
        "news.example/rss": (200, rss(item("Our party"), item("We moved office", "/2"))),
    }
    found = kit.own.check(url)
    assert (found.level, found.kind) == (level, kind)
    assert words in found.message
    if "linkedin" in url or "naukri" in url or "remoteok" in url or "workday" in url:
        assert web.asked == []  # answered without a request
    if "closed" in url:
        assert "closed.example/jobs" not in web.asked
    with pytest.raises((ValidationFailedError, ConflictError)):
        kit.own.add(ACTOR, url)
    assert kit.own.list_feeds() == []


def test_bad_links_are_refused(kit: Kit) -> None:
    for url in ("", "ftp://x.example/a", "http://localhost/feed", "https://u:p@x.example/", "word",
                "https://x.example/" + "a" * 1000):  # fmt: skip
        with pytest.raises(ValidationFailedError):
            kit.own.check(url)


def test_a_feed_is_added_read_and_removed(kit: Kit, web: Web) -> None:
    assert kit.search() == "skipped"  # no feeds yet
    kit.own.add(ACTOR, "https://feeds.example/jobs.xml", name="My feed")
    with pytest.raises(ConflictError, match="already added"):
        kit.own.add(ACTOR, "https://feeds.example/jobs.xml")
    assert kit.search() == "succeeded"
    with kit.sessions() as s:
        jobs = {j.title: j for j in s.scalars(select(Job))}
        assert set(jobs) == {"Java Engineer", "Data Analyst"}
        assert jobs["Java Engineer"].sources == ["own_feed"]
    (feed,) = kit.own.list_feeds()
    assert (feed.name, feed.last_job_count, feed.last_error) == ("My feed", 2, None)

    # Asked again within the hour: the site is left alone.
    before = len(web.asked)
    kit.search()
    assert len(web.asked) == before

    # A job the feed dropped is not called closed: feeds show only their newest items.
    web.pages["feeds.example/jobs.xml"] = (200, rss(item("QA Engineer at Initech", "/3")))
    _an_hour_later(kit)
    assert kit.search() == "succeeded"
    with kit.sessions() as s:
        assert len(s.scalars(select(Job)).all()) == 3
        assert s.scalar(select(Job).where(Job.closed_at.is_not(None))) is None

    assert kit.own.set_paused(ACTOR, feed.id, True).paused
    assert kit.search() == "skipped"
    assert kit.own.remove(ACTOR, feed.id) == "My feed" and kit.own.list_feeds() == []
    with pytest.raises(NotFoundError):
        kit.own.remove(ACTOR, feed.id)


def test_one_broken_feed_never_stops_the_others(kit: Kit, web: Web) -> None:
    web.pages["two.example/f"] = (200, rss(item("Designer at Umbrella")))
    kit.own.add(ACTOR, "https://feeds.example/jobs.xml")
    kit.own.add(ACTOR, "https://two.example/f")
    web.pages["feeds.example/jobs.xml"] = (200, "<html>moved</html>")
    assert kit.search() == "succeeded"
    errors = [f.last_error for f in kit.own.list_feeds()]
    assert errors == ["The link no longer gives a feed.", None]
    # Every feed down: the source fails and each feed says why.
    web.pages["feeds.example/jobs.xml"] = web.pages["two.example/f"] = (403, "")
    _an_hour_later(kit)
    assert kit.search() == "failed"
    assert all("refused" in (f.last_error or "") for f in kit.own.list_feeds())


def test_a_feed_without_companies_needs_a_name(kit: Kit, web: Web) -> None:
    web.pages["acme.example/jobs.rss"] = (200, rss(item("Java Engineer"), item("QA Lead", "/2")))
    url = "https://acme.example/jobs.rss"
    found: SourceCheck = kit.own.check(url)
    assert found.needs_company and found.level == "unsupported"
    with pytest.raises(ValidationFailedError, match="which company"):
        kit.own.add(ACTOR, url)
    kit.own.add(ACTOR, url, company="Acme")
    kit.search()
    with kit.sessions() as s:
        assert s.scalar(select(OwnFeed.style)) == "single"
        assert {j.title for j in s.scalars(select(Job))} == {"Java Engineer", "QA Lead"}


def _an_hour_later(kit: Kit) -> None:
    with kit.sessions() as s, s.begin():
        s.execute(update(OwnFeed).values(last_checked_at=datetime.now(UTC) - timedelta(hours=2)))


def test_a_board_that_fails_right_after_the_check_is_reported(kit: Kit, web: Web) -> None:
    kit.own._probe._fetcher_factory = fake_fetcher_factory(lambda _r: httpx.Response(503))
    assert "didn't open just now" in kit.own.add(ACTOR, "https://jobs.lever.co/acme").note
