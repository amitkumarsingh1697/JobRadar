"""Evidence-based eligibility and hard filters (spec §2, §5.6, §6). Pure functions.

Rules that matter:
- "Remote" never means "India allowed" by itself. India eligibility is ``confirmed`` only
  with explicit India evidence, ``likely`` with explicit worldwide/Asia/APAC evidence,
  ``excluded`` with an explicit restriction that leaves India out, else ``unknown``.
- Hard filters return ``eligible``, ``rejected`` (with reasons) or ``uncertain`` (with
  reasons). Missing data never causes a rejection.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum

from jobradar.domain.preferences import Preferences
from jobradar.domain.text import fold


class IndiaEligibility(StrEnum):
    CONFIRMED = "confirmed"
    LIKELY = "likely"
    UNKNOWN = "unknown"
    EXCLUDED = "excluded"


class Eligibility(StrEnum):
    ELIGIBLE = "eligible"
    REJECTED = "rejected"
    UNCERTAIN = "uncertain"


@dataclass(frozen=True, slots=True)
class Evidence:
    quote: str
    source: str  # which field the quote came from


@dataclass(frozen=True, slots=True)
class JobFacts:
    """The subset of a job the domain rules need (built from the DB row)."""

    title: str
    company_status: str | None
    remote_type: str
    locations: tuple[str, ...]
    allowed_regions: tuple[str, ...]
    evidence_quotes: tuple[str, ...]
    description: str
    posted_at: datetime | None
    salary_currency: str | None


_WORLDWIDE = re.compile(r"\b(worldwide|anywhere|global(ly)?|any location|all countries|\*)\b|^\*$")
_ASIA = re.compile(r"\b(asia|apac|asia[- ]pacific|south asia|emea and apac|ist|utc ?\+ ?5:?30)\b")
_RESTRICTIVE = re.compile(
    r"\b(only|must (be )?(based|located|reside)|residents? of|authorized to work in|"
    r"work authorization in|eligible to work in)\b"
)
# A region named next to "remote"/"only" in the title, e.g. "Engineer - US Remote",
# "Backend Engineer (Remote, Canada)", "Developer (EU only)". The title beats a generic
# "Anywhere" region list from an aggregator.
_REGION_WORDS = (
    r"us|usa|u\.s\.?|u\.s\.a\.?|united states|north america|americas|canada|uk|u\.k\.|"
    r"united kingdom|britain|europe|european union|eu|emea|latam|latin america|germany|france|"
    r"spain|portugal|netherlands|poland|brazil|mexico|argentina|colombia|australia|anz|"
    r"new zealand|japan|singapore|philippines|israel|south africa|nigeria|kenya|ireland"
)
_TITLE_REGION = re.compile(
    rf"(?<![a-z])(?P<a>{_REGION_WORDS})(?![a-z])[\s\-–:/,()]*(remote|only|based)\b|"
    rf"\b(remote|only)\b[\s\-–:/,()]*(?<![a-z])(?P<b>{_REGION_WORDS})(?![a-z])"
)
# A region as the title's last part: "Engineer - Canada", "Engineer (Germany)",
# "Engineer, UK". Postings use this for a country-specific opening.
_TITLE_TRAILING_REGION = re.compile(rf"[\-–,(|/]\s*(?P<c>{_REGION_WORDS})\s*\)?\s*$")
# The job's own location line in the description: "Headquarters: Remote, USA",
# "Location: Remote - Canada", "This position is US - Remote Eligible",
# "remote within the United States".
_DESC_REGION = re.compile(
    rf"\b(headquarters|location|work location|job location)\s*:\s*remote\s*[,\-–(]\s*"
    rf"(?P<a>{_REGION_WORDS})(?![a-z])|"
    rf"(?<![a-z])(?P<b>{_REGION_WORDS})\s*[\-–]?\s*remote eligible\b|"
    rf"\bremote\s+(within|in)\s+(the\s+)?(?P<c>{_REGION_WORDS})(?![a-z])",
    re.IGNORECASE,
)
_INDIA_TEXT = re.compile(r"\b(india|indian)\b")
_REMOTE_INDIA_DESC = re.compile(
    r"(remote[^.\n]{0,40}\bindia\b|\bindia\b[^.\n]{0,40}remote|work from anywhere in india|"
    r"hire (in|from) india|open to candidates (in|from) india)"
)


def india_eligibility(
    facts: JobFacts, prefs: Preferences
) -> tuple[IndiaEligibility, list[Evidence]]:
    india_words = {
        fold(x)
        for x in prefs.locations.india
        + prefs.locations.noida
        + prefs.locations.gurugram
        + prefs.locations.ncr
    }
    regions = [fold(r) for r in facts.allowed_regions if r.strip()]
    locations = [fold(loc) for loc in facts.locations if loc.strip()]
    evidence: list[Evidence] = []

    def mentions_india(text: str) -> bool:
        return bool(_INDIA_TEXT.search(text)) or any(
            re.search(rf"\b{re.escape(w)}\b", text) for w in india_words
        )

    # 0. A region restriction in the title ("US Remote") excludes India unless the title
    #    itself names India or a wider region that includes it.
    title = fold(facts.title)
    if _title_region(facts.title, title) and not (
        mentions_india(title) or _WORLDWIDE.search(title) or _ASIA.search(title)
    ):
        evidence.append(Evidence(facts.title, "title"))
        return IndiaEligibility.EXCLUDED, evidence

    # 1. Structured allowed regions (Himalayas, Remotive, WWR).
    if regions:
        if any(mentions_india(r) for r in regions):
            evidence.append(Evidence(", ".join(facts.allowed_regions), "allowed_regions"))
            return IndiaEligibility.CONFIRMED, evidence
        if any(_WORLDWIDE.search(r) for r in regions):
            evidence.append(Evidence(", ".join(facts.allowed_regions), "allowed_regions"))
            return IndiaEligibility.LIKELY, evidence
        if any(_ASIA.search(r) for r in regions):
            evidence.append(Evidence(", ".join(facts.allowed_regions), "allowed_regions"))
            return IndiaEligibility.LIKELY, evidence
        evidence.append(Evidence(", ".join(facts.allowed_regions), "allowed_regions"))
        return IndiaEligibility.EXCLUDED, evidence

    # 2. Locations: an Indian location (remote or not) is explicit evidence.
    for raw, loc in zip(facts.locations, locations, strict=False):
        if mentions_india(loc):
            evidence.append(Evidence(raw, "location"))
            return IndiaEligibility.CONFIRMED, evidence
    for raw, loc in zip(facts.locations, locations, strict=False):
        if _WORLDWIDE.search(loc):
            evidence.append(Evidence(raw, "location"))
            return IndiaEligibility.LIKELY, evidence

    # 3. Description text.
    desc = fold(facts.description)
    match = _REMOTE_INDIA_DESC.search(desc)
    if match:
        evidence.append(
            Evidence(_snippet(facts.description, match.start(), match.end()), "description")
        )
        return IndiaEligibility.CONFIRMED, evidence

    # 4. Remote, but only in one named region: every location is "Remote, USA"-style, or
    #    the description's own location line says so.
    restricted = [
        raw
        for raw, loc in zip(facts.locations, locations, strict=False)
        if "remote" in loc and _title_region(raw, loc)
    ]
    if (
        restricted
        and len(restricted) == len(locations)
        and not any(_WORLDWIDE.search(loc) or _ASIA.search(loc) for loc in locations)
    ):
        evidence.append(Evidence(", ".join(restricted), "location"))
        return IndiaEligibility.EXCLUDED, evidence
    if not mentions_india(desc):
        for m in _DESC_REGION.finditer(facts.description):
            region = m.group("a") or m.group("b") or m.group("c") or ""
            if region.lower() == "us" and not re.fullmatch(r"U\.?S\.?", region):
                continue  # the word "us", not the country
            evidence.append(
                Evidence(_snippet(facts.description, m.start(), m.end()), "description")
            )
            return IndiaEligibility.EXCLUDED, evidence

    # 5. A non-India location with explicit restriction words excludes India.
    if locations and facts.remote_type in ("onsite", "hybrid"):
        evidence.append(Evidence(", ".join(facts.locations), "location"))
        return IndiaEligibility.EXCLUDED, evidence
    restrictive = _RESTRICTIVE.search(desc)
    if restrictive and facts.remote_type == "remote" and not mentions_india(desc):
        evidence.append(
            Evidence(
                _snippet(facts.description, restrictive.start(), restrictive.end()), "description"
            )
        )
        return IndiaEligibility.UNKNOWN, evidence
    return IndiaEligibility.UNKNOWN, evidence


def _title_region(raw: str, folded: str) -> bool:
    matches = [m.group("a") or m.group("b") or "" for m in _TITLE_REGION.finditer(folded)]
    trailing = _TITLE_TRAILING_REGION.search(folded)
    if trailing:
        matches.append(trailing.group("c"))
    for region in matches:
        # "us" must be written as a country code ("US", "U.S."), not the word "us".
        if region == "us" and not re.search(r"\bU\.?S\b", raw):
            continue
        return True
    return False


def location_tier(facts: JobFacts, india: IndiaEligibility, prefs: Preferences) -> int | None:
    """Spec §2 tiers 1–7, or None when there is not enough evidence."""
    locs = " | ".join(fold(x) for x in facts.locations)
    is_remote = facts.remote_type == "remote"
    india_ok = india in (IndiaEligibility.CONFIRMED, IndiaEligibility.LIKELY)
    if is_remote and india_ok:
        return 1 if (facts.salary_currency or "").upper() == "USD" else 2

    def has(words: list[str]) -> bool:
        return any(re.search(rf"\b{re.escape(fold(w))}\b", locs) for w in words)

    if has(prefs.locations.noida):
        return 3
    if has(prefs.locations.gurugram):
        return 4
    if has(prefs.locations.ncr):
        return 5
    if has(prefs.locations.india):
        return 6
    if locs and india == IndiaEligibility.EXCLUDED and not is_remote:
        return 7  # international on-site/hybrid; visa feasibility is checked separately
    return None


_YEARS = re.compile(
    r"(?<![\d.])(?P<min>\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to)\s*(?P<max>\d{1,2})\s*)?\+?\s*"
    r"(?:years?|yrs?)(?:'|’)?\s*(?:of\s+)?(?:[a-z/+#\- ]{0,40}?\s*)?(?:experience|exp\b)",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class ExperienceReq:
    min_years: float | None
    max_years: float | None
    evidence: str | None
    ambiguous: bool = False


# "With over 40 years of experience, Acme..." describes the company, not the job.
_COMPANY_HISTORY = re.compile(
    r"\b(?:over|more than|nearly|almost|around|our|its|their|with|decades?)\W+(?:\w+\W+)?$",
    re.IGNORECASE,
)
MAX_PLAUSIBLE_YEARS = 25  # no job posting asks for more; larger numbers are company history


def _is_requirement(description: str, match: re.Match[str]) -> bool:
    years = int(match.group("min"))
    if years > MAX_PLAUSIBLE_YEARS:
        return False
    before = description[max(0, match.start() - 24) : match.start()]
    return not (years >= 15 and _COMPANY_HISTORY.search(before))


def experience_requirement(description: str) -> ExperienceReq:
    """First explicit 'N+ years ... experience' phrase. Several different minimums → ambiguous.
    Company history ("with over 40 years of experience") is not a requirement."""
    matches = [m for m in _YEARS.finditer(description) if _is_requirement(description, m)]
    if not matches:
        return ExperienceReq(None, None, None)
    first = matches[0]
    minimum = float(first.group("min"))
    maximum = float(first.group("max")) if first.group("max") else None
    if maximum is not None and maximum < minimum:
        minimum, maximum = maximum, minimum
    distinct = {m.group("min") for m in matches}
    return ExperienceReq(
        min_years=minimum,
        max_years=maximum,
        evidence=_snippet(description, first.start(), first.end()),
        ambiguous=len(distinct) > 1,
    )


class Seniority(StrEnum):
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    LEAD = "lead"
    STAFF = "staff"
    MANAGER = "manager"
    UNKNOWN = "unknown"


def seniority_from_title(title: str) -> Seniority:
    t = f" {fold(title)} "
    if re.search(
        r"\b(intern|internship|trainee|junior|jr|graduate|fresher|apprentice|entry level)\b", t
    ):
        return Seniority.JUNIOR
    if re.search(r"\b(head of|director|engineering manager|manager)\b", t):
        return Seniority.MANAGER
    if re.search(r"\b(staff|principal|distinguished|architect)\b", t):
        return Seniority.STAFF
    if re.search(r"\b(lead|tech lead|team lead)\b", t):
        return Seniority.LEAD
    if re.search(r"\b(senior|sr|snr|sde ?(ii|iii|2|3)|engineer (ii|iii|2|3))\b", t):
        return Seniority.SENIOR
    if re.search(r"\b(engineer|developer|programmer|sde)\b", t):
        return Seniority.MID
    return Seniority.UNKNOWN


@dataclass(slots=True)
class FilterResult:
    eligibility: Eligibility
    reasons: list[str] = field(default_factory=list)
    uncertainties: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)


_NO_VISA = re.compile(
    r"\b(no|not|unable to|cannot|can't) (offer |provide )?(visa )?sponsor", re.IGNORECASE
)


def hard_filters(
    facts: JobFacts,
    india: IndiaEligibility,
    tier: int | None,
    exp: ExperienceReq,
    prefs: Preferences,
    now: datetime,
) -> FilterResult:
    rejected: list[str] = []
    uncertain: list[str] = []
    flags: list[str] = []
    title = f" {fold(facts.title)} "

    if facts.company_status == "blocked":
        rejected.append("company is on the blocklist")

    for family, phrases in prefs.roles.excluded_families.items():
        hit = next((p for p in phrases if f" {fold(p).strip()} " in title), None)
        if hit:
            label = (
                "junior or intern role" if family == "junior" else "role outside your target roles"
            )
            rejected.append(f"{label} (title contains '{hit.strip()}')")
            break

    if exp.max_years is not None and exp.max_years <= prefs.experience.junior_max_years:
        rejected.append(f"requires at most {exp.max_years:g} years: clearly junior")
    elif exp.min_years is not None and exp.min_years > prefs.experience.upper_bound:
        uncertain.append(f"requires {exp.min_years:g}+ years (above your upper bound)")
    if exp.ambiguous:
        flags.append("experience requirement is ambiguous (several different figures)")

    if facts.posted_at is not None:
        age_days = (now - facts.posted_at).total_seconds() / 86400
        if age_days > prefs.freshness.exclude_days and not prefs.freshness.allow_stale:
            rejected.append(
                f"posted {age_days:.0f} days ago (older than {prefs.freshness.exclude_days})"
            )
        elif age_days > prefs.freshness.flag_days:
            flags.append(f"posted {age_days:.0f} days ago")
    else:
        flags.append("posting date unknown")

    if india == IndiaEligibility.EXCLUDED and facts.remote_type == "remote":
        rejected.append("remote role restricted to regions that exclude India")
    elif tier == 7:
        if _NO_VISA.search(facts.description):
            rejected.append("international role without visa sponsorship")
        else:
            uncertain.append("international role: visa sponsorship not stated")
    elif india == IndiaEligibility.UNKNOWN and facts.remote_type == "remote":
        uncertain.append("remote role: India eligibility not stated")
    elif tier is None and india == IndiaEligibility.UNKNOWN:
        uncertain.append("location or remote eligibility unknown")

    if rejected:
        return FilterResult(Eligibility.REJECTED, rejected, uncertain, flags)
    if uncertain:
        return FilterResult(Eligibility.UNCERTAIN, [], uncertain, flags)
    return FilterResult(Eligibility.ELIGIBLE, [], [], flags)


def _snippet(text: str, start: int, end: int, pad: int = 60) -> str:
    s = max(0, start - pad)
    e = min(len(text), end + pad)
    return ("…" if s else "") + " ".join(text[s:e].split()) + ("…" if e < len(text) else "")
