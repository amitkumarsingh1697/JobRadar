"""Workable and Hacker News adapters, Wikidata parsing and robots.txt handling."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from jobradar.domain.jobs import PostedAtKind, RemoteType
from jobradar.infrastructure.enrich.robots import RobotsCache
from jobradar.infrastructure.enrich.wikidata import parse_entities, search_ids
from jobradar.infrastructure.net.safe_fetch import HostRateLimiter, SafeFetcher
from jobradar.infrastructure.sources.fixtures import load_fixture_payloads
from jobradar.infrastructure.sources.hackernews import latest_thread_id, parse_post
from jobradar.infrastructure.sources.registry import get_adapter


def _parse(key: str, fixtures_dir: Path):  # type: ignore[no-untyped-def]
    adapter = get_adapter(key)
    jobs, rejected = [], []
    for payload in load_fixture_payloads(fixtures_dir, adapter):
        result = adapter.parse(payload)
        jobs += result.jobs
        rejected += result.rejected
    return jobs, rejected


def test_workable(fixtures_dir: Path) -> None:
    jobs, rejected = _parse("workable", fixtures_dir)
    assert len(jobs) == 2 and len(rejected) == 1
    first, second = jobs
    assert first.source_job_id == "globex:AB12CD34" and first.company_name == "Globex"
    assert first.remote_type is RemoteType.REMOTE  # telecommuting flag
    assert first.locations == ["Bengaluru, Karnataka, India"]  # hidden Berlin location dropped
    assert first.posted_at_kind is PostedAtKind.ORIGINAL and first.posted_at is not None
    assert "Spring Boot" in first.description_text
    assert first.apply_url == "https://apply.workable.com/j/AB12CD34/apply"
    assert first.careers_url == "https://apply.workable.com/globex/"
    assert second.locations == ["Berlin, Germany"] and second.remote_type is RemoteType.UNKNOWN


def test_workable_rejects_non_object() -> None:
    adapter = get_adapter("workable")
    payload = load_fixture_payloads(Path(__file__).parents[1] / "fixtures" / "sources", adapter)[0]
    result = adapter.parse(replace(payload, body=b"[]"))
    assert not result.jobs and result.rejected[0].reason == "response is not an object"


def test_hackernews(fixtures_dir: Path) -> None:
    jobs, rejected = _parse("hackernews", fixtures_dir)
    assert [j.company_name for j in jobs] == ["Initech", "Pied Piper"]
    initech, piper = jobs
    assert initech.title == "Senior Backend Engineer (Java)"
    assert initech.locations == ["Bengaluru, India", "REMOTE (India)"]
    assert initech.remote_type is RemoteType.REMOTE
    assert initech.url == "https://news.ycombinator.com/item?id=46000001"
    assert initech.apply_url == "https://initech.example/careers"
    assert "payments infrastructure" in initech.description_text
    assert "a reply, ignored" not in initech.description_text
    assert piper.title == "Staff Engineer, Platform"
    assert all("$" not in loc for loc in piper.locations)
    assert piper.apply_url == "https://jobs.lever.co/piedpiper/123"
    reasons = sorted(r.reason for r in rejected)
    assert reasons == [
        "deleted or empty comment",
        "first line does not follow 'Company | Role | Location'",
        "no engineering role named in the first line",
    ]


def test_hackernews_ignores_other_threads() -> None:
    adapter = get_adapter("hackernews")
    payload = load_fixture_payloads(Path(__file__).parents[1] / "fixtures" / "sources", adapter)[0]
    other = replace(payload, body=b'{"title": "Ask HN: Who wants to be hired?", "children": []}')
    result = adapter.parse(other)
    assert not result.jobs and result.rejected[0].reason == "not a Who is hiring thread"


def test_latest_thread_id_picks_newest_hiring_thread() -> None:
    listing = {
        "hits": [
            {"objectID": "1", "title": "Ask HN: Who is hiring? (October 2026)", "created_at_i": 1},
            {
                "objectID": "3",
                "title": "Ask HN: Freelancer? Seeking freelancer?",
                "created_at_i": 9,
            },
            {"objectID": "2", "title": "Ask HN: Who is hiring? (November 2026)", "created_at_i": 5},
        ]
    }
    assert latest_thread_id(listing) == 2
    assert latest_thread_id({"hits": []}) is None
    assert latest_thread_id("nonsense") is None


# ------------------------------------------------------------------ Wikidata


def test_wikidata_parsing() -> None:
    assert search_ids({"search": [{"id": "Q1"}, {"id": "P31"}, {"x": 1}]}) == ["Q1"]
    assert search_ids(None) == []
    data = {
        "entities": {
            "Q7": {
                "id": "Q7",
                "labels": {"en": {"value": "Acme"}},
                "claims": {
                    "P856": [
                        {
                            "mainsnak": {"datavalue": {"value": "https://acme.com"}},
                            "rank": "normal",
                        },
                        {
                            "mainsnak": {"datavalue": {"value": "https://old.com"}},
                            "rank": "deprecated",
                        },
                    ],
                    "P17": [{"mainsnak": {"datavalue": {"value": {"id": "Q668"}}}}],
                    "P452": [{"mainsnak": {"datavalue": {"value": {"id": "Q11661"}}}}],
                    "P749": [{"mainsnak": {"datavalue": {"value": {"id": "Q99"}}}}],
                },
            },
            "Q404": {"id": "Q404", "missing": ""},
        }
    }
    (entity,) = parse_entities(data)
    assert entity.qid == "Q7" and entity.label == "Acme"
    assert entity.websites == ("https://acme.com",)  # deprecated values are ignored
    assert entity.country_ids == ("Q668",) and entity.industry_ids == ("Q11661",)
    assert entity.parent_ids == ("Q99",)
    assert parse_entities({"entities": []}) == [] and parse_entities("x") == []


# ------------------------------------------------------------------ robots.txt


def _fetcher(handler) -> SafeFetcher:  # type: ignore[no-untyped-def]
    async def resolve(host: str, _port: int) -> list[str]:
        return ["93.184.215.14"]

    async def no_sleep(_s: float) -> None:
        return None

    return SafeFetcher(
        user_agent="JobRadar-test",
        resolver=resolve,
        transport=httpx.MockTransport(handler),
        rate_limiter=HostRateLimiter(min_interval_s=0),
        max_attempts=1,
        sleep=no_sleep,
    )


@pytest.mark.parametrize(
    ("status", "body", "url", "allowed"),
    [
        (200, "User-agent: *\nDisallow: /private\n", "https://a.com/careers", True),
        (200, "User-agent: *\nDisallow: /private\n", "https://a.com/private/x", False),
        (200, "User-agent: *\nDisallow: /\n", "https://a.com/", False),
        (404, "", "https://a.com/anything", True),  # no robots.txt: allowed (RFC 9309)
        (403, "", "https://a.com/anything", True),
        (500, "", "https://a.com/anything", False),  # server error: assume disallowed
        (429, "", "https://a.com/anything", False),
    ],
)
def test_robots(status: int, body: str, url: str, allowed: bool) -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.headers["host"] + request.url.path)
        return httpx.Response(status, text=body, headers={"content-type": "text/plain"})

    async def check() -> tuple[bool, bool]:
        async with _fetcher(handler) as fetcher:
            cache = RobotsCache(fetcher, "JobRadar-test")
            first = await cache.allowed(url)
            second = await cache.allowed(url)
            return first, second

    first, second = asyncio.run(check())
    assert first is allowed and second is allowed
    assert calls == ["a.com/robots.txt"]  # fetched once per site


def test_hackernews_and_workable_fetch(fixtures_dir: Path) -> None:
    thread = (fixtures_dir / "hackernews" / "thread.json").read_bytes()
    board = (fixtures_dir / "workable" / "globex.json").read_bytes()
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["host"] + request.url.path + "?" + request.url.query.decode())
        if request.url.path == "/api/v1/search_by_date":
            return httpx.Response(
                200,
                json={
                    "hits": [
                        {
                            "objectID": "46000000",
                            "title": "Ask HN: Who is hiring? (December 2026)",
                            "created_at_i": 10,
                        }
                    ]
                },
            )
        if request.url.path == "/api/v1/items/46000000":
            return httpx.Response(200, content=thread, headers={"content-type": "application/json"})
        if request.url.path == "/api/accounts/globex":
            return httpx.Response(200, content=board, headers={"content-type": "application/json"})
        return httpx.Response(404)

    from jobradar.infrastructure.sources.base import BoardRef

    async def fetch() -> tuple[int, int]:
        async with _fetcher(handler) as fetcher:
            hn = await get_adapter("hackernews").fetch(fetcher, [])
            wk = await get_adapter("workable").fetch(fetcher, [BoardRef("c", "Globex", "globex")])
            return len(get_adapter("hackernews").parse(hn[0]).jobs), len(
                get_adapter("workable").parse(wk[0]).jobs
            )

    assert asyncio.run(fetch()) == (2, 2)
    assert seen[0].startswith("hn.algolia.com/api/v1/search_by_date?tags=story")
    assert "www.workable.com/api/accounts/globex?details=true" in seen


def test_hackernews_fetch_without_thread_returns_nothing() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"hits": []})

    async def fetch() -> int:
        async with _fetcher(handler) as fetcher:
            return len(await get_adapter("hackernews").fetch(fetcher, []))

    assert asyncio.run(fetch()) == 0


@pytest.mark.parametrize(
    ("first_line", "title"),
    [
        ("Acme | Senior AI Engineer (Full Time) | NYC | Hybrid", "Senior AI Engineer"),
        ("Acme | Backend Engineer [contract, 6 months] | Remote", "Backend Engineer"),
        ("Acme | Staff Engineer | Remote | Full-time", "Staff Engineer"),
    ],
)
def test_hackernews_role_with_employment_type(first_line: str, title: str) -> None:
    job, reason = parse_post({"id": 1, "text": f"{first_line}<p>Details</p>"}, "HN")
    assert job is not None, reason
    assert job.title == title and job.company_name == "Acme"


@pytest.mark.parametrize(
    "first_line",
    [
        "Acme | Software Engineer Intern | SF | ONSITE",
        "Acme | Engineer https://acme.example/jobs | Remote",
        "Acme | Multiple roles | Canada | Full-time",
    ],
)
def test_hackernews_still_rejects_non_role_segments(first_line: str) -> None:
    job, _ = parse_post({"id": 1, "text": f"{first_line}<p>Details</p>"}, "HN")
    assert job is None
