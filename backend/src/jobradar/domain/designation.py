"""Search by designation (JR-P2-02): the titles that count as "the same kind of role".

A designation such as "Senior Java Engineer" means a role family (through the role
taxonomy) and, when it states one, a level. Titles use levels loosely, so a level stands
for a small range (a Lead or an SDE III is close to Senior), and a title that states no
level counts when the posting asks for enough years.
"""

from __future__ import annotations

from dataclasses import dataclass

from jobradar.domain import taxonomy as tax
from jobradar.domain.text import normalize_title

# A stated level -> the job levels (``job.seniority``) that are close enough, and the years
# from which a title without a level counts too (None: any).
_LEVELS: dict[str, tuple[tuple[str, ...], float | None]] = {
    "intern": (("junior",), None),
    "junior": (("junior",), None),
    "mid": (("mid", "senior"), None),
    "senior": (("senior", "lead"), 5),
    "lead": (("lead", "senior", "staff"), 7),
    "staff": (("staff", "lead"), 8),
    "principal": (("staff",), 10),
    "manager": (("manager",), None),
    "senior_manager": (("manager",), None),
    "director": (("manager",), None),
    "executive": (("manager",), None),
}
MIN_CONFIDENCE = 0.8  # a family found in the title, not guessed from a skills list


@dataclass(frozen=True, slots=True)
class Designation:
    phrase: str  # normalized title as typed
    core: str  # without its level words
    families: tuple[str, ...] = ()  # role family slugs
    level: str | None = None
    job_levels: tuple[str, ...] = ()  # empty: any level
    unlevelled_from: float | None = None


def parse(text: str, taxonomy: tax.Taxonomy | None = None) -> Designation:
    t = taxonomy or tax.load()
    phrase = normalize_title(text)
    core = " ".join(tax.core_words(phrase)) or phrase
    families = tuple(m.family for m in tax.classify(text, None, t))
    level = tax.seniority(text)
    levels, years = _LEVELS.get(level or "", ((), None))
    return Designation(phrase, core, families, level, levels, years)
