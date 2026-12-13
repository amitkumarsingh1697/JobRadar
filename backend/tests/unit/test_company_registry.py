"""Company tiers and the Wikidata registry parser (JR-P1-03). No network."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from jobradar.domain.company_tier import tier_for
from jobradar.infrastructure.enrich.wikidata_registry import (
    QUERIES,
    RegistryClient,
    RegistryRow,
    parse_file,
    parse_results,
    query_text,
)
from tests.integration.helpers import fake_fetcher_factory


def b(qid: str, name: str | None, site: str | None, **extra: str) -> dict[str, object]:
    row: dict[str, object] = {
        "item": {"type": "uri", "value": f"http://www.wikidata.org/entity/{qid}"}
    }
    if name is not None:
        row["name"] = {"type": "literal", "value": name}
    if site is not None:
        row["website"] = {"type": "uri", "value": site}
    for key, value in extra.items():
        row[key] = {"type": "literal", "value": value}
    return row


SAMPLE = {
    "head": {"vars": ["item", "name", "website"]},
    "results": {
        "bindings": [
            b(
                "Q95",
                "Google",
                "https://www.google.com",
                employees="182502",
                country="United States",
                industry="internet industry",
                exchanges="NASDAQ",
                aliases="Google LLC|Google Inc.",
            ),
            b("Q1", "Small Co", "https://small.example", employees="40"),
            b("Q2", None, "https://noname.example"),
            b("Q3", "No Site", None),
            b("Q4", "Bad Site", "ftp://files.example"),
            b("X5", "Not An Item", "https://x.example"),
            b("Q95", "Google", "https://www.google.com", employees="100"),
            b("Q6", "Odd Count", "https://odd.example", employees="lots"),
        ]
    },
}


@pytest.mark.parametrize(
    ("employees", "exchanges", "tier", "rule"),
    [
        (150_000, (), 1, "10,000+ employees"),
        (10_000, (), 1, "10,000+ employees"),
        (6_000, ("NSE",), 1, "listed, 5,000+ employees"),
        (6_000, (), 2, "1,000+ employees"),
        (1_000, (), 2, "1,000+ employees"),
        (200, ("BSE",), 2, "listed on a stock exchange"),
        (None, ("NYSE",), 2, "listed on a stock exchange"),
        (999, (), 3, "under 1,000 employees"),
        (None, (), 3, "no size evidence"),
        (0, (), 3, "no size evidence"),
    ],
)
def test_tier_rules(
    employees: int | None, exchanges: tuple[str, ...], tier: int, rule: str
) -> None:
    got, evidence = tier_for(employees, exchanges)
    assert got == tier
    assert evidence["rule"] == rule
    assert evidence["source"] == "wikidata"
    if exchanges:
        assert evidence["listed_on"] == sorted(exchanges)


def test_parser_keeps_only_complete_rows_and_the_larger_count() -> None:
    rows = {r.qid: r for r in parse_results(SAMPLE)}
    assert set(rows) == {"Q95", "Q1", "Q6"}
    google = rows["Q95"]
    assert google.employees == 182502
    assert google.exchanges == ("NASDAQ",)
    assert google.aliases == ("Google LLC", "Google Inc.")
    assert google.country == "United States"
    assert rows["Q6"].employees is None


@pytest.mark.parametrize("data", [None, [], {"results": None}, {"results": {"bindings": "x"}}, "x"])
def test_parser_tolerates_garbage(data: object) -> None:
    assert parse_results(data) == []


def test_parse_file_accepts_a_list_of_responses() -> None:
    other = {"results": {"bindings": [b("Q7", "Seven", "https://seven.example")]}}
    rows = parse_file(json.dumps([SAMPLE, other]))
    assert {r.qid for r in rows} == {"Q95", "Q1", "Q6", "Q7"}
    with pytest.raises(ValueError):
        parse_file("not json")


def test_every_query_asks_for_an_official_website() -> None:
    for _name, where in QUERIES:
        text = query_text(where)
        assert "wdt:P856" in text
        assert "LIMIT" not in text and "P279*" not in text  # stays inside the time limit


def test_client_runs_each_band_and_survives_a_failed_one() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["host"] == "query.wikidata.org"
        seen.append(request.url.params["query"])
        if len(seen) == 2:
            return httpx.Response(400)
        return httpx.Response(
            200, json=SAMPLE, headers={"content-type": "application/sparql-results+json"}
        )

    async def go() -> tuple[list[RegistryRow], dict[str, Any]]:
        async with fake_fetcher_factory(handler)() as fetcher:
            return await RegistryClient(fetcher).fetch()

    rows, report = asyncio.run(go())
    assert len(seen) == len(QUERIES)
    assert sum(1 for v in report.values() if "error" in v) == 1
    assert {r.qid for r in rows} == {"Q95", "Q1", "Q6"}
