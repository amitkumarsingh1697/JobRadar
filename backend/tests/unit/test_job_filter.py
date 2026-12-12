"""JobFilterV1 parsing (API_SPECIFICATION §2; M4.1)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from jobradar.domain import job_filter as jf

ID = "1f5a3c2e-8d2b-4b7e-a0a9-2a9d6c0f3e21"


def test_query_parameters_become_a_filter() -> None:
    f = jf.parse(
        {
            "q": ["  senior   java "],
            "country": ["de", "NL,IN"],
            "arrangement": ["remote", "hybrid", "remote"],
            "band": "strong",
            "relevance_min": "60",
            "employer_id": [ID],
            "skill": ["spring_boot"],
            "first_seen_after": "2026-12-01T00:00:00Z",
            "include_dismissed": "true",
            "section": "all",
        }
    )
    assert f.q == "senior java"
    assert f.country == ("DE", "NL", "IN")
    assert f.arrangement == ("remote", "hybrid")
    assert f.band == ("strong",) and f.relevance_min == 60
    assert f.first_seen_after == datetime(2026, 12, 1, tzinfo=UTC)
    assert f.include_dismissed is True and f.section == "all"


def test_stored_json_round_trips() -> None:
    f = jf.parse({"country": ["IN"], "posted_within_days": 7, "salary_usd_min": 90000})
    again = jf.parse(f.to_json())
    assert again == f
    assert f.to_json() == {"country": ["IN"], "salary_usd_min": 90000, "posted_within_days": 7}
    assert jf.parse({}).is_empty


@pytest.mark.parametrize(
    ("params", "field"),
    [
        ({"colour": "red"}, "colour"),
        ({"country": "Germany"}, "country"),
        ({"arrangement": "moon"}, "arrangement"),
        ({"geo_eligibility": "ineligible"}, "geo_eligibility"),
        ({"band": "amazing"}, "band"),
        ({"relevance_min": "101"}, "relevance_min"),
        ({"relevance_min": "high"}, "relevance_min"),
        ({"posted_within_days": "0"}, "posted_within_days"),
        ({"employer_id": "acme"}, "employer_id"),
        ({"skill": "Spring Boot"}, "skill"),
        ({"section": "backend"}, "section"),
        ({"first_seen_after": "yesterday"}, "first_seen_after"),
        ({"include_dismissed": "maybe"}, "include_dismissed"),
        ({"q": "x" * 101}, "q"),
        (
            {"country": [f"A{chr(65 + i)}" for i in range(26)] + ["BA", "BB", "BC", "BD", "BE"]},
            "country",
        ),
        ({"salary_usd_min": "200000", "salary_usd_max": "100000"}, "salary_usd_max"),
    ],
)
def test_bad_values_are_named(params: dict[str, object], field: str) -> None:
    with pytest.raises(jf.FilterError) as exc:
        jf.parse(params)
    assert field in exc.value.problems


def test_every_problem_is_reported_at_once() -> None:
    with pytest.raises(jf.FilterError) as exc:
        jf.parse({"band": "x", "country": "xyz", "limit": "5"}, ignore=("limit",))
    assert set(exc.value.problems) == {"band", "country"}


def test_salary_bands() -> None:
    assert jf.salary_band(None, None) == "not_disclosed"
    assert jf.salary_band(120_000, "meets_floor") == "100-150k"
    assert jf.salary_band(49_999, None) == "<50k"
    assert jf.salary_band(300_000, None) == "300k+"
    assert jf.salary_band(80_000, "not_comparable") == "not_comparable"
