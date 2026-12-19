"""Parse tests for every adapter against the (synthetic, labelled) fixtures."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from jobradar.domain.jobs import PostedAtKind, RemoteType, SalaryPeriod
from jobradar.infrastructure.sources.base import RawPayload
from jobradar.infrastructure.sources.fixtures import load_fixture_payloads
from jobradar.infrastructure.sources.registry import all_adapters, get_adapter

ADAPTERS = all_adapters()


def parse(key: str, fixtures_dir: Path):  # type: ignore[no-untyped-def]
    adapter = get_adapter(key)
    payloads = load_fixture_payloads(fixtures_dir, adapter)
    assert payloads, f"no fixtures for {key}"
    jobs, rejected = [], []
    for p in payloads:
        result = adapter.parse(p)
        jobs += result.jobs
        rejected += result.rejected
    return jobs, rejected


def test_registry_lists_nine_sources_with_metadata() -> None:
    assert set(ADAPTERS) == {
        "greenhouse",
        "ashby",
        "lever",
        "himalayas",
        "remoteok",
        "remotive",
        "wwr",
        "workable",
        "hackernews",
        "amazon_jobs",
    }
    for a in ADAPTERS.values():
        assert a.version and a.attribution and a.hosts
        assert a.rate_policy.min_interval_s > 0
    assert ADAPTERS["lever"].feasibility.value == "go_verify"
    assert ADAPTERS["workable"].feasibility.value == "go_verify"
    assert ADAPTERS["hackernews"].feasibility.value == "go_verify"
    assert ADAPTERS["amazon_jobs"].feasibility.value == "go_verify"
    assert ADAPTERS["remotive"].rate_policy.max_fetches_per_24h == 4


def test_unknown_source_raises() -> None:
    with pytest.raises(KeyError):
        get_adapter("linkedin")


def test_greenhouse(fixtures_dir: Path) -> None:
    jobs, rejected = parse("greenhouse", fixtures_dir)
    assert len(jobs) == 2 and len(rejected) == 1
    first = jobs[0]
    assert first.source_job_id == "acme:1001"
    assert first.company_name == "Acme"
    assert first.locations == ["Remote - India", "India"]
    assert first.remote_type is RemoteType.REMOTE
    assert first.posted_at_kind is PostedAtKind.ORIGINAL
    assert first.posted_at == datetime(2026, 11, 27, 14, 0, tzinfo=UTC)
    assert (
        "alert(1)" not in first.description_text and "Spring Boot, Kafka" in first.description_text
    )
    assert jobs[1].posted_at_kind is PostedAtKind.LAST_UPDATED
    assert "missing" in rejected[0].reason


def test_ashby(fixtures_dir: Path) -> None:
    jobs, rejected = parse("ashby", fixtures_dir)
    assert len(jobs) == 2 and not rejected
    staff, manager = jobs
    assert staff.remote_type is RemoteType.REMOTE
    assert staff.posted_at_kind is PostedAtKind.LAST_PUBLISHED
    assert staff.salary.min == Decimal(150000) and staff.salary.max == Decimal(190000)
    assert staff.salary.currency == "USD" and staff.salary.period is SalaryPeriod.YEAR
    assert staff.locations == ["Remote", "India"]
    assert staff.apply_url and staff.apply_url.endswith("/application")
    assert manager.remote_type is RemoteType.HYBRID
    assert manager.raw_fields["isListed"] is False
    assert not manager.salary.is_known


def test_lever(fixtures_dir: Path) -> None:
    jobs, rejected = parse("lever", fixtures_dir)
    assert len(jobs) == 1 and len(rejected) == 1
    job = jobs[0]
    assert job.title == "Lead Java Engineer" and job.remote_type is RemoteType.REMOTE
    assert job.posted_at == datetime(2025, 11, 27, 8, 0, tzinfo=UTC)
    assert job.salary.currency == "INR" and job.salary.period is SalaryPeriod.YEAR
    assert "8+ years Java" in job.description_text


def test_lever_non_list_response_is_rejected_not_crashing() -> None:
    adapter = get_adapter("lever")
    result = adapter.parse(
        RawPayload("lever", "x", "application/json", b'{"ok": false}', datetime.now(UTC))
    )
    assert not result.jobs and result.rejected[0].reason == "response is not a JSON list"


def test_himalayas(fixtures_dir: Path) -> None:
    jobs, rejected = parse("himalayas", fixtures_dir)
    assert len(jobs) == 2 and len(rejected) == 1
    acme, umbrella = jobs
    assert acme.allowed_regions == ["India", "Singapore"]
    assert acme.eligibility_evidence[0].quote == "locationRestrictions: India, Singapore"
    assert not acme.salary.is_known  # 0 means "not disclosed", never zero pay
    assert acme.posted_at_kind is PostedAtKind.LAST_UPDATED
    assert (
        umbrella.allowed_regions == ["*"] and "worldwide" in umbrella.eligibility_evidence[0].quote
    )
    assert umbrella.salary.max == Decimal(220000) and umbrella.salary.period is SalaryPeriod.YEAR


def test_remoteok_skips_legal_notice_and_maps_zero_salary(fixtures_dir: Path) -> None:
    jobs, rejected = parse("remoteok", fixtures_dir)
    assert [j.company_name for j in jobs] == ["Hooli", "Pied Piper"] and not rejected
    hooli, pied = jobs
    assert not hooli.salary.is_known and hooli.salary.currency is None
    assert pied.salary.min == Decimal(120000) and pied.locations == []
    assert all(j.remote_type is RemoteType.REMOTE for j in jobs)


def test_remotive(fixtures_dir: Path) -> None:
    jobs, rejected = parse("remotive", fixtures_dir)
    assert len(jobs) == 1 and len(rejected) == 1
    job = jobs[0]
    assert job.allowed_regions == ["India", "Asia"]
    assert job.salary.raw == "$90k - $120k" and not job.salary.is_known
    assert job.posted_at is not None and job.posted_at.tzinfo is not None


def test_wwr(fixtures_dir: Path) -> None:
    jobs, rejected = parse("wwr", fixtures_dir)
    assert len(jobs) == 1 and len(rejected) == 1
    job = jobs[0]
    assert (job.company_name, job.title) == ("Initrode", "Senior Kotlin/Java Engineer")
    assert job.allowed_regions == ["Anywhere in the World"]
    assert job.description_text == "Work on JVM services."
    assert job.posted_at == datetime(2026, 11, 28, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "body",
    [
        b'<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]>'
        b"<rss><channel><item><title>&lol2;</title></item></channel></rss>",
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>'
        b"<rss><channel><item><title>&xxe;</title></item></channel></rss>",
        b"not xml at all <<<",
    ],
)
def test_wwr_rejects_unsafe_or_invalid_xml(body: bytes) -> None:
    result = get_adapter("wwr").parse(
        RawPayload("wwr", "x", "application/rss+xml", body, datetime.now(UTC))
    )
    assert not result.jobs and "XML" in result.rejected[0].reason


@pytest.mark.parametrize("key", ["greenhouse", "ashby", "himalayas", "remotive"])
def test_empty_job_lists_parse_to_nothing(key: str) -> None:
    adapter = get_adapter(key)
    result = adapter.parse(
        RawPayload(key, "x", "application/json", b'{"jobs": []}', datetime.now(UTC))
    )
    assert result.jobs == [] and result.rejected == []


@pytest.mark.parametrize(
    "key", ["greenhouse", "ashby", "himalayas", "remotive", "remoteok", "lever"]
)
def test_malformed_json_raises_for_the_run_to_record(key: str) -> None:
    adapter = get_adapter(key)
    with pytest.raises(ValueError):
        adapter.parse(RawPayload(key, "x", "application/json", b"{not json", datetime.now(UTC)))


def test_content_hash_changes_with_content(fixtures_dir: Path) -> None:
    jobs, _ = parse("remotive", fixtures_dir)
    job = jobs[0]
    before = job.content_hash()
    job.title = "Java Architect (updated)"
    assert job.content_hash() != before
