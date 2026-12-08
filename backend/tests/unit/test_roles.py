"""Role family suggestions and search strategy (M3.3b; ROLE_TAXONOMY §4, §6)."""

from __future__ import annotations

from datetime import date

from jobradar.domain import roles
from jobradar.domain import taxonomy as tax

T = tax.load()
TODAY = date(2026, 12, 1)
JAVA = frozenset({"java", "spring_boot", "spring", "kafka", "microservices", "sql", "rest_api",
                  "hibernate", "aws", "docker"})  # fmt: skip


def cand(*jobs: roles.Job, skills: frozenset[str] = JAVA, lead: str | None = None,
         seniority: str | None = "senior") -> roles.Candidate:  # fmt: skip
    return roles.Candidate(skills, frozenset({"java", "spring_boot"}), jobs, lead, seniority, TODAY)


def test_java_backend_from_titles_skills_and_years() -> None:
    c = cand(roles.Job("Senior Java Developer", date(2020, 1, 1), None, True),
             roles.Job("Backend Engineer", date(2016, 6, 1), date(2019, 12, 1)))  # fmt: skip
    found = {s.family: s for s in roles.suggest(c, T)}
    assert "java_backend" in found
    s = found["java_backend"]
    assert s.score >= 80
    kinds = {r["kind"] for r in s.reasons}
    assert kinds == {"skills", "titles", "experience"}
    assert s.seniority_min == "senior" and s.seniority_max == "staff"
    # The parent is dropped when its more specific child scores >= 70.
    assert "backend_engineering" not in found
    assert len(found) <= roles.MAX_SUGGESTIONS


def test_skills_alone_do_not_reach_the_threshold() -> None:
    assert roles.suggest(cand(), T) == []


def test_title_only_and_leadership_rules() -> None:
    lead = cand(roles.Job("Tech Lead", date(2022, 1, 1), None, True), lead="tech_lead")
    found = {s.family for s in roles.suggest(lead, T)}
    assert "tech_lead" in found
    assert "engineering_manager" not in found  # people management not evidenced
    em = roles.score(lead, T.families["engineering_manager"], T)
    assert any("people management" in c for c in em.cautions)
    mgr = cand(roles.Job("Engineering Manager", date(2021, 1, 1), None, True),
               skills=frozenset({"people_management", "hiring", "mentoring", "system_design"}),
               lead="people_manager", seniority="manager")  # fmt: skip
    found = {s.family for s in roles.suggest(mgr, T)}
    assert "engineering_manager" in found
    no_title = cand(lead="people_manager",
                    skills=frozenset({"people_management", "hiring", "mentoring"}))  # fmt: skip
    assert "engineering_manager" not in {s.family for s in roles.suggest(no_title, T)}


def test_old_titles_count_for_years_not_for_titles() -> None:
    old = cand(roles.Job("Java Developer", date(2012, 1, 1), date(2018, 1, 1)))
    s = roles.score(old, T.families["java_backend"], T)
    assert not any(r["kind"] == "titles" for r in s.reasons)
    assert any(r["kind"] == "experience" for r in s.reasons)


def test_equivalent_and_child_skills_count() -> None:
    kotlin = frozenset({"kotlin", "spring_boot"})
    s = roles.score(cand(skills=kotlin), T.families["java_backend"], T)
    skills = next(r for r in s.reasons if r["kind"] == "skills")
    assert "java" in skills["evidence"]  # kotlin is equivalent to java (0.7)
    assert "spring" in skills["evidence"]  # spring_boot implies spring


def test_strategy() -> None:
    s = roles.strategy(
        "java_backend", primary_skills=frozenset({"java", "spring_boot", "python"}),
        skills=JAVA, seniority_min="senior", seniority_max="staff",
        custom_titles=["Platform Engineer (JVM)"], excluded_titles=["Sales Engineer"],
        rejected_families=["frontend"], t=T,
    )  # fmt: skip
    assert s.primary_titles and all(isinstance(x, str) for x in s.primary_titles)
    assert "Platform Engineer (JVM)" in s.alternative_titles
    assert s.skill_keywords == ["java", "spring_boot"]  # python is not a family skill
    assert "spring_boot" in s.framework_keywords
    assert s.seniority_variants == ["senior", "sr", "staff"]
    assert "Sales Engineer" in s.excluded_titles
    assert T.families["frontend"].name in s.excluded_titles
