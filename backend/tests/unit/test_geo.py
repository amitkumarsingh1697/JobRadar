"""Locations, remote scope, visa and relocation (CANONICAL §7; TC-GEO-01/02/04/06)."""

from __future__ import annotations

import pytest

from jobradar.domain.geo import parse_location, relocation, remote_scope, visa_sponsorship
from jobradar.domain.geo_data import COUNTRIES, REGIONS


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Bengaluru, India", [("IN", "Bengaluru", None)]),
        ("Bangalore", [("IN", "Bangalore", None)]),
        ("Hybrid - San Francisco", [("US", "San Francisco", None)]),
        ("Office - San Francisco", [("US", "San Francisco", None)]),
        ("U.S.A.", [("US", None, None)]),
        ("Austin, TX", [("US", "Austin", "TX")]),
        ("Toronto, ON", [("CA", "Toronto", "ON")]),
        ("New York, NY, United States", [("US", "New York", "NY")]),
        ("Berlin, Germany", [("DE", "Berlin", None)]),
        ("London, UK", [("GB", "London", None)]),
        ("Singapore", [("SG", None, None)]),
        ("Mumbai or Pune", [("IN", "Mumbai", None), ("IN", "Pune", None)]),
        ("Bengaluru, India; London, UK", [("IN", "Bengaluru", None), ("GB", "London", None)]),
        ("Trinidad and Tobago", [("TT", None, None)]),
        ("Hyderabad", [(None, "Hyderabad", None)]),  # India or Pakistan: not guessed
        ("Cambridge", [(None, "Cambridge", None)]),  # UK or US
        ("Hyderabad, Telangana, India", [("IN", "Hyderabad", "Telangana")]),
        ("Dubai, UAE", [("AE", "Dubai", None)]),
        ("Zürich", [("CH", "Zürich", None)]),
    ],
)
def test_locations(raw: str, expected: list[tuple[str | None, str | None, str | None]]) -> None:
    got = [(p.country_code, p.city, p.region) for p in parse_location(raw)]
    assert got == expected  # TC-GEO-04


@pytest.mark.parametrize(
    ("raw", "country", "region"),
    [
        ("Remote - EMEA", None, "EMEA"),
        ("Remote (US)", "US", None),
        ("Remote - U.S.", "US", None),
        ("Remote (U.S.", "US", None),
        ("Remote - U.K.", "GB", None),
        ("US - Remote", "US", None),
        ("Remote, India", "IN", None),
        ("Remote - Europe", None, "EUROPE"),
        ("Remote", None, None),
        ("Anywhere", None, None),
        # M3.4e: labels seen on the Mac that gave no country before
        ("US - Remote Zone 1 (Job Requisitions Only", "US", None),
        ("UK - Remote Zone 1", "GB", None),
        ("USA - Remote - CA", "US", None),
        ("Remote - California", "US", None),
        ("Remote - Texas", "US", None),
        ("Remote-Friendly US", "US", None),
        ("Republic of Ireland (Remote", "IE", None),
        ("Latin America [Remote", None, "LATAM"),
        ("Remote in Germany", "DE", None),
        ("Remote, join us", None, None),  # a lower-case "us" is a word, not a country
        ("Anywhere in the World", None, None),
    ],
)
def test_remote_locations(raw: str, country: str | None, region: str | None) -> None:
    (place,) = parse_location(raw)
    assert (place.kind, place.country_code, place.geo_region_code) == (
        "remote_eligibility",
        country,
        region,
    )


SCOPES = [
    (["Remote"], "", "unknown", set()),  # G-1
    (["Remote"], "Great team, great product.", "unknown", set()),
    (["Remote"], "Work from anywhere in the world.", "worldwide", {"*"}),
    (["Remote"], "We are fully distributed and hire globally remote.", "worldwide", {"*"}),
    (["Remote"], "You must be based in the United States.", "countries", {"US"}),
    (["Remote"], "Only candidates in Germany will be considered.", "countries", {"DE"}),
    (["Remote"], "This role is remote within the EU.", "region", {"EU"}),
    (["Remote"], "Open to candidates in India", "countries", {"IN"}),
    (["Remote"], "Must reside in Canada.", "countries", {"CA"}),
    (["Remote"], "UK only.", "countries", {"GB"}),
    (["Remote"], "Hours: UTC+1 to UTC+3", "timezone_band", None),
    (["Remote"], "Overlap with US time zones required", "timezone_band", None),
    (["Remote - EMEA"], "", "region", {"EMEA"}),
    (["Remote (US)"], "", "countries", {"US"}),
    (["Remote", "Bengaluru, India"], "", "countries", {"IN"}),  # G-2
    (["Remote", "London, UK", "Berlin, Germany"], "", "unknown", set()),  # two offices
    # TC-GEO-02: a restriction beats worldwide wording
    (["Remote"], "Work from anywhere! Must be located in Brazil.", "countries", {"BR"}),
    (["Remote - Anywhere"], "Must be based in the United Kingdom.", "countries", {"GB"}),
    # M3.4e: where the company sits is not who may apply (WWR "Headquarters:" line)
    (["Anywhere in the World"], "Headquarters: Remote, US\nURL: https://x.example\nHi.",
     "worldwide", {"*"}),
    (["Remote"], "HQ: London, UK\nOpen to candidates in India.", "countries", {"IN"}),
    (["Anywhere in the World"], "Headquarters: Austin\nMust be based in the US.",
     "countries", {"US"}),
]  # fmt: skip


@pytest.mark.parametrize(("locations", "text", "scope", "values"), SCOPES)
def test_remote_scope(
    locations: list[str], text: str, scope: str, values: set[str] | None
) -> None:  # TC-GEO-01, TC-GEO-02
    got = remote_scope("remote", locations, [], text)
    assert got.arrangement == "remote" and got.scope == scope
    if values is not None:
        assert {e.value for e in got.eligibility} == values
    assert all(e.evidence for e in got.eligibility)


def test_arrangement() -> None:
    assert remote_scope("hybrid", ["Berlin"]).scope is None
    assert remote_scope("onsite", ["Remote"]).arrangement == "onsite"  # source decides
    assert remote_scope("unknown", ["Remote - Europe"]).arrangement == "remote"
    assert remote_scope("unknown", ["Berlin"]).arrangement == "unknown"
    assert remote_scope("remote", ["Remote"], ["US", "Canada"]).scope == "countries"


@pytest.mark.parametrize(
    ("text", "visa"),
    [
        ("We are unable to sponsor visas for this role.", "not_offered"),
        ("Applicants must be authorized to work without visa sponsorship.", "not_offered"),
        ("We do not provide sponsorship.", "not_offered"),
        ("Visa sponsorship is available.", "offered"),
        ("We can sponsor work visas.", "offered"),
        ("A great place to work.", "unknown"),
    ],
)
def test_visa(text: str, visa: str) -> None:  # TC-GEO-06
    assert visa_sponsorship(text) == visa


@pytest.mark.parametrize(
    ("text", "result"),
    [
        ("Relocation assistance provided.", "offered"),
        ("We offer relocation to Berlin.", "offered"),
        ("No relocation support.", "not_offered"),
        ("Relocation is not available for this role.", "not_offered"),
        ("Hybrid in Pune.", "unknown"),
    ],
)
def test_relocation(text: str, result: str) -> None:  # TC-GEO-06
    assert relocation(text) == result


@pytest.mark.parametrize(
    ("title", "values"),
    [
        ("Engineering Manager - Infrastructure | USA | Remote", {"US"}),
        ("Senior Software Engineer (Java) - US Remote", {"US"}),
        ("EM, Quality (Hybrid @ Bellevue or Remote @ Florida)", {"US"}),
        ("Senior Software Engineer (Chile)", {"CL"}),
        ("Manager, Infrastructure & Platform (West Coast Preferred)", {"US"}),
        ("Staff Engineer, Identity & AI Platform - India", {"IN"}),
        ("Staff Engineer, Payments (Remote, EMEA)", {"EMEA"}),
        ("Software Engineer, Data", set()),
        ("Senior Full Stack Developer (React/Node)", set()),
        ("Java Developer", set()),
        ("Engineer - Remote", set()),
    ],
)
def test_title_restrictions(title: str, values: set[str]) -> None:  # M3.4g
    from jobradar.domain.geo import title_places

    assert {e.value for e in title_places(title)} == values


def test_title_restriction_beats_worldwide_wording() -> None:  # M3.4g, TC-GEO-02
    got = remote_scope("remote", ["Anywhere in the World"], [], "Work from anywhere.",
                       "Engineering Manager | USA | Remote")  # fmt: skip
    assert (got.scope, {e.value for e in got.eligibility}) == ("countries", {"US"})
    assert got.eligibility[0].evidence.startswith("title: ")


def test_state_name_keeps_the_state() -> None:
    (place,) = parse_location("Remote - California")
    assert (place.country_code, place.region) == ("US", "CA")


def test_reference_data() -> None:
    assert len(COUNTRIES) == 249 and COUNTRIES["IN"] == "India"
    for _, members in REGIONS.values():
        assert members <= set(COUNTRIES)
