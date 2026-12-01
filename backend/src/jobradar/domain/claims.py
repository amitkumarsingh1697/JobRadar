"""The owner's claim profile: every fact a resume or cover letter may state.

The profile comes from a private YAML file (never committed: the repository is public).
Each bullet, summary sentence and cover-letter paragraph is a *claim* with a stable id.
Generated materials may only restate claims, and every sentence must cite the claims it
draws on (SECURITY.md §5, TEST_STRATEGY.md §3 "Materials").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

CLAIM_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{2,79}$")
MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_TEXT = 600

ClaimKind = Literal["summary", "experience", "project", "cover", "skills", "cert", "education"]
CLAIM_KINDS: tuple[str, ...] = (
    "summary",
    "experience",
    "project",
    "cover",
    "skills",
    "cert",
    "education",
)

Text = Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
Short = Annotated[str, Field(min_length=1, max_length=200)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class ClaimIn(_Strict):
    id: str
    text: Text
    alt: list[Text] = []  # other approved wordings, e.g. a shorter one for the 1-page resume
    tags: list[Short] = []

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not CLAIM_ID.match(value):
            raise ValueError("claim id must be 3-80 chars of a-z, 0-9, '.', '_' or '-'")
        return value


class TitleIn(_Strict):
    title: Short
    start: str
    end: str | None = None  # None means "present"

    @field_validator("start", "end")
    @classmethod
    def _month(cls, value: str | None) -> str | None:
        if value is not None and not MONTH.match(value):
            raise ValueError("dates must look like 2024-10")
        return value


class RoleIn(_Strict):
    id: str
    employer: Short
    client: Short | None = None
    client_note: Short | None = None
    location: Short | None = None
    titles: list[TitleIn] = Field(min_length=1)
    claims: list[ClaimIn] = Field(min_length=1)


class ProjectIn(_Strict):
    id: str
    name: Short
    tagline: Short | None = None
    note: Short | None = None
    stack: Short | None = None
    claims: list[ClaimIn] = Field(min_length=1)


class SkillGroupIn(_Strict):
    group: Short
    items: list[Short] = Field(min_length=1)
    # Always shown, even on the short resume that only fits a few groups.
    keep: bool = False


class CoverIn(_Strict):
    id: str
    heading: Short | None = None
    text: Text
    role: Literal["opening", "evidence", "plan", "closing"] = "evidence"
    tags: list[Short] = []


class ContactIn(_Strict):
    name: Short
    headline: Short | None = None
    location: Short | None = None
    phone: Short | None = None
    email: Short | None = None
    links: dict[str, Short] = {}

    @field_validator("links")
    @classmethod
    def _links(cls, value: dict[str, str]) -> dict[str, str]:
        for url in value.values():
            if not url.startswith("https://"):
                raise ValueError("profile links must start with https://")
        return value


class ProfileIn(_Strict):
    contact: ContactIn
    summary: list[ClaimIn] = Field(min_length=1)
    skills: list[SkillGroupIn] = []
    roles: list[RoleIn] = Field(min_length=1)
    projects: list[ProjectIn] = []
    projects_intro: Text | None = None
    certifications: list[ClaimIn] = []
    education: list[ClaimIn] = []
    cover_letter: list[CoverIn] = []


@dataclass(frozen=True, slots=True)
class Claim:
    id: str
    kind: str
    text: str
    section: str | None = None  # role or project id
    employer: str | None = None
    client: str | None = None
    alt: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    heading: str | None = None
    position: int = 0

    @property
    def wordings(self) -> tuple[str, ...]:
        return (self.text, *self.alt)


@dataclass(frozen=True, slots=True)
class Profile:
    """A parsed profile: the structure (``data``) plus a flat claim index."""

    data: dict[str, Any]
    claims: dict[str, Claim] = field(default_factory=dict)

    @property
    def contact(self) -> dict[str, Any]:
        return dict(self.data.get("contact") or {})

    def employers(self) -> set[str]:
        """Every organization named as an employer or client anywhere in the profile."""
        names: set[str] = set()
        for role in self.data.get("roles") or []:
            names.add(role["employer"])
            if role.get("client"):
                names.add(role["client"])
        return names

    def skill_items(self) -> list[str]:
        return [item for group in self.data.get("skills") or [] for item in group["items"]]

    def evidence_text(self) -> list[str]:
        """Everything the profile shows the owner has used: skills, claims, tags, stacks."""
        out = self.skill_items()
        for claim in self.claims.values():
            out += [claim.text, *claim.alt, *claim.tags]
        out += [p.get("stack") or "" for p in self.data.get("projects") or []]
        return out


class ProfileError(ValueError):
    """The profile YAML is not valid. The message is safe to show (no file content)."""


def parse_profile(data: Any) -> Profile:
    """Validate a profile mapping and index its claims. Raises ProfileError."""
    if not isinstance(data, dict):
        raise ProfileError("the profile must be a mapping at the top level")
    try:
        parsed = ProfileIn.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise ProfileError(f"{where}: {first['msg']}") from exc
    claims: dict[str, Claim] = {}
    position = 0

    def add(claim: Claim) -> None:
        nonlocal position
        if claim.id in claims:
            raise ProfileError(f"duplicate claim id {claim.id!r}")
        claims[claim.id] = Claim(**{**_fields(claim), "position": position})
        position += 1

    for c in parsed.summary:
        add(Claim(c.id, "summary", c.text, alt=tuple(c.alt), tags=tuple(c.tags)))
    section_ids: set[str] = set()
    for role in parsed.roles:
        _section_id(role.id, section_ids)
        for c in role.claims:
            add(
                Claim(
                    c.id,
                    "experience",
                    c.text,
                    section=role.id,
                    employer=role.employer,
                    client=role.client,
                    alt=tuple(c.alt),
                    tags=tuple(c.tags),
                )
            )
    for project in parsed.projects:
        _section_id(project.id, section_ids)
        for c in project.claims:
            add(
                Claim(
                    c.id,
                    "project",
                    c.text,
                    section=project.id,
                    alt=tuple(c.alt),
                    tags=tuple(c.tags) + ((project.stack,) if project.stack else ()),
                )
            )
    for c in parsed.certifications:
        add(Claim(c.id, "cert", c.text, alt=tuple(c.alt), tags=tuple(c.tags)))
    for c in parsed.education:
        add(Claim(c.id, "education", c.text, alt=tuple(c.alt), tags=tuple(c.tags)))
    for cover in parsed.cover_letter:
        if not CLAIM_ID.match(cover.id):
            raise ProfileError(f"cover_letter claim id {cover.id!r} is not valid")
        add(
            Claim(
                cover.id,
                "cover",
                cover.text,
                heading=cover.heading,
                section=cover.role,
                tags=tuple(cover.tags),
            )
        )
    if parsed.skills:
        text = "; ".join(f"{g.group}: {', '.join(g.items)}" for g in parsed.skills)
        add(Claim("skills.all", "skills", text[:4000]))
    return Profile(parsed.model_dump(mode="json"), claims)


def _section_id(value: str, seen: set[str]) -> None:
    if not CLAIM_ID.match(value):
        raise ProfileError(f"section id {value!r} is not valid")
    if value in seen:
        raise ProfileError(f"duplicate section id {value!r}")
    seen.add(value)


def _fields(claim: Claim) -> dict[str, Any]:
    return {name: getattr(claim, name) for name in Claim.__slots__}


def format_month(value: str | None) -> str:
    """'2024-10' -> 'Oct 2024'; None -> 'Present'."""
    if value is None:
        return "Present"
    year, month = value.split("-")
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    return f"{names[int(month) - 1]} {year}"
