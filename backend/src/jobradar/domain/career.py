"""Career profile rules (RESUME_INTELLIGENCE §6–§7, CANONICAL §11). Pure: no I/O.

* :func:`facts_from_extraction` turns a ``ResumeExtractionV1`` result into the profile's
  rows, each with provenance ``resume_extracted`` and the extractor's confidence.
* :func:`entry_key` says when two experience, education or certification entries are the
  same, so a second resume adds only what is new.
* :func:`can_confirm` is the gate before a profile can be confirmed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any
from urllib.parse import urlsplit

from jobradar.domain import taxonomy as tax
from jobradar.domain.text import fold

PROVENANCES = ("resume_extracted", "ai_inferred", "user_confirmed", "user_entered", "unknown")
VERIFIED = frozenset({"user_confirmed", "user_entered"})
LEADERSHIP_LEVELS = ("none", "mentor", "tech_lead", "people_manager", "manager_of_managers")
SENIORITY_LEVELS = ("intern", "junior", "mid", "senior", "staff", "principal", "lead", "manager",
                    "senior_manager", "director", "executive")  # fmt: skip
# Matching may use unconfirmed facts at or above this confidence (CANONICAL §11).
USABLE_CONFIDENCE = 0.7
MIN_CONFIRMED_SKILLS = 3
HEADER_FIELDS = (
    "headline", "total_experience_months", "relevant_experience_months", "seniority_level",
    "leadership_level", "team_size_managed_max", "summary",
)  # fmt: skip
SECTIONS = ("experience", "education", "certifications", "projects")


def skill_for(name: str, t: tax.Taxonomy | None = None) -> tax.Skill | None:
    """The taxonomy skill a name means ("Spring Boot", "springboot", "k8s"), if any."""
    t = t or tax.load()
    wanted = fold(name).strip()
    if not wanted:
        return None
    compact = re.sub(r"[\s._-]+", "", wanted)
    for skill in t.skills.values():
        for phrase in skill.phrases():
            if phrase == wanted or re.sub(r"[\s._-]+", "", phrase) == compact:
                return skill
    return None


def _month(value: str | None) -> date | None:
    if not value:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})", value)
    return date(int(m.group(1)), int(m.group(2)), 1) if m else None


@dataclass(slots=True)
class Draft:
    """What a resume contributes to a profile, ready to merge."""

    header: dict[str, tuple[Any, float]] = field(default_factory=dict)  # field -> (value, conf)
    skills: list[dict[str, Any]] = field(default_factory=list)
    experience: list[dict[str, Any]] = field(default_factory=list)
    education: list[dict[str, Any]] = field(default_factory=list)
    certifications: list[dict[str, Any]] = field(default_factory=list)


def facts_from_extraction(result: dict[str, Any], t: tax.Taxonomy | None = None) -> Draft:
    t = t or tax.load()
    d = Draft()

    def fact(key: str) -> dict[str, Any] | None:
        value = result.get(key)
        return value if isinstance(value, dict) and value.get("value") not in (None, "") else None

    if f := fact("current_title"):
        d.header["headline"] = (str(f["value"])[:200], float(f["confidence"]))
    if f := fact("total_experience_months"):
        d.header["total_experience_months"] = (int(f["value"]), float(f["confidence"]))
    if (f := fact("seniority")) and f["value"] in SENIORITY_LEVELS:
        d.header["seniority_level"] = (f["value"], float(f["confidence"]))
    if (f := fact("leadership_level")) and f["value"] in LEADERSHIP_LEVELS:
        d.header["leadership_level"] = (f["value"], float(f["confidence"]))
    if f := fact("team_size_managed_max"):
        d.header["team_size_managed_max"] = (min(int(f["value"]), 32767), float(f["confidence"]))
    if f := fact("summary"):
        d.header["summary"] = (str(f["value"]), float(f["confidence"]))
    for s in result.get("skills") or []:
        skill = t.skills.get(str(s.get("skill")))
        if skill is None:
            continue
        last = s.get("last_used")
        years = s.get("years")
        d.skills.append({
            "skill_id": skill.id,
            "slug": skill.slug,
            "raw_name": skill.name[:100],
            "category": skill.category,  # the taxonomy's categories
            "tier": "primary" if s.get("tier") == "primary" else "secondary",
            "years": None if years is None else min(round(float(years), 1), 60.0),
            "last_used_year": int(str(last)[:4]) if last else None,
            "confidence": float(s.get("confidence") or 0),
            "evidence": str(s.get("evidence") or "")[:300] or None,
        })  # fmt: skip
    for pos, e in enumerate(result.get("experience") or []):
        start, end = _month(e.get("start")), _month(e.get("end"))
        d.experience.append({
            "employer_name": (e.get("employer") or None) and str(e["employer"])[:200],
            "title": (e.get("title") or None) and str(e["title"])[:200],
            "start_month": start,
            "end_month": None if e.get("current") else end,
            "is_current": bool(e.get("current")),
            "date_precision": (
                "month" if e.get("month_precision") else "year" if start else "unknown"
            ),
            "is_internship": bool(e.get("internship")),
            "position": pos,
            "confidence": float(e.get("confidence") or 0),
        })  # fmt: skip
    for ed in result.get("education") or []:
        d.education.append({
            "degree": (ed.get("degree") or None) and str(ed["degree"])[:120],
            "institution": (ed.get("institution") or None) and str(ed["institution"])[:200],
            "start_year": ed.get("start_year"),
            "end_year": ed.get("end_year"),
            "confidence": float(ed.get("confidence") or 0),
        })  # fmt: skip
    for c in result.get("certifications") or []:
        if c.get("value"):
            d.certifications.append(
                {"name": str(c["value"])[:200], "confidence": float(c.get("confidence") or 0)}
            )
    return d


def entry_key(section: str, row: dict[str, Any]) -> tuple[Any, ...]:
    """When two entries are the same one (case and spacing ignored)."""

    def k(value: Any) -> str:
        return fold(str(value or ""))

    if section == "experience":
        start = row.get("start_month")
        return (k(row.get("employer_name")), k(row.get("title")),
                start.year if isinstance(start, date) else None)  # fmt: skip
    if section == "education":
        return (k(row.get("degree")), k(row.get("institution")), row.get("end_year"))
    if section == "certifications":
        return (k(row.get("name")),)
    return (k(row.get("name")),)


def can_confirm(
    *, total_experience_months: int | None, experience_entries: int, verified_skills: int
) -> list[str]:
    """What is missing before a profile can be confirmed (empty: it can)."""
    missing: list[str] = []
    if not experience_entries and total_experience_months is None:
        missing.append("Add at least one job or your total experience.")
    if verified_skills < MIN_CONFIRMED_SKILLS:
        missing.append(f"Confirm at least {MIN_CONFIRMED_SKILLS} skills.")
    return missing


def usable(provenance: str, confidence: float | None) -> bool:
    """May matching use this fact? Verified ones always; extracted ones at ≥ 0.7."""
    if provenance in VERIFIED:
        return True
    return provenance in ("resume_extracted", "ai_inferred") and (
        confidence is not None and confidence >= USABLE_CONFIDENCE
    )


# ----------------------------------------------------------------- profile links

MAX_LINKS = 10
_KNOWN_SITES = {
    "github.com": "GitHub",
    "gitlab.com": "GitLab",
    "linkedin.com": "LinkedIn",
    "stackoverflow.com": "Stack Overflow",
    "medium.com": "Medium",
    "dev.to": "DEV",
    "x.com": "X",
    "twitter.com": "X",
    "kaggle.com": "Kaggle",
    "behance.net": "Behance",
    "dribbble.com": "Dribbble",
}


class LinkError(ValueError):
    """A profile link that can't be kept, with a sentence for the user."""


def clean_links(raw: list[dict[str, object]]) -> list[dict[str, str]]:
    """Validate profile links (PRD-PROFILE-001): http(s) only, no user name or password
    in the address, at most 300 characters, labels at most 40, at most 10 links, no
    repeats. An empty label is named after a known site, else "Website"."""
    if len(raw) > MAX_LINKS:
        raise LinkError(f"Keep at most {MAX_LINKS} links.")
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for i, item in enumerate(raw, 1):
        url = str(item.get("url") or "").strip()
        label = " ".join(str(item.get("label") or "").split())
        if not url:
            raise LinkError(f"Link {i} has no address.")
        if len(url) > 300:
            raise LinkError(f"Link {i} is longer than 300 characters.")
        if len(label) > 40:
            raise LinkError(f"The name of link {i} is longer than 40 characters.")
        parts = urlsplit(url if "://" in url else f"https://{url}")
        if parts.scheme not in ("http", "https") or not parts.hostname or "." not in parts.hostname:
            raise LinkError(f"Link {i} isn't a web address (it must start with https://).")
        if parts.username or parts.password:
            raise LinkError(f"Link {i} must not contain a user name or password.")
        clean = parts.geturl()
        key = clean.rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        host = parts.hostname.lower().removeprefix("www.")
        out.append({"label": label or _KNOWN_SITES.get(host, "Website"), "url": clean})
    return out
