"""Answers the user saved and approved, and which form question each one may answer (JR-P3-01).

An answer is only ever the user's own words. A question gets one when it is clearly about a
topic they answered, or when it is word for word a question they answered before. Anything
else stays blank and is listed for them. Never answered here, whatever was saved:

* questions about gender, ethnicity, disability, veteran status and the like;
* declarations ("I certify…", "I agree…");
* work permission or sponsorship for another country than the one the answer is about.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

MAX_ANSWER = 5000
MAX_QUESTION = 500


@dataclass(frozen=True, slots=True)
class Topic:
    label: str
    example: str
    pattern: re.Pattern[str]
    by_country: bool = False


def _p(text: str) -> re.Pattern[str]:
    return re.compile(text, re.IGNORECASE)


TOPICS: dict[str, Topic] = {
    "notice_period": Topic(
        "Notice period", "60 days",
        _p(r"\bnotice period\b|\bhow (soon|early) (can|could|are) you (join|start|able to)"),
    ),
    "current_pay": Topic(
        "Current pay", "₹40 lakh a year",
        _p(r"\b(current|present|existing)\b.{0,30}\b(ctc|salary|compensation|pay|remuneration)\b"),
    ),
    "expected_pay": Topic(
        "Expected pay", "₹60 lakh a year",
        _p(r"\b(expected|desired|target)\b.{0,30}\b(ctc|salary|compensation|pay|remuneration)\b"
           r"|\b(salary|compensation|pay|ctc) (expectations?|requirements?)\b"),
    ),
    "relocation": Topic(
        "Willing to relocate", "Yes",
        _p(r"\b(willing|open|able|ready|comfortable)\b.{0,30}\brelocat"),
    ),
    "work_authorization": Topic(
        "Allowed to work in the country", "Yes",
        _p(r"\b(authori[sz]ed|eligible|legally|right|permitted|permission)\b.{0,40}\bwork\b"
           r"|\bwork (authori[sz]ation|permit)\b"),
        by_country=True,
    ),
    "sponsorship": Topic(
        "Need visa sponsorship", "No",
        _p(r"\bsponsor(ship|ed)?\b"), by_country=True,
    ),
    "total_experience": Topic(
        "Total years of experience", "10",
        _p(r"\btotal\b.{0,30}\b(years?|experience)\b|^\W*(number of )?years of "
           r"((work|professional|overall) )?experience\W*$"),
    ),
    "heard_from": Topic(
        "How you heard about the job", "Job search",
        _p(r"\bhow did you (hear|learn|find out)\b|\bhow you heard\b"),
    ),
}  # fmt: skip

_PRIVATE = _p(
    r"\b(gender|sex|sexual|pronouns?|race|racial|ethnic\w*|hispanic|latin[oax]|veteran|"
    r"disab\w+|transgender|lgbt\w*|religio\w+|caste|marital|date of birth|age|"
    r"nationality|criminal|convict\w+)\b"
)
_DECLARATION = _p(
    r"\bi (hereby )?(certify|agree|acknowledge|consent|confirm|understand|accept|declare)\b"
    r"|\bdo you (agree|consent|acknowledge|accept)\b|\b(privacy (policy|notice)|gdpr)\b"
    r"|\bsignature\b"
)
# "How many years with Java?" is not a question about total experience.
_SKILL_YEARS = _p(r"\b(experience|years?)\b.{0,40}\b(with|in|using|on|as an?)\b\s+\w+")
# Two-letter forms are case-sensitive: "contact us" is not the United States.
_COUNTRIES: dict[str, re.Pattern[str]] = {
    code: re.compile(text)
    for code, text in {
        "IN": r"(?i:\bindia\b)",
        "US": r"(?i:\b(united states|america)\b)|\bU\.?S\.?(A\.?)?(?!\w)",
        "GB": r"(?i:\b(united kingdom|britain|england)\b)|\bU\.?K\.?(?!\w)",
        "CA": r"(?i:\bcanada\b)",
        "DE": r"(?i:\bgermany\b)",
        "FR": r"(?i:\bfrance\b)",
        "NL": r"(?i:\bnetherlands\b)",
        "IE": r"(?i:\bireland\b)",
        "ES": r"(?i:\bspain\b)",
        "PL": r"(?i:\bpoland\b)",
        "PT": r"(?i:\bportugal\b)",
        "CH": r"(?i:\bswitzerland\b)",
        "SE": r"(?i:\bsweden\b)",
        "AU": r"(?i:\baustralia\b)",
        "SG": r"(?i:\bsingapore\b)",
        "AE": r"(?i:\b(uae|emirates|dubai)\b)",
        "JP": r"(?i:\bjapan\b)",
        "IL": r"(?i:\bisrael\b)",
        "BR": r"(?i:\bbrazil\b)",
        "MX": r"(?i:\bmexico\b)",
    }.items()
}
_OTHER_REGION = _p(r"\b(european union|europe|eu|eea|schengen)\b")


@dataclass(frozen=True, slots=True)
class Answer:
    """One saved answer: about a topic, or to one exact question."""

    id: str
    topic: str | None
    question: str
    text: str
    country_code: str | None = None


@dataclass(frozen=True, slots=True)
class Reply:
    """What one form question gets: an answer, or the reason it stays blank."""

    answer: Answer | None
    note: str | None = None
    yours: bool = False  # never answered by JobRadar, whatever is saved


def normalize(question: str) -> str:
    """Two wordings are the same question only when nothing but case, spacing and
    punctuation differs."""
    return " ".join(re.sub(r"[^\w]+", " ", question.casefold()).split())


def is_private(question: str) -> bool:
    return bool(_PRIVATE.search(question))


def topics_of(question: str) -> list[str]:
    found = [k for k, t in TOPICS.items() if t.pattern.search(question)]
    if "total_experience" in found and _SKILL_YEARS.search(question):
        found.remove("total_experience")
    if "sponsorship" in found and "work_authorization" in found:
        # "Will you require sponsorship for work authorization?" asks about sponsorship;
        # "Are you authorized to work without sponsorship?" asks for permission.
        found.remove("sponsorship" if re.search(r"\bwithout\b", question, re.I)
                     else "work_authorization")  # fmt: skip
    return found


def countries_in(question: str) -> set[str]:
    found = {code for code, p in _COUNTRIES.items() if p.search(question)}
    return found | ({"EU"} if _OTHER_REGION.search(question) else set())


def reply_to(question: str, answers: Sequence[Answer], job_countries: Iterable[str] = ()) -> Reply:
    """The saved answer for ``question``, or why there is none."""
    if _PRIVATE.search(question):
        return Reply(None, "Personal question: only you answer this.", yours=True)
    if _DECLARATION.search(question):
        return Reply(None, "A declaration: only you can make it.", yours=True)
    asked = normalize(question)
    for a in answers:
        if a.topic is None and asked and normalize(a.question) == asked:
            return Reply(a)
    topics = topics_of(question)
    if len(topics) > 1:
        return Reply(None, "It asks more than one thing.")
    if not topics:
        return Reply(None, "No saved answer.")
    topic = TOPICS[topics[0]]
    saved = [a for a in answers if a.topic == topics[0]]
    if not saved:
        return Reply(None, f"No saved answer for “{topic.label}”.")
    if not topic.by_country:
        return Reply(saved[0])
    about = countries_in(question) or set(job_countries)
    if len(about) != 1:
        return Reply(None, "It isn't clear which country this is about.")
    (country,) = about
    match = next((a for a in saved if a.country_code == country), None)
    return Reply(match) if match else Reply(None, "Your saved answer is about another country.")


def option_for(answer: str, options: Sequence[str]) -> str | None:
    """The one listed option that says exactly the saved answer, else None."""
    wanted = normalize(answer)
    hits = [o for o in options if normalize(o) == wanted]
    return hits[0] if len(hits) == 1 else None
