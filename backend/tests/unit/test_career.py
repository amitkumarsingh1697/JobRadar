"""Career profile rules (M3.3a; domain/career.py, CANONICAL §11, RESUME_INTELLIGENCE §6)."""

from __future__ import annotations

from datetime import date

import pytest

from jobradar.domain import career
from jobradar.domain import resume as resume_domain
from tests.fixtures.resumes import golden_set


@pytest.mark.parametrize(
    ("name", "slug"),
    [("Spring Boot", "spring_boot"), ("springboot", "spring_boot"), ("K8s", "kubernetes"),
     ("  java ", "java"), ("Haskell-ish", None), ("", None)],
)  # fmt: skip
def test_skill_for(name: str, slug: str | None) -> None:
    found = career.skill_for(name)
    assert (found.slug if found else None) == slug


def test_facts_from_a_golden_resume() -> None:
    g = next(x for x in golden_set() if x.fmt == "text")
    result = resume_domain.extract(g.text, today=date(2026, 12, 1)).to_json()
    d = career.facts_from_extraction(result)
    assert {s["slug"] for s in d.skills} == g.skills
    assert all(0 < s["confidence"] <= 1 and s["tier"] in ("primary", "secondary")
               for s in d.skills)  # fmt: skip
    assert len(d.experience) == len([e for e in g.entries if e.dated])
    assert all(isinstance(e["start_month"], date) and e["start_month"].day == 1
               for e in d.experience)  # fmt: skip
    value, conf = d.header["total_experience_months"]
    assert abs(value - g.total_months) <= 6 and 0 < conf <= 1
    assert d.education and d.education[0]["degree"]


def test_facts_ignore_unknown_and_invalid_values() -> None:
    d = career.facts_from_extraction({
        "skills": [{"skill": "not_a_skill", "confidence": 0.9}],
        "seniority": {"value": "wizard", "confidence": 0.7, "evidence": ""},
        "leadership_level": {"value": "tech_lead", "confidence": 0.7, "evidence": ""},
        "current_title": {"value": "", "confidence": 0.9, "evidence": ""},
        "certifications": [{"value": "", "confidence": 0.8}],
    })  # fmt: skip
    assert d.skills == [] and d.certifications == []
    assert d.header == {"leadership_level": ("tech_lead", 0.7)}


def test_entry_key_ignores_case_and_spacing() -> None:
    a = {"employer_name": "Acme  Corp", "title": "Senior Engineer", "start_month": date(2020, 3, 1)}
    b = {"employer_name": "acme corp", "title": "senior engineer", "start_month": date(2020, 7, 1)}
    c = {**b, "start_month": date(2021, 1, 1)}
    assert career.entry_key("experience", a) == career.entry_key("experience", b)
    assert career.entry_key("experience", a) != career.entry_key("experience", c)
    assert career.entry_key("certifications", {"name": "CKA"}) == career.entry_key(
        "certifications", {"name": "cka"})  # fmt: skip


def test_can_confirm() -> None:
    assert career.can_confirm(total_experience_months=None, experience_entries=0,
                              verified_skills=0) == [
        "Add at least one job or your total experience.", "Confirm at least 3 skills."]  # fmt: skip
    assert career.can_confirm(total_experience_months=60, experience_entries=0,
                              verified_skills=3) == []  # fmt: skip


@pytest.mark.parametrize(
    ("provenance", "confidence", "ok"),
    [("user_entered", None, True), ("user_confirmed", 0.1, True),
     ("resume_extracted", 0.7, True), ("resume_extracted", 0.69, False),
     ("resume_extracted", None, False), ("ai_inferred", 0.8, True), ("unknown", 1.0, False)],
)  # fmt: skip
def test_usable(provenance: str, confidence: float | None, ok: bool) -> None:
    assert career.usable(provenance, confidence) is ok


def test_clean_links() -> None:  # M4.6b
    from jobradar.domain.career import LinkError, clean_links

    assert clean_links([{"url": "linkedin.com/in/x", "label": "  "}]) == [
        {"label": "LinkedIn", "url": "https://linkedin.com/in/x"}
    ]
    assert (
        clean_links([{"url": "https://a.example/p", "label": "My  site"}])[0]["label"] == "My site"
    )
    for bad in ("", "javascript:alert(1)", "https://u:p@x.com", "notaurl", "https://" + "a" * 300):
        with pytest.raises(LinkError):
            clean_links([{"url": bad}])
    with pytest.raises(LinkError):
        clean_links([{"url": "https://x.com", "label": "y" * 41}])
