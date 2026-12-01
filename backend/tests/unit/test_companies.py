"""Company discovery rules: identity, page inspection, India ladder, relevance, trend."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from pydantic import ValidationError

from jobradar.domain.companies import (
    Credibility,
    IndiaLevel,
    IndiaVerdict,
    RoleObs,
    board_token_guesses,
    classify,
    company_domain_from,
    hiring_trend,
    india_ladder,
    inspect_page,
    matches_target_role,
    name_key,
    name_similarity,
    registrable_domain,
    relevance,
    snapshot_counts,
    website_matches_company,
)
from jobradar.domain.eligibility import Evidence, IndiaEligibility
from jobradar.domain.preferences import Discovery, Preferences, ProfileSignals, RelevanceWeights

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
PREFS = Preferences(profile=ProfileSignals(skills=["Java", "Spring Boot", "Kafka"]))


def role(
    title: str = "Senior Java Engineer",
    *,
    remote: bool = False,
    india: IndiaEligibility = IndiaEligibility.UNKNOWN,
    source: str = "location",
    quote: str = "Bengaluru, India",
    description: str = "java spring boot",
    pay: float | None = None,
    at: datetime | None = NOW,
) -> RoleObs:
    evidence = (Evidence(quote, source),) if india != IndiaEligibility.UNKNOWN else ()
    return RoleObs(title, remote, india, evidence, description, pay, at)


# ------------------------------------------------------------------ identity


def test_name_key_strips_only_legal_suffixes() -> None:
    assert name_key("Nova Labs, Pvt. Ltd.") == "nova labs"
    assert name_key("Acme Technologies Inc") == "acme technologies"
    assert name_key("ＡＣＭＥ  GmbH") == "acme"  # NFKC folds full-width letters
    assert name_key("Ben & Jerry's") == "ben and jerry s"
    assert name_key("Inc.") == ""


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://careers.acme.co.in/jobs/1", "acme.co.in"),
        ("stripe.com", "stripe.com"),
        ("https://WWW.Example.COM:8443/x", "example.com"),
        ("https://foo.github.io/", "foo.github.io"),  # private suffix: one site per tenant
        ("boards.greenhouse.io", None),  # ATS host, never a company domain
        ("https://jobs.lever.co/acme", None),
        ("https://acme.wd5.myworkdayjobs.com/x", None),
        ("https://www.linkedin.com/company/acme", None),  # restricted
        ("https://in.indeed.com/viewjob", None),
        ("https://bit.ly/abc", None),
        ("http://10.0.0.1/", None),
        ("https://[::1]/", None),
        ("https://x.notarealtld/", None),
        ("", None),
        (None, None),
    ],
)
def test_registrable_domain(value: str | None, expected: str | None) -> None:
    assert registrable_domain(value) == expected


def test_signal_domain_prefers_source_field_then_careers_then_apply() -> None:
    assert company_domain_from("acme.com", "https://jobs.lever.co/acme/1", None) == (
        "acme.com",
        "source_field",
    )
    assert company_domain_from(None, "https://apply.acme.io/1", "https://acme.com/careers") == (
        "acme.com",
        "careers_url",
    )
    assert company_domain_from(None, "https://jobs.lever.co/acme/1", None) == (None, "")


def test_name_similarity_is_symmetric_and_ignores_suffixes() -> None:
    assert name_similarity("Acme Inc.", "ACME") == 100
    assert name_similarity("Acme", "Globex") < 50


# ------------------------------------------------------------------ page inspection

HOME = """
<html><head><title>Acme Payments | Home</title>
<meta name="description" content="Acme is a payments infrastructure company.">
<script type="application/ld+json">
{"@context":"https://schema.org","@graph":[{"@type":"Organization","name":"Acme Payments",
 "url":"https://acme.com","address":{"@type":"PostalAddress","addressCountry":"IN"}}]}
</script>
<script>var secret = "never in the excerpt";</script>
<script src="https://boards.greenhouse.io/embed/job_board/js?for=acmepay"></script>
</head><body>
<a href="/careers">Careers</a>
<a href="https://blog.acme.com/jobs-report">Jobs report</a>
<a href="https://other.com/careers">Partner careers</a>
<a href="javascript:alert(1)">Join us</a>
<a href="https://jobs.lever.co/acme-labs">Lever board</a>
<a href="https://acme.wd3.myworkdayjobs.com/External">Workday</a>
<p>Build the future of payments.</p>
</body></html>
"""


def test_inspect_page_finds_org_careers_and_ats() -> None:
    facts = inspect_page(HOME, "https://acme.com/")
    assert facts.title == "Acme Payments | Home"
    assert facts.meta_description == "Acme is a payments infrastructure company."
    assert facts.org_name == "Acme Payments" and facts.org_country == "IN"
    assert facts.careers_links[0] == "https://acme.com/careers"
    assert "https://blog.acme.com/jobs-report" in facts.careers_links  # same registrable domain
    assert all("other.com" not in link for link in facts.careers_links)
    boards = {(b.ats, b.board_token, b.fetchable) for b in facts.ats_boards}
    assert ("greenhouse", "acmepay", True) in boards
    assert ("lever", "acme-labs", True) in boards
    assert ("workday", "acme", False) in boards
    assert "never in the excerpt" not in facts.text_excerpt
    assert "Build the future of payments." in facts.text_excerpt


def test_inspect_page_survives_bad_markup_and_jsonld() -> None:
    facts = inspect_page(
        '<script type="application/ld+json">{not json</script><a href="careers">x', "https://a.com/"
    )
    assert facts.org_name is None and facts.ats_boards == ()


def test_website_match_needs_the_company_name() -> None:
    facts = inspect_page(HOME, "https://acme.com/")
    assert website_matches_company(facts, "Acme Payments Inc.") == "Acme Payments"
    assert website_matches_company(facts, "Acme") == "Acme Payments"
    assert website_matches_company(facts, "Globex") is None
    nova = inspect_page("<title>Novartis Global</title>", "https://novartis.com/")
    assert website_matches_company(nova, "Nova") is None  # a prefix is not the same company


@pytest.mark.parametrize(
    ("text", "category", "staffing"),
    [
        ("We provide staff augmentation for global clients", "staffing_agency", True),
        ("Hiring on behalf of our client, a leading bank", "staffing_agency", True),
        ("An IT services and outsourcing partner", "it_services_outsourcing", False),
        ("The payments platform for India", "fintech", False),
        ("B2B SaaS for logistics", "saas", False),
        ("We make great coffee", None, False),
    ],
)
def test_classification_keywords(text: str, category: str | None, staffing: bool) -> None:
    result = classify([(text, "website")])
    assert result.category == category and result.is_staffing is staffing
    if category:
        assert result.quote and result.source == "website"


# ------------------------------------------------------------------ India ladder


def test_india_ladder_highest_level_wins() -> None:
    roles = [
        role(
            remote=True, india=IndiaEligibility.LIKELY, source="allowed_regions", quote="Anywhere"
        ),
        role(india=IndiaEligibility.CONFIRMED, source="location", quote="Pune, India"),
    ]
    verdict = india_ladder(roles, NOW, 90)
    assert verdict.level == IndiaLevel.INDIA_CONFIRMED and verdict.quote == "Pune, India"


@pytest.mark.parametrize(
    ("roles", "level"),
    [
        (
            [
                role(
                    remote=True,
                    india=IndiaEligibility.CONFIRMED,
                    source="description",
                    quote="remote within India",
                )
            ],
            IndiaLevel.INDIA_REMOTE_EXPLICIT,
        ),
        (
            [
                role(
                    remote=True,
                    india=IndiaEligibility.LIKELY,
                    source="allowed_regions",
                    quote="Worldwide",
                )
            ],
            IndiaLevel.REMOTE_WORLDWIDE_STRUCTURED,
        ),
        (
            [role(remote=True, india=IndiaEligibility.LIKELY, source="location", quote="Anywhere")],
            IndiaLevel.REMOTE_REGION_UNCLEAR,
        ),
        ([role(remote=True)], IndiaLevel.REMOTE_REGION_UNCLEAR),  # "remote" alone ≠ India
        (
            [role(india=IndiaEligibility.EXCLUDED, source="title", quote="US Remote")] * 2,
            IndiaLevel.EXCLUDED_REGIONS_ONLY,
        ),
        (
            [role(india=IndiaEligibility.EXCLUDED, source="title", quote="US only"), role()],
            IndiaLevel.UNKNOWN,
        ),  # some excluded, others silent: not "excluded only"
        ([role()], IndiaLevel.UNKNOWN),
        ([], IndiaLevel.UNKNOWN),
    ],
)
def test_india_ladder_levels(roles: list[RoleObs], level: IndiaLevel) -> None:
    assert india_ladder(roles, NOW, 90).level == level


def test_india_evidence_decays_after_max_age() -> None:
    old = role(india=IndiaEligibility.CONFIRMED, at=NOW - timedelta(days=91))
    assert india_ladder([old], NOW, 90).level == IndiaLevel.UNKNOWN
    assert india_ladder([old], NOW, 120).level == IndiaLevel.INDIA_CONFIRMED


# ------------------------------------------------------------------ roles and snapshots


@pytest.mark.parametrize(
    ("title", "matches"),
    [
        ("Senior Java Engineer", True),
        ("Engineering Manager, Payments", True),
        ("Junior Java Developer", False),  # excluded family beats a target family
        ("Senior Account Executive", False),
        ("Office Manager", False),
    ],
)
def test_target_role_matching(title: str, matches: bool) -> None:
    assert matches_target_role(title, PREFS) is matches


def test_snapshot_counts() -> None:
    counts = snapshot_counts(
        [
            role(remote=True, india=IndiaEligibility.CONFIRMED, pay=1.2),
            role("Java Developer"),
            role("Recruiter"),
        ],
        PREFS,
    )
    assert (counts.total_open, counts.matching, counts.senior_matching) == (3, 2, 1)
    assert (counts.remote_matching, counts.india_matching, counts.pay_published) == (1, 1, 1)


# ------------------------------------------------------------------ relevance

CRED_NONE = Credibility(None, False, False, False)
CRED_FULL = Credibility("high", True, True, True)
INDIA = IndiaVerdict(IndiaLevel.INDIA_CONFIRMED, "Pune, India", "location", "Senior Java Engineer")
NO_INDIA = IndiaVerdict(IndiaLevel.UNKNOWN, None, None, None)


def test_relevance_strong_company_is_high_and_explained() -> None:
    roles = [role(remote=True, india=IndiaEligibility.CONFIRMED, pay=1.1) for _ in range(4)]
    r = relevance(roles, INDIA, "fintech", CRED_FULL, PREFS, snapshot_age_days=1)
    parts = {p.name: p for p in r.parts}
    assert r.coverage == pytest.approx(1.0)
    assert parts["tech_stack"].score == 100 and parts["india"].score == 100
    assert parts["senior_activity"].score == pytest.approx(92.9, abs=0.1)  # 40·log2(5)
    assert parts["compensation"].score == 100 and parts["credibility"].score == 100
    assert r.relevance >= 90 and r.confidence == "high"


def test_unknown_components_are_excluded_not_zero() -> None:
    r = relevance([], NO_INDIA, None, CRED_NONE, Preferences(), snapshot_age_days=None)
    unknown = {p.name for p in r.parts if not p.known}
    assert unknown == {
        "tech_stack",
        "senior_activity",
        "india",
        "remote",
        "compensation",
        "category",
    }
    assert r.coverage == pytest.approx(0.1)  # only credibility is known
    assert r.relevance == pytest.approx(50 + (0 - 50) * (0.1 / 0.6), abs=0.1)
    assert r.confidence == "low"


def test_thin_evidence_is_pulled_toward_neutral() -> None:
    # Category and credibility only (15 % of the weight): a perfect 100 counts for a quarter.
    # (The review queue also requires at least one matching open role; see integration tests.)
    r = relevance([], NO_INDIA, "product", CRED_FULL, Preferences(), snapshot_age_days=None)
    assert r.raw == pytest.approx(100.0) and r.relevance == pytest.approx(62.5)


def test_no_profile_skills_means_tech_unknown() -> None:
    r = relevance([role()], NO_INDIA, None, CRED_NONE, Preferences(), snapshot_age_days=None)
    tech = next(p for p in r.parts if p.name == "tech_stack")
    assert tech.score is None and "no profile skills" in tech.why


def test_staffing_category_and_credibility_parts() -> None:
    r = relevance(
        [role()],
        NO_INDIA,
        "staffing_agency",
        Credibility("low", True, False, False),
        PREFS,
        snapshot_age_days=3,
    )
    parts = {p.name: p for p in r.parts}
    assert parts["category"].score == 40
    assert parts["credibility"].score == 45  # 15 (low website) + 30 (ATS verified)


def test_relevance_weights_and_settings_validate() -> None:
    assert sum(RelevanceWeights().normalized().values()) == pytest.approx(1)
    with pytest.raises(ValidationError):
        RelevanceWeights(
            tech_stack=0,
            senior_activity=0,
            india=0,
            remote=0,
            compensation=0,
            category=0,
            credibility=0,
        )
    with pytest.raises(ValidationError):
        Discovery(suggest_threshold=70, highlight_threshold=60)
    with pytest.raises(ValidationError):
        Discovery(category_scores={"crypto_casino": 10})
    with pytest.raises(ValidationError):
        Discovery(max_probes_per_run=5000)
    assert Preferences().discovery.category_scores["staffing_agency"] == 40


# ------------------------------------------------------------------ trend


def test_hiring_trend_needs_four_snapshots() -> None:
    weekly = [(NOW - timedelta(weeks=w), 10 - w) for w in range(3)]
    assert hiring_trend(weekly, NOW) is None
    weekly = [(NOW - timedelta(weeks=w), 20 - w) for w in range(13)]
    assert hiring_trend(weekly, NOW) == {"latest": 20, "change_4w": 4, "change_12w": 12}


@pytest.mark.parametrize(
    ("name", "guesses"),
    [
        ("Grafana Labs", ["grafanalabs", "grafana-labs", "grafana"]),
        ("Customer.io", ["customerio", "customer-io", "customer"]),
        ("Airbnb, Inc.", ["airbnb"]),
        ("Zürich Tech GmbH", ["zurichtech", "zurich-tech", "zurich"]),
        ("AB", []),  # too short to be a safe guess
        ("株式会社", []),  # nothing ASCII to guess from
        ("", []),
        ("Acme <script>", ["acmescript", "acme-script", "acme"]),
    ],
)
def test_board_token_guesses(name: str, guesses: list[str]) -> None:
    assert board_token_guesses(name) == guesses
