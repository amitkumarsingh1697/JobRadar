"""How one saved search looks at the jobs (JR-P2-01): its role focus and its own weights.

Jobs are matched once per person. A search that puts more weight on, say, leadership
re-weighs the stored parts of that match, so nothing is scored again and a search is never
out of date. ``application/search.py`` holds the same formula as SQL.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from jobradar.domain import matching as m
from jobradar.domain import taxonomy as tax

# What the person can weigh -> the match components it moves. "preferences" is the
# location, work mode, pay and followed-company part.
PARTS: dict[str, tuple[str, ...]] = {
    "skills": ("core_skills", "technical_depth"),
    "role": ("role_alignment",),
    "experience": ("seniority_experience",),
    "leadership": ("leadership",),
    "preferences": (),
}
LEVELS: dict[str, float] = {"off": 0.0, "less": 0.5, "normal": 1.0, "more": 2.0}
MAX_FOCUS = 12


class LensError(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Lens:
    focus: tuple[str, ...] = ()  # role family slugs; empty: any role
    weights: Mapping[str, str] = field(default_factory=dict)  # part -> level, normal left out

    @property
    def reweighs(self) -> bool:
        return bool(self.weights) or bool(self.focus)

    def component_weights(self) -> dict[str, float]:
        out = dict(m.WEIGHTS)
        for part, level in self.weights.items():
            for component in PARTS[part]:
                out[component] *= LEVELS[level]
        return out

    @property
    def relevance_share(self) -> float:
        prefs = (1 - m.RELEVANCE_SHARE) * LEVELS[self.weights.get("preferences", "normal")]
        return m.RELEVANCE_SHARE / (m.RELEVANCE_SHARE + prefs)


def clean_weights(raw: Any) -> dict[str, str]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise LensError("weights: an object")
    out: dict[str, str] = {}
    for part, level in raw.items():
        if part not in PARTS:
            raise LensError(f"weights: not one of {', '.join(PARTS)}")
        if level not in LEVELS:
            raise LensError(f"weights.{part}: not one of {', '.join(LEVELS)}")
        if level != "normal":
            out[part] = level
    if all(out.get(p) == "off" for p in PARTS if p != "preferences"):
        raise LensError("weights: at least one part of the match has to count")
    return out


def clean_focus(raw: Any, taxonomy: tax.Taxonomy | None = None) -> list[str]:
    if raw is None:
        return []
    if not isinstance(raw, list) or any(not isinstance(s, str) for s in raw):
        raise LensError("role_focus: a list of role family names")
    slugs = list(dict.fromkeys(raw))
    if len(slugs) > MAX_FOCUS:
        raise LensError(f"role_focus: at most {MAX_FOCUS}")
    families = (taxonomy or tax.load()).families
    unknown = [s for s in slugs if s not in families]
    if unknown:
        raise LensError(f"role_focus: unknown role family {unknown[0]}")
    return slugs


def families_in(focus: tuple[str, ...], taxonomy: tax.Taxonomy | None = None) -> list[str]:
    """The chosen families and everything under them."""
    t = taxonomy or tax.load()
    chosen = set(focus)
    return sorted(s for s in t.families if s in chosen or chosen & set(t.ancestors(s)))
