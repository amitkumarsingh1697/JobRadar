"""Role taxonomy, job classification and skill extraction (ROLE_TAXONOMY, EB-035)."""

from __future__ import annotations

import copy
from typing import Any

import pytest
import yaml

from jobradar.domain import taxonomy as T

# Labelled titles: the families a reviewer expects (parents included). Real-world shapes:
# seniority words, separators, locations, team names, abbreviations.
LABELLED: list[tuple[str, set[str]]] = [
    ("Senior Java Developer", {"java_backend", "backend_engineering"}),
    ("Sr. Java Engineer - Bangalore", {"java_backend", "backend_engineering"}),
    ("Java Backend Developer (Spring Boot)", {"java_backend", "backend_engineering"}),
    ("Backend Engineer", {"backend_engineering"}),
    ("Senior Backend Engineer, Payments", {"backend_engineering"}),
    ("Software Engineer, Backend", {"backend_engineering"}),
    ("Senior Software Engineer - Backend (Java)", {"java_backend", "backend_engineering"}),
    ("Backend Developer", {"backend_engineering"}),
    ("Full Stack Engineer", {"full_stack"}),
    ("Senior Full-Stack Developer (React/Node)", {"full_stack"}),
    ("Fullstack Software Engineer", {"full_stack"}),
    ("Frontend Engineer", {"frontend"}),
    ("Senior Front End Developer", {"frontend"}),
    ("React Developer", {"frontend"}),
    ("Product Engineer", {"product_engineering", "full_stack"}),
    ("Tech Lead", {"tech_lead"}),
    ("Technical Lead - Java", {"tech_lead"}),
    ("Lead Software Engineer", {"tech_lead"}),
    ("Engineering Lead, Platform", {"tech_lead"}),
    ("Staff Engineer", {"staff_principal"}),
    ("Staff Software Engineer, Infrastructure", {"staff_principal"}),
    ("Principal Engineer", {"staff_principal"}),
    ("Senior Staff Software Engineer", {"staff_principal"}),
    ("Principal Software Engineer - Java", {"staff_principal"}),
    ("iOS Engineer", {"mobile"}),
    ("Senior Android Developer", {"mobile"}),
    ("Engineering Manager", {"engineering_manager"}),
    ("Senior Engineering Manager, Growth", {"engineering_manager"}),
    ("Software Development Manager", {"engineering_manager"}),
    ("Manager, Software Engineering", {"engineering_manager"}),
    ("Director of Engineering", {"eng_director"}),
    ("Head of Engineering", {"eng_director"}),
    ("VP Engineering", {"eng_director"}),
    ("AI Engineer", {"ai_engineering"}),
    ("Applied AI Engineer", {"ai_engineering"}),
    ("Senior GenAI Engineer", {"ai_engineering"}),
    ("Generative AI Engineer", {"ai_engineering"}),
    ("Agentic AI Engineer", {"ai_engineering"}),
    ("LLM Engineer", {"llm_engineering", "ai_engineering"}),
    ("ML Platform Engineer", {"ai_platform", "ai_engineering"}),
    ("MLOps Engineer", {"ai_platform", "ai_engineering"}),
    ("Machine Learning Engineer", {"ml_engineering"}),
    ("Senior ML Engineer", {"ml_engineering"}),
    ("Data Engineer", {"data_engineering"}),
    ("Senior Analytics Engineer", {"data_engineering"}),
    ("Data Platform Engineer", {"data_engineering"}),
    ("Data Scientist", {"data_science"}),
    ("Cloud Engineer", {"cloud_engineering"}),
    ("AWS Engineer", {"cloud_engineering"}),
    ("DevOps Engineer", {"devops_sre"}),
    ("Site Reliability Engineer", {"devops_sre"}),
    ("Senior SRE", {"devops_sre"}),
    ("Platform Engineer", {"devops_sre"}),
    ("Solutions Architect", {"solutions_architect"}),
    ("Cloud Solutions Architect", {"solutions_architect"}),
    ("Software Architect", {"software_architect"}),
    ("Enterprise Architect", {"software_architect"}),
    ("QA Engineer", {"qa_sdet"}),
    ("SDET II", {"qa_sdet"}),
    ("Test Automation Engineer", {"qa_sdet"}),
    ("Security Engineer", {"security_engineering"}),
    ("Application Security Engineer", {"security_engineering"}),
    # No family: outside engineering, or a title that names no specialization.
    ("Sales Engineer", set()),
    ("Customer Success Engineer", set()),
    ("Account Executive", set()),
    ("Recruiter", set()),
    ("Product Manager", set()),
    ("Software Engineer", set()),
    ("Senior Software Engineer", set()),
    ("Mechanical Engineer", set()),
    # From the Mac's real postings (8 Dec 2026), wrong in taxonomy v1.
    ("Internal Audit Intern", set()),
    ("New Business Enterprise Account Executive (Public Sector)", set()),
    ("People Systems Engineer", set()),
    ("Java Backend Engineer", {"java_backend", "backend_engineering"}),
    ("Senior Security Engineer, Network & Zero Trust", {"security_engineering"}),
    ("Staff+ Software Engineer, Inference Velocity", {"staff_principal"}),
]


def test_labelled_titles_meet_the_accuracy_targets() -> None:
    """Precision ≥ 0.92 and recall ≥ 0.85 over (title, family) pairs (ROLE_TAXONOMY §5)."""
    tp = fp = fn = 0
    wrong: list[str] = []
    for title, expected in LABELLED:
        got = {m.family for m in T.classify(title)}
        tp += len(got & expected)
        fp += len(got - expected)
        fn += len(expected - got)
        if got != expected:
            wrong.append(f"{title}: got {sorted(got)}, expected {sorted(expected)}")
    precision = tp / (tp + fp)
    recall = tp / (tp + fn)
    assert precision >= 0.92 and recall >= 0.85, "\n".join(wrong)


def test_release_taxonomy_is_valid_and_covers_the_owner_families() -> None:
    tax = T.load()
    assert tax.version == 3
    # DEC-04.1: full-stack, EM, staff/principal, AI/ML and agentic-AI families exist.
    for slug in ("full_stack", "engineering_manager", "staff_principal", "ai_engineering",
                 "llm_engineering", "ml_engineering", "java_backend", "tech_lead"):  # fmt: skip
        assert slug in tax.families
    assert tax.ancestors("llm_engineering") == ["ai_engineering"]
    assert tax.families["engineering_manager"].leadership == "required"


def test_seed_rows_are_consistent() -> None:
    rows = T.seed_rows()
    family_ids = {r["id"] for r in rows["role_family"]}
    skill_ids = {r["id"] for r in rows["skill"]}
    assert len(family_ids) == len(rows["role_family"])
    seen: set[Any] = set()
    for r in rows["role_family"]:  # parents come first
        assert r["parent_id"] is None or r["parent_id"] in seen
        seen.add(r["id"])
    seen = set()
    for r in rows["skill"]:
        assert r["parent_id"] is None or r["parent_id"] in seen
        seen.add(r["id"])
    assert all(r["role_family_id"] in family_ids for r in rows["role_title"])
    assert all(r["skill_id"] in skill_ids for r in rows["role_family_skill"])
    assert all(r["skill_a"] < r["skill_b"] for r in rows["skill_equivalence"])
    aliases = [r["alias_normalized"] for r in rows["skill_alias"]]
    assert len(aliases) == len(set(aliases))
    assert T.entity_id("family", "java_backend") == T.entity_id("family", "java_backend")


def _doc() -> dict[str, Any]:
    from importlib import resources

    text = resources.files("jobradar.domain").joinpath("taxonomy_v1.yaml").read_text("utf-8")
    return copy.deepcopy(yaml.safe_load(text))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d.update(version=0), "version"),
        (lambda d: d["skills"].append(dict(d["skills"][0])), "duplicate skill"),
        (
            lambda d: d["skills"].append(
                {"slug": "x", "name": "X", "category": "c", "parent": "nope"}
            ),
            "unknown parent",
        ),
        (
            lambda d: d["skills"].append({"slug": "x", "name": "Java", "category": "c"}),
            "names both",
        ),
        (lambda d: d["families"][0].update(category="nope"), "unknown category"),
        (lambda d: d["families"][0].update(leadership="sometimes"), "leadership"),
        (lambda d: d["families"][0]["skills"].update(required=["nope"]), "unknown skill"),
        (lambda d: d["families"][1].update(parent="nope"), "unknown parent"),
        (lambda d: d["equivalences"].append(["aws", "gcp", 1.5]), "strength"),
        (
            lambda d: d["families"][0]["titles"]["synonym"].append("Backend Engineer"),
            "duplicate title",
        ),
    ],
)
def test_invalid_taxonomies_are_refused(change: Any, message: str) -> None:
    doc = _doc()
    change(doc)
    with pytest.raises(ValueError, match=message):
        T.parse(doc)


def test_excluded_title_maps_to_nothing_even_with_matching_skills() -> None:
    skills = T.extract_skills("Sales Engineer", "Requirements:\nJava, Spring Boot, Kafka")
    assert T.classify("Sales Engineer", skills) == []


def test_business_development_is_not_engineering_management() -> None:  # v3, M3.4g
    assert T.classify("Enterprise Business Development Manager, India") == []
    assert T.classify("Sales Development Manager") == []
    assert {m.family for m in T.classify("Software Development Manager")} == {"engineering_manager"}
    assert T.load().version == 3


def test_longer_phrase_of_another_family_wins() -> None:
    assert {m.family for m in T.classify("Senior ML Platform Engineer")} == {
        "ai_platform",
        "ai_engineering",
    }
    assert {m.family for m in T.classify("JavaScript Developer")} == {"frontend"}


def test_exact_and_synonym_confidence() -> None:
    exact = T.classify("Senior Data Engineer - Remote")
    assert [(m.family, m.method, m.confidence) for m in exact] == [
        ("data_engineering", "title_exact", 0.95)
    ]
    partial = T.classify("Data Engineer, Growth Analytics")
    assert [(m.family, m.method, m.confidence) for m in partial] == [
        ("data_engineering", "title_synonym", 0.8)
    ]


def test_skills_fallback_only_when_the_title_names_no_family() -> None:
    desc = "Requirements:\nJava, Spring Boot and microservices\nPeople management"
    skills = T.extract_skills("Software Engineer", desc)
    families = {m.family: m for m in T.classify("Software Engineer", skills)}
    assert set(families) == {"java_backend", "backend_engineering"}
    assert families["java_backend"].method == "skills"
    assert families["java_backend"].confidence == 0.6
    # Leadership is never inferred from a skills list (ROLE_TAXONOMY §4).
    assert "engineering_manager" not in families
    # A title that names a family ignores the skills.
    assert {m.family for m in T.classify("Data Engineer", skills)} == {"data_engineering"}


def test_skills_never_classify_non_engineering_titles_or_levels() -> None:
    desc = (
        "Requirements:\nPython, LLMs, RAG, LangChain, embeddings, AWS, Kubernetes, Terraform\n"
        "System design and microservices, mentoring"
    )
    for title in ("Internal Audit Intern", "Account Executive", "Senior Recruiter"):
        assert T.classify(title, T.extract_skills(title, desc)) == []
    families = {
        m.family for m in T.classify("Software Engineer, Payin", T.extract_skills("x", desc))
    }
    assert families
    assert families.isdisjoint(
        {"tech_lead", "staff_principal", "software_architect", "solutions_architect",
         "engineering_manager"}
    )  # fmt: skip
    # At most two families from a skills list (each may bring its parent).
    tax = T.load()
    leaves = {f for f in families if not any(f in tax.ancestors(o) for o in families)}
    assert len(leaves) <= T.SKILLS_FALLBACK_MAX


def test_family_exclusion_drops_the_family() -> None:
    skills = T.extract_skills("Developer", "Requirements:\nJava and Spring Boot and Hibernate")
    assert "java_backend" in {m.family for m in T.classify("Developer", skills)}
    assert T.classify("JavaScript Platform Developer", skills) == []


def test_extract_skills_sections_and_evidence() -> None:
    desc = (
        "About us\nWe use Kubernetes everywhere.\n"
        "What you'll bring:\nJava and Spring Boot\nExperience with PostgreSQL\n"
        "AWS is a plus\n"
        "Nice to have\nTerraform\n"
        "Benefits\nReact training budget\n"
        "Requirements\nGo to market with us\n"
    )
    hits = {h.skill: h for h in T.extract_skills("Senior Backend Engineer (Kotlin)", desc)}
    assert {k: h.importance for k, h in hits.items()} == {
        "kotlin": "required",  # from the title
        "java": "required",
        "spring_boot": "required",
        "postgresql": "required",
        "aws": "preferred",
        "terraform": "preferred",
        "kubernetes": "mentioned",
        "react": "mentioned",
    }
    assert "spring" not in hits  # "Spring Boot" is one skill
    assert "go" not in hits  # the bare word "go" is never the language
    assert hits["aws"].evidence == "AWS is a plus"
    long = T.extract_skills("x", "Python " + "word " * 200)
    assert len(long[0].evidence) == 300


def test_aliases_and_symbols() -> None:
    hits = {h.skill for h in T.extract_skills("x", "k8s, golang, C++, C#, .NET, node.js, Postgres")}
    assert hits == {"kubernetes", "go", "cpp", "csharp", "dotnet", "nodejs", "postgresql"}
    assert T.extract_skills("x", None) == []


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Senior Java Developer", "senior"),
        ("Sr. Software Engineer", "senior"),
        ("Staff Engineer", "staff"),
        ("Senior Staff Engineer", "staff"),
        ("Principal Engineer", "principal"),
        ("Lead Software Engineer", "lead"),
        ("Engineering Manager", "manager"),
        ("Senior Engineering Manager", "senior_manager"),
        ("Director of Engineering", "director"),
        ("Head of Engineering", "director"),
        ("VP Engineering", "executive"),
        ("Software Engineer II", "mid"),
        ("Junior Developer", "junior"),
        ("Software Engineering Intern", "intern"),
        ("Backend Engineer", None),
    ],
)
def test_seniority(title: str, level: str | None) -> None:
    assert T.seniority(title) == level
