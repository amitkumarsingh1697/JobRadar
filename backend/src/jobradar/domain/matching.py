"""Per-user matching: eligibility, relevance, preference fit, rank (JOB_MATCHING_ENGINE).

Pure functions over three summaries: :class:`Candidate` (the career profile, approved
role families and their settings), :class:`Wants` (where and how the user searches)
and :class:`Posting` (one job's stored facts). Skills and families are taxonomy slugs.

The stages stay apart (§1):

1. **Eligibility** (§5): can this user plausibly apply? Each rule passes, fails or is
   unknown. Missing data never fails a rule (PRD-MATCH-004).
2. **Relevance** (§2): how well the requirements meet the profile. A weighted mean over
   the components that are *known* for this pair; ``coverage`` is the known weight.
   Preferences never enter it.
3. **Preference fit**: location priority, arrangement, salary against the floor, and
   employer choice.
4. **Rank** = 0.75 × relevance pulled toward 50 by missing evidence + 0.25 × fit.
   The band (strong, good, partial, weak) reads that evidence-weighted relevance too.

Explanations are template keys with facts as parameters (§6); :func:`render` turns them
into text. Nothing here speaks of a chance of being hired (PRD-MATCH-008).

Deviations from the spec, until the data exists: the ``domain`` and
``education_certs`` components are always unknown (postings carry no extracted domain
or degree requirement yet), so they never count for or against a job.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from jobradar.domain import taxonomy as tax
from jobradar.domain.lifecycle import ENDED
from jobradar.domain.match import band as band_of
from jobradar.domain.remote_evidence import LABEL, LOCKS_TO, RemoteEvidence
from jobradar.domain.text import normalize_title

SCORING_VERSION = "m2.0"

WEIGHTS: dict[str, float] = {
    "core_skills": 0.30,
    "role_alignment": 0.20,
    "seniority_experience": 0.15,
    "technical_depth": 0.10,
    "domain": 0.10,
    "leadership": 0.10,
    "education_certs": 0.05,
}
IMPORTANCE = {"required": 1.0, "preferred": 0.4, "mentioned": 0.15}
STALE_SKILL_YEARS = 5
STALE_SKILL_CREDIT = 0.6
UNVERIFIED_CREDIT = 0.5
EQUIVALENCE_CAP = 0.7
LOW_EVIDENCE = 0.6
UNKNOWN_RELEVANCE = 50.0  # what the unknown part of the evidence counts as
DEPTH_CATEGORIES = frozenset({"architecture", "practice"})
LEADERSHIP_SKILL_CATEGORIES = frozenset({"leadership", "engineering_management"})
PREF_WEIGHTS = {"location": 0.40, "arrangement": 0.25, "salary": 0.25, "employer": 0.10}
PRIORITY_FIT = {1: 100.0, 2: 75.0, 3: 50.0}
# Preference-fit points for salary. Meeting the minimum is full marks unless a preferred
# amount is set; then only the preferred amount is.
SALARY_FIT = {"meets_target": 100.0, "meets_floor": 100.0, "near_floor": 50.0,
              "below_floor": 20.0}  # fmt: skip
MEETS_FLOOR_WITH_TARGET = 85.0
RELEVANCE_SHARE = 0.75

# Seniority as a position on one scale, so distance works across ladders.
RANK: dict[str, float] = {
    "intern": 0, "junior": 1, "mid": 2, "senior": 3, "lead": 3.5, "staff": 4,
    "principal": 5, "manager": 4, "senior_manager": 5, "director": 6, "executive": 7,
}  # fmt: skip
LEADERSHIP_RANK = {"none": 0, "mentor": 1, "tech_lead": 2, "people_manager": 3,
                   "manager_of_managers": 4}  # fmt: skip
MANAGER_LEVELS = frozenset({"manager", "senior_manager", "director", "executive"})
YEARS_TO_LEVEL = ((1.0, "intern"), (2.5, "junior"), (5.0, "mid"), (9.0, "senior"),
                  (13.0, "staff"))  # fmt: skip

_EMPLOYMENT = {
    "full_time": ("full time", "fulltime", "full-time", "permanent", "regular"),
    "part_time": ("part time", "parttime", "part-time"),
    "contract": ("contract", "contractor", "freelance", "consultant"),
    "internship": ("intern", "internship"),
    "temporary": ("temporary", "temp", "fixed term", "seasonal"),
}
_PERIOD_PER_YEAR = {"hour": Decimal(2080), "day": Decimal(260), "week": Decimal(52),
                    "month": Decimal(12), "year": Decimal(1)}  # fmt: skip

PASS, UNKNOWN, FAIL = "pass", "unknown", "fail"


# ------------------------------------------------------------------------- inputs


@dataclass(frozen=True, slots=True)
class SkillFact:
    tier: str = "secondary"  # primary | secondary
    last_used_year: int | None = None
    usable: bool = True  # verified, or extracted with enough confidence


@dataclass(frozen=True, slots=True)
class FamilyChoice:
    priority: int | None = None
    seniority_min: str | None = None
    seniority_max: str | None = None
    excluded_titles: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Candidate:
    skills: dict[str, SkillFact]  # taxonomy slug -> fact
    approved: dict[str, FamilyChoice]  # family slug -> settings
    rejected: frozenset[str] = frozenset()
    seniority: str | None = None
    experience_months: int | None = None
    leadership: str | None = None  # LEADERSHIP_RANK key, None = unknown
    profile_version: int = 0
    # Role-track ordering (JR_ROLE_PRIORITY_STEP): an approved family at priority n counts
    # 1 - step × (n - 1) for role alignment. 0, the default, ignores priorities entirely.
    priority_step: float = 0.0
    # JR_REQUIRE_ROLE_FAMILY: a posting whose title maps to no role family counts as an
    # unrelated role (role alignment 0) instead of unknown. Off by default.
    require_family: bool = False
    # JR_ROLE_FAMILY_GATE: once families are approved, a posting whose title maps to none of
    # them (or their parents/children) is ineligible, not just ranked low. Off by default.
    family_gate: bool = False
    # JR_EXPERIENCE_MAX_YEARS: a posting asking for more years than this is ineligible.
    # None, the default, sets no limit.
    max_required_years: float | None = None


@dataclass(frozen=True, slots=True)
class Place:
    country: str
    city: str | None = None
    priority: int = 1
    arrangements: frozenset[str] = frozenset({"remote", "hybrid", "onsite"})
    relocate: bool = False
    needs_sponsorship: str = "unknown"
    authorized: str = "unknown"


@dataclass(frozen=True, slots=True)
class Floor:
    amount: Decimal
    currency: str
    period: str
    component: str = "base"
    usd_annual: Decimal | None = None  # the floor in USD a year, when a rate is known
    target: Decimal | None = None  # the preferred amount, same currency and period
    flex_pct: int = 0  # how far below the floor still counts as "near" (JR-P1-06)

    @property
    def annual(self) -> Decimal:
        return self.amount * _PERIOD_PER_YEAR[self.period]

    @property
    def target_annual(self) -> Decimal | None:
        return None if self.target is None else self.target * _PERIOD_PER_YEAR[self.period]

    @property
    def near_annual(self) -> Decimal:
        """The lowest yearly amount still within the user's stated flexibility."""
        return self.annual * (Decimal(100) - Decimal(self.flex_pct)) / Decimal(100)

    def _usd(self, annual: Decimal) -> Decimal | None:
        if self.usd_annual is None or not self.annual:
            return None
        return self.usd_annual * annual / self.annual


@dataclass(frozen=True, slots=True)
class Wants:
    places: tuple[Place, ...] = ()
    remote_mode: str = "any"
    excluded_locations: tuple[str, ...] = ()
    floor: Floor | None = None
    include_undisclosed_salary: bool = True
    employment_types: frozenset[str] = frozenset({"full_time"})
    freshness_max_days: int = 30
    followed: frozenset[str] = frozenset()  # employer ids
    excluded_employers: frozenset[str] = frozenset()
    country_regions: dict[str, frozenset[str]] = field(default_factory=dict)
    prefs_revision: int = 0

    @property
    def residence(self) -> Place | None:
        """The first enabled country at the best priority: where remote work happens."""
        return min(self.places, key=lambda p: p.priority) if self.places else None


@dataclass(frozen=True, slots=True)
class Pay:
    component: str  # base | total | ote | ...
    disclosure: str
    currency: str | None
    period: str
    annual_min: Decimal | None
    annual_max: Decimal | None
    usd_annual_max: Decimal | None = None


@dataclass(frozen=True, slots=True)
class Office:
    country: str | None
    city: str | None = None
    raw: str = ""


@dataclass(frozen=True, slots=True)
class Posting:
    title: str
    employer_id: str | None = None
    skills: dict[str, str] = field(default_factory=dict)  # slug -> required|preferred|mentioned
    families: tuple[tax.Mapping, ...] = ()
    experience_min: float | None = None  # years
    employment_type: str | None = None
    lifecycle: str | None = None
    first_seen_at: datetime | None = None
    posted_at: datetime | None = None  # the date the source gives (original or last published)
    offices: tuple[Office, ...] = ()
    arrangement: str = "unknown"  # remote | hybrid | onsite | unknown
    remote_scope: str = "unknown"
    remote_countries: frozenset[str] = frozenset()
    remote_regions: frozenset[str] = frozenset()
    visa: str = "unknown"  # offered | not_offered | unknown
    pay: tuple[Pay, ...] = ()
    # Soft signals from the text about who may take it (JR-P1-01, domain/remote_evidence)
    evidence: RemoteEvidence | None = None


# ------------------------------------------------------------------------ outputs


@dataclass(frozen=True, slots=True)
class Reason:
    key: str
    params: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {"key": self.key, "params": self.params}


@dataclass(frozen=True, slots=True)
class Result:
    eligibility: str
    rules: dict[str, str]  # rule -> pass | unknown | fail
    geo_eligibility: str
    relevance: float | None
    coverage: float
    components: dict[str, float | None]  # None = unknown
    preference_fit: float
    rank_score: float
    band: str
    confidence: str
    low_evidence: bool
    families: tuple[str, ...]
    primary_family: str | None
    salary_status: str | None
    reasons: tuple[Reason, ...]
    scoring_version: str = SCORING_VERSION


# ------------------------------------------------------------------------- engine


def evaluate(t: tax.Taxonomy, c: Candidate, w: Wants, p: Posting, now: datetime) -> Result:
    reasons: list[Reason] = []
    rules = _eligibility(t, c, w, p, now, reasons)
    eligibility = _overall(rules)
    geo = {PASS: "eligible", UNKNOWN: "unknown", FAIL: "ineligible"}[rules["location"]]
    components = {
        "core_skills": _core_skills(t, c, p, now.year, reasons),
        "role_alignment": _role_alignment(t, c, p, reasons),
        "seniority_experience": _seniority(c, p, reasons),
        "technical_depth": _depth(t, c, p, now.year),
        "domain": None,
        "leadership": _leadership(t, c, p, reasons),
        "education_certs": None,
    }
    known = {k: v for k, v in components.items() if v is not None}
    coverage = sum(WEIGHTS[k] for k in known)
    relevance = (
        round(100 * sum(WEIGHTS[k] * v for k, v in known.items()) / coverage, 1)
        if coverage
        else None
    )
    low = coverage < LOW_EVIDENCE
    if low:
        reasons.append(Reason("evidence.low", {"coverage": round(coverage * 100)}))
    salary_status = _salary_status(w.floor, p.pay)
    reasons.append(Reason(f"salary.{salary_status or 'no_floor'}"))
    fit = _preference_fit(w, p, rules, salary_status)
    adjusted = (
        UNKNOWN_RELEVANCE
        if relevance is None
        else relevance * coverage + UNKNOWN_RELEVANCE * (1 - coverage)
    )
    rank = round(RELEVANCE_SHARE * adjusted + (1 - RELEVANCE_SHARE) * fit, 1)
    families = tuple(m.family for m in p.families)
    approved = [m for m in p.families if _related_approved(t, c, m.family)]
    chosen = approved or list(p.families)
    primary = chosen[0] if chosen else None
    return Result(
        eligibility=eligibility,
        rules=rules,
        geo_eligibility=geo,
        relevance=relevance,
        coverage=round(coverage, 3),
        components={k: None if v is None else round(v, 3) for k, v in components.items()},
        preference_fit=round(fit, 1),
        rank_score=rank,
        # The band reads the evidence-weighted score: a job whose few known parts all fit
        # is not "strong" when most of what matters is unknown (M3.4h).
        band=band_of(None if relevance is None else adjusted),
        confidence=_confidence(coverage, eligibility),
        low_evidence=low,
        families=families,
        primary_family=primary.family if primary else None,
        salary_status=salary_status,
        reasons=tuple(reasons),
    )


def _overall(rules: dict[str, str]) -> str:
    if FAIL in rules.values():
        return "ineligible"
    if rules["location"] == UNKNOWN:
        return "unknown"
    if rules["authorization"] == UNKNOWN:
        return "likely_eligible"
    return "eligible"


def _confidence(coverage: float, eligibility: str) -> str:
    if coverage >= 0.8 and eligibility in ("eligible", "ineligible"):
        return "high"
    return "medium" if coverage >= LOW_EVIDENCE else "low"


# -------------------------------------------------------------------- eligibility


def _eligibility(
    t: tax.Taxonomy, c: Candidate, w: Wants, p: Posting, now: datetime, reasons: list[Reason]
) -> dict[str, str]:
    location, place = _location(w, p, reasons)
    rules = {
        "location": location,
        "authorization": _authorization(w, p, place, reasons),
        "seniority": _seniority_rule(c, p, reasons),
        "employment_type": _employment(w, p, reasons),
        "exclusion": _exclusion(c, w, p, reasons),
        "lifecycle": FAIL if p.lifecycle in {str(s) for s in ENDED} else PASS,
        "freshness": _freshness(w, p, now),
    }
    # Opt-in rules: present only when switched on, so default results are unchanged.
    if c.family_gate and c.approved:
        rules["role"] = _role_gate(t, c, p, reasons)
    if c.max_required_years is not None:
        rules["experience"] = _experience_rule(c.max_required_years, p, reasons)
    if rules["lifecycle"] == FAIL:
        reasons.append(Reason("eligibility.lifecycle.ended", {"status": p.lifecycle}))
    if rules["freshness"] == FAIL:
        reasons.append(Reason("eligibility.freshness.old", {"days": w.freshness_max_days}))
    return rules


def _place_for(w: Wants, country: str | None, city: str | None) -> Place | None:
    """The user's place that covers a country and city: the city row, else the country."""
    rows = [pl for pl in w.places if pl.country == country]
    exact = [pl for pl in rows if pl.city and city and pl.city.casefold() == city.casefold()]
    whole = [pl for pl in rows if pl.city is None]
    best = exact or whole or rows
    return min(best, key=lambda pl: pl.priority) if best else None


def _office_match(w: Wants, p: Posting) -> tuple[Place, Office] | None:
    for office in p.offices:
        if office.country and (place := _place_for(w, office.country, office.city)):
            return place, office
    return None


def _location(w: Wants, p: Posting, reasons: list[Reason]) -> tuple[str, Place | None]:
    if p.arrangement == "remote":
        mine: list[Reason] = []
        state, place = _remote(w, p, mine)
        if state != PASS and (hit := _office_match(w, p)) is not None:
            # A remote job that also names an office in one of your places (M3.4e)
            reasons.append(Reason("eligibility.location.office", {"place": _place_name(hit[1])}))
            return PASS, hit[0]
        reasons.extend(mine)
        return state, place
    return _onsite(w, p, reasons)


def _remote(w: Wants, p: Posting, reasons: list[Reason]) -> tuple[str, Place | None]:
    home = w.residence
    if home is None:
        return UNKNOWN, None
    regions = w.country_regions.get(home.country, frozenset())
    if p.remote_scope == "worldwide":
        reasons.append(Reason("eligibility.location.remote_worldwide"))
        return PASS, home
    if p.remote_scope == "countries" and p.remote_countries:
        if home.country in p.remote_countries:
            reasons.append(Reason("eligibility.location.remote_country",
                                  {"country": home.country}))  # fmt: skip
            return PASS, home
        reasons.append(Reason("eligibility.location.remote_elsewhere",
                              {"countries": sorted(p.remote_countries)}))  # fmt: skip
        return FAIL, None
    if p.remote_scope == "region" and p.remote_regions:
        if regions & p.remote_regions:
            reasons.append(Reason("eligibility.location.remote_region",
                                  {"regions": sorted(regions & p.remote_regions)}))  # fmt: skip
            return PASS, home
        reasons.append(Reason("eligibility.location.remote_elsewhere",
                              {"countries": sorted(p.remote_regions)}))  # fmt: skip
        return FAIL, None
    verdict = _evidence(p, home.country)
    if verdict == "open":
        found = p.evidence.positive if p.evidence else ()
        reasons.append(Reason("eligibility.location.remote_signal_open",
                              {"signals": [LABEL[k] for k in found]}))  # fmt: skip
        return PASS, home
    if verdict == "locked":
        reasons.append(Reason("eligibility.location.remote_signal_locked",
                              {"signals": _against(p, home.country)}))  # fmt: skip
        return FAIL, None
    if verdict == "hint":
        reasons.append(Reason("eligibility.location.remote_signal_hint",
                              {"signals": _against(p, home.country)}))  # fmt: skip
    reasons.append(Reason("eligibility.location.remote_unknown"))
    return UNKNOWN, home


def _evidence(p: Posting, country: str) -> str:
    return "none" if p.evidence is None else p.evidence.for_home(country)


def _against(p: Posting, country: str) -> list[str]:
    if p.evidence is None:
        return []
    return [LABEL[k] for k in p.evidence.negative if country not in LOCKS_TO.get(k, frozenset())]


def _onsite(w: Wants, p: Posting, reasons: list[Reason]) -> tuple[str, Place | None]:
    countries = [o for o in p.offices if o.country]
    if not countries:
        # No office named: two independent region-lock signals still settle it (JR-P1-01).
        home = w.residence
        if home is not None and _evidence(p, home.country) == "locked":
            reasons.append(Reason("eligibility.location.remote_signal_locked",
                                  {"signals": _against(p, home.country)}))  # fmt: skip
            return FAIL, None
        reasons.append(Reason("eligibility.location.unknown"))
        return UNKNOWN, None
    for office in countries:
        place = _place_for(w, office.country, office.city)
        if place is not None:
            reasons.append(Reason("eligibility.location.office",
                                  {"place": _place_name(office)}))  # fmt: skip
            return PASS, place
    names = sorted({_place_name(o) for o in countries})
    if any(pl.relocate for pl in w.places):
        reasons.append(Reason("eligibility.location.relocation", {"places": names}))
        return UNKNOWN, None
    reasons.append(Reason("eligibility.location.outside", {"places": names}))
    return FAIL, None


def _place_name(o: Office) -> str:
    return f"{o.city}, {o.country}" if o.city else str(o.country)


def _authorization(w: Wants, p: Posting, place: Place | None, reasons: list[Reason]) -> str:
    if place is None or place.authorized == "yes" or place.needs_sponsorship != "yes":
        return PASS
    if p.visa == "offered":
        reasons.append(Reason("eligibility.authorization.sponsored"))
        return PASS
    if p.visa == "not_offered":
        reasons.append(Reason("eligibility.authorization.no_sponsorship",
                              {"country": place.country}))  # fmt: skip
        return FAIL
    reasons.append(Reason("eligibility.authorization.unknown", {"country": place.country}))
    return UNKNOWN


def _job_level(p: Posting) -> str | None:
    return tax.seniority(p.title)


def _user_range(c: Candidate, p: Posting) -> tuple[float, float] | None:
    for m in p.families:
        choice = c.approved.get(m.family)
        if choice and (choice.seniority_min or choice.seniority_max):
            lo = RANK.get(choice.seniority_min or choice.seniority_max or "")
            hi = RANK.get(choice.seniority_max or choice.seniority_min or "")
            if lo is not None and hi is not None:
                return lo, hi
    if c.seniority in RANK:
        r = RANK[c.seniority]
        return r, r + 1 if c.seniority not in MANAGER_LEVELS else r
    if c.experience_months is not None:  # M3.4e: no stated level, so read it from years
        r = RANK[level_for_years(c.experience_months / 12)]
        return r, r + 1
    return None


def level_for_years(years: float) -> str:
    """An individual-contributor level for this many years, when nothing else says."""
    for limit, level in YEARS_TO_LEVEL:
        if years < limit:
            return level
    return "principal"


def _distance(level: float, span: tuple[float, float]) -> float:
    lo, hi = span
    return lo - level if level < lo else level - hi if level > hi else 0.0


def title_in_families(t: tax.Taxonomy, c: Candidate, title: str) -> bool:
    """Whether a title maps to one of the candidate's approved families (or a relative).

    Used before a posting is stored (JR_ROLE_FAMILY_GATE), so it reads the title alone.
    """
    return any(_related_approved(t, c, mp.family) for mp in tax.classify(title, None, t))


def _role_gate(t: tax.Taxonomy, c: Candidate, p: Posting, reasons: list[Reason]) -> str:
    """PASS when the title maps to an approved family (or a parent/child of one)."""
    if any(_related_approved(t, c, m.family) for m in p.families):
        return PASS
    reasons.append(Reason("eligibility.role.outside"))
    return FAIL


def _experience_rule(limit: float, p: Posting, reasons: list[Reason]) -> str:
    if p.experience_min is None:
        return UNKNOWN
    if p.experience_min > limit:
        reasons.append(
            Reason("eligibility.experience.too_many", {"asked": p.experience_min, "limit": limit})
        )
        return FAIL
    return PASS


def _seniority_rule(c: Candidate, p: Posting, reasons: list[Reason]) -> str:
    level, span = _job_level(p), _user_range(c, p)
    if level is None or span is None:
        return UNKNOWN
    if _distance(RANK[level], span) >= 2:
        reasons.append(Reason("eligibility.seniority.outside", {"level": level}))
        return FAIL
    return PASS


def employment_kind(raw: str | None) -> str | None:
    """A posting's employment type in the user's vocabulary, or None when unclear."""
    if not raw:
        return None
    text = raw.casefold().replace("_", " ")
    for kind, words in _EMPLOYMENT.items():
        if any(word in text for word in words):
            return kind
    return None


def _employment(w: Wants, p: Posting, reasons: list[Reason]) -> str:
    kind = employment_kind(p.employment_type)
    if kind is None:
        return UNKNOWN
    if kind in w.employment_types:
        return PASS
    reasons.append(Reason("eligibility.employment.not_wanted", {"kind": kind}))
    return FAIL


def _exclusion(c: Candidate, w: Wants, p: Posting, reasons: list[Reason]) -> str:
    if p.employer_id and p.employer_id in w.excluded_employers:
        reasons.append(Reason("eligibility.exclusion.employer"))
        return FAIL
    title = normalize_title(p.title)
    for m in p.families:
        choice = c.approved.get(m.family)
        for excluded in choice.excluded_titles if choice else ():
            if normalize_title(excluded) and normalize_title(excluded) in title:
                reasons.append(Reason("eligibility.exclusion.title", {"title": excluded}))
                return FAIL
    for raw in w.excluded_locations:
        needle = raw.casefold()
        for o in p.offices:
            if needle in (o.city or "").casefold() or needle == (o.country or "").casefold():
                reasons.append(Reason("eligibility.exclusion.location", {"place": raw}))
                return FAIL
    return PASS


def _freshness(w: Wants, p: Posting, now: datetime) -> str:
    """Age from the oldest date known: the source's posting date or when JobRadar first saw
    the job. A new instance first sees a years-old posting today, so first_seen alone would
    call it fresh."""
    known = [d for d in (p.posted_at, p.first_seen_at) if d is not None]
    if not known:
        return UNKNOWN
    return FAIL if now - min(known) > timedelta(days=w.freshness_max_days) else PASS


# ---------------------------------------------------------------------- relevance


def _credit(t: tax.Taxonomy, c: Candidate, wanted: str, year: int) -> tuple[float, str]:
    """How far the profile covers one job skill, and how ("matched", "uncertain", …)."""
    fact = c.skills.get(wanted)
    via = wanted
    if fact is None:
        for slug in c.skills:  # a child skill implies its parent
            parent = t.skills[slug].parent if slug in t.skills else None
            while parent is not None:
                if parent == wanted:
                    fact, via = c.skills[slug], slug
                    break
                parent = t.skills[parent].parent if parent in t.skills else None
            if fact is not None:
                break
    if fact is not None:
        credit = 1.0
        if fact.last_used_year is not None and year - fact.last_used_year > STALE_SKILL_YEARS:
            credit = STALE_SKILL_CREDIT
        if not fact.usable:
            return credit * UNVERIFIED_CREDIT, "uncertain"
        return credit, "matched" if via == wanted else "matched_child"
    best = 0.0
    for a, b, strength in t.equivalences:
        other = b if a == wanted else a if b == wanted else None
        if other and other in c.skills and c.skills[other].usable:
            best = max(best, min(strength, EQUIVALENCE_CAP))
    return (best, "equivalent") if best else (0.0, "missing")


def _name(t: tax.Taxonomy, slug: str) -> str:
    return t.skills[slug].name if slug in t.skills else slug


def _core_skills(
    t: tax.Taxonomy, c: Candidate, p: Posting, year: int, reasons: list[Reason]
) -> float | None:
    if len(p.skills) < 2:
        return None
    total = got = 0.0
    matched: list[str] = []
    missing: list[str] = []
    uncertain: list[str] = []
    for slug, importance in sorted(p.skills.items()):
        weight = IMPORTANCE.get(importance, IMPORTANCE["mentioned"])
        credit, how = _credit(t, c, slug, year)
        total += weight
        got += weight * credit
        if how == "uncertain":
            uncertain.append(_name(t, slug))
        elif how == "missing" and importance == "required":
            missing.append(_name(t, slug))
        elif how != "missing":
            matched.append(_name(t, slug))
    reasons.append(Reason("core_skills.matched", {"n": len(matched), "m": len(p.skills),
                                                  "skills": matched}))  # fmt: skip
    for name in missing:
        reasons.append(Reason("core_skills.missing_required", {"skill": name}))
    for name in uncertain:
        reasons.append(Reason("core_skills.uncertain", {"skill": name}))
    return got / total if total else None


def _related_approved(t: tax.Taxonomy, c: Candidate, family: str) -> bool:
    if family in c.approved:
        return True
    if family not in t.families:
        return False
    if any(a in c.approved for a in t.ancestors(family)):
        return True
    return any(family in t.ancestors(a) for a in c.approved if a in t.families)


def _role_alignment(
    t: tax.Taxonomy, c: Candidate, p: Posting, reasons: list[Reason]
) -> float | None:
    if not p.families:
        if c.require_family and c.approved:
            reasons.append(Reason("role.unmapped"))
            return 0.0
        return None
    best, how, which = 0.0, "unrelated", p.families[0].family
    for m in p.families:
        if m.family in c.approved:
            score = 0.5 if m.method == "skills" else 1.0
            score *= _priority_factor(c, m.family)
            label = "approved"
        elif _related_approved(t, c, m.family):
            score = 0.5 if m.method == "skills" else 0.7
            label = "related"
        elif m.family in c.rejected:
            score, label = 0.2, "rejected"
        else:
            score, label = 0.0, "unrelated"
        if score > best or (score == best and how == "unrelated"):
            best, how, which = score, label, m.family
    name = t.families[which].name if which in t.families else which
    reasons.append(Reason(f"role.{how}", {"family": name}))
    return best


PRIORITY_STEP_MAX = 0.3
PRIORITY_FLOOR = 0.4


def _priority_factor(c: Candidate, family: str) -> float:
    """How much an approved family counts by its priority (1 = first). 1.0 when off."""
    step = min(max(c.priority_step, 0.0), PRIORITY_STEP_MAX)
    priority = c.approved[family].priority
    if not step or priority is None or priority <= 1:
        return 1.0
    return max(PRIORITY_FLOOR, 1.0 - step * (priority - 1))


def _seniority(c: Candidate, p: Posting, reasons: list[Reason]) -> float | None:
    parts: list[float] = []
    level, span = _job_level(p), _user_range(c, p)
    if level is not None and span is not None:
        lo, hi = span
        rank = RANK[level]
        if lo <= rank <= hi:
            parts.append(1.0)
        elif rank > hi and rank - hi <= 1:
            parts.append(0.6)
            reasons.append(Reason("seniority.stretch", {"level": level}))
        elif rank < lo and lo - rank <= 1:
            parts.append(0.7)
            reasons.append(Reason("seniority.below", {"level": level}))
        else:
            parts.append(0.2)
    if p.experience_min is not None and c.experience_months is not None:
        years = c.experience_months / 12
        short = p.experience_min - years
        if short <= 0:
            parts.append(1.0)
        elif short <= 1:
            parts.append(0.7)
        else:
            parts.append(max(0.0, 0.7 * (3 - short) / 2))
        key = "experience.meets" if short <= 0 else "experience.short"
        reasons.append(Reason(key, {"years": round(years, 1), "asked": p.experience_min}))
    return sum(parts) / len(parts) if parts else None


def _depth(t: tax.Taxonomy, c: Candidate, p: Posting, year: int) -> float | None:
    wanted = [s for s in p.skills if s in t.skills and t.skills[s].category in DEPTH_CATEGORIES]
    if not wanted:
        return None
    return sum(_credit(t, c, s, year)[0] for s in wanted) / len(wanted)


def _leadership(t: tax.Taxonomy, c: Candidate, p: Posting, reasons: list[Reason]) -> float | None:
    expected = "none"
    for m in p.families:
        family = t.families.get(m.family)
        if family and family.leadership != "none" and expected != "required":
            expected = family.leadership
    asks = any(t.skills[s].category in LEADERSHIP_SKILL_CATEGORIES
               for s in p.skills if s in t.skills)  # fmt: skip
    if expected == "none" and not asks:
        return None
    if c.leadership is None:
        return None  # unknown, not zero (PRD-MATCH-004)
    level = _job_level(p)
    need = (
        "people_manager"
        if expected == "required" and level in MANAGER_LEVELS
        else "tech_lead"
        if expected == "required"
        else "mentor"
    )
    have = LEADERSHIP_RANK.get(c.leadership, 0)
    gap = LEADERSHIP_RANK[need] - have
    if gap > 0:
        reasons.append(Reason("leadership.short", {"needed": need}))
    return 1.0 if gap <= 0 else 0.5 if gap == 1 else 0.0


# ------------------------------------------------------------------ preference fit


def _salary_status(floor: Floor | None, pay: tuple[Pay, ...]) -> str | None:
    """How disclosed pay compares with the user's expectation (JR-P1-06).

    ``meets_target`` (at or above the preferred amount), ``meets_floor``, ``near_floor``
    (below the minimum but within the stated flexibility), ``below_floor``,
    ``not_disclosed`` or ``not_comparable``. A posting without a currency or a pay
    period is never compared, and the currency is never taken from the location.
    """
    if floor is None:
        return None
    disclosed = [x for x in pay if x.disclosure == "employer_disclosed"]
    if not disclosed:
        return "not_disclosed"
    wanted = ("base",) if floor.component == "base" else ("total", "base")
    rows = [x for x in disclosed if x.component in wanted]
    if not rows:
        return "not_comparable"  # only a different component
    tops: list[tuple[Decimal, bool]] = []  # (annual top, in USD)
    for x in rows:
        if x.currency is None or x.period == "unknown":
            continue
        top = x.annual_max if x.annual_max is not None else x.annual_min
        if top is None:
            continue
        if x.currency == floor.currency:
            tops.append((top, False))
        elif x.usd_annual_max is not None and floor.usd_annual is not None:
            tops.append((x.usd_annual_max, True))
    if not tops:
        return "not_comparable"

    def reaches(limit: Decimal | None) -> bool:
        for top, usd in tops:
            bound = floor._usd(limit) if usd and limit is not None else limit
            if bound is not None and top >= bound:
                return True
        return False

    if floor.target_annual is not None and reaches(floor.target_annual):
        return "meets_target"
    if reaches(floor.annual):
        return "meets_floor"
    if floor.flex_pct and reaches(floor.near_annual):
        return "near_floor"
    return "below_floor"


def _preference_fit(w: Wants, p: Posting, rules: dict[str, str], salary: str | None) -> float:
    location = 0.0
    place: Place | None = None
    if rules["location"] != FAIL:
        if p.arrangement == "remote":
            place = w.residence
        else:
            for o in p.offices:
                found = _place_for(w, o.country, o.city)
                if found and (place is None or found.priority < place.priority):
                    place = found
        location = PRIORITY_FIT.get(place.priority, 50.0) if place else 50.0
    preferred = {
        "remote_only": {"remote"}, "remote_preferred": {"remote"},
        "onsite_preferred": {"onsite"}, "any": {"remote", "hybrid", "onsite"},
    }.get(w.remote_mode, {"remote", "hybrid", "onsite"})  # fmt: skip
    acceptable = place.arrangements if place else frozenset({"remote", "hybrid", "onsite"})
    if p.arrangement == "unknown":
        arrangement = 60.0
    elif w.remote_mode == "remote_only" and p.arrangement != "remote":
        arrangement = 0.0
    elif p.arrangement in preferred and p.arrangement in acceptable:
        arrangement = 100.0
    elif p.arrangement in acceptable:
        arrangement = 70.0
    else:
        arrangement = 20.0
    # Salary moves only this preference part; it never makes a job ineligible.
    pay = SALARY_FIT.get(salary or "", 60.0)
    if salary == "meets_floor" and w.floor is not None and w.floor.target is not None:
        pay = MEETS_FLOOR_WITH_TARGET
    if salary == "not_disclosed" and not w.include_undisclosed_salary:
        pay = 20.0
    employer = 100.0 if p.employer_id and p.employer_id in w.followed else 60.0
    parts = {"location": location, "arrangement": arrangement, "salary": pay,
             "employer": employer}  # fmt: skip
    return sum(PREF_WEIGHTS[k] * v for k, v in parts.items())


# -------------------------------------------------------------------- explanations

TEMPLATES: dict[str, str] = {
    "core_skills.matched": "{n} of {m} skills in the posting match your profile",
    "core_skills.missing_required": "{skill} is required; it is not on your profile",
    "core_skills.uncertain": "{skill} is on your resume but not confirmed",
    "role.approved": "The role is in {family}, one of your role families",
    "role.related": "The role is in {family}, close to one of your role families",
    "role.rejected": "The role is in {family}, a family you turned down",
    "role.unrelated": "The role is in {family}, not one of your role families",
    "role.unmapped": "The title is not one of your role families",
    "eligibility.role.outside": "The title is outside your approved role families",
    "eligibility.experience.too_many": "The posting asks for {asked} years; your limit is {limit}",
    "seniority.stretch": "The posting is a {level} role, one level above your range",
    "seniority.below": "The posting is a {level} role, one level below your range",
    "experience.meets": "You have {years} years of experience; the posting asks for {asked}",
    "experience.short": "You have {years} years of experience; the posting asks for {asked}",
    "leadership.short": "The role expects {needed} experience that your profile doesn't show",
    "evidence.low": "Only {coverage}% of the usual evidence is known for this job",
    "eligibility.location.remote_worldwide": "Remote from anywhere",
    "eligibility.location.remote_country": "Remote, open to people in {country}",
    "eligibility.location.remote_region": "Remote, open to your region ({regions})",
    "eligibility.location.remote_elsewhere": "Remote, but only for {countries}",
    "eligibility.location.remote_unknown": "Remote; the posting doesn't say where from",
    "eligibility.location.office": "Office in {place}, one of your locations",
    "eligibility.location.outside": "Office in {places}, outside your locations",
    "eligibility.location.relocation": "Office in {places}; you said you could relocate",
    "eligibility.location.unknown": "The posting doesn't say where the job is",
    "eligibility.location.remote_signal_open": "Remote; the posting points to India ({signals})",
    "eligibility.location.remote_signal_locked": "Looks limited to another country ({signals})",
    "eligibility.location.remote_signal_hint": "One sign it may be for another country ({signals})",
    "eligibility.authorization.sponsored": "The posting offers visa sponsorship",
    "eligibility.authorization.no_sponsorship": (
        "You need sponsorship in {country}; the posting says it offers none"
    ),
    "eligibility.authorization.unknown": (
        "You need sponsorship in {country}; the posting does not mention visa sponsorship"
    ),
    "eligibility.seniority.outside": "The posting is a {level} role, far from your range",
    "eligibility.employment.not_wanted": "The job is {kind}, not a type you chose",
    "eligibility.exclusion.employer": "You excluded this employer",
    "eligibility.exclusion.title": 'The title contains "{title}", which you excluded',
    "eligibility.exclusion.location": "The job is in {place}, which you excluded",
    "eligibility.lifecycle.ended": "The posting is no longer open ({status})",
    "eligibility.freshness.old": "Posted more than {days} days ago",
    "salary.meets_target": "Meets your preferred salary",
    "salary.meets_floor": "Meets your minimum salary",
    "salary.near_floor": "Just below your minimum, within the flexibility you set",
    "salary.below_floor": "Below your minimum salary",
    "salary.not_disclosed": "Salary not disclosed",
    "salary.not_comparable": "Salary not comparable with your floor",
    "salary.no_floor": "You have not set a salary floor",
}


_GOOD = frozenset({
    "core_skills.matched", "role.approved", "role.related", "experience.meets",
    "eligibility.location.remote_worldwide", "eligibility.location.remote_country",
    "eligibility.location.remote_region", "eligibility.location.office",
    "eligibility.location.remote_signal_open", "eligibility.authorization.sponsored",
    "salary.meets_target", "salary.meets_floor",
})  # fmt: skip
_BLOCKER = frozenset({
    "role.rejected", "eligibility.role.outside", "eligibility.experience.too_many",
    "eligibility.location.remote_elsewhere", "eligibility.location.outside",
    "eligibility.location.remote_signal_locked", "eligibility.authorization.no_sponsorship",
    "eligibility.seniority.outside", "eligibility.employment.not_wanted",
    "eligibility.exclusion.employer", "eligibility.exclusion.title",
    "eligibility.exclusion.location", "eligibility.lifecycle.ended",
    "eligibility.freshness.old",
})  # fmt: skip
_INFO = frozenset({"salary.not_disclosed", "salary.not_comparable", "salary.no_floor",
                   "evidence.low"})  # fmt: skip


def tone(key: str, params: dict[str, Any] | None = None) -> str:
    """How a reason reads: good | blocker | info | concern."""
    if key == "core_skills.matched" and params:  # "0 of 5 skills" is no good news
        return "good" if 2 * params.get("n", 0) >= params.get("m", 0) else "concern"
    if key in _GOOD:
        return "good"
    if key in _BLOCKER:
        return "blocker"
    return "info" if key in _INFO else "concern"


def _fmt(value: Any) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v) for v in value)
    return str(value)


def render(reason: Reason | dict[str, Any]) -> str:
    """The sentence for one explanation item, filled only from its stored facts."""
    key, params = (
        (reason.key, reason.params)
        if isinstance(reason, Reason)
        else (reason["key"], reason["params"])
    )
    return TEMPLATES[key].format(**{k: _fmt(v) for k, v in params.items()})
