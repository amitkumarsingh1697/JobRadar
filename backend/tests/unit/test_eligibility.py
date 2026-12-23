"""India eligibility, location tiers, experience, seniority and hard filters (spec §2, §6)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from jobradar.domain.eligibility import (
    Eligibility,
    ExperienceReq,
    IndiaEligibility,
    JobFacts,
    Seniority,
    experience_requirement,
    hard_filters,
    india_eligibility,
    location_tier,
    seniority_from_title,
)
from jobradar.domain.preferences import Freshness, Preferences

NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)
PREFS = Preferences()


def facts(**kw: object) -> JobFacts:
    base = JobFacts(
        title="Senior Java Engineer",
        company_status="approved",
        remote_type="remote",
        locations=(),
        allowed_regions=(),
        evidence_quotes=(),
        description="",
        posted_at=NOW - timedelta(days=1),
        salary_currency=None,
    )
    return replace(base, **kw)  # type: ignore[arg-type]


# ------------------------------------------------------------------ India eligibility


@pytest.mark.parametrize(
    ("kw", "expected"),
    [
        ({"allowed_regions": ("India",)}, IndiaEligibility.CONFIRMED),
        ({"allowed_regions": ("United States", "India")}, IndiaEligibility.CONFIRMED),
        ({"allowed_regions": ("Bengaluru",)}, IndiaEligibility.CONFIRMED),
        ({"allowed_regions": ("Worldwide",)}, IndiaEligibility.LIKELY),
        ({"allowed_regions": ("Anywhere in the world",)}, IndiaEligibility.LIKELY),
        ({"allowed_regions": ("APAC",)}, IndiaEligibility.LIKELY),
        ({"allowed_regions": ("Asia-Pacific",)}, IndiaEligibility.LIKELY),
        ({"allowed_regions": ("USA", "Canada")}, IndiaEligibility.EXCLUDED),
        ({"allowed_regions": ("Indiana",)}, IndiaEligibility.EXCLUDED),  # not India
        ({"locations": ("Remote - India",)}, IndiaEligibility.CONFIRMED),
        ({"locations": ("Gurgaon, Haryana",), "remote_type": "onsite"}, IndiaEligibility.CONFIRMED),
        ({"locations": ("Anywhere",)}, IndiaEligibility.LIKELY),
        ({"description": "This role is fully remote within India."}, IndiaEligibility.CONFIRMED),
        ({"description": "We hire from India and Europe, remote."}, IndiaEligibility.CONFIRMED),
        ({"locations": ("London, UK",), "remote_type": "hybrid"}, IndiaEligibility.EXCLUDED),
        ({"locations": ("Berlin",), "remote_type": "onsite"}, IndiaEligibility.EXCLUDED),
        ({}, IndiaEligibility.UNKNOWN),
        ({"locations": ("Remote",)}, IndiaEligibility.UNKNOWN),  # "remote" alone is not India
        ({"description": "Must be based in the US. Remote."}, IndiaEligibility.UNKNOWN),
        # A remote role tied to one region by its location or its own location line.
        ({"locations": ("Remote, USA",)}, IndiaEligibility.EXCLUDED),
        ({"locations": ("United States - Remote", "Canada (Remote)")}, IndiaEligibility.EXCLUDED),
        ({"locations": ("Remote, USA", "Remote, India")}, IndiaEligibility.CONFIRMED),
        ({"locations": ("Remote, USA", "Remote")}, IndiaEligibility.UNKNOWN),
        ({"locations": ("Remote, USA", "Anywhere")}, IndiaEligibility.LIKELY),
        ({"locations": ("Remote - APAC",)}, IndiaEligibility.UNKNOWN),
        (
            {"description": "About us.\nHeadquarters: Remote, USA\nThe role..."},
            IndiaEligibility.EXCLUDED,
        ),
        ({"description": "Location: Remote - Canada"}, IndiaEligibility.EXCLUDED),
        ({"description": "This position is US - Remote Eligible."}, IndiaEligibility.EXCLUDED),
        (
            {"description": "The role is remote within the United States."},
            IndiaEligibility.EXCLUDED,
        ),
        (
            {"description": "Join us remote in the team. Tell us about you."},
            IndiaEligibility.UNKNOWN,
        ),
        (
            {"description": "Headquarters: San Francisco. Remote in India is fine."},
            IndiaEligibility.CONFIRMED,
        ),
        (
            {"description": "Location: Remote, USA. We also hire in India."},
            IndiaEligibility.CONFIRMED,
        ),
    ],
)
def test_india_eligibility(kw: dict[str, object], expected: IndiaEligibility) -> None:
    state, evidence = india_eligibility(facts(**kw), PREFS)
    assert state == expected
    if expected != IndiaEligibility.UNKNOWN or kw.get("description"):
        assert evidence or expected == IndiaEligibility.UNKNOWN


def test_india_evidence_quotes_the_source_field() -> None:
    state, evidence = india_eligibility(
        facts(description="Lots of text. You can work remote from anywhere in India. More."),
        PREFS,
    )
    assert state == IndiaEligibility.CONFIRMED
    assert evidence[0].source == "description" and "india" in evidence[0].quote.lower()


def test_remote_word_never_means_india() -> None:
    for desc in ("Remote", "100% remote", "remote-first company", "Remote (US time zones)"):
        state, _ = india_eligibility(facts(description=desc, locations=("Remote",)), PREFS)
        assert state != IndiaEligibility.CONFIRMED, desc


# ------------------------------------------------------------------ location tiers


@pytest.mark.parametrize(
    ("kw", "india", "tier"),
    [
        ({"salary_currency": "USD"}, IndiaEligibility.CONFIRMED, 1),
        ({"salary_currency": "usd"}, IndiaEligibility.LIKELY, 1),
        ({"salary_currency": "INR"}, IndiaEligibility.CONFIRMED, 2),
        ({}, IndiaEligibility.LIKELY, 2),
        ({"remote_type": "onsite", "locations": ("Noida, UP",)}, IndiaEligibility.CONFIRMED, 3),
        ({"remote_type": "hybrid", "locations": ("Gurugram",)}, IndiaEligibility.CONFIRMED, 4),
        ({"remote_type": "onsite", "locations": ("New Delhi",)}, IndiaEligibility.CONFIRMED, 5),
        ({"remote_type": "onsite", "locations": ("Pune",)}, IndiaEligibility.CONFIRMED, 6),
        ({"remote_type": "onsite", "locations": ("London",)}, IndiaEligibility.EXCLUDED, 7),
        ({"remote_type": "remote"}, IndiaEligibility.UNKNOWN, None),
        ({"remote_type": "unknown"}, IndiaEligibility.UNKNOWN, None),
    ],
)
def test_location_tier(kw: dict[str, object], india: IndiaEligibility, tier: int | None) -> None:
    assert location_tier(facts(**kw), india, PREFS) == tier


def test_noida_beats_wider_ncr_when_several_locations() -> None:
    f = facts(remote_type="hybrid", locations=("Delhi", "Noida"))
    assert location_tier(f, IndiaEligibility.CONFIRMED, PREFS) == 3


# ------------------------------------------------------------------ experience


@pytest.mark.parametrize(
    ("text", "lo", "hi", "ambiguous"),
    [
        ("7+ years of experience with Java", 7, None, False),
        ("You have 5 - 8 years experience", 5, 8, False),
        ("5 to 8 yrs of backend experience", 5, 8, False),
        ("8–3 years of experience", 3, 8, False),  # swapped range is normalized
        ("3+ years of Java experience and 5+ years of experience overall", 3, None, True),
        ("We have been around for 10 years.", None, None, False),
        # Company history is not a requirement (Truelogic showed 40 years, 2026-12-23).
        ("With over 40 years of experience, Acme builds software.", None, None, False),
        ("Our 25 years of industry experience. You bring 2+ years of experience.", 2, None, False),
        ("Founded in 1999, we have 100 years experience combined", None, None, False),
        ("15+ years of experience in talent acquisition leadership", 15, None, False),
        ("", None, None, False),
    ],
)
def test_experience_requirement(
    text: str, lo: float | None, hi: float | None, ambiguous: bool
) -> None:
    req = experience_requirement(text)
    assert req.min_years == lo and req.max_years == hi and req.ambiguous is ambiguous
    if lo is not None:
        assert (req.evidence and "year" in req.evidence.lower()) or "yrs" in (req.evidence or "")


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Software Engineering Intern", Seniority.JUNIOR),
        ("Junior Developer", Seniority.JUNIOR),
        ("Engineering Manager, Payments", Seniority.MANAGER),
        ("Staff Engineer", Seniority.STAFF),
        ("Principal Architect", Seniority.STAFF),
        ("Java Tech Lead", Seniority.LEAD),
        ("Senior Backend Engineer", Seniority.SENIOR),
        ("Sr. Software Engineer", Seniority.SENIOR),
        ("SDE III", Seniority.SENIOR),
        ("Software Engineer", Seniority.MID),
        ("Recruiter", Seniority.UNKNOWN),
    ],
)
def test_seniority(title: str, level: Seniority) -> None:
    assert seniority_from_title(title) == level


# ------------------------------------------------------------------ hard filters


def run_filters(f: JobFacts, *, prefs: Preferences = PREFS, exp: ExperienceReq | None = None):  # type: ignore[no-untyped-def]
    india, _ = india_eligibility(f, prefs)
    tier = location_tier(f, india, prefs)
    return hard_filters(f, india, tier, exp or experience_requirement(f.description), prefs, NOW)


def test_eligible_when_evidence_is_complete() -> None:
    r = run_filters(facts(allowed_regions=("India",)))
    assert r.eligibility == Eligibility.ELIGIBLE and not r.reasons and not r.uncertainties


@pytest.mark.parametrize(
    ("kw", "needle"),
    [
        ({"company_status": "blocked"}, "blocklist"),
        ({"title": "Java Developer Intern"}, "junior"),
        ({"title": "Graduate Software Engineer"}, "junior"),
        ({"title": "Technical Recruiter"}, "outside your target roles"),
        ({"title": "Sales Engineer"}, "outside your target roles"),
        ({"description": "1-3 years of experience required"}, "at most 3"),
        ({"posted_at": NOW - timedelta(days=61)}, "days ago"),
        ({"allowed_regions": ("USA",)}, "exclude India"),
        (
            {
                "remote_type": "onsite",
                "locations": ("London",),
                "description": "We are unable to offer visa sponsorship.",
            },
            "without visa",
        ),
    ],
)
def test_rejections_have_reasons(kw: dict[str, object], needle: str) -> None:
    base = (
        {"allowed_regions": ("India",)}
        if "allowed_regions" not in kw and "locations" not in kw
        else {}
    )
    r = run_filters(facts(**{**base, **kw}))
    assert r.eligibility == Eligibility.REJECTED
    assert any(needle in reason for reason in r.reasons), r.reasons


def test_salesforce_developer_is_not_sales() -> None:
    r = run_filters(facts(title="Salesforce Developer", allowed_regions=("India",)))
    assert r.eligibility == Eligibility.ELIGIBLE


@pytest.mark.parametrize(
    ("kw", "needle"),
    [
        ({}, "India eligibility not stated"),
        ({"remote_type": "onsite", "locations": ("London",)}, "visa sponsorship not stated"),
        ({"remote_type": "unknown"}, "unknown"),
        ({"allowed_regions": ("India",), "description": "16+ years of experience"}, "upper bound"),
    ],
)
def test_uncertain_never_rejected_for_missing_data(kw: dict[str, object], needle: str) -> None:
    r = run_filters(facts(**kw))
    assert r.eligibility == Eligibility.UNCERTAIN
    assert any(needle in u for u in r.uncertainties), r.uncertainties


def test_missing_posting_date_is_a_flag_not_a_rejection() -> None:
    r = run_filters(facts(allowed_regions=("India",), posted_at=None))
    assert r.eligibility == Eligibility.ELIGIBLE and "posting date unknown" in r.flags


def test_freshness_boundaries_and_allow_stale() -> None:
    f = facts(allowed_regions=("India",), posted_at=NOW - timedelta(days=45))
    r = run_filters(f)
    assert r.eligibility == Eligibility.ELIGIBLE and any("45 days" in x for x in r.flags)
    old = facts(allowed_regions=("India",), posted_at=NOW - timedelta(days=90))
    assert run_filters(old).eligibility == Eligibility.REJECTED
    lenient = Preferences(freshness=Freshness(allow_stale=True))
    assert run_filters(old, prefs=lenient).eligibility == Eligibility.ELIGIBLE


def test_ambiguous_experience_is_flagged() -> None:
    f = facts(
        allowed_regions=("India",),
        description="5+ years of Java experience. 8+ years of experience in total.",
    )
    r = run_filters(f)
    assert any("ambiguous" in x for x in r.flags)


def test_several_rejection_reasons_are_all_reported() -> None:
    r = run_filters(
        facts(company_status="blocked", title="Junior Developer", allowed_regions=("USA",))
    )
    assert len(r.reasons) == 3


# ------------------------------------------------------------------ live-data regressions (1 Dec 2026)


@pytest.mark.parametrize(
    ("title", "regions", "expected"),
    [
        (
            "Senior Software Engineer (Java)- US Remote",
            ("Anywhere in the World",),
            IndiaEligibility.EXCLUDED,
        ),
        ("Backend Engineer (Remote, Canada)", (), IndiaEligibility.EXCLUDED),
        ("Developer (EU only)", ("Worldwide",), IndiaEligibility.EXCLUDED),
        ("Staff Engineer, Remote - LATAM", (), IndiaEligibility.EXCLUDED),
        ("Engineer, U.S.-based", (), IndiaEligibility.EXCLUDED),
        ("Join us: remote Java lead", ("Worldwide",), IndiaEligibility.LIKELY),  # pronoun "us"
        ("Java Lead (Remote, India)", (), IndiaEligibility.CONFIRMED),
        ("Senior Engineer (Remote - US or India)", (), IndiaEligibility.CONFIRMED),
        ("Senior Engineer (Remote, APAC or EU)", (), IndiaEligibility.UNKNOWN),
        ("Senior Engineer", ("Anywhere in the World",), IndiaEligibility.LIKELY),
        # A country as the title's last part (live run, 1 Dec 2026).
        (
            "Senior Software Developer, Agentic AI - Canada",
            ("Worldwide",),
            IndiaEligibility.EXCLUDED,
        ),
        ("Backend Engineer (Germany)", ("Anywhere",), IndiaEligibility.EXCLUDED),
        ("Platform Engineer, UK", (), IndiaEligibility.EXCLUDED),
        ("Senior Engineer - EMEA", ("Worldwide",), IndiaEligibility.EXCLUDED),
        ("Payments Engineer - US", ("Worldwide",), IndiaEligibility.EXCLUDED),
        ("Senior Engineer - India", (), IndiaEligibility.CONFIRMED),
        ("Senior Engineer, Canada Payments Team", ("Worldwide",), IndiaEligibility.LIKELY),
        ("Engineer for us", ("Worldwide",), IndiaEligibility.LIKELY),
    ],
)
def test_title_region_restriction(
    title: str, regions: tuple[str, ...], expected: IndiaEligibility
) -> None:
    f = facts(title=title, allowed_regions=regions)
    state, evidence = india_eligibility(f, PREFS)
    if expected == IndiaEligibility.CONFIRMED:
        f = facts(title=title, allowed_regions=regions, locations=(title,))
        state, evidence = india_eligibility(f, PREFS)
    assert state == expected, (title, state)
    if expected == IndiaEligibility.EXCLUDED:
        assert evidence[0].source == "title"
        assert run_filters(f).eligibility == Eligibility.REJECTED


@pytest.mark.parametrize(
    "title",
    [
        "AI Workflow Evaluator - AI Trainer",
        "AI Tutor (Java)",
        "Data Annotation Specialist",
        "Search Quality Rater",
    ],
)
def test_ai_training_contract_roles_are_rejected(title: str) -> None:
    r = run_filters(facts(title=title, allowed_regions=("India",)))
    assert r.eligibility == Eligibility.REJECTED
    assert any("role outside your target roles" in reason for reason in r.reasons), r.reasons


@pytest.mark.parametrize(
    "title", ["Staff Engineer, AI Training Platform", "Senior Engineer, LLM Evaluation"]
)
def test_engineering_roles_about_ai_training_are_not_rejected(title: str) -> None:
    r = run_filters(facts(title=title, allowed_regions=("India",)))
    assert r.eligibility == Eligibility.ELIGIBLE, r.reasons
