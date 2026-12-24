"""Per-user matching engine (M3.4a; JOB_MATCHING_ENGINE §1–§6, TC-MATCH-02..05, 07, 11, 12, 16)."""

from __future__ import annotations

import re
import string
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from jobradar.domain import matching as m
from jobradar.domain import taxonomy as tax
from jobradar.domain.remote_evidence import remote_evidence

T = tax.load()
NOW = datetime(2026, 12, 8, tzinfo=UTC)
IN = m.Place("IN", priority=1, arrangements=frozenset({"remote", "hybrid", "onsite"}))
PUNE = m.Place("IN", "Pune", priority=2, arrangements=frozenset({"onsite"}))
DE = m.Place("DE", priority=3, needs_sponsorship="yes")
WANTS = m.Wants(
    places=(IN, PUNE, DE),
    country_regions={"IN": frozenset({"apac", "south_asia"})},
    floor=m.Floor(Decimal(6_000_000), "INR", "year", usd_annual=Decimal(70_000)),
)
CANDIDATE = m.Candidate(
    skills={
        "java": m.SkillFact("primary", 2026),
        "spring_boot": m.SkillFact("primary", 2026),
        "microservices": m.SkillFact(),
        "system_design": m.SkillFact(),
        "postgresql": m.SkillFact(last_used_year=2015),  # stale
        "kubernetes": m.SkillFact(usable=False),  # read from a resume, not confirmed
    },
    approved={"java_backend": m.FamilyChoice(1, "senior", "staff", ("sales engineer",))},
    rejected=frozenset({"frontend"}),
    seniority="senior",
    experience_months=11 * 12,
    leadership="mentor",
)
JAVA = tax.Mapping("java_backend", 0.95, "title_exact")
POSTING = m.Posting(
    title="Senior Java Engineer",
    employer_id="e1",
    skills={"java": "required", "spring": "required", "kafka": "required",
            "system_design": "preferred", "postgresql": "preferred", "kubernetes": "mentioned"},
    families=(JAVA,),
    experience_min=7,
    employment_type="Full-time",
    lifecycle="open_verified",
    first_seen_at=NOW - timedelta(days=2),
    offices=(m.Office("IN", "Bengaluru"),),
    arrangement="hybrid",
    pay=(m.Pay("base", "employer_disclosed", "INR", "year", Decimal(5_000_000), Decimal(8_000_000)),),
)  # fmt: skip


def run(c: m.Candidate = CANDIDATE, w: m.Wants = WANTS, p: m.Posting = POSTING) -> m.Result:
    return m.evaluate(T, c, w, p, NOW)


def keys(r: m.Result) -> set[str]:
    return {x.key for x in r.reasons}


def test_strong_eligible_match() -> None:  # TC-MATCH-03
    r = run()
    assert r.eligibility == "eligible" and r.geo_eligibility == "eligible"
    assert set(r.rules.values()) == {"pass"}
    assert r.components["role_alignment"] == 1.0
    assert r.components["seniority_experience"] == 1.0
    assert r.components["domain"] is None and r.components["education_certs"] is None
    # spring via spring_boot (child), postgresql stale (0.6), kubernetes unconfirmed (0.5)
    core = (1 + 1 + 0 + 0.4 + 0.4 * 0.6 + 0.15 * 0.5) / (3 + 0.4 + 0.4 + 0.15)
    assert r.components["core_skills"] == pytest.approx(core, abs=1e-3)
    assert r.coverage == pytest.approx(0.75)  # core, role, seniority, depth
    assert r.band in ("good", "strong") and r.confidence == "medium" and not r.low_evidence
    assert r.salary_status == "meets_floor" and r.primary_family == "java_backend"
    assert 0 < r.rank_score <= 100 and r.scoring_version == m.SCORING_VERSION


def test_explanation_separates_missing_from_unverified() -> None:  # TC-MATCH-07, TC-MATCH-16
    r = run()
    found = {(x.key, x.params.get("skill")) for x in r.reasons}
    assert ("core_skills.missing_required", "Kafka") in found
    assert ("core_skills.uncertain", "Kubernetes") in found
    assert ("core_skills.missing_required", "Kubernetes") not in found
    assert {"eligibility.location.office", "salary.meets_floor", "role.approved",
            "experience.meets"} <= keys(r)  # fmt: skip
    text = [m.render(x) for x in r.reasons]
    assert "Kafka is required; it is not on your profile" in text
    assert "Office in Bengaluru, IN, one of your locations" in text


def test_every_template_resolves_and_says_nothing_about_chances() -> None:  # TC-MATCH-11/12
    banned = re.compile(r"chance|probab|likel(y|ihood) (to|of) (be|get)|hired|odds", re.I)
    for key, template in m.TEMPLATES.items():
        assert not banned.search(template), key
        names = {f for _, f, _, _ in string.Formatter().parse(template) if f}
        assert m.render(m.Reason(key, dict.fromkeys(names, "x"))), key
    # Every reason a range of postings produce has a template, filled from its params.
    postings = [POSTING, *VARIANTS.values()]
    for p in postings:
        for reason in run(p=p).reasons:
            assert reason.key in m.TEMPLATES
            m.render(reason.to_json())


VARIANTS = {
    "remote_world": replace(POSTING, arrangement="remote", remote_scope="worldwide", offices=()),
    "remote_us": replace(
        POSTING,
        arrangement="remote",
        remote_scope="countries",
        remote_countries=frozenset({"US"}),
        offices=(),
    ),
    "remote_apac": replace(
        POSTING,
        arrangement="remote",
        remote_scope="region",
        remote_regions=frozenset({"apac"}),
        offices=(),
    ),
    "remote_unknown": replace(POSTING, arrangement="remote", offices=()),
    "berlin_no_visa": replace(POSTING, offices=(m.Office("DE", "Berlin"),), visa="not_offered"),
    "berlin_silent": replace(POSTING, offices=(m.Office("DE", "Berlin"),)),
    "berlin_visa": replace(POSTING, offices=(m.Office("DE", "Berlin"),), visa="offered"),
    "london": replace(POSTING, offices=(m.Office("GB", "London"),)),
    "nowhere": replace(POSTING, offices=()),
    "contract": replace(POSTING, employment_type="Contractor"),
    "odd_type": replace(POSTING, employment_type="Flexible"),
    "intern": replace(POSTING, title="Java Intern"),
    "director": replace(POSTING, title="Director of Engineering", families=()),
    "closed": replace(POSTING, lifecycle="closed"),
    "old": replace(POSTING, first_seen_at=NOW - timedelta(days=45)),
    # Seen today by a new instance, but the source says it was posted long ago
    "old_posting": replace(POSTING, first_seen_at=NOW, posted_at=NOW - timedelta(days=428)),
    "new_posting": replace(POSTING, first_seen_at=NOW, posted_at=NOW - timedelta(days=3)),
    "excluded_title": replace(POSTING, title="Senior Sales Engineer"),
    "excluded_employer": replace(POSTING, employer_id="bad"),
}


@pytest.mark.parametrize(("variant", "eligibility", "rule", "outcome"), [
    ("remote_world", "eligible", "location", "pass"),
    ("remote_us", "ineligible", "location", "fail"),
    ("remote_apac", "eligible", "location", "pass"),
    ("remote_unknown", "unknown", "location", "unknown"),
    ("berlin_no_visa", "ineligible", "authorization", "fail"),
    ("berlin_silent", "likely_eligible", "authorization", "unknown"),
    ("berlin_visa", "eligible", "authorization", "pass"),
    ("london", "ineligible", "location", "fail"),
    ("nowhere", "unknown", "location", "unknown"),
    ("contract", "ineligible", "employment_type", "fail"),
    ("odd_type", "eligible", "employment_type", "unknown"),
    ("intern", "ineligible", "seniority", "fail"),
    ("director", "ineligible", "seniority", "fail"),
    ("closed", "ineligible", "lifecycle", "fail"),
    ("old", "ineligible", "freshness", "fail"),
    ("old_posting", "ineligible", "freshness", "fail"),
    ("new_posting", "eligible", "freshness", "pass"),
    ("excluded_title", "ineligible", "exclusion", "fail"),
    ("excluded_employer", "ineligible", "exclusion", "fail"),
])  # fmt: skip
def test_eligibility_rules(variant: str, eligibility: str, rule: str, outcome: str) -> None:
    wants = replace(WANTS, excluded_employers=frozenset({"bad"}))
    r = run(w=wants, p=VARIANTS[variant])  # TC-MATCH-02
    assert (r.eligibility, r.rules[rule]) == (eligibility, outcome)


def test_relocation_turns_outside_into_unknown() -> None:
    wants = replace(WANTS, places=(replace(IN, relocate=True),))
    assert run(w=wants, p=VARIANTS["london"]).rules["location"] == "unknown"


def test_excluded_location_and_city_priority() -> None:
    pune = replace(POSTING, offices=(m.Office("IN", "Pune"),), arrangement="onsite")
    r = run(p=pune)
    assert r.eligibility == "eligible"
    wants = replace(WANTS, excluded_locations=("pune",))
    assert run(w=wants, p=pune).rules["exclusion"] == "fail"
    # The Pune row is priority 2: less fit than a priority-1 place.
    assert r.preference_fit < run(p=replace(POSTING, arrangement="onsite")).preference_fit


def test_missing_data_never_makes_a_job_ineligible() -> None:  # TC-MATCH-05
    bare = m.Posting(title="Engineer")
    nobody = m.Candidate(skills={}, approved={})
    r = m.evaluate(T, nobody, m.Wants(), bare, NOW)
    assert r.eligibility == "unknown" and "fail" not in r.rules.values()


def test_all_components_unknown() -> None:  # TC-MATCH-04
    bare = m.Posting(title="Engineer", skills={"java": "required"})
    r = run(p=bare)
    assert r.relevance is None and r.coverage == 0 and r.band == "weak"
    assert r.low_evidence and r.confidence == "low" and "evidence.low" in keys(r)
    # Thin evidence pulls the rank toward the middle rather than to zero.
    assert r.rank_score == pytest.approx(0.75 * 50 + 0.25 * r.preference_fit, abs=0.1)


def test_leadership_is_conditional() -> None:
    assert run().components["leadership"] is None  # an IC family that asks for none
    em = replace(POSTING, title="Engineering Manager",
                 families=(tax.Mapping("engineering_manager", 0.9, "title_exact"),))  # fmt: skip
    r = run(p=em)
    assert r.components["leadership"] == 0.0 and "leadership.short" in keys(r)
    lead = replace(CANDIDATE, leadership="people_manager", seniority="manager")
    assert run(c=lead, p=em).components["leadership"] == 1.0
    unknown = replace(CANDIDATE, leadership=None)
    assert run(c=unknown, p=em).components["leadership"] is None


def test_role_alignment_levels() -> None:
    def align(family: str, method: str = "title_exact") -> float | None:
        p = replace(POSTING, families=(tax.Mapping(family, 0.9, method),))
        return run(p=p).components["role_alignment"]

    assert align("java_backend") == 1.0
    assert align("java_backend", "skills") == 0.5
    assert align("backend_engineering") == 0.7  # the parent of an approved family
    assert align("frontend") == 0.2  # turned down
    assert align("data_science") == 0.0
    assert run(p=replace(POSTING, families=())).components["role_alignment"] is None


def test_seniority_and_years() -> None:
    def fit(title: str, years: float | None = None) -> float | None:
        p = replace(POSTING, title=title, experience_min=years)
        return run(p=p).components["seniority_experience"]

    assert fit("Senior Java Engineer") == 1.0
    assert fit("Principal Java Engineer") == 0.6  # one above the range (senior–staff)
    assert fit("Java Engineer II") == 0.7  # one below
    assert fit("Java Engineer", 12) == 0.7  # 11 years, asks 12
    assert fit("Java Engineer", 13) == pytest.approx(0.35)
    assert fit("Java Engineer", 15) == 0.0
    assert fit("Java Engineer") is None


def test_level_from_years_when_none_is_stated() -> None:  # M3.4e
    assert [m.level_for_years(y) for y in (0.5, 2, 4, 7.5, 10, 20)] == [
        "intern", "junior", "mid", "senior", "staff", "principal"]  # fmt: skip
    # No stated level and no level on the family: years decide (7.5 → senior–staff).
    years_only = replace(CANDIDATE, seniority=None, experience_months=90,
                         approved={"java_backend": m.FamilyChoice(1)})  # fmt: skip
    assert run(c=years_only).rules["seniority"] == "pass"
    assert run(c=years_only, p=VARIANTS["intern"]).rules["seniority"] == "fail"
    nothing = replace(years_only, experience_months=None)
    assert run(c=nothing).rules["seniority"] == "unknown"


def test_remote_job_with_an_office_in_your_country_passes() -> None:  # M3.4e
    mixed = replace(POSTING, arrangement="remote", remote_scope="countries",
                    remote_countries=frozenset({"US"}),
                    offices=(m.Office("IN", "Bengaluru"),))  # fmt: skip
    r = run(p=mixed)
    assert r.rules["location"] == "pass"
    assert "eligibility.location.office" in keys(r)
    assert "eligibility.location.remote_elsewhere" not in keys(r)
    # Without that office it stays a US-only remote job.
    assert run(p=replace(mixed, offices=())).rules["location"] == "fail"
    # An office elsewhere does not help.
    elsewhere = replace(mixed, offices=(m.Office("GB", "London"),))
    assert run(p=elsewhere).rules["location"] == "fail"


def test_equivalent_skills_are_capped() -> None:
    kotlin = replace(CANDIDATE, skills={"kotlin": m.SkillFact()})
    p = replace(POSTING, skills={"java": "required", "spring": "mentioned"})
    core = run(c=kotlin, p=p).components["core_skills"]
    assert core == pytest.approx(0.7 * 1 / 1.15, abs=1e-3)


@pytest.mark.parametrize(("pay", "status"), [
    ((), "not_disclosed"),
    ((m.Pay("base", "third_party_estimated", "INR", "year", None, Decimal(9_000_000)),), "not_disclosed"),
    ((m.Pay("base", "employer_disclosed", "INR", "year", Decimal(4_000_000), Decimal(5_000_000)),), "below_floor"),
    ((m.Pay("base", "employer_disclosed", None, "year", None, Decimal(9_000_000)),), "not_comparable"),
    ((m.Pay("base", "employer_disclosed", "INR", "unknown", None, Decimal(9_000_000)),), "not_comparable"),
    ((m.Pay("ote", "employer_disclosed", "INR", "year", None, Decimal(9_000_000)),), "not_comparable"),
    ((m.Pay("base", "employer_disclosed", "USD", "year", None, Decimal(90_000),
            Decimal(90_000)),), "meets_floor"),
    ((m.Pay("base", "employer_disclosed", "USD", "year", None, Decimal(50_000),
            Decimal(50_000)),), "below_floor"),
])  # fmt: skip
def test_salary_status(pay: tuple[m.Pay, ...], status: str) -> None:
    r = run(p=replace(POSTING, pay=pay))
    assert r.salary_status == status
    assert r.eligibility == "eligible"  # salary never decides eligibility


def _inr(top: int) -> tuple[m.Pay, ...]:
    return (m.Pay("base", "employer_disclosed", "INR", "year", None, Decimal(top)),)


@pytest.mark.parametrize(("top", "status"), [
    (9_500_000, "meets_target"),   # at or above the preferred ₹90L
    (7_000_000, "meets_floor"),    # between minimum ₹60L and preferred
    (5_500_000, "near_floor"),     # within 10% below the minimum
    (5_300_000, "below_floor"),    # more than 10% below
])  # fmt: skip
def test_salary_target_and_flexibility(top: int, status: str) -> None:
    floor = replace(WANTS.floor, target=Decimal(9_000_000), flex_pct=10)
    r = run(w=replace(WANTS, floor=floor), p=replace(POSTING, pay=_inr(top)))
    assert r.salary_status == status
    assert r.eligibility == "eligible"  # never hides or rejects a job
    assert f"salary.{status}" in keys(r)


def test_salary_flexibility_never_moves_the_floor() -> None:
    floor = replace(WANTS.floor, flex_pct=10)
    assert floor.annual == WANTS.floor.annual  # the stated minimum is unchanged
    no_flex = run(p=replace(POSTING, pay=_inr(5_500_000)))
    assert no_flex.salary_status == "below_floor"  # without flexibility it is below
    fits = [run(w=replace(WANTS, floor=replace(WANTS.floor, target=Decimal(9_000_000),
                                                flex_pct=10)), p=replace(POSTING, pay=_inr(t)))
            .preference_fit for t in (9_500_000, 7_000_000, 5_500_000, 5_300_000)]  # fmt: skip
    assert fits == sorted(fits, reverse=True) and len(set(fits)) == 4


def test_salary_target_in_another_currency_uses_the_rate() -> None:
    floor = replace(WANTS.floor, target=Decimal(9_000_000))  # USD 70k floor => USD 105k target
    usd = (m.Pay("base", "employer_disclosed", "USD", "year", None, Decimal(110_000),
                 Decimal(110_000)),)  # fmt: skip
    assert run(w=replace(WANTS, floor=floor), p=replace(POSTING, pay=usd)).salary_status == (
        "meets_target"
    )
    usd_mid = (m.Pay("base", "employer_disclosed", "USD", "year", None, Decimal(80_000),
                     Decimal(80_000)),)  # fmt: skip
    assert run(w=replace(WANTS, floor=floor), p=replace(POSTING, pay=usd_mid)).salary_status == (
        "meets_floor"
    )


def test_salary_never_hides_and_shapes_fit() -> None:
    below = replace(POSTING, pay=(m.Pay("base", "employer_disclosed", "INR", "year", None,
                                        Decimal(1_000_000)),))  # fmt: skip
    hidden = replace(POSTING, pay=())
    assert run(p=below).preference_fit < run(p=hidden).preference_fit < run().preference_fit
    strict = replace(WANTS, include_undisclosed_salary=False)
    assert run(w=strict, p=hidden).preference_fit < run(p=hidden).preference_fit
    assert run(w=replace(WANTS, floor=None)).salary_status is None


def test_arrangement_and_employer_fit() -> None:
    remote_only = replace(WANTS, remote_mode="remote_only")
    assert run(w=remote_only).preference_fit < run().preference_fit
    followed = replace(WANTS, followed=frozenset({"e1"}))
    assert run(w=followed).preference_fit > run().preference_fit
    assert run(w=followed).relevance == run().relevance  # preferences never touch relevance


@pytest.mark.parametrize(("raw", "kind"), [
    ("Full-time", "full_time"), ("FullTime", "full_time"), ("full_time", "full_time"),
    ("Permanent", "full_time"), ("Part-time", "part_time"), ("Contract", "contract"),
    ("Internship", "internship"), ("Temporary", "temporary"), (None, None), ("Other", None),
])  # fmt: skip
def test_employment_kind(raw: str | None, kind: str | None) -> None:
    assert m.employment_kind(raw) == kind


def test_thin_evidence_is_never_strong() -> None:  # M3.4h: band reads evidence-weighted relevance
    # A non-engineering title in no role family: only its seniority is known, and it fits.
    bd = m.Posting(title="Enterprise Business Development Manager, India",
                   offices=(m.Office("IN"),), first_seen_at=NOW)  # fmt: skip
    r = run(p=bd)
    assert r.components["role_alignment"] is None
    assert r.relevance is not None and r.relevance >= 80  # the known part fits…
    assert r.low_evidence and r.band in ("partial", "weak")  # …but that is not a strong match
    full = run(p=replace(POSTING, skills={"java": "required", "spring": "required"}))
    assert full.coverage >= 0.6 and full.band == "strong"


# ---------------------------------------------------- JR-P1-01: remote evidence


def _remote_unknown(text: str) -> m.Posting:
    return replace(POSTING, arrangement="remote", remote_scope="unknown", offices=(),
                   evidence=remote_evidence(text))  # fmt: skip


@pytest.mark.parametrize(
    ("text", "location", "eligibility"),
    [
        ("Remote. Great team.", "unknown", "unknown"),
        ("We match your 401(k).", "unknown", "unknown"),
        ("401(k) match. Must be authorized to work in the United States.", "fail", "ineligible"),
        ("Hiring anywhere in India; IST hours.", "pass", "likely_eligible"),
    ],
)
def test_remote_evidence_settles_unknown_remote_jobs(
    text: str, location: str, eligibility: str
) -> None:
    r = run(p=_remote_unknown(text))
    assert r.rules["location"] == location
    assert r.eligibility == eligibility or (
        eligibility == "likely_eligible" and r.eligibility == "eligible"
    )
    if location != "unknown":
        rendered = [m.render(x) for x in r.reasons]
        assert any("India" in s or "another country" in s for s in rendered)


def test_us_signals_do_not_count_against_a_us_resident() -> None:
    us = m.Wants(places=(m.Place("US"),))
    r = run(w=us, p=_remote_unknown("401(k). Must be authorized to work in the United States."))
    assert r.rules["location"] == "unknown"


def test_a_job_with_no_place_but_two_lock_signals_is_ineligible() -> None:
    bare = replace(POSTING, arrangement="unknown", offices=(),
                   evidence=remote_evidence("W-2 role. E-Verify employer. 401k."))  # fmt: skip
    assert run(p=bare).rules["location"] == "fail"
    one = replace(bare, evidence=remote_evidence("401k"))
    assert run(p=one).rules["location"] == "unknown"
