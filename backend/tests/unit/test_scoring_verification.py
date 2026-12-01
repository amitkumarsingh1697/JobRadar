"""Fitness / Priority / Confidence, verification states and preference validation."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from jobradar.domain.eligibility import ExperienceReq, IndiaEligibility
from jobradar.domain.preferences import (
    Compensation,
    Experience,
    FitnessWeights,
    Freshness,
    FxRate,
    Preferences,
    PriorityWeights,
    ProfileSignals,
)
from jobradar.domain.scoring import (
    compensation_score,
    confidence,
    fitness,
    freshness_score,
    normalize_pay,
    priority,
)
from jobradar.domain.verification import (
    VerificationState,
    from_absence,
    from_http,
    from_listing,
)

NOW = datetime(2026, 11, 30, 12, tzinfo=UTC)
NO_EXP = ExperienceReq(None, None, None)
PROFILE = Preferences(
    profile=ProfileSignals(
        skills=["Java", "Spring Boot", "Kafka", "PostgreSQL", "AWS"],
        domains=["fintech"],
        has_leadership=True,
        education=["B.Tech"],
    )
)

# ------------------------------------------------------------------ fitness


def test_fitness_without_profile_is_unknown_not_zero() -> None:
    r = fitness("Senior Java Engineer", "Java, Spring Boot and Kafka.", NO_EXP, Preferences())
    skills = next(c for c in r.components if c.name == "skills")
    assert skills.score is None and "no profile skills" in skills.evidence[0]
    assert r.fitness is not None and r.fitness > 0  # role is always known
    assert r.coverage < 0.6 and r.low_evidence


def test_fitness_uses_only_known_components() -> None:
    r = fitness(
        "Senior Java Engineer",
        "Java, Spring Boot, Kafka and Go. Payments platform. Mentoring engineers. "
        "Bachelor's degree in computer science.",
        ExperienceReq(6, None, "6+ years of experience"),
        PROFILE,
    )
    names = {c.name: c for c in r.components}
    assert names["projects"].score is None  # Phase 3
    assert names["skills"].score == 1.0  # "go" is no longer a tech term (false positives)
    assert names["domain"].score == 1.0 and names["leadership"].score == 1.0
    assert r.fitness == 100.0 and not r.low_evidence
    assert r.coverage == pytest.approx(1 - 15 / 100, abs=0.001)


def test_fitness_gaps_are_listed() -> None:
    r = fitness(
        "Senior Engineer",
        "Python, Django and Kubernetes. 12+ years of experience.",
        ExperienceReq(12, None, "12+ years"),
        PROFILE,
    )
    assert any("python" in g for g in r.gaps) and any("12+" in g for g in r.gaps)
    skills = next(c for c in r.components if c.name == "skills")
    assert skills.score == 0.0


def test_skill_match_respects_word_boundaries() -> None:
    prefs = Preferences(profile=ProfileSignals(skills=["JavaScript"]))
    r = fitness("Engineer", "We use Java.", NO_EXP, prefs)
    skills = next(c for c in r.components if c.name == "skills")
    assert skills.score == 0.0  # owning JavaScript is not owning Java


# ------------------------------------------------------------------ compensation


def test_pay_normalization_and_scores() -> None:
    prefs = Preferences(
        compensation=Compensation(
            floor_inr_annual=7_350_000,
            floor_usd_annual=90_000,
            fx={"USD": FxRate(inr_per_unit=84.0, as_of=date(2026, 11, 1))},
        )
    )
    monthly = normalize_pay(Decimal(500_000), Decimal(700_000), "INR", "month", prefs)
    assert monthly.inr_annual_max == Decimal(8_400_000)
    score, why = compensation_score(monthly, "INR", prefs)
    assert 70 <= score < 100 and "vs floor" in why
    usd = normalize_pay(Decimal(120_000), Decimal(160_000), "usd", "year", prefs)
    assert usd.usd_annual_max == Decimal(160_000) and "84.0" in (usd.fx_note or "")
    assert compensation_score(usd, "USD", prefs)[0] == 100.0
    low = normalize_pay(None, Decimal(3_000_000), "INR", "year", prefs)
    assert compensation_score(low, "INR", prefs) == (20, compensation_score(low, "INR", prefs)[1])


@pytest.mark.parametrize(
    ("lo", "hi", "cur", "period"),
    [
        (None, None, "INR", "year"),
        (Decimal(1), None, None, "year"),
        (Decimal(1), None, "EUR", "year"),
        (Decimal(1), None, "INR", "unknown"),
    ],
)
def test_unknown_pay_is_neutral(
    lo: Decimal | None, hi: Decimal | None, cur: str | None, period: str
) -> None:
    pay = normalize_pay(lo, hi, cur, period, Preferences())
    assert not pay.known
    assert compensation_score(pay, cur, Preferences())[0] == 50


# ------------------------------------------------------------------ priority / confidence


def test_freshness_curve() -> None:
    p = Preferences()
    assert freshness_score(NOW - timedelta(hours=10), NOW, p)[0] == 100
    mid = freshness_score(NOW - timedelta(days=15), NOW, p)[0]
    assert 40 < mid < 100
    assert freshness_score(NOW - timedelta(days=45), NOW, p)[0] < 40
    assert freshness_score(NOW - timedelta(days=200), NOW, p)[0] == 10
    assert freshness_score(None, NOW, p)[0] == 50
    assert freshness_score(NOW + timedelta(hours=3), NOW, p)[0] == 100  # clock skew


def test_priority_is_bounded_and_explained() -> None:
    p = Preferences()
    best = priority(100, 1, (100, ""), (100, ""), IndiaEligibility.CONFIRMED, "priority", p)
    worst = priority(0, 7, (0, ""), (0, ""), IndiaEligibility.EXCLUDED, "suggested", p)
    assert best.priority == 100 and 0 <= worst.priority < 30
    assert set(best.parts) == {
        "fitness",
        "location",
        "compensation",
        "freshness",
        "eligibility",
        "company",
    }
    unknown = priority(None, None, (50, ""), (50, ""), IndiaEligibility.UNKNOWN, None, p)
    assert unknown.parts["fitness"][2].startswith("fitness unknown")
    assert unknown.parts["location"][0] == 40


def test_low_evidence_fitness_is_shrunk_toward_neutral() -> None:
    p = Preferences()
    args = (1, (50.0, ""), (50.0, ""), IndiaEligibility.CONFIRMED, "approved", p)
    full = priority(100, *args, coverage=0.9)
    thin = priority(100, *args, coverage=0.15)
    none = priority(None, *args, coverage=0.0)
    assert full.parts["fitness"][0] == 100
    assert thin.parts["fitness"][0] == pytest.approx(62.5)
    assert "weighted toward neutral" in thin.parts["fitness"][2]
    assert none.parts["fitness"][0] == 50
    assert full.priority > thin.priority > none.priority
    low = priority(0, *args, coverage=0.15)
    assert low.parts["fitness"][0] == pytest.approx(37.5)  # symmetric: low scores too


def test_confidence_reflects_data_not_match() -> None:
    full = confidence(
        source_kind="ats",
        has_posted_at=True,
        salary_known=True,
        india=IndiaEligibility.CONFIRMED,
        description_len=2000,
        experience_known=True,
        coverage=0.9,
    )
    assert full == ("high", 1.0, [])
    thin = confidence(
        source_kind="aggregator",
        has_posted_at=False,
        salary_known=False,
        india=IndiaEligibility.UNKNOWN,
        description_len=50,
        experience_known=False,
        coverage=0.2,
    )
    assert thin[0] == "low" and thin[1] == 0 and len(thin[2]) == 6


# ------------------------------------------------------------------ verification


def test_listing_verdicts() -> None:
    assert from_listing("ats", "greenhouse", NOW).state == VerificationState.VERIFIED_OPEN
    v = from_listing("board", "himalayas", NOW)
    assert v.state == VerificationState.LIKELY_OPEN and "not proof" in v.evidence


def test_absence_needs_two_checks_twelve_hours_apart() -> None:
    assert from_absence([NOW], None).state == VerificationState.UNVERIFIED
    assert from_absence([NOW - timedelta(hours=6), NOW], None).state == VerificationState.UNVERIFIED
    closed = from_absence([NOW - timedelta(hours=13), NOW], None)
    assert closed.state == VerificationState.CLOSED and "not checked" in closed.evidence
    assert from_absence([NOW - timedelta(hours=13), NOW], 404).state == VerificationState.CLOSED
    assert from_absence([NOW], 200).state == VerificationState.VERIFIED_OPEN
    assert from_absence([NOW - timedelta(hours=13), NOW], 503).state == VerificationState.UNVERIFIED


@pytest.mark.parametrize(
    ("status", "body", "err", "state"),
    [
        (None, None, "timeout", VerificationState.TEMPORARILY_UNAVAILABLE),
        (429, None, None, VerificationState.TEMPORARILY_UNAVAILABLE),
        (503, None, None, VerificationState.TEMPORARILY_UNAVAILABLE),
        (None, None, "connect", VerificationState.TEMPORARILY_UNAVAILABLE),
        (403, None, None, VerificationState.RESTRICTED),
        (401, None, None, VerificationState.RESTRICTED),
        (404, None, None, VerificationState.UNVERIFIED),
        (410, None, None, VerificationState.UNVERIFIED),
        (200, "This position has been filled. Thanks!", None, VerificationState.CLOSED),
        (200, "We are no longer accepting applications", None, VerificationState.CLOSED),
        (200, "Apply now!", None, VerificationState.LIKELY_OPEN),
        (302, None, None, VerificationState.UNVERIFIED),
    ],
)
def test_http_verdicts_never_close_on_errors(
    status: int | None, body: str | None, err: str | None, state: VerificationState
) -> None:
    assert from_http(status, body, err).state == state


# ------------------------------------------------------------------ preference validation


@pytest.mark.parametrize(
    "build",
    [
        lambda: Experience(target_years=5, lower_bound=6),
        lambda: Freshness(flag_days=70, exclude_days=60),
        lambda: Freshness(prefer_hours=24 * 40),
        lambda: FitnessWeights(
            skills=0, experience=0, role=0, domain=0, projects=0, leadership=0, education=0
        ),
        lambda: PriorityWeights(fitness=-1),
        lambda: PriorityWeights(fitness=101),
        lambda: Compensation(floor_inr_annual=0),
        lambda: Compensation(fx={"usd": FxRate(inr_per_unit=84, as_of=date(2026, 1, 1))}),
        lambda: Compensation(fx={"USD": FxRate(inr_per_unit=0, as_of=date(2026, 1, 1))}),
        lambda: Preferences.model_validate({"surprise": 1}),
        lambda: Preferences.model_validate({"experience": {"target_years": "lots"}}),
    ],
)
def test_invalid_preferences_are_rejected(build) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValidationError):
        build()


def test_weights_normalize_to_one() -> None:
    assert sum(PriorityWeights().normalized().values()) == pytest.approx(1)
    assert sum(FitnessWeights(skills=50).normalized().values()) == pytest.approx(1)


def test_preferences_are_immutable() -> None:
    p = Preferences()
    with pytest.raises(ValidationError):
        p.low_evidence_coverage = 0.1  # type: ignore[misc]


def test_documented_example_preferences_are_valid() -> None:
    import yaml

    from tests.conftest import FIXTURES

    example = FIXTURES.parents[2].parent / "docs" / "examples" / "prefs.example.yaml"
    data = yaml.safe_load(example.read_text(encoding="utf-8"))
    merged = {**Preferences().model_dump(mode="json"), **data}
    assert Preferences.model_validate(merged).compensation.fx["USD"].inr_per_unit == 84.0


@pytest.mark.parametrize(
    ("text", "counts"),
    [
        ("You will be part of a great team.", False),  # the word "be" is not a B.E. degree
        ("B.E. or B.Tech in Computer Science", True),
        ("Bachelor's degree preferred", True),
        ("AWS certification is a plus", True),
        ("Must be able to travel", False),
    ],
)
def test_education_needs_a_real_degree_mention(text: str, counts: bool) -> None:
    r = fitness("Senior Engineer", text, NO_EXP, PROFILE)
    edu = next(c for c in r.components if c.name == "education")
    assert edu.known is counts


# ------------------------------------------------------------------ broad profiles (2.1.0)

_BROAD = Preferences.model_validate(
    {
        "profile": {
            "skills": ["Java", "Spring Boot", "Python", "AWS", "Kubernetes", "React", "SQL"],
            "core_skills": ["Java", "Spring Boot"],
            "has_leadership": True,
        }
    }
)
_NO_YEARS = ExperienceReq(None, None, None)


@pytest.mark.parametrize(
    "title",
    [
        "Staff Security Engineer, Detection & Response",
        "Senior Value Engineer - AI & Process Optimization",
        "Analytics Lead, Full Stack",
        "Senior iOS Engineer",
        "QA Lead",
    ],
)
def test_off_target_specialization_caps_fitness(title: str) -> None:
    result = fitness(title, "Python, AWS, Kubernetes, React and SQL.", _NO_YEARS, _BROAD)
    assert result.fitness is not None and result.fitness <= 50
    role = next(c for c in result.components if c.name == "role")
    assert role.score == 0.2 and "outside your track" in role.evidence[0]


def test_java_title_is_not_off_target_even_with_a_specialist_word() -> None:
    result = fitness(
        "Senior Java Engineer, Security Platform", "Java, Spring Boot.", _NO_YEARS, _BROAD
    )
    role = next(c for c in result.components if c.name == "role")
    assert role.score == 1.0 and (result.fitness or 0) > 80


def test_core_stack_separates_jobs_a_broad_profile_would_all_match() -> None:
    java = fitness("Senior Software Engineer", "Java, Spring Boot, AWS and SQL.", _NO_YEARS, _BROAD)
    other = fitness("Senior Software Engineer", "Python, React, AWS and SQL.", _NO_YEARS, _BROAD)
    assert java.fitness == 100 and other.fitness is not None and other.fitness < 75
    assert "job does not name your core stack" in other.gaps


def test_without_core_skills_the_skills_share_is_unchanged() -> None:
    prefs = Preferences.model_validate({"profile": {"skills": ["Python", "React"]}})
    result = fitness("Senior Software Engineer", "Python and React.", _NO_YEARS, prefs)
    skills = next(c for c in result.components if c.name == "skills")
    assert skills.score == 1.0


def test_confirmed_india_clearly_outranks_likely() -> None:
    args = (80.0, 2, (50.0, "unknown"), (100.0, "fresh"))
    confirmed = priority(*args, IndiaEligibility.CONFIRMED, None, Preferences())
    likely = priority(*args, IndiaEligibility.LIKELY, None, Preferences())
    assert confirmed.priority - likely.priority >= 4.5


def test_k8s_counts_as_kubernetes_once() -> None:
    prefs = Preferences.model_validate({"profile": {"skills": ["Kubernetes"]}})
    result = fitness("Senior Software Engineer", "K8s and Kubernetes.", _NO_YEARS, prefs)
    skills = next(c for c in result.components if c.name == "skills")
    assert skills.score == 1.0 and skills.evidence == ["matched: kubernetes"]


def test_new_built_in_excluded_groups_reach_older_stored_preferences() -> None:
    # A revision stored before "ai_training" existed only lists the older groups.
    old = Preferences.model_validate(
        {"roles": {"excluded_families": {"junior": ["intern"], "non_engineering": ["sales"]}}}
    )
    assert "ai trainer" in old.roles.excluded_families["ai_training"]
    assert old.roles.excluded_families["junior"] == ["intern"]  # the owner's list is kept
    off = Preferences.model_validate({"roles": {"excluded_families": {"ai_training": []}}})
    assert off.roles.excluded_families["ai_training"] == []  # switched off stays off
