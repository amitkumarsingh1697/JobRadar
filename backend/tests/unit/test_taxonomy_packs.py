"""Role taxonomy packs (JR_TAXONOMY_PACKS) for a second install, e.g. an HR candidate.

The owner's install has no packs and must classify exactly as before; the "hr" pack adds
HR operations, talent acquisition and analyst-transition families on top.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from jobradar import config
from jobradar.config.validation import check_settings, errors
from jobradar.domain import matching as m
from jobradar.domain import taxonomy as T

from .test_taxonomy import LABELLED

HR = T.load_packs(("hr",))
BASE = T.load_packs(())
NOW = datetime(2026, 12, 19, tzinfo=UTC)


@pytest.fixture
def packs_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[pytest.MonkeyPatch]:
    config.settings.get_settings.cache_clear()
    yield monkeypatch
    config.settings.get_settings.cache_clear()
    T.configure("")


def families(title: str, tax: T.Taxonomy = HR) -> set[str]:
    return {m_.family for m_ in T.classify(title, [], tax)}


# ------------------------------------------------------------------ owner unchanged


def test_without_packs_the_released_taxonomy_is_unchanged(packs_env: pytest.MonkeyPatch) -> None:
    packs_env.delenv("JR_TAXONOMY_PACKS", raising=False)
    config.settings.get_settings()
    tax = T.load()
    assert tax is BASE
    assert tax.version == 3
    assert not {"hr_operations", "talent_acquisition", "ba_transition"} & set(tax.families)
    assert T.seed_rows(tax) == T.seed_rows(T.parse(T._yaml("taxonomy_v1.yaml")))


def test_hr_titles_stay_unclassified_for_the_owner() -> None:
    for title in ("HR Executive", "Talent Acquisition Specialist", "IT Recruiter"):
        assert families(title, BASE) == set()


def test_the_pack_does_not_change_any_engineering_classification() -> None:
    engineering = [title for title, expected in LABELLED if expected]
    assert len(engineering) > 50
    for title in engineering:
        assert families(title, HR) == families(title, BASE), title


# ------------------------------------------------------------------ configuration


def test_configured_packs_come_from_settings(packs_env: pytest.MonkeyPatch) -> None:
    packs_env.setenv("JR_TAXONOMY_PACKS", " HR, hr ")
    config.settings.get_settings()
    assert T.configured_packs() == ("hr",)
    assert T.load() is HR
<<<<<<< HEAD
    assert HR.version == 3 * T.PACK_VERSION_BASE + 3
=======
    assert HR.version == 3 * T.PACK_VERSION_BASE + 2
>>>>>>> 5e2bede51546ab4345697a84a7e60ffed571e60d


def test_unknown_pack_is_rejected(packs_env: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="unknown taxonomy pack"):
        T.parse_packs("hr,legal")
    packs_env.setenv("JR_TAXONOMY_PACKS", "legal")
    settings = config.settings.get_settings()  # does not raise: config check reports it
    assert T.configured_packs() == ()
    issues = errors(check_settings(settings))  # SaaS mode has errors of its own too
    assert "JR_TAXONOMY_PACKS" in [i.env_var for i in issues]


def test_known_pack_passes_the_config_check(packs_env: pytest.MonkeyPatch) -> None:
    packs_env.setenv("JR_TAXONOMY_PACKS", "hr")
    assert not [
        i for i in check_settings(config.settings.Settings()) if i.setting == "taxonomy_packs"
    ]


def test_pack_version_must_be_in_range() -> None:
    base = T._yaml("taxonomy_v1.yaml")
    with pytest.raises(ValueError, match="1 to 999"):
        T.merge(base, [{"version": 1000}])
    with pytest.raises(ValueError, match="1 to 999"):
        T.merge(base, [{"families": []}])


def test_a_pack_cannot_redefine_a_released_row() -> None:
    base = T._yaml("taxonomy_v1.yaml")
    clash = {"version": 1, "skills": [{"slug": "java", "name": "Java", "category": "language"}]}
    with pytest.raises(ValueError, match="duplicate skill java"):
        T.parse(T.merge(base, [clash]))


# ------------------------------------------------------------------ HR classification

HR_LABELLED: list[tuple[str, set[str]]] = [
    ("HR Executive", {"hr_operations"}),
    ("Executive - HR", {"hr_operations"}),
    ("Human Resource Executive", {"hr_operations"}),
    ("HR Operations Executive (Noida)", {"hr_operations"}),
    ("HR Coordinator", {"hr_operations"}),
    ("Associate - People Operations", {"hr_operations"}),
    ("Onboarding Specialist", {"hr_operations"}),
    ("HR Generalist", {"hr_generalist", "hr_operations"}),
    ("Talent Acquisition Specialist", {"talent_acquisition"}),
    ("Talent Acquisition Executive - Gurgaon", {"talent_acquisition"}),
    ("Recruiter", {"talent_acquisition"}),
    ("Recruitment Executive (Bulk Hiring)", {"talent_acquisition"}),
    ("Non IT Recruiter", {"talent_acquisition"}),
    ("IT Recruiter", {"it_recruiter", "talent_acquisition"}),
    ("Senior Technical Recruiter", {"it_recruiter", "talent_acquisition"}),
    ("HR Business Analyst", {"ba_transition"}),
    ("HR Operations Analyst", {"ba_transition"}),
    ("Associate Business Analyst", {"ba_transition"}),  # the longer phrase wins
    ("Business Analyst", {"ba_transition", "data_science"}),
    ("HR Manager", {"hr_management"}),
    ("Head of Talent Acquisition", {"hr_management"}),
    ("Talent Acquisition Manager", {"hr_management"}),
    ("HR Business Partner", {"hr_management"}),
    ("Sales Executive", set()),
    ("Java Developer", {"java_backend", "backend_engineering"}),
    # An engineering job on a recruiting team is not a recruiting job (Amazon, 2026-12-19).
    ("Software Dev Engineer I, Amazon University Talent Acquisition", set()),
    ("SDE I Intern, Amazon University Talent Acquisition", set()),
    ("SDE Intern (Talent Acquisition)", set()),
    ("Java Developer - HR Business Analyst Tools", {"java_backend", "backend_engineering"}),
    # ...while recruiting and HR roles that name engineering keep their family.
    ("GSS Tech Sourcing Recruiter, WWAS TA", {"talent_acquisition"}),
    ("Engineering Recruiter", {"it_recruiter", "talent_acquisition"}),
    ("Recruiter - Software Engineers", {"talent_acquisition"}),
    ("HR Business Partner, Engineering", {"hr_management"}),
]


@pytest.mark.parametrize(("title", "expected"), HR_LABELLED)
def test_hr_titles(title: str, expected: set[str]) -> None:
    assert families(title) == expected


def test_hr_skills_are_extracted_from_a_description() -> None:
    text = (
        "Requirements:\n- Hands-on with greytHR or Zoho People\n- Employee onboarding and "
        "exit formalities\n- Advanced Excel and MIS reporting\nNice to have: Boolean search"
    )
    hits = {h.skill: h.importance for h in T.extract_skills("HR Executive", text, HR)}
    assert {"greythr", "zoho_people", "onboarding", "exit_management", "ms_excel", "hr_mis"} <= set(
        hits
    )
    assert hits["boolean_search"] == "preferred"


def test_hr_titles_are_never_inferred_from_skills() -> None:
    """An engineering title full of HR words stays an engineering-only decision."""
    hits = T.extract_skills("Proposal Coordinator", "Requirements: onboarding, payroll, Excel", HR)
    assert T.classify("Proposal Coordinator", hits, HR) == []


# ------------------------------------------------------------------ matching end to end

CANDIDATE = m.Candidate(
    skills={s: m.SkillFact("primary", 2026) for s in (
        "onboarding", "exit_management", "hr_documentation", "greythr", "zoho_people",
        "full_cycle_recruitment", "sourcing", "boolean_search", "ms_excel", "hr_mis")},
    approved={
        "hr_operations": m.FamilyChoice(1, "junior", "mid"),
        "talent_acquisition": m.FamilyChoice(2, "junior", "mid"),
        "ba_transition": m.FamilyChoice(3, "junior", "junior"),
    },
    seniority="junior",
    experience_months=18,
)  # fmt: skip
WANTS = m.Wants(places=(m.Place("IN", priority=1),))


def posting(title: str, skills: dict[str, str]) -> m.Posting:
    return m.Posting(
        title=title,
        skills=skills,
        families=tuple(T.classify(title, [], HR)),
        experience_min=1,
        employment_type="Full-time",
        lifecycle="open_verified",
        first_seen_at=NOW - timedelta(days=1),
        offices=(m.Office("IN", "Noida"),),
        arrangement="onsite",
        pay=(
            m.Pay("base", "employer_disclosed", "INR", "year", Decimal(400_000), Decimal(600_000)),
        ),
    )


def test_an_hr_operations_job_matches_an_hr_candidate() -> None:
    p = posting("HR Executive", {"onboarding": "required", "greythr": "required",
                                 "ms_excel": "preferred", "payroll_inputs": "mentioned"})  # fmt: skip
    r = m.evaluate(HR, CANDIDATE, WANTS, p, NOW)
    assert r.eligibility == "eligible"
    assert r.primary_family == "hr_operations"
    assert r.components["role_alignment"] == 1.0
    assert r.relevance is not None and r.relevance >= 80


def test_a_manager_job_ranks_below_an_executive_job() -> None:
    skills = {"onboarding": "required", "hr_policy": "required", "ms_excel": "preferred"}
    executive = m.evaluate(HR, CANDIDATE, WANTS, posting("HR Executive", skills), NOW)
    manager = m.evaluate(HR, CANDIDATE, WANTS, posting("HR Manager", skills), NOW)
    assert manager.components["role_alignment"] == 0.0
    assert manager.rank_score < executive.rank_score


def test_an_engineering_job_does_not_match_an_hr_candidate() -> None:
    p = posting("Java Developer", {"java": "required", "spring_boot": "required"})
    r = m.evaluate(HR, CANDIDATE, WANTS, p, NOW)
    assert r.components["role_alignment"] == 0.0
    assert r.components["core_skills"] == 0.0


# ------------------------------------------------------------------ track priority


def _alignment(title: str, step: float) -> float | None:
    c = replace(CANDIDATE, priority_step=step)
    return m.evaluate(HR, c, WANTS, posting(title, {}), NOW).components["role_alignment"]


def test_priorities_do_not_rank_by_default() -> None:
    """The owner's install (step 0): every approved family counts the same, as before."""
    assert _alignment("HR Executive", 0.0) == 1.0
    assert _alignment("Talent Acquisition Specialist", 0.0) == 1.0
    assert _alignment("HR Business Analyst", 0.0) == 1.0


def test_track_priority_orders_hr_first() -> None:
    assert _alignment("HR Executive", 0.1) == 1.0
    assert _alignment("Talent Acquisition Specialist", 0.1) == pytest.approx(0.9)
    assert _alignment("HR Business Analyst", 0.1) == pytest.approx(0.8)
    hr = m.evaluate(HR, replace(CANDIDATE, priority_step=0.1), WANTS,
                    posting("HR Executive", {}), NOW)  # fmt: skip
    ta = m.evaluate(HR, replace(CANDIDATE, priority_step=0.1), WANTS,
                    posting("Talent Acquisition Specialist", {}), NOW)  # fmt: skip
    assert hr.rank_score > ta.rank_score


def test_priority_step_is_bounded() -> None:
    c = replace(CANDIDATE, approved={"ba_transition": m.FamilyChoice(9)}, priority_step=5.0)
    r = m.evaluate(HR, c, WANTS, posting("HR Business Analyst", {}), NOW)
    assert r.components["role_alignment"] == m.PRIORITY_FLOOR
    no_priority = replace(
        CANDIDATE, approved={"ba_transition": m.FamilyChoice()}, priority_step=0.2
    )
    r = m.evaluate(HR, no_priority, WANTS, posting("HR Business Analyst", {}), NOW)
    assert r.components["role_alignment"] == 1.0


def test_priority_step_setting_is_validated(packs_env: pytest.MonkeyPatch) -> None:
    packs_env.setenv("JR_ROLE_PRIORITY_STEP", "0.5")
    with pytest.raises(ValidationError):
        config.settings.Settings()
    packs_env.setenv("JR_ROLE_PRIORITY_STEP", "0.1")
    assert config.settings.Settings().role_priority_step == 0.1


# ------------------------------------------------------------------ unmapped titles


def _unmapped(require: bool) -> m.Result:
    c = replace(CANDIDATE, require_family=require)
    p = replace(posting("Senior Software Engineer, Treasury", {}), experience_min=3)
    return m.evaluate(HR, c, WANTS, p, NOW)


def test_unmapped_titles_stay_unknown_by_default() -> None:
    r = _unmapped(False)
    assert r.components["role_alignment"] is None
    assert "role.unmapped" not in {x.key for x in r.reasons}


def test_required_family_makes_unmapped_titles_weak() -> None:
    r = _unmapped(True)
    assert r.components["role_alignment"] == 0.0
    assert r.band == "weak"
    assert "role.unmapped" in {x.key for x in r.reasons}
    fit = m.evaluate(HR, replace(CANDIDATE, require_family=True), WANTS,
                     posting("Talent Acquisition Specialist", {}), NOW)  # fmt: skip
    assert fit.rank_score > r.rank_score
    assert m.render(next(x for x in r.reasons if x.key == "role.unmapped"))


def test_required_family_needs_approved_families() -> None:
    c = replace(CANDIDATE, approved={}, require_family=True)
    r = m.evaluate(HR, c, WANTS, posting("Proposal Coordinator", {}), NOW)
    assert r.components["role_alignment"] is None


# ------------------------------------------------------------------ role gate, experience cap


def test_the_pack_covers_roles_close_to_an_hr_resume() -> None:
    assert families("Training Coordinator") == {"learning_development"}
    assert families("Payroll Executive") == {"payroll_compensation"}
    assert families("Admin Executive") == {"hr_admin"}
    assert families("HR Intern") == {"hr_operations"}
    assert families("HR Management Trainee") == {"hr_operations"}


def test_gate_and_cap_are_absent_by_default() -> None:
    p = posting("Senior Software Engineer, Treasury", {})
    r = m.evaluate(HR, CANDIDATE, WANTS, replace(p, experience_min=8), NOW)
    assert "role" not in r.rules and "experience" not in r.rules


def test_role_gate_makes_titles_outside_the_families_ineligible() -> None:
    c = replace(CANDIDATE, family_gate=True)
    outside = m.evaluate(HR, c, WANTS, posting("Senior Software Engineer, Treasury", {}), NOW)
    assert outside.rules["role"] == "fail" and outside.eligibility == "ineligible"
    assert m.render(next(x for x in outside.reasons if x.key == "eligibility.role.outside"))
    java = m.evaluate(HR, c, WANTS, posting("Java Developer", {}), NOW)
    assert java.eligibility == "ineligible"
    inside = m.evaluate(HR, c, WANTS, posting("Talent Acquisition Specialist", {}), NOW)
    assert inside.rules["role"] == "pass" and inside.eligibility == "eligible"
    # A child of an approved family passes too (IT recruiter under talent acquisition).
    child = m.evaluate(HR, c, WANTS, posting("IT Recruiter", {}), NOW)
    assert child.rules["role"] == "pass"


def test_role_gate_waits_for_approved_families() -> None:
    c = replace(CANDIDATE, approved={}, family_gate=True)
    r = m.evaluate(HR, c, WANTS, posting("Senior Software Engineer", {}), NOW)
    assert "role" not in r.rules


def test_title_check_before_storing() -> None:
    c = replace(CANDIDATE, family_gate=True)
    assert m.title_in_families(HR, c, "HR Executive")
    assert m.title_in_families(HR, c, "Technical Recruiter")
    assert not m.title_in_families(HR, c, "Senior Software Engineer")
    assert not m.title_in_families(HR, c, "Staff Data Scientist")
<<<<<<< HEAD
    assert not m.title_in_families(
        HR, c, "Software Dev Engineer I, Amazon University Talent Acquisition"
    )
=======
>>>>>>> 5e2bede51546ab4345697a84a7e60ffed571e60d


def test_experience_cap() -> None:
    c = replace(CANDIDATE, max_required_years=2)
    base = posting("HR Executive", {})
    over = m.evaluate(HR, c, WANTS, replace(base, experience_min=3), NOW)
    assert over.rules["experience"] == "fail" and over.eligibility == "ineligible"
    assert m.render(next(x for x in over.reasons if x.key == "eligibility.experience.too_many"))
    assert (
        m.evaluate(HR, c, WANTS, replace(base, experience_min=2), NOW).rules["experience"] == "pass"
    )
    assert m.evaluate(HR, c, WANTS, replace(base, experience_min=0), NOW).eligibility == "eligible"
    unknown = m.evaluate(HR, c, WANTS, replace(base, experience_min=None), NOW)
    assert unknown.rules["experience"] == "unknown" and unknown.eligibility == "eligible"


def test_gate_settings_are_validated(packs_env: pytest.MonkeyPatch) -> None:
    s = config.settings.Settings()
    assert s.role_family_gate is False and s.experience_max_years is None
    packs_env.setenv("JR_ROLE_FAMILY_GATE", "true")
    packs_env.setenv("JR_EXPERIENCE_MAX_YEARS", "2")
    s = config.settings.Settings()
    assert s.role_family_gate is True and s.experience_max_years == 2
    packs_env.setenv("JR_EXPERIENCE_MAX_YEARS", "-1")
    with pytest.raises(ValidationError):
        config.settings.Settings()
