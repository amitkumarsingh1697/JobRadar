"""Role families for a candidate: suggestions and search strategy (ROLE_TAXONOMY §4, §6).

Pure functions over the taxonomy and a :class:`Candidate` summary of the profile.

Score per family (0–100), the weighted mean of the parts that apply:

* **skills** (0.45): weighted overlap of the profile's usable skills with the family's
  required (weight 1.0) and common (0.6) skills. A skill counts when the profile has it,
  a child of it (``spring_boot`` counts for ``spring``), or an equivalent from the
  taxonomy at the equivalence weight (``kotlin`` for ``java`` at 0.7).
* **titles** (0.30): the best classification confidence of a job title held in the
  last five years that maps to the family or one of its children.
* **years** (0.15): years in jobs of the family; two years or more is a full fit. The
  taxonomy has no typical-years band per family yet, so this is a floor, not a band.
* **leadership** (0.10, only for families that expect it): people management fits fully,
  tech lead half; for ``optional`` any lead or mentor evidence fits fully.

Rules: suggest at ≥ 55, at most 6. A family whose child scores ≥ 70 is dropped for the
child. ``title_only`` families (tech lead, staff, architects, managers) need a title
that maps to them; families that **require** leadership are never suggested without
people-management evidence. Reasons and cautions are facts, not prose.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

from jobradar.domain import taxonomy as tax

SUGGEST_AT = 55.0
PREFER_CHILD_AT = 70.0
MAX_SUGGESTIONS = 6
RECENT_YEARS = 5
FULL_YEARS = 2.0
WEIGHTS = {"skills": 0.45, "titles": 0.30, "years": 0.15, "leadership": 0.10}
IMPORTANCE = {"required": 1.0, "common": 0.6}
LEVELS = ("intern", "junior", "mid", "senior", "staff", "principal", "lead", "manager",
          "senior_manager", "director", "executive")  # fmt: skip
# The individual-contributor ladder, for a default seniority range.
LADDER = ("intern", "junior", "mid", "senior", "staff", "principal")
LEVEL_TOKENS = {
    "intern": ("intern",), "junior": ("junior", "associate"), "mid": ("",),
    "senior": ("senior", "sr"), "staff": ("staff",), "principal": ("principal",),
    "lead": ("lead",), "manager": ("manager",), "senior_manager": ("senior manager",),
    "director": ("director", "head of"), "executive": ("vp", "cto"),
}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Job:
    title: str
    start: date | None
    end: date | None  # None and current: today
    current: bool = False


@dataclass(frozen=True, slots=True)
class Candidate:
    skills: frozenset[str]  # usable skill slugs
    primary: frozenset[str]  # primary skill slugs among them
    jobs: tuple[Job, ...]
    leadership: str | None  # LEADERSHIP_LEVELS or None
    seniority: str | None
    today: date


@dataclass(slots=True)
class Suggestion:
    family: str
    score: float
    reasons: list[dict[str, Any]] = field(default_factory=list)
    cautions: list[str] = field(default_factory=list)
    seniority_min: str | None = None
    seniority_max: str | None = None


def _months(job: Job, today: date) -> int:
    if job.start is None:
        return 0
    end = today if job.current or job.end is None else job.end
    return max(0, (end.year - job.start.year) * 12 + end.month - job.start.month + 1)


def _family_set(t: tax.Taxonomy, slug: str) -> set[str]:
    """The family and its descendants."""
    out = {slug}
    changed = True
    while changed:
        changed = False
        for f in t.families.values():
            if f.parent in out and f.slug not in out:
                out.add(f.slug)
                changed = True
    return out


def _has(t: tax.Taxonomy, skills: frozenset[str], wanted: str) -> float:
    """How far the profile covers one skill: 1, an equivalent's weight, or 0."""
    if wanted in skills:
        return 1.0
    for s in skills:  # a child skill implies its parent
        parent = t.skills[s].parent if s in t.skills else None
        while parent is not None:
            if parent == wanted:
                return 1.0
            parent = t.skills[parent].parent if parent in t.skills else None
    best = 0.0
    for a, b, w in t.equivalences:
        if (a == wanted and b in skills) or (b == wanted and a in skills):
            best = max(best, w)
    return best


def _range(c: Candidate) -> tuple[str | None, str | None]:
    if c.seniority in LADDER:
        i = LADDER.index(c.seniority)
        return c.seniority, LADDER[min(i + 1, len(LADDER) - 1)]
    return (c.seniority, c.seniority) if c.seniority else (None, None)


def score(c: Candidate, family: tax.Family, t: tax.Taxonomy) -> Suggestion:
    """The score, reasons and cautions of one family (ROLE_TAXONOMY §4)."""
    parts: list[tuple[float, float]] = []
    reasons: list[dict[str, Any]] = []
    cautions: list[str] = []
    core = {s: IMPORTANCE[i] for s, i in family.skills.items() if i in IMPORTANCE}
    if core:
        got = {s: _has(t, c.skills, s) for s in core}
        fit = sum(core[s] * got[s] for s in core) / sum(core.values())
        parts.append((fit, WEIGHTS["skills"]))
        matched = sorted(s for s, v in got.items() if v > 0)
        if matched:
            reasons.append({
                "kind": "skills",
                "text": f"{len(matched)} of {len(core)} core skills for this family are on "
                        "your profile",
                "evidence": matched,
            })  # fmt: skip
        missing = sorted(s for s in family.required if got.get(s, 0) == 0)
        if missing:
            cautions.append("Missing required skills: " + ", ".join(missing))
    members = _family_set(t, family.slug)
    title_fit, months, titles = 0.0, 0, []
    cutoff = date(c.today.year - RECENT_YEARS, c.today.month, 1)
    for job in c.jobs:
        hits = [m for m in tax.classify(job.title, None, t) if m.family in members]
        if not hits:
            continue
        months += _months(job, c.today)
        recent = job.current or job.end is None or job.end >= cutoff
        if recent:
            title_fit = max(title_fit, *(m.confidence for m in hits))
            titles.append(job.title)
    parts.append((title_fit, WEIGHTS["titles"]))
    if titles:
        reasons.append({"kind": "titles", "text": "Your recent titles map to this family",
                        "evidence": titles[:5]})  # fmt: skip
    years = months / 12
    parts.append((min(1.0, years / FULL_YEARS), WEIGHTS["years"]))
    if months:
        reasons.append({"kind": "experience",
                        "text": f"{years:.1f} years in jobs of this family"})  # fmt: skip
    lead = c.leadership or "none"
    if family.leadership in ("required", "optional"):
        if family.leadership == "required":
            fit = {"people_manager": 1.0, "manager_of_managers": 1.0, "tech_lead": 0.5}.get(lead, 0)
        else:
            fit = 1.0 if lead != "none" else 0.0
        parts.append((fit, WEIGHTS["leadership"]))
        if lead != "none":
            reasons.append({"kind": "leadership", "text": f"Leadership on your profile: {lead}"})
        if family.leadership == "required" and lead not in ("people_manager",
                                                             "manager_of_managers"):  # fmt: skip
            cautions.append("This family asks for people management (reports, hiring, "
                            "reviews); your profile does not show it")  # fmt: skip
    total = 100 * sum(v * w for v, w in parts) / sum(w for _, w in parts)
    low, high = _range(c)
    return Suggestion(family.slug, round(total, 1), reasons, cautions, low, high)


def suggest(c: Candidate, t: tax.Taxonomy | None = None) -> list[Suggestion]:
    """Up to six families worth suggesting, best first."""
    t = t or tax.load()
    scored = {slug: score(c, f, t) for slug, f in t.families.items()}
    keep: list[Suggestion] = []
    for slug, s in scored.items():
        f = t.families[slug]
        if s.score < SUGGEST_AT:
            continue
        if f.title_only and not any(r["kind"] == "titles" for r in s.reasons):
            continue
        if f.leadership == "required" and (c.leadership or "none") not in (
            "people_manager",
            "manager_of_managers",
        ):
            continue
        children = [x for x in t.families.values() if x.parent == slug]
        if any(scored[ch.slug].score >= PREFER_CHILD_AT for ch in children):
            continue  # the more specific family says it better
        keep.append(s)
    keep.sort(key=lambda s: (-s.score, s.family))
    return keep[:MAX_SUGGESTIONS]


@dataclass(frozen=True, slots=True)
class Strategy:
    family: str
    primary_titles: list[str]
    alternative_titles: list[str]
    skill_keywords: list[str]
    framework_keywords: list[str]
    seniority_variants: list[str]
    excluded_titles: list[str]


def strategy(
    family_slug: str,
    *,
    primary_skills: frozenset[str],
    skills: frozenset[str],
    seniority_min: str | None,
    seniority_max: str | None,
    custom_titles: list[str],
    excluded_titles: list[str],
    rejected_families: list[str],
    t: tax.Taxonomy | None = None,
) -> Strategy:
    """What makes a job a candidate for this family for this user (ROLE_TAXONOMY §6)."""
    t = t or tax.load()
    f = t.families[family_slug]
    canonical = [x.title for x in f.titles if x.kind == "canonical"]
    synonyms = [x.title for x in f.titles if x.kind == "synonym"]
    children = [x.title for ch in t.families.values() if ch.parent == f.slug
                for x in ch.titles if x.kind == "canonical"]  # fmt: skip
    core = {s for s, i in f.skills.items() if i in IMPORTANCE}
    frameworks = {s for s in f.skills if t.skills.get(s) and t.skills[s].category == "framework"}
    if seniority_min in LEVELS and seniority_max in LEVELS:
        lo, hi = sorted((LEVELS.index(seniority_min), LEVELS.index(seniority_max)))
        levels = LEVELS[lo : hi + 1]
    else:
        levels = ()
    variants = [tok for lv in levels for tok in LEVEL_TOKENS[lv] if tok]
    excluded = [x.title for x in f.titles if x.kind == "excluded"]
    excluded += [p for p, kind in f.exclusions if kind == "title_phrase"]
    excluded += excluded_titles
    excluded += [t.families[r].name for r in rejected_families if r in t.families]
    return Strategy(
        family=family_slug,
        primary_titles=canonical,
        alternative_titles=list(dict.fromkeys([*synonyms, *children, *custom_titles])),
        skill_keywords=sorted(primary_skills & core),
        framework_keywords=sorted(skills & frameworks),
        seniority_variants=list(dict.fromkeys(variants)),
        excluded_titles=list(dict.fromkeys(excluded)),
    )
