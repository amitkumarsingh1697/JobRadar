"""Role taxonomy, skills and job classification (ROLE_TAXONOMY, DATA_MODEL §5, EB-035).

The taxonomy is data (``taxonomy_v1.yaml``), reviewed in pull requests. Everything here is
deterministic and explainable: a job's role families come from its title (exact or
synonym phrases) and only fall back to its skills when the title names no family; skills
come from whole-word matches of each skill's name and aliases, ranked by the section of
the posting they appear in.

Ids are uuid5 of the slug, so the database rows, the seed and the classifier agree
without a lookup.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from typing import Any

import yaml

from jobradar.domain.text import fold, normalize_title

CLASSIFIER_VERSION = 1
EXTRACTOR_VERSION = 1
_NAMESPACE = uuid.UUID("7c0f1f5e-5b1e-4f3a-9d0e-6a4f0b6c2d11")

LEADERSHIP = ("none", "optional", "required")
TITLE_KINDS = ("canonical", "synonym", "excluded")
IMPORTANCE = ("required", "common", "optional")
JOB_IMPORTANCE = ("required", "preferred", "mentioned")

# Seniority words removed before deciding whether a title is exactly a family title.
# "staff", "principal" and "lead" stay: they name families of their own.
_SENIORITY_NOISE = frozenset(
    {"senior", "junior", "mid", "level", "i", "ii", "iii", "iv", "v", "1", "2", "3", "4"}
)
_STOP_TAIL = frozenset({"remote", "hybrid", "onsite", "contract", "full", "time", "fulltime"})


def entity_id(kind: str, slug: str) -> uuid.UUID:
    """Stable id of a taxonomy row ("category", "family", "skill", "title")."""
    return uuid.uuid5(_NAMESPACE, f"{kind}:{slug}")


@dataclass(frozen=True, slots=True)
class Skill:
    slug: str
    name: str
    category: str
    parent: str | None
    aliases: tuple[str, ...]
    match_name: bool = True

    @property
    def id(self) -> uuid.UUID:
        return entity_id("skill", self.slug)

    def phrases(self) -> tuple[str, ...]:
        names = (fold(self.name), self.slug.replace("_", " ")) if self.match_name else ()
        return tuple(dict.fromkeys(p for p in (*names, *map(fold, self.aliases)) if p))


@dataclass(frozen=True, slots=True)
class Title:
    family: str
    title: str
    kind: str

    @property
    def normalized(self) -> str:
        return normalize_title(self.title)

    @property
    def id(self) -> uuid.UUID:
        return entity_id("title", f"{self.family}:{self.normalized}")


@dataclass(frozen=True, slots=True)
class Family:
    slug: str
    name: str
    category: str
    parent: str | None
    leadership: str
    titles: tuple[Title, ...]
    skills: dict[str, str]  # skill slug -> importance
    exclusions: tuple[tuple[str, str], ...]  # (pattern, kind)
    title_only: bool = False  # never inferred from a skills list (seniority/role levels)

    @property
    def id(self) -> uuid.UUID:
        return entity_id("family", self.slug)

    @property
    def required(self) -> frozenset[str]:
        return frozenset(s for s, i in self.skills.items() if i == "required")

    @property
    def common(self) -> frozenset[str]:
        return frozenset(s for s, i in self.skills.items() if i == "common")


@dataclass(frozen=True, slots=True)
class Taxonomy:
    version: int
    categories: tuple[tuple[str, str], ...]
    skills: dict[str, Skill]
    families: dict[str, Family]
    equivalences: tuple[tuple[str, str, float], ...]
    _skill_patterns: tuple[tuple[re.Pattern[str], str], ...] = field(repr=False)
    _titles: tuple[tuple[tuple[str, ...], Title], ...] = field(repr=False)

    def ancestors(self, slug: str) -> list[str]:
        out: list[str] = []
        parent = self.families[slug].parent
        while parent is not None and parent not in out:
            out.append(parent)
            parent = self.families[parent].parent
        return out


@dataclass(frozen=True, slots=True)
class Mapping:
    family: str
    confidence: float
    method: str  # title_exact | title_synonym | skills
    title: Title | None = None
    evidence: str = ""


@dataclass(frozen=True, slots=True)
class SkillHit:
    skill: str
    importance: str  # required | preferred | mentioned
    evidence: str


# --------------------------------------------------------------------------- loading


def _str_list(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ValueError(f"expected a list of strings, got {value!r}")
    return tuple(value)


def parse(document: dict[str, Any]) -> Taxonomy:
    """Build and check a taxonomy from its YAML document. Raises ValueError if invalid."""
    version = document.get("version")
    if not isinstance(version, int) or version < 1:
        raise ValueError("taxonomy version must be a positive integer")
    categories = tuple((c["slug"], c["name"]) for c in document.get("categories") or [])
    category_slugs = {c for c, _ in categories}
    skills: dict[str, Skill] = {}
    for raw in document.get("skills") or []:
        skill = Skill(
            slug=raw["slug"],
            name=raw["name"],
            category=raw["category"],
            parent=raw.get("parent"),
            aliases=_str_list(raw.get("aliases")),
            match_name=bool(raw.get("match_name", True)),
        )
        if skill.slug in skills:
            raise ValueError(f"duplicate skill {skill.slug}")
        skills[skill.slug] = skill
    for skill in skills.values():
        if skill.parent is not None and skill.parent not in skills:
            raise ValueError(f"skill {skill.slug}: unknown parent {skill.parent}")
    families: dict[str, Family] = {}
    for raw in document.get("families") or []:
        slug = raw["slug"]
        if slug in families:
            raise ValueError(f"duplicate family {slug}")
        if raw["category"] not in category_slugs:
            raise ValueError(f"family {slug}: unknown category {raw['category']}")
        leadership = raw.get("leadership", "none")
        if leadership not in LEADERSHIP:
            raise ValueError(f"family {slug}: leadership must be one of {LEADERSHIP}")
        titles = tuple(
            Title(slug, t, kind)
            for kind in TITLE_KINDS
            for t in _str_list((raw.get("titles") or {}).get(kind))
        )
        fam_skills: dict[str, str] = {}
        for importance in IMPORTANCE:
            for s in _str_list((raw.get("skills") or {}).get(importance)):
                if s not in skills:
                    raise ValueError(f"family {slug}: unknown skill {s}")
                fam_skills[s] = importance
        exclusions = tuple(
            (fold(e["pattern"]), e.get("kind", "title_phrase")) for e in raw.get("exclusions") or []
        )
        families[slug] = Family(
            slug=slug,
            name=raw["name"],
            category=raw["category"],
            parent=raw.get("parent"),
            leadership=leadership,
            titles=titles,
            skills=fam_skills,
            exclusions=exclusions,
            title_only=bool(raw.get("title_only", False)),
        )
    for family in families.values():
        if family.parent is not None and family.parent not in families:
            raise ValueError(f"family {family.slug}: unknown parent {family.parent}")
    seen_titles: dict[tuple[str, str], str] = {}
    for family in families.values():
        for t in family.titles:
            key = (t.family, t.normalized)
            if key in seen_titles:
                raise ValueError(f"family {family.slug}: duplicate title {t.title!r}")
            seen_titles[key] = t.kind
    equivalences: list[tuple[str, str, float]] = []
    for a, b, strength in document.get("equivalences") or []:
        if a not in skills or b not in skills:
            raise ValueError(f"equivalence {a}-{b}: unknown skill")
        if not 0 < float(strength) <= 1:
            raise ValueError(f"equivalence {a}-{b}: strength must be in (0, 1]")
        lo, hi = sorted((a, b))
        equivalences.append((lo, hi, float(strength)))

    patterns: list[tuple[re.Pattern[str], str]] = []
    owner: dict[str, str] = {}
    for skill in skills.values():
        for phrase in skill.phrases():
            if phrase in owner and owner[phrase] != skill.slug:
                raise ValueError(f"alias {phrase!r} names both {owner[phrase]} and {skill.slug}")
            owner[phrase] = skill.slug
    # Longest phrases first, so "spring boot" is found before "spring".
    for phrase in sorted(owner, key=len, reverse=True):
        patterns.append(
            (re.compile(rf"(?<![a-z0-9+#.]){re.escape(phrase)}(?![a-z0-9+#])"), owner[phrase])
        )
    titles_index = tuple(
        (tuple(t.normalized.split()), t)
        for family in families.values()
        for t in family.titles
        if t.normalized
    )
    return Taxonomy(
        version=version,
        categories=categories,
        skills=skills,
        families=families,
        equivalences=tuple(equivalences),
        _skill_patterns=tuple(patterns),
        _titles=titles_index,
    )


# Extra role packs an install can add to the released taxonomy (``JR_TAXONOMY_PACKS``).
# A pack is additive only: new categories, skills, families and equivalences. It never
# changes or removes a released row, so an install without packs is exactly as before.
PACKS: dict[str, str] = {"hr": "taxonomy_pack_hr.yaml"}
# The version of a taxonomy with packs: base × PACK_VERSION_BASE + the packs' versions.
# It only grows when the base or a pack is bumped, so `db upgrade` re-classifies jobs.
PACK_VERSION_BASE = 1000


def _yaml(name: str) -> dict[str, Any]:
    document = yaml.safe_load(resources.files("jobradar.domain").joinpath(name).read_text("utf-8"))
    if not isinstance(document, dict):
        raise ValueError(f"{name}: not a taxonomy document")
    return document


def parse_packs(value: str) -> tuple[str, ...]:
    """``"hr, x"`` -> ``("hr", "x")``, sorted and without duplicates. Unknown names raise."""
    names = sorted({n.strip().lower() for n in value.split(",") if n.strip()})
    unknown = [n for n in names if n not in PACKS]
    if unknown:
        raise ValueError(
            f"unknown taxonomy pack(s): {', '.join(unknown)} (known: {', '.join(PACKS)})"
        )
    return tuple(names)


def merge(base: dict[str, Any], packs: list[dict[str, Any]]) -> dict[str, Any]:
    """The base document with the packs' rows appended (parse() then checks duplicates)."""
    out = {k: list(v) if isinstance(v, list) else v for k, v in base.items()}
    version = int(base["version"]) * PACK_VERSION_BASE
    for pack in packs:
        pack_version = pack.get("version")
        if not isinstance(pack_version, int) or not 1 <= pack_version < PACK_VERSION_BASE:
            raise ValueError("taxonomy pack version must be an integer from 1 to 999")
        version += pack_version
        for key in ("categories", "skills", "families", "equivalences"):
            out[key] = [*(out.get(key) or []), *(pack.get(key) or [])]
    out["version"] = version
    return out


@cache
def load_packs(packs: tuple[str, ...] = ()) -> Taxonomy:
    """The released taxonomy (``taxonomy_v1.yaml``) plus the named packs, if any."""
    base = _yaml("taxonomy_v1.yaml")
    if not packs:
        return parse(base)
    return parse(merge(base, [_yaml(PACKS[n]) for n in parse_packs(",".join(packs))]))


# The packs of this install. Set from the settings when they are read
# (``config.settings.get_settings``): the domain layer never reads configuration itself.
_CONFIGURED: dict[str, tuple[str, ...]] = {"packs": ()}


def configure(packs: str) -> None:
    """Use these packs from now on (``JR_TAXONOMY_PACKS``). Unknown names raise."""
    _CONFIGURED["packs"] = parse_packs(packs)


def configured_packs() -> tuple[str, ...]:
    """The packs this install uses; empty for the owner's install."""
    return _CONFIGURED["packs"]


def load() -> Taxonomy:
    """The taxonomy of this install: the released one plus its configured packs."""
    return load_packs(configured_packs())


# --------------------------------------------------------------------------- skills

_HEADING_REQUIRED = re.compile(
    r"\b(requirements?|qualifications?|must[ -]haves?|what you('ll| will)? (need|bring)|"
    r"you (have|bring|are)|who you are|about you|skills|experience|minimum|basic)\b"
)
_HEADING_PREFERRED = re.compile(
    r"\b(nice[ -]to[ -]haves?|good[ -]to[ -]haves?|preferred|bonus|plus|desired|"
    r"would be (great|nice)|extra credit|ideally)\b"
)
_HEADING_OTHER = re.compile(
    r"\b(about (us|the (company|team|role))|benefits|perks|what we offer|why join|"
    r"responsibilit\w*|what you('ll| will) do|the role|our (team|company|mission)|"
    r"compensation|equal opportunity|location)\b"
)
_INLINE_PREFERRED = re.compile(r"\b(nice to have|is a plus|a plus|preferred|bonus|ideally)\b")


def _section(line: str) -> str | None:
    """The section a heading line opens, or None when the line is not a heading."""
    raw = line.strip()
    if not raw or raw[0] in "-*•·–" or raw[:2].rstrip(".)").isdigit():
        return None  # a bullet is content, never a heading
    stripped = fold(raw).strip(" :#\t")
    if not stripped or stripped.endswith(".") or len(stripped) > 60:
        return None
    if not raw.endswith(":") and len(stripped.split()) > 5:
        return None
    if _HEADING_PREFERRED.search(stripped):
        return "preferred"
    if _HEADING_OTHER.search(stripped):
        return "mentioned"
    if _HEADING_REQUIRED.search(stripped):
        return "required"
    return None


_RANK = {"required": 0, "preferred": 1, "mentioned": 2}


def extract_skills(
    title: str, description: str | None, taxonomy: Taxonomy | None = None
) -> list[SkillHit]:
    """Skills a posting names, each with the strongest importance it is given.

    The title counts as required. In the body, a skill under a requirements heading is
    required, under a nice-to-have heading (or on a line that says "a plus") preferred,
    and anywhere else mentioned. Evidence is the line it was found on (≤ 300 chars).
    """
    tax = taxonomy or load()
    best: dict[str, SkillHit] = {}

    def add(slug: str, importance: str, evidence: str) -> None:
        current = best.get(slug)
        if current is None or _RANK[importance] < _RANK[current.importance]:
            best[slug] = SkillHit(slug, importance, evidence.strip()[:300])

    def found(text: str) -> list[str]:
        folded, out = fold(text), []
        for pattern, slug in tax._skill_patterns:
            # A matched phrase is blanked out, so "spring boot" does not also count as
            # "spring" (phrases are tried longest first).
            folded, n = pattern.subn(lambda m: " " * len(m.group(0)), folded)
            if n:
                out.append(slug)
        return out

    for slug in found(title):
        add(slug, "required", title)
    section = "mentioned"
    for line in (description or "").splitlines():
        if not line.strip():
            continue
        slugs = found(line)
        # A line naming a skill is content ("Kafka is a plus"), unless it ends with a colon.
        opened = _section(line) if not slugs or line.rstrip().endswith(":") else None
        if opened is not None:
            section = opened
            continue
        importance = section
        if importance == "required" and _INLINE_PREFERRED.search(fold(line)):
            importance = "preferred"
        for slug in slugs:
            add(slug, importance, line)
    return sorted(best.values(), key=lambda h: (_RANK[h.importance], h.skill))


# --------------------------------------------------------------------------- titles

SKILLS_FALLBACK_MAX = 2
_ENGINEERING_WORDS = frozenset(
    {"engineer", "engineering", "developer", "programmer", "software", "sde", "swe", "devops",
     "sre", "coder", "technologist"}
)  # fmt: skip
_NON_ENGINEERING = re.compile(
    r"\b(sales|account executive|account manager|recruit\w*|talent|audit\w*|accountant|"
    r"marketing|people|hr|human resources|customer success|support|legal|finance|"
    r"business development|partnerships?)\b"
)


# Nouns that name an engineering job (not the field: "HR Business Partner, Engineering").
_ENGINEER_NOUNS = frozenset({"engineer", "developer", "programmer", "sde", "sdet", "swe", "coder"})
# Families that a team name may not lend to an engineering title.
_NON_ENGINEERING_CATEGORIES = frozenset({"people", "business_analysis"})
# Where the role part of a title ends and its team or location begins.
_ROLE_PART = re.compile(r"\s*(?:,|\(|\||:|\s[-–—]\s)")


def _engineering_title(words: tuple[str, ...]) -> bool:
    """Only a software-engineering title may be classified from its skills list."""
    return bool(_ENGINEERING_WORDS & set(words)) and not _NON_ENGINEERING.search(" ".join(words))


def _find(words: tuple[str, ...], phrase: tuple[str, ...]) -> int:
    n = len(phrase)
    for i in range(len(words) - n + 1):
        if words[i : i + n] == phrase:
            return i
    return -1


def _core(words: tuple[str, ...]) -> tuple[str, ...]:
    out = [w for w in words if w not in _SENIORITY_NOISE]
    while out and out[-1] in _STOP_TAIL:
        out.pop()
    return tuple(out)


def core_words(normalized: str) -> tuple[str, ...]:
    """A normalized title's words without level words and trailing noise."""
    return _core(tuple(normalized.split()))


def classify(
    title: str,
    skills: list[SkillHit] | None = None,
    taxonomy: Taxonomy | None = None,
) -> list[Mapping]:
    """Role families of a job (ROLE_TAXONOMY §5). Empty when the title is excluded."""
    tax = taxonomy or load()
    words = tuple(normalize_title(title).split())
    core = _core(words)
    found: list[tuple[int, int, Title]] = []
    for phrase, t in tax._titles:
        start = _find(words, phrase)
        if start >= 0:
            found.append((start, start + len(phrase), t))
    if any(t.kind == "excluded" for _, _, t in found):
        return []
    # A phrase inside a longer phrase of another family gives way to it:
    # "ml platform engineer" is AI platform work, not the "platform engineer" of DevOps.
    kept = [
        (s, e, t)
        for s, e, t in found
        if not any(
            s2 <= s and e <= e2 and (e2 - s2) > (e - s) and t2.family != t.family
            for s2, e2, t2 in found
        )
    ]
    best: dict[str, Mapping] = {}
    for _, _, t in kept:
        exact = tuple(t.normalized.split()) == core
        conf, method = (0.95, "title_exact") if exact else (0.8, "title_synonym")
        if t.kind == "synonym" and exact:
            method = "title_synonym"
        current = best.get(t.family)
        if current is None or conf > current.confidence:
            best[t.family] = Mapping(t.family, conf, method, t, t.title)
    if not best and skills and _engineering_title(words):
        have = {h.skill for h in skills if h.importance != "mentioned"} or {h.skill for h in skills}
        scored: list[tuple[int, str, list[str]]] = []
        for family in tax.families.values():
            if not family.required and not family.common:
                continue
            if family.leadership == "required" or family.title_only:
                continue  # levels and leadership are never inferred from a skills list
            if not family.required <= have:
                continue
            common = family.common & have
            needed = 1 if family.required else 3
            if len(common) >= needed:
                hit = sorted(family.required | common)
                scored.append((len(hit), family.slug, hit))
        # The best two families only: a long skills list is not five different jobs.
        for _, slug, hit in sorted(scored, key=lambda x: (-x[0], x[1]))[:SKILLS_FALLBACK_MAX]:
            best[slug] = Mapping(slug, 0.6, "skills", None, ", ".join(hit))
    # "Software Dev Engineer I, Amazon University Talent Acquisition" is an engineering job
    # on a recruiting team: when the role part of the title (before the first comma, dash
    # or bracket) names an engineering job, people and analyst families found only in the
    # team part give way.
    role = tuple(normalize_title(_ROLE_PART.split(fold(title), maxsplit=1)[0]).split())
    if _ENGINEER_NOUNS & set(role):
        in_role = {t.family for _, _, t in kept if _find(role, tuple(t.normalized.split())) >= 0}
        for slug in list(best):
            if tax.families[slug].category in _NON_ENGINEERING_CATEGORIES and slug not in in_role:
                best.pop(slug)
    # Families whose exclusions the title names are dropped.
    folded = fold(title)
    for slug in list(best):
        for pattern, kind in tax.families[slug].exclusions:
            if kind == "title_phrase" and re.search(rf"(?<![a-z0-9]){re.escape(pattern)}", folded):
                best.pop(slug, None)
                break
    # A child family implies its parent with the same confidence.
    for slug, m in list(best.items()):
        for parent in tax.ancestors(slug):
            if parent not in best:
                best[parent] = Mapping(parent, m.confidence, m.method, None, m.evidence)
    return sorted(best.values(), key=lambda m: (-m.confidence, m.family))


# --------------------------------------------------------------------------- seniority

_SENIORITY_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("executive", re.compile(r"\b(vp|vice president|cto|chief)\b")),
    ("director", re.compile(r"\b(director|head of)\b")),
    ("senior_manager", re.compile(r"\bsenior (engineering |software )?manager\b")),
    ("manager", re.compile(r"\b(manager|em)\b")),
    ("principal", re.compile(r"\b(principal|distinguished)\b")),
    ("staff", re.compile(r"\bstaff\b")),
    ("lead", re.compile(r"\blead\b")),
    ("intern", re.compile(r"\b(intern|internship|trainee)\b")),
    ("junior", re.compile(r"\b(junior|graduate|entry level|i)\b")),
    ("senior", re.compile(r"\b(senior|iii)\b")),
    ("mid", re.compile(r"\bii\b")),
)


def seniority(title: str) -> str | None:
    """The seniority level a title states (ROLE_TAXONOMY §3), or None when it states none."""
    words = normalize_title(title)
    for level, pattern in _SENIORITY_RULES:
        if pattern.search(words):
            return level
    return None


# --------------------------------------------------------------------------- seed rows


def seed_rows(tax: Taxonomy | None = None) -> dict[str, list[dict[str, Any]]]:
    """The reference rows of a taxonomy, table by table, in insert order.

    Used by migration 0017c and by :class:`TaxonomyService.sync` (later versions).
    """
    t = tax or load()
    categories = [
        {"id": entity_id("category", slug), "slug": slug, "name": name, "position": i}
        for i, (slug, name) in enumerate(t.categories)
    ]
    # Parents before children, so the self-references resolve in one pass.
    skills_sorted = sorted(t.skills.values(), key=lambda s: (_depth_skill(t, s.slug), s.slug))
    skills = [
        {
            "id": s.id,
            "slug": s.slug,
            "name": s.name,
            "category": s.category,
            "parent_id": entity_id("skill", s.parent) if s.parent else None,
            "status": "active",
        }
        for s in skills_sorted
    ]
    aliases = [
        {"alias_normalized": phrase[:100], "skill_id": s.id}
        for s in t.skills.values()
        for phrase in s.phrases()
    ]
    equivalences = [
        {
            "skill_a": min(entity_id("skill", a), entity_id("skill", b)),
            "skill_b": max(entity_id("skill", a), entity_id("skill", b)),
            "strength": round(strength, 2),
        }
        for a, b, strength in t.equivalences
    ]
    families_sorted = sorted(t.families.values(), key=lambda f: (len(t.ancestors(f.slug)), f.slug))
    families = [
        {
            "id": f.id,
            "slug": f.slug,
            "name": f.name,
            "category_id": entity_id("category", f.category),
            "parent_id": entity_id("family", f.parent) if f.parent else None,
            "leadership_expected": f.leadership,
            "status": "active",
            "taxonomy_version": t.version,
        }
        for f in families_sorted
    ]
    titles = [
        {
            "id": title.id,
            "role_family_id": f.id,
            "title": title.title[:160],
            "normalized": title.normalized[:160],
            "kind": title.kind,
            "seniority_level": None,
            "language": "en",
        }
        for f in t.families.values()
        for title in f.titles
    ]
    family_skills = [
        {
            "role_family_id": f.id,
            "skill_id": entity_id("skill", skill),
            "importance": importance,
            "weight": {"required": 1.0, "common": 0.6, "optional": 0.3}[importance],
        }
        for f in t.families.values()
        for skill, importance in f.skills.items()
    ]
    exclusions = [
        {"role_family_id": f.id, "pattern": pattern[:160], "kind": kind}
        for f in t.families.values()
        for pattern, kind in f.exclusions
    ]
    return {
        "role_category": categories,
        "skill": skills,
        "skill_alias": aliases,
        "skill_equivalence": equivalences,
        "role_family": families,
        "role_title": titles,
        "role_family_skill": family_skills,
        "role_family_exclusion": exclusions,
    }


def _depth_skill(t: Taxonomy, slug: str) -> int:
    depth, parent = 0, t.skills[slug].parent
    while parent is not None and depth < 20:
        depth, parent = depth + 1, t.skills[parent].parent
    return depth
