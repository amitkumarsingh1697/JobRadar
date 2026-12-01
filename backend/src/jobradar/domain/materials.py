"""Resume and cover-letter structure, built only from the owner's claims.

The builders are deterministic: they pick and order approved wording by relevance to the
job description, and reorder (never add) skills. An optional tailoring step (an LLM) may
supply new wording, but only sentences that passed the provenance validator reach here.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any

from jobradar.domain.claims import Claim, Profile, format_month
from jobradar.domain.provenance import Sentence, tech_terms
from jobradar.domain.text import fold

TEMPLATE_VERSION = "1.1.0"
MATERIAL_KINDS = ("resume_in", "resume_us", "cover_letter")
_CONTENT_WORD = re.compile(r"[a-z][a-z0-9+#.]{3,}")


@dataclass(frozen=True, slots=True)
class Layout:
    kind: str
    paper: str
    summary_max: int
    role_bullets: tuple[int, ...]  # bullets per role, most recent first; the last repeats
    projects: int
    project_bullets: int
    skill_groups: int | None
    prefer_short: bool
    certifications: int | None = None


LAYOUTS: dict[str, Layout] = {
    # India: two pages are normal and expected (A4).
    "resume_in": Layout("resume_in", "A4", 4, (4, 4, 3, 2), 5, 3, None, prefer_short=False),
    # US: one page (Letter); shorter wording where the owner approved one.
    "resume_us": Layout(
        "resume_us", "Letter", 2, (3, 2, 1, 1), 1, 1, 3, prefer_short=True, certifications=1
    ),
}


@dataclass(frozen=True, slots=True)
class JobContext:
    title: str
    company: str
    text: str


@dataclass(slots=True)
class RoleBlock:
    employer: str
    client: str | None
    client_note: str | None
    location: str | None
    titles: list[tuple[str, str]]
    bullets: list[Sentence]


@dataclass(slots=True)
class ProjectBlock:
    name: str
    tagline: str | None
    note: str | None
    stack: str | None
    bullets: list[Sentence]


@dataclass(slots=True)
class ResumeDoc:
    kind: str
    paper: str
    contact: dict[str, Any]
    summary: list[Sentence]
    skills: list[tuple[str, list[str]]]
    roles: list[RoleBlock]
    projects_intro: str | None
    projects: list[ProjectBlock]
    certifications: list[Sentence]
    education: list[Sentence]


@dataclass(slots=True)
class CoverLetterDoc:
    kind: str
    paper: str
    contact: dict[str, Any]
    company: str
    title: str
    greeting: str
    paragraphs: list[tuple[str | None, Sentence]]
    signoff: str


@dataclass(slots=True)
class Tailoring:
    """Validated wording from the tailoring step. Anything missing uses approved wording."""

    summary: list[Sentence] | None = None
    bullets: dict[str, Sentence] = field(default_factory=dict)
    cover: list[Sentence] | None = None


# ------------------------------------------------------------------ relevance


_LEAD_TITLE = re.compile(r"\b(manager|head|director|lead|vp|chief)\b")
# For a people-leading title, claims tagged with these count like a matching technology.
LEADERSHIP_TAGS = ("leadership", "hiring", "mentoring", "management")


def job_terms(job: JobContext) -> tuple[set[str], set[str]]:
    """(technologies, content words) of the job, used to rank claims."""
    text = f"{job.title}\n{job.text}"
    terms = set(tech_terms(text))
    if _LEAD_TITLE.search(fold(job.title)):
        terms |= set(LEADERSHIP_TAGS)
    return terms, set(_CONTENT_WORD.findall(fold(text)))


def claim_relevance(claim: Claim, terms: set[str], words: set[str]) -> float:
    source = fold(" ".join([*claim.wordings, *claim.tags]))
    tech = sum(1 for t in terms if re.search(rf"(?<![a-z0-9]){re.escape(t)}(?![a-z0-9])", source))
    overlap = len(set(_CONTENT_WORD.findall(source)) & words)
    return tech * 3 + min(overlap, 12) * 0.5


def rank(claims: Sequence[Claim], job: JobContext) -> list[Claim]:
    terms, words = job_terms(job)
    return sorted(claims, key=lambda c: (-claim_relevance(c, terms, words), c.position))


# ------------------------------------------------------------------ resume


def build_resume(
    profile: Profile, kind: str, job: JobContext, tailoring: Tailoring | None = None
) -> ResumeDoc:
    layout = LAYOUTS[kind]
    tailoring = tailoring or Tailoring()
    data = profile.data
    claims = profile.claims

    roles: list[RoleBlock] = []
    for index, role in enumerate(data["roles"]):
        limit = layout.role_bullets[min(index, len(layout.role_bullets) - 1)]
        own = [claims[c["id"]] for c in role["claims"]]
        chosen = rank(own, job)[:limit]
        roles.append(
            RoleBlock(
                employer=role["employer"],
                client=role.get("client"),
                client_note=role.get("client_note"),
                location=role.get("location"),
                titles=[
                    (t["title"], f"{format_month(t['start'])} – {format_month(t.get('end'))}")
                    for t in role["titles"]
                ],
                bullets=[tailoring.bullets.get(c.id) or _approved(c, layout) for c in chosen],
            )
        )

    project_rows = data.get("projects") or []
    scored = []
    terms, words = job_terms(job)
    for position, project in enumerate(project_rows):
        own = [claims[c["id"]] for c in project["claims"]]
        best = max((claim_relevance(c, terms, words) for c in own), default=0.0)
        scored.append((-best, position, project, own))
    projects = [
        ProjectBlock(
            name=p["name"],
            tagline=p.get("tagline"),
            note=p.get("note"),
            stack=p.get("stack"),
            bullets=[
                tailoring.bullets.get(c.id) or _approved(c, layout)
                for c in rank(own, job)[: layout.project_bullets]
            ],
        )
        for _score, _pos, p, own in sorted(scored, key=lambda x: (x[0], x[1]))[: layout.projects]
    ]

    # When the layout has fewer summary slots than sentences, a sentence that repeats a
    # bullet ("Leads a team of 10" next to "Lead 10 direct reports") gives up its slot.
    shown = [b.text for r in roles for b in r.bullets] + [
        b.text for p in projects for b in p.bullets
    ]
    summary_claims = [c for c in claims.values() if c.kind == "summary"]
    if tailoring.summary:
        candidates = list(tailoring.summary)
    else:
        # The summary keeps the owner's order: it is written as a paragraph.
        candidates = [_approved(c, layout) for c in summary_claims]
    summary = _without_repeats(candidates, shown, keep=layout.summary_max)[: layout.summary_max]

    return ResumeDoc(
        kind=kind,
        paper=layout.paper,
        contact=profile.contact,
        summary=summary,
        skills=order_skills(data.get("skills") or [], job, layout.skill_groups),
        roles=roles,
        projects_intro=None if layout.prefer_short else data.get("projects_intro"),
        projects=projects,
        certifications=[_approved(c, layout) for c in claims.values() if c.kind == "cert"][
            : layout.certifications
        ],
        education=[_approved(c, layout) for c in claims.values() if c.kind == "education"],
    )


def _without_repeats(
    candidates: Sequence[Sentence], shown: Sequence[str], *, keep: int
) -> list[Sentence]:
    out = list(candidates)
    for sentence in list(candidates):
        if len(out) <= keep:
            break
        if any(repeats(sentence.text, other) for other in shown):
            out.remove(sentence)
    return out


REPEAT_SHARE = 0.55


def repeats(sentence: str, other: str) -> bool:
    """True when most of a sentence's content words (and its numbers) appear in ``other``."""
    if not _stems(sentence):
        return False
    numbers = set(re.findall(r"\d+", sentence))
    if numbers and not numbers & set(re.findall(r"\d+", other)):
        return False
    return overlap_share(sentence, other) >= REPEAT_SHARE


def overlap_share(sentence: str, other: str) -> float:
    """Share of a sentence's content words that also appear in ``other`` (0 to 1)."""
    mine = _stems(sentence)
    return len(mine & _stems(other)) / len(mine) if mine else 0.0


def _stems(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9+#]*", fold(text))
    return {
        w[:-1] if w.endswith("s") and len(w) > 4 else w for w in words if len(w) > 2 or w.isdigit()
    } - _FILLER


_FILLER = frozenset(
    [
        "and",
        "the",
        "for",
        "with",
        "from",
        "into",
        "that",
        "this",
        "are",
        "was",
        "were",
        "has",
        "have",
        "its",
        "our",
        "their",
    ]
)


def order_skills(
    groups: Sequence[Mapping[str, Any]], job: JobContext, limit: int | None
) -> list[tuple[str, list[str]]]:
    """Put the job's technologies first within each group, and matching groups first.

    Only reorders: never adds a skill and never renames one.
    """
    terms, _words = job_terms(job)
    out: list[tuple[int, int, str, list[str], bool]] = []
    for position, group in enumerate(groups):
        items = list(group["items"])
        hits = [i for i in items if any(t in fold(i) for t in terms)]
        rest = [i for i in items if i not in hits]
        out.append((-len(hits), position, group["group"], hits + rest, bool(group.get("keep"))))
    ordered = sorted(out, key=lambda x: (x[0], x[1]))
    if limit is not None:
        # Groups the owner marked "keep" always make the cut; the rest fill by relevance.
        kept = [g for g in ordered if g[4]][:limit]
        others = [g for g in ordered if not g[4]][: limit - len(kept)]
        chosen = {id(g) for g in kept + others}
        ordered = [g for g in ordered if id(g) in chosen]
    return [(name, items) for _h, _p, name, items, _k in ordered]


def _approved(claim: Claim, layout: Layout) -> Sentence:
    text = min(claim.wordings, key=len) if layout.prefer_short else claim.text
    return Sentence(text, (claim.id,), "approved")


# ------------------------------------------------------------------ cover letter


COVER_EVIDENCE = 3  # evidence paragraphs in a cover letter
COVER_TAILORED_MAX = 1  # of which at most this many are model-written


def build_cover_letter(
    profile: Profile, job: JobContext, tailoring: Tailoring | None = None, *, paper: str = "A4"
) -> CoverLetterDoc:
    tailoring = tailoring or Tailoring()
    covers = [c for c in profile.claims.values() if c.kind == "cover"]
    by_role: dict[str, list[Claim]] = {}
    for claim in covers:
        by_role.setdefault(claim.section or "evidence", []).append(claim)
    company = job.company.strip()[:120]
    title = job.title.strip()[:160]
    paragraphs: list[tuple[str | None, Sentence]] = [
        (None, Sentence(f"I'm applying for the {title} role at {company}.", (), "template"))
    ]
    openings = [_plain(c) for c in by_role.get("opening", [])]
    paragraphs += [(None, s) for s in openings]
    evidence = rank(by_role.get("evidence", []), job)
    # Model paragraphs add to the owner's own evidence; they never replace all of it.
    # At most COVER_TAILORED_MAX are used, each must say something the opening and the
    # other kept paragraphs do not, and the rest of the slots go to the owner's evidence
    # paragraphs (most relevant first) that the kept paragraphs did not already cite.
    tailored: list[Sentence] = []
    for s in tailoring.cover or []:
        shown = [o.text for o in openings] + [t.text for t in tailored]
        if len(tailored) < COVER_TAILORED_MAX and not any(repeats(s.text, o) for o in shown):
            tailored.append(s)
    cited = {c for s in tailored for c in s.claims}
    own = [c for c in evidence if c.id not in cited][: COVER_EVIDENCE - len(tailored)]
    paragraphs += [(None, s) for s in tailored]
    paragraphs += [(c.heading, _plain(c)) for c in own]
    paragraphs += [(c.heading, _plain(c)) for c in by_role.get("plan", [])[:1]]
    paragraphs += [(None, _plain(c)) for c in by_role.get("closing", [])]
    return CoverLetterDoc(
        kind="cover_letter",
        paper=paper,
        contact=profile.contact,
        company=company,
        title=title,
        greeting="Dear Hiring Team,",
        paragraphs=paragraphs,
        signoff="Sincerely,",
    )


def _plain(claim: Claim) -> Sentence:
    return Sentence(claim.text, (claim.id,), "approved")


# ------------------------------------------------------------------ helpers


def sentences(doc: ResumeDoc | CoverLetterDoc) -> list[tuple[str, Sentence]]:
    """Every generated sentence with a stable span reference (for claim refs)."""
    out: list[tuple[str, Sentence]] = []
    if isinstance(doc, CoverLetterDoc):
        return [(f"p{i}", s) for i, (_h, s) in enumerate(doc.paragraphs)]
    out += [(f"summary.{i}", s) for i, s in enumerate(doc.summary)]
    for r, role in enumerate(doc.roles):
        out += [(f"role{r}.{i}", s) for i, s in enumerate(role.bullets)]
    for p, project in enumerate(doc.projects):
        out += [(f"project{p}.{i}", s) for i, s in enumerate(project.bullets)]
    out += [(f"cert.{i}", s) for i, s in enumerate(doc.certifications)]
    out += [(f"edu.{i}", s) for i, s in enumerate(doc.education)]
    return out


def plain_text(doc: ResumeDoc | CoverLetterDoc) -> str:
    parts = [s.text for _ref, s in sentences(doc)]
    if isinstance(doc, ResumeDoc):
        parts += [", ".join(items) for _g, items in doc.skills]
        parts += [p.stack or "" for p in doc.projects]
    return "\n".join(parts)


def to_dict(doc: ResumeDoc | CoverLetterDoc) -> dict[str, Any]:
    return asdict(doc)
