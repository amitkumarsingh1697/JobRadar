"""Fitness, Priority and Confidence (spec §6, ADR-012). Deterministic and explainable.

- Fitness = 100 · Σ wᵢ·sᵢ / Σ wᵢ over **known** components only; coverage = Σ w_known.
  An unknown component is excluded, never scored 0, and never inflates the score silently:
  coverage is always reported and a "low evidence" flag is raised below the threshold.
- Priority = Σ vⱼ·pⱼ with normalized weights (bounded additive, 0–100).
- Confidence is about the data, not the match: evidence completeness × source reliability.
No LLM is used here; every component lists the evidence it used.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from jobradar.domain.eligibility import ExperienceReq, IndiaEligibility
from jobradar.domain.preferences import Preferences
from jobradar.domain.text import fold

# A generic technology vocabulary used to find what a job asks for. Matching the owner's
# skills (from preferences, not code) against this keeps scoring explainable.
TECH_TERMS: tuple[str, ...] = (
    "java",
    "kotlin",
    "scala",
    "python",
    "golang",
    "rust",
    "c++",
    "c#",
    ".net",
    "node.js",
    "nodejs",
    "typescript",
    "javascript",
    "php",
    "ruby",
    "elixir",
    "spring",
    "spring boot",
    "spring security",
    "hibernate",
    "jpa",
    "micronaut",
    "quarkus",
    "fastapi",
    "django",
    "flask",
    "express.js",
    "fastify",
    "nestjs",
    "graphql",
    "grpc",
    "rest api",
    "restful",
    "microservices",
    "kafka",
    "rabbitmq",
    "redis",
    "elasticsearch",
    "postgresql",
    "postgres",
    "mysql",
    "oracle",
    "sql server",
    "mongodb",
    "cassandra",
    "dynamodb",
    "bigquery",
    "snowflake",
    "spark",
    "airflow",
    "aws",
    "gcp",
    "azure",
    "kubernetes",
    "k8s",
    "docker",
    "terraform",
    "opentofu",
    "jenkins",
    "github actions",
    "ci/cd",
    "react",
    "next.js",
    "angular",
    "vue",
    "html",
    "css",
    "oauth",
    "oidc",
    "keycloak",
    "jwt",
    "llm",
    "rag",
    "langchain",
    "openai",
    "claude",
    "gemini",
    "ollama",
    "machine learning",
    "pytorch",
    "tensorflow",
    "junit",
    "mockito",
    "playwright",
    "prometheus",
    "grafana",
    "opentelemetry",
    "datadog",
    "splunk",
    "sentry",
    "linux",
    "sql",
)
DOMAIN_TERMS: dict[str, tuple[str, ...]] = {
    "fintech": ("fintech", "payments", "banking", "capital markets", "trading", "investment bank"),
    "cloud_data": ("data platform", "data pipeline", "etl", "data integration", "connectors"),
    "ai": ("ai", "llm", "machine learning", "genai", "agentic", "copilot"),
    "saas": ("saas", "b2b", "multi-tenant"),
    "ecommerce": ("e-commerce", "ecommerce", "marketplace", "retail", "ordering"),
    "devtools": ("developer tools", "developer productivity", "code review", "devtools"),
}
_LEADERSHIP = re.compile(
    r"\b(lead(ing)? (a |the )?team|mentor(ing)?|people manage(ment|r)|direct reports|"
    r"technical leadership|own(ership)? of|drive (the )?architecture|hiring)\b"
)
# Degrees need their dotted or explicit form: the plain word "be" is not a B.E. degree.
_EDUCATION = re.compile(
    r"\b(bachelor'?s?|b\.?tech\b|b\.e\.|b\.sc?\b|m\.?tech\b|degree in|degree|"
    r"computer science|master'?s?|ph\.?d\b|certif\w*)"
)

SOURCE_RELIABILITY = {"ats": 1.0, "board": 0.8, "manual": 0.7, "aggregator": 0.6}


@dataclass(frozen=True, slots=True)
class Component:
    name: str
    score: float | None  # 0..1, None = unknown
    weight: float  # normalized
    evidence: list[str] = field(default_factory=list)

    @property
    def known(self) -> bool:
        return self.score is not None


@dataclass(frozen=True, slots=True)
class FitnessResult:
    fitness: float | None
    coverage: float
    components: list[Component]
    gaps: list[str]
    low_evidence: bool


# Spellings of the same technology; the value is the canonical term.
TERM_ALIASES: dict[str, str] = {
    "nodejs": "node.js",
    "postgres": "postgresql",
    "restful": "rest api",
    "k8s": "kubernetes",
}


def _terms_in(text: str, vocabulary: tuple[str, ...]) -> set[str]:
    found = set()
    for term in vocabulary:
        pattern = rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])"
        if re.search(pattern, text):
            found.add(term)
    # Collapse aliases so a job is not double-counted.
    return {TERM_ALIASES.get(t, t) for t in found}


def fitness(
    title: str,
    description: str,
    exp: ExperienceReq,
    prefs: Preferences,
) -> FitnessResult:
    weights = prefs.fitness_weights.normalized()
    text = fold(f"{title}\n{description}")
    profile_skills = {fold(s) for s in prefs.profile.skills}
    comps: list[Component] = []
    gaps: list[str] = []

    # Skills: share of the job's technologies the owner can evidence.
    job_terms = _terms_in(text, TECH_TERMS)
    if job_terms and profile_skills:
        matched = sorted(t for t in job_terms if _owner_has(t, profile_skills))
        missing = sorted(job_terms - set(matched))
        share = len(matched) / len(job_terms)
        evidence = [f"matched: {', '.join(matched) or 'none'}"]
        core = {fold(s) for s in prefs.profile.core_skills}
        if core:
            core_hits = sorted(t for t in job_terms if _owner_has(t, core))
            share = 0.5 * share + (0.5 if core_hits else 0.0)
            evidence.append(f"core stack: {', '.join(core_hits) or 'not named'}")
            if not core_hits:
                gaps.append("job does not name your core stack")
        comps.append(Component("skills", share, weights["skills"], evidence))
        gaps += [f"skill not in profile: {m}" for m in missing]
    else:
        reason = (
            "no profile skills configured"
            if not profile_skills
            else "job names no known technologies"
        )
        comps.append(Component("skills", None, weights["skills"], [reason]))

    # Experience compatibility.
    target = prefs.experience.target_years
    if exp.min_years is not None:
        if exp.min_years <= target + 1:
            s = 1.0
        else:
            s = max(0.0, 1.0 - 0.2 * (exp.min_years - target - 1))
        if exp.max_years is not None and exp.max_years < prefs.experience.lower_bound:
            s = min(s, 0.3)
        comps.append(Component("experience", s, weights["experience"], [exp.evidence or ""]))
        if s < 1.0:
            gaps.append(f"experience asked: {exp.min_years:g}+ years")
    else:
        comps.append(Component("experience", None, weights["experience"], ["no years stated"]))

    # Role / seniority alignment (title is always known).
    role_score, role_evidence = _role_alignment(title, prefs)
    comps.append(Component("role", role_score, weights["role"], [role_evidence]))

    # Domain relevance: known only when the job names a domain.
    job_domains = {d for d, words in DOMAIN_TERMS.items() if _terms_in(text, words)}
    owner_domains = {fold(d) for d in prefs.profile.domains}
    if job_domains and owner_domains:
        hit = sorted(job_domains & owner_domains)
        comps.append(
            Component(
                "domain",
                1.0 if hit else 0.4,
                weights["domain"],
                [f"job domains: {', '.join(sorted(job_domains))}"],
            )
        )
    else:
        comps.append(Component("domain", None, weights["domain"], ["no domain evidence"]))

    # Projects/achievements need the claim profile and a reviewed matcher (Phase 3).
    comps.append(Component("projects", None, weights["projects"], ["evaluated from Phase 3"]))

    # Leadership: known only when the job asks for it.
    lead = _LEADERSHIP.search(text)
    if lead:
        comps.append(
            Component(
                "leadership",
                1.0 if prefs.profile.has_leadership else 0.3,
                weights["leadership"],
                [f"job asks: '{lead.group(0)}'"],
            )
        )
        if not prefs.profile.has_leadership:
            gaps.append("leadership asked; not in profile")
    else:
        comps.append(Component("leadership", None, weights["leadership"], ["not asked"]))

    # Education/certifications: known only when the job mentions them.
    edu = _EDUCATION.search(text)
    if edu:
        has = bool(prefs.profile.education or prefs.profile.certifications)
        comps.append(
            Component(
                "education",
                1.0 if has else 0.5,
                weights["education"],
                [f"job mentions '{edu.group(0)}'"],
            )
        )
    else:
        comps.append(Component("education", None, weights["education"], ["not mentioned"]))

    known = [c for c in comps if c.known]
    coverage = sum(c.weight for c in known)
    score = None
    if coverage > 0:
        score = round(100 * sum(c.weight * (c.score or 0) for c in known) / coverage, 1)
    if score is not None and role_evidence.startswith("specialization outside"):
        cap = prefs.roles.off_target_fitness_cap
        if score > cap:
            score = float(cap)
            gaps.append(f"Fitness capped at {cap:g}: {role_evidence}")
    return FitnessResult(
        score, round(coverage, 3), comps, gaps, coverage < prefs.low_evidence_coverage
    )


def _owner_has(term: str, skills: set[str]) -> bool:
    pattern = re.compile(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])")
    return term in skills or any(pattern.search(s) for s in skills)


def _role_alignment(title: str, prefs: Preferences) -> tuple[float, str]:
    t = f" {fold(title)} "
    off = next(
        (
            word
            for word in prefs.roles.off_target
            if re.search(rf"(?<![a-z0-9]){re.escape(fold(word))}(?![a-z0-9])", t)
        ),
        None,
    )
    if off and not re.search(r"\b(java|backend|llm|agentic)\b", t):
        return 0.2, f"specialization outside your track: '{off}'"
    for family, phrases in prefs.roles.families.items():
        for phrase in phrases:
            words = fold(phrase).split()
            if all(re.search(rf"\b{re.escape(w)}\b", t) for w in words):
                strong = family in (
                    "java_lead",
                    "tech_lead",
                    "staff",
                    "manager",
                    "ai",
                    "full_stack",
                )
                senior = re.search(r"\b(senior|sr|lead|staff|principal|manager)\b", t)
                return (1.0 if strong or senior else 0.7), f"title matches {family}: '{phrase}'"
    if re.search(r"\b(engineer|developer|sde|architect)\b", t):
        return 0.4, "engineering title outside the target families"
    return 0.2, "title does not match target roles"


# ---------------------------------------------------------------- compensation


@dataclass(frozen=True, slots=True)
class NormalizedPay:
    inr_annual_min: Decimal | None
    inr_annual_max: Decimal | None
    usd_annual_max: Decimal | None
    fx_note: str | None
    known: bool


_PERIOD_FACTOR = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}


def normalize_pay(
    minimum: Decimal | None,
    maximum: Decimal | None,
    currency: str | None,
    period: str,
    prefs: Preferences,
) -> NormalizedPay:
    if (minimum is None and maximum is None) or not currency or period not in _PERIOD_FACTOR:
        return NormalizedPay(None, None, None, None, False)
    factor = Decimal(_PERIOD_FACTOR[period])
    cur = currency.upper()
    if cur == "INR":
        rate, note = Decimal(1), None
    elif cur in prefs.compensation.fx:
        fx = prefs.compensation.fx[cur]
        rate, note = (
            Decimal(str(fx.inr_per_unit)),
            f"1 {cur} = ₹{fx.inr_per_unit} ({fx.as_of}, {fx.source})",
        )
    else:
        return NormalizedPay(None, None, None, f"no FX rate for {cur}", False)
    lo = minimum * factor * rate if minimum is not None else None
    hi = maximum * factor * rate if maximum is not None else lo
    usd = None
    if cur == "USD":
        usd = maximum if maximum is not None else minimum
        usd = usd * factor if usd is not None else None
    return NormalizedPay(lo, hi, usd, note, True)


def compensation_score(
    pay: NormalizedPay, currency: str | None, prefs: Preferences
) -> tuple[float, str]:
    c = prefs.compensation
    if not pay.known:
        return c.unknown_score, "compensation unknown (neutral, not zero)"
    if (currency or "").upper() == "USD" and pay.usd_annual_max is not None:
        value, floor, unit = float(pay.usd_annual_max), c.floor_usd_annual, "USD"
    elif pay.inr_annual_max is not None:
        value, floor, unit = float(pay.inr_annual_max), c.floor_inr_annual, "INR"
    else:
        return c.unknown_score, "compensation unknown (neutral, not zero)"
    if value < floor:
        return (
            c.below_floor_score,
            f"top of range {value:,.0f} {unit} is below the floor {floor:,.0f}",
        )
    top = floor * c.top_multiplier
    if value >= top:
        return 100.0, f"top of range {value:,.0f} {unit} ≥ {c.top_multiplier}× floor"
    share = (value - floor) / (top - floor)
    return c.at_floor_score + share * (
        100 - c.at_floor_score
    ), f"{value:,.0f} {unit} vs floor {floor:,.0f}"


# ---------------------------------------------------------------- priority


def freshness_score(
    posted_at: datetime | None, now: datetime, prefs: Preferences
) -> tuple[float, str]:
    if posted_at is None:
        return 50.0, "posting date unknown (neutral)"
    hours = max(0.0, (now - posted_at).total_seconds() / 3600)
    f = prefs.freshness
    if hours <= f.prefer_hours:
        return 100.0, f"posted {hours:.0f} h ago"
    days = hours / 24
    if days <= f.flag_days:
        span = f.flag_days - f.prefer_hours / 24
        return 100 - 60 * (days - f.prefer_hours / 24) / span, f"posted {days:.0f} d ago"
    if days <= f.exclude_days:
        return 40 - 20 * (days - f.flag_days) / (
            f.exclude_days - f.flag_days
        ), f"posted {days:.0f} d ago"
    return 10.0, f"posted {days:.0f} d ago"


ELIGIBILITY_CERTAINTY = {
    IndiaEligibility.CONFIRMED: 100.0,
    # "Likely" usually rests on an aggregator's "worldwide" label, which live runs showed
    # is often wrong; explicit India evidence should clearly outrank it.
    IndiaEligibility.LIKELY: 55.0,
    IndiaEligibility.UNKNOWN: 30.0,
    IndiaEligibility.EXCLUDED: 0.0,
}
COMPANY_PREF = {"priority": 100.0, "approved": 60.0, "watch": 60.0}


@dataclass(frozen=True, slots=True)
class PriorityResult:
    priority: float
    parts: dict[str, tuple[float, float, str]]  # name -> (score 0..100, weight, why)


def priority(
    fitness_value: float | None,
    tier: int | None,
    comp: tuple[float, str],
    fresh: tuple[float, str],
    india: IndiaEligibility,
    company_status: str | None,
    prefs: Preferences,
    coverage: float = 1.0,
) -> PriorityResult:
    """Bounded additive Priority. A Fitness judged on little evidence is shrunk toward the
    neutral 50 in proportion to its coverage, so 100 on 15% evidence cannot dominate."""
    w = prefs.priority_weights.normalized()
    if fitness_value is None:
        fit_score, fit_why = 50.0, "fitness unknown (neutral)"
    else:
        threshold = prefs.low_evidence_coverage
        trust = min(1.0, coverage / threshold) if threshold else 1.0
        fit_score = 50 + (fitness_value - 50) * trust
        fit_why = f"fitness {fitness_value:.0f}"
        if trust < 1:
            fit_why += f" on {coverage:.0%} evidence, weighted toward neutral: {fit_score:.0f}"
    tiers = prefs.locations.tier_scores
    parts = {
        "fitness": (fit_score, w["fitness"], fit_why),
        "location": (
            tiers[str(tier)] if tier else tiers["unknown"],
            w["location"],
            f"tier {tier}" if tier else "tier unknown",
        ),
        "compensation": (comp[0], w["compensation"], comp[1]),
        "freshness": (fresh[0], w["freshness"], fresh[1]),
        "eligibility": (
            ELIGIBILITY_CERTAINTY[india],
            w["eligibility"],
            f"India eligibility {india.value}",
        ),
        "company": (
            COMPANY_PREF.get(company_status or "", 50.0),
            w["company"],
            f"company {company_status or 'not in catalog'}",
        ),
    }
    total = sum(score * weight for score, weight, _ in parts.values())
    return PriorityResult(round(min(100.0, max(0.0, total)), 1), parts)


# ---------------------------------------------------------------- confidence


def confidence(
    *,
    source_kind: str,
    has_posted_at: bool,
    salary_known: bool,
    india: IndiaEligibility,
    description_len: int,
    experience_known: bool,
    coverage: float,
) -> tuple[str, float, list[str]]:
    checks = {
        "posting date": has_posted_at,
        "salary": salary_known,
        "eligibility evidence": india != IndiaEligibility.UNKNOWN,
        "full description": description_len >= 500,
        "experience requirement": experience_known,
        "scoring coverage ≥ 60%": coverage >= 0.6,
    }
    completeness = sum(checks.values()) / len(checks)
    value = round(completeness * SOURCE_RELIABILITY.get(source_kind, 0.6), 2)
    label = "high" if value >= 0.7 else "medium" if value >= 0.45 else "low"
    missing = [k for k, ok in checks.items() if not ok]
    return label, value, missing
