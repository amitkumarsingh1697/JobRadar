"""Amazon careers source (owner override; infrastructure/sources/amazon_jobs.py)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, datetime

import httpx
import pytest

from jobradar import config
from jobradar.domain.jobs import PostedAtKind
from jobradar.infrastructure.net.safe_fetch import HostRateLimiter, HTTPStatusError, SafeFetcher
from jobradar.infrastructure.sources import amazon_jobs as az
from jobradar.infrastructure.sources.base import RawPayload

NOW = datetime(2026, 12, 19, tzinfo=UTC)


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    config.settings.get_settings.cache_clear()
    yield monkeypatch
    config.settings.get_settings.cache_clear()


def _job(n: int, **extra: object) -> dict[str, object]:
    return {"id_icims": str(n), "title": f"HR Partner {n}",
            "job_path": f"/en/jobs/{n}/hr-partner", "url_next_step": f"https://account.amazon.jobs/jobs/{n}/apply",
            "normalized_location": "Hyderabad, Telangana, IND", "location": "IN, TS, Hyderabad",
            "posted_date": "December 17, 2026", "description": "<p>Partner with leaders.</p>",
            "basic_qualifications": "- 1+ years of HR experience", "job_schedule_type": "full-time",
            "job_category": "Human Resources", **extra}  # fmt: skip


def _fetcher(handler) -> SafeFetcher:  # type: ignore[no-untyped-def]
    async def resolve(host: str, port: int) -> list[str]:
        return ["93.184.215.14"]

    return SafeFetcher(user_agent="test", resolver=resolve,
                       transport=httpx.MockTransport(handler),
                       rate_limiter=HostRateLimiter(min_interval_s=0), max_attempts=1)  # fmt: skip


def test_queries_from_settings(env: pytest.MonkeyPatch) -> None:
    assert az.queries() == [("", "")]
    env.setenv("JR_CAREERS_SEARCH_TERMS", "HR, Recruiter,HR")
    env.setenv("JR_CAREERS_COUNTRY_CODES", "ind")
    config.settings.get_settings.cache_clear()
    assert az.queries() == [("HR", "IND"), ("Recruiter", "IND")]


def test_posted_date() -> None:
    assert az.posted("December 17, 2026") == datetime(2026, 12, 17, tzinfo=UTC)
    assert az.posted("2 days") is None and az.posted(None) is None


def test_fetch_filters_by_country_pages_and_dedupes(env: pytest.MonkeyPatch) -> None:
    env.setenv("JR_CAREERS_SEARCH_TERMS", "HR,Recruiter")
    env.setenv("JR_CAREERS_COUNTRY_CODES", "IND")
    config.settings.get_settings.cache_clear()
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["host"] == "www.amazon.jobs"
        assert request.url.path == "/en/search.json"
        q = dict(request.url.params)
        seen.append(q)
        if q["base_query"] == "HR":
            start = int(q["offset"])
            return httpx.Response(200, json={"hits": 150, "jobs": [
                _job(start + i) for i in range(100 if start == 0 else 50)]})  # fmt: skip
        return httpx.Response(200, json={"jobs": [_job(5), _job(999)]})  # 5 already seen

    async def go() -> list[RawPayload]:
        async with _fetcher(handler) as f:
            return await az.AmazonJobsAdapter().fetch(f, [])

    payloads = asyncio.run(go())
    assert [(q["base_query"], q["offset"]) for q in seen] == [("HR", "0"), ("HR", "100"),
                                                              ("Recruiter", "0")]  # fmt: skip
    assert all(q["normalized_country_code[]"] == "IND" and q["sort"] == "recent" for q in seen)
    ids = [j["id_icims"] for p in payloads for j in json.loads(p.body)["jobs"]]
    assert len(ids) == len(set(ids)) == 151


def test_blocked_search_fails(env: pytest.MonkeyPatch) -> None:
    async def go() -> None:
        async with _fetcher(lambda r: httpx.Response(429)) as f:
            await az.AmazonJobsAdapter().fetch(f, [])

    with pytest.raises(HTTPStatusError):
        asyncio.run(go())


def test_parse() -> None:
    body = json.dumps({"jobs": [_job(7), _job(8, url_next_step="javascript:x"), {"title": "x"}]})
    r = az.AmazonJobsAdapter().parse(RawPayload("amazon_jobs", "u", "application/json",
                                                body.encode(), NOW))  # fmt: skip
    assert len(r.rejected) == 1
    job, other = r.jobs
    assert job.company_name == "Amazon" and job.source_job_id == "7"
    assert job.url == "https://www.amazon.jobs/en/jobs/7/hr-partner"
    assert job.apply_url == "https://account.amazon.jobs/jobs/7/apply"
    assert other.apply_url == other.url  # only https apply links are kept
    assert job.locations == ["Hyderabad, Telangana, IND", "IN, TS, Hyderabad"]
    assert job.posted_at == datetime(2026, 12, 17, tzinfo=UTC)
    assert job.posted_at_kind == PostedAtKind.LAST_PUBLISHED
    assert "1+ years of HR experience" in job.description_text
    assert job.employment_type == "full-time" and job.department == "Human Resources"
