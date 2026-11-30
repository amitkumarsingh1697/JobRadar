"""Fuzzy duplicate detection. Pure functions; the decision rules are in one place.

Policy (spec §5): deterministic keys merge automatically (same source identity or same
canonical URL). Fuzzy similarity never merges by itself. It only proposes a
``dedupe_candidate`` for review, and only above a threshold.
"""

from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz

from jobradar.domain.text import fold

CANDIDATE_THRESHOLD = 90.0


@dataclass(frozen=True, slots=True)
class JobFingerprint:
    company_key: str
    normalized_title: str
    locations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Similarity:
    score: float
    title_score: float
    location_overlap: bool

    @property
    def is_candidate(self) -> bool:
        return self.score >= CANDIDATE_THRESHOLD


def similarity(a: JobFingerprint, b: JobFingerprint) -> Similarity:
    if a.company_key != b.company_key:
        return Similarity(0.0, 0.0, False)
    title_score = float(fuzz.token_set_ratio(a.normalized_title, b.normalized_title))
    locs_a = {fold(x) for x in a.locations}
    locs_b = {fold(x) for x in b.locations}
    overlap = not locs_a or not locs_b or bool(locs_a & locs_b)
    # Different locations usually mean different requisitions: penalize, don't exclude.
    score = title_score if overlap else title_score - 15.0
    return Similarity(max(score, 0.0), title_score, overlap)
