"""Claim-provenance validator: a generated sentence may only restate cited claims.

Checks for every sentence (TEST_STRATEGY.md §3 "Materials"):

1. It cites at least one claim, and every cited id exists in the approved profile.
2. Every number in it (years, percentages, counts, versions) appears in a cited claim.
3. Every employer or client it names belongs to a cited claim.
4. Every technology it names appears in a cited claim or in the owner's skills.
5. It contains no link, e-mail address or phone number (contact details come from the
   profile header, never from generated text).
6. Its content words are mostly grounded in the cited claims (catches invented facts
   that carry no number or keyword).

Context words (the target company and job title) are allowed where the caller says so,
for example "I'm applying for the Senior Engineer role at Acme".
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from jobradar.domain.claims import Claim, Profile
from jobradar.domain.scoring import TECH_TERMS, TERM_ALIASES
from jobradar.domain.text import fold

GROUNDING_MIN = 0.5
# Linking words a cover letter or summary needs that carry no fact of their own. They count
# as grounded; facts (numbers, employers, technologies) are still checked separately.
_PROSE_TEXT = """
    role team teams work worked working bring brings help helps helped build built
    building join joining apply applying position opportunity experience experienced
    engineering engineer engineers software system systems product products platform
    platforms company companies years year ready want excited eager keen look looking
    forward contribute contributing deliver delivered delivering focus focused
    strong solid hands-on practical approach skills skill ability able background
    track record proven like similar same kind way ways problems problem solve solving
    end owner ownership own owned day first next new well good better best fit
    """
_PROSE = frozenset(_PROSE_TEXT.split())
MAX_SENTENCE = 450
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
_WORD = re.compile(r"[a-z][a-z0-9+#.\-]*[a-z0-9+#]|[a-z]")
_LINK = re.compile(r"(https?://|www\.|\b[\w.-]+\.(com|io|in|org|net|dev|ai)\b)", re.IGNORECASE)
# A model sometimes writes its citations into the prose: "claims [exp.acme.api]".
_CITATION = re.compile(r"\[[^\]]*\]|\bclaims?\s*[:\[(]", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_PHONE = re.compile(r"\+?\d[\d\s()-]{8,}\d")
_STOP = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "been",
        "being",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "he",
        "her",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "more",
        "most",
        "my",
        "no",
        "not",
        "of",
        "on",
        "or",
        "our",
        "out",
        "over",
        "own",
        "she",
        "so",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "across",
        "also",
        "after",
        "all",
        "any",
        "before",
        "both",
        "each",
        "few",
        "just",
        "only",
        "other",
        "same",
        "some",
        "about",
        "against",
        "between",
        "during",
        "further",
        "here",
        "once",
        "again",
        "am",
        "i'm",
        "i've",
        "i'd",
        "i'll",
        "it's",
        "that's",
        "role",
        "team",
        "teams",
        "work",
        "working",
        "worked",
        "help",
        "helped",
        "helping",
        "years",
        "year",
        "experience",
    ]
)


@dataclass(frozen=True, slots=True)
class Sentence:
    text: str
    claims: tuple[str, ...]
    origin: str = "approved"  # approved (verbatim claim wording) or llm


@dataclass(frozen=True, slots=True)
class Problem:
    code: str
    detail: str


@dataclass(frozen=True, slots=True)
class SentenceReport:
    text: str
    claims: tuple[str, ...]
    origin: str
    problems: tuple[Problem, ...] = ()
    grounding: float | None = None

    @property
    def ok(self) -> bool:
        return not self.problems


@dataclass(slots=True)
class Context:
    """Words a sentence may use without a claim: the target company and job title."""

    company: str | None = None
    title: str | None = None
    extra_terms: set[str] = field(default_factory=set)

    def words(self) -> set[str]:
        text = " ".join(x for x in (self.company, self.title) if x)
        return set(_words(text)) | {fold(t) for t in self.extra_terms}

    def numbers(self) -> set[str]:
        text = " ".join(x for x in (self.company, self.title) if x)
        return set(_NUMBER.findall(text))


def check_sentence(
    sentence: Sentence, profile: Profile, context: Context | None = None
) -> SentenceReport:
    context = context or Context()
    problems: list[Problem] = []
    text = sentence.text.strip()
    if not text:
        problems.append(Problem("empty", "the sentence is empty"))
    if len(text) > MAX_SENTENCE:
        problems.append(Problem("too_long", f"longer than {MAX_SENTENCE} characters"))
    template = sentence.origin == "template"  # fixed wording around context words only
    if not sentence.claims and not template:
        problems.append(Problem("no_citation", "cites no claim"))
    unknown = [c for c in sentence.claims if c not in profile.claims]
    if unknown:
        problems.append(Problem("unknown_claim", ", ".join(sorted(unknown))[:200]))
    cited = [profile.claims[c] for c in sentence.claims if c in profile.claims]
    source = _source_text(cited, profile)
    folded = fold(text)

    bare = text
    for word in (context.company, context.title):
        if word:
            bare = bare.replace(word, " ")
    if _LINK.search(bare) or _EMAIL.search(bare) or _PHONE.search(bare):
        problems.append(Problem("contact_or_link", "contains a link, e-mail or phone number"))
    if sentence.origin != "approved" and (
        _CITATION.search(text) or any(_contains(folded, fold(c)) for c in profile.claims)
    ):
        problems.append(Problem("citation_in_text", "contains a claim id or citation marker"))

    allowed_numbers = set(_NUMBER.findall(source)) | context.numbers()
    for number in _NUMBER.findall(text):
        if number not in allowed_numbers:
            problems.append(Problem("unsupported_number", number))

    named = fold(" ".join(x for x in (context.company, context.title) if x))
    cited_orgs = {fold(x) for c in cited for x in (c.employer, c.client) if x}
    for org in profile.employers():
        key = fold(org)
        if (
            _contains(folded, key)
            and key not in cited_orgs
            and not _contains(source, key)
            and not _contains(named, key)
        ):
            problems.append(Problem("unsupported_employer", org))

    skills = fold(" ".join(profile.skill_items()))
    for term in _tech_terms(folded):
        if not any(_contains(_canon(t), term) for t in (source, skills, named)):
            problems.append(Problem("unsupported_technology", term))

    grounding = None
    if sentence.origin != "approved" and cited:
        words = [w for w in _words(text) if w not in _STOP and len(w) > 2]
        allowed = set(_words(source)) | context.words() | set(_words(skills)) | _PROSE
        if words:
            grounding = sum(1 for w in words if _grounded(w, allowed)) / len(words)
            if grounding < GROUNDING_MIN:
                problems.append(
                    Problem("ungrounded", f"only {grounding:.0%} of its words come from claims")
                )
    elif sentence.origin == "approved" and cited and not _is_wording(text, cited):
        problems.append(Problem("not_approved_wording", "text differs from the claim"))

    return SentenceReport(
        text, tuple(sentence.claims), sentence.origin, tuple(_dedupe(problems)), grounding
    )


def check_all(
    sentences: Iterable[Sentence], profile: Profile, context: Context | None = None
) -> list[SentenceReport]:
    return [check_sentence(s, profile, context) for s in sentences]


def keyword_coverage(
    job_text: str, material_text: str, profile_text: Sequence[str]
) -> dict[str, list[str]]:
    """Diagnostic only: JD technologies the material mentions, and those it does not.

    It never adds terms; the owner sees which gaps are real (not anywhere in the profile:
    skills, claims, tags or project stacks) and which are only unmentioned (in the profile
    but not selected). Spellings of one technology ("postgres", "postgresql") count once.
    """
    jd = set(_tech_terms(fold(job_text)))
    mat = set(_tech_terms(fold(material_text)))
    profile_terms = _canon(fold(" ".join(profile_text)))
    return {
        "covered": sorted(jd & mat),
        "in_profile_not_used": sorted(t for t in jd - mat if _contains(profile_terms, t)),
        "not_in_profile": sorted(t for t in jd - mat if not _contains(profile_terms, t)),
    }


def tech_terms(text: str) -> list[str]:
    return _tech_terms(fold(text))


# ------------------------------------------------------------------ helpers


def _source_text(cited: Sequence[Claim], profile: Profile) -> str:
    parts: list[str] = []
    for claim in cited:
        parts += [*claim.wordings, *claim.tags]
        parts += [x for x in (claim.employer, claim.client, claim.heading) if x]
    return fold(" ".join(parts))


def _canon(folded: str) -> str:
    """Rewrite alias spellings to their canonical term ("postgres" -> "postgresql")."""
    for alias, canonical in TERM_ALIASES.items():
        folded = re.sub(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", canonical, folded)
    return folded


def _tech_terms(folded: str) -> list[str]:
    folded = _canon(folded)
    found = [term for term in TECH_TERMS if term not in TERM_ALIASES and _contains(folded, term)]
    # A longer term ("spring boot") covers the shorter one inside it ("spring").
    return [t for t in found if not any(t != o and _contains(o, t) for o in found)]


def _contains(haystack: str, needle: str) -> bool:
    if not needle:
        return False
    pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
    return re.search(pattern, haystack) is not None


def _words(text: str) -> list[str]:
    return _WORD.findall(fold(text))


def _grounded(word: str, allowed: set[str]) -> bool:
    if word in allowed:
        return True
    stem = _stem(word)
    return any(_stem(a) == stem for a in allowed if a[:3] == word[:3])


def _stem(word: str) -> str:
    for suffix in ("ations", "ation", "ings", "ing", "ers", "er", "ed", "es", "s", "ly"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 4:
            return word[: -len(suffix)]
    return word


def _is_wording(text: str, cited: Sequence[Claim]) -> bool:
    norm = _norm(text)
    return any(_norm(w) == norm for c in cited for w in c.wordings)


def _norm(text: str) -> str:
    return " ".join(fold(text).split()).rstrip(".")


def _dedupe(problems: list[Problem]) -> list[Problem]:
    seen: set[tuple[str, str]] = set()
    out = []
    for p in problems:
        if (p.code, p.detail) not in seen:
            seen.add((p.code, p.detail))
            out.append(p)
    return out
