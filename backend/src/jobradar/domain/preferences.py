"""Owner preferences (spec §2, ADR-012). Stored as versioned revisions in the database;
YAML is only an import/export format.

The defaults below are generic and come from the specification. Personal values
(compensation target, the owner's skills) are **not** in code: the repository is public.
They are entered at setup with ``jobradar prefs import`` from a git-ignored file, or edited
later in the UI / Telegram.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Weight = Annotated[float, Field(ge=0, le=100)]
Score = Annotated[float, Field(ge=0, le=100)]

SCORING_VERSION = "2.4.0"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


DEFAULT_EXCLUDED_FAMILIES: dict[str, list[str]] = {
    "junior": [
        "intern",
        "internship",
        "trainee",
        "junior",
        "graduate",
        "fresher",
        "apprentice",
        "entry level",
        "campus",
    ],
    "non_engineering": [
        "recruiter",
        "talent acquisition",
        "sales",
        "account executive",
        "marketing",
        "customer success",
        "designer",
        "hr ",
        "accountant",
        "data entry",
        "copywriter",
        "content writer",
    ],
    # Contract work training or rating AI models: not a software engineering job.
    "ai_training": [
        "ai trainer",
        "ai tutor",
        "ai workflow evaluator",
        "ai data trainer",
        "annotator",
        "data annotation",
        "data labeling",
        "data labelling",
        "rater",
    ],
}


class RoleTargets(_Strict):
    # Each family: title keywords; a title matches a family when all words of any phrase occur.
    families: dict[str, list[str]] = {
        "java_lead": ["java lead", "lead java", "java tech lead", "lead backend", "backend lead"],
        "java_senior": [
            "senior java",
            "java senior",
            "senior backend",
            "senior software engineer",
            "senior software development engineer",
            "java developer",
            "java engineer",
            "backend engineer",
            "software engineer java",
        ],
        "full_stack": ["full stack", "fullstack"],
        "tech_lead": [
            "tech lead",
            "technical lead",
            "lead engineer",
            "lead software engineer",
            "associate technical lead",
        ],
        "staff": ["staff engineer", "staff software engineer", "principal engineer"],
        "manager": ["engineering manager", "software development manager", "manager engineering"],
        "ai": [
            "ai engineer",
            "llm engineer",
            "machine learning engineer",
            "agentic",
            "genai",
            "applied ai",
        ],
    }
    # Specializations outside the owner's track. A title naming one (and no strong target
    # phrase such as "java") gets a low role score and caps Fitness, however many of the
    # job's technologies the owner knows. Matched as whole words or phrases.
    off_target: list[str] = [
        "security",
        "secops",
        "detection",
        "threat",
        "value engineer",
        "analytics",
        "data scientist",
        "data analyst",
        "solutions engineer",
        "solutions architect",
        "sales engineer",
        "support engineer",
        "customer engineer",
        "qa",
        "test engineer",
        "sdet",
        "network engineer",
        "hardware",
        "firmware",
        "embedded",
        "ios",
        "android",
        "mobile",
        "mechanical",
        "electrical",
        "clinical",
        "pharma",
    ]
    off_target_fitness_cap: Annotated[float, Field(ge=0, le=100)] = 50
    # Built-in groups are merged into a stored list that predates them, so a new group
    # (like "ai_training") reaches existing installs. To switch a group off, set it to [].
    excluded_families: dict[str, list[str]] = Field(
        default_factory=lambda: {k: list(v) for k, v in DEFAULT_EXCLUDED_FAMILIES.items()}
    )

    @field_validator("excluded_families")
    @classmethod
    def _add_new_default_families(cls, value: dict[str, list[str]]) -> dict[str, list[str]]:
        merged = {k: list(v) for k, v in DEFAULT_EXCLUDED_FAMILIES.items() if k not in value}
        return {**value, **merged}


class LocationTiers(_Strict):
    noida: list[str] = ["noida", "greater noida"]
    gurugram: list[str] = ["gurugram", "gurgaon"]
    ncr: list[str] = ["delhi", "new delhi", "ncr", "faridabad", "ghaziabad"]
    india: list[str] = [
        "india",
        "bengaluru",
        "bangalore",
        "hyderabad",
        "pune",
        "mumbai",
        "chennai",
        "kolkata",
        "ahmedabad",
        "kochi",
        "jaipur",
        "chandigarh",
        "indore",
        "coimbatore",
        "trivandrum",
        "thiruvananthapuram",
        "mohali",
        "bhubaneswar",
        "nagpur",
        "vadodara",
        "mysore",
    ]
    tier_scores: dict[str, Score] = {
        "1": 100,
        "2": 85,
        "3": 75,
        "4": 70,
        "5": 60,
        "6": 45,
        "7": 35,
        "unknown": 40,
    }


class FxRate(_Strict):
    """Currency → INR. Owner-maintained; the date is shown next to every converted value."""

    inr_per_unit: Annotated[float, Field(gt=0)]
    as_of: date
    source: str = "owner-entered"


class Compensation(_Strict):
    floor_inr_annual: Annotated[float, Field(gt=0)] = 6_000_000  # spec default ₹60 LPA
    floor_usd_annual: Annotated[float, Field(gt=0)] = 70_000  # spec default US$70k
    prefer_fixed: bool = True
    fx: dict[str, FxRate] = {}
    below_floor_score: Score = 20
    unknown_score: Score = 50
    at_floor_score: Score = 70
    top_multiplier: Annotated[float, Field(gt=1)] = 1.3

    @field_validator("fx")
    @classmethod
    def _upper_codes(cls, value: dict[str, FxRate]) -> dict[str, FxRate]:
        for code in value:
            if len(code) != 3 or not code.isalpha() or not code.isupper():
                raise ValueError(f"currency code {code!r} must be 3 upper-case letters")
        return value


class Experience(_Strict):
    target_years: Annotated[float, Field(ge=0, le=50)] = 7
    lower_bound: Annotated[float, Field(ge=0, le=50)] = 6
    upper_bound: Annotated[float, Field(ge=0, le=50)] = 15
    junior_max_years: Annotated[float, Field(ge=0, le=10)] = 3

    @model_validator(mode="after")
    def _ordered(self) -> Experience:
        if not self.lower_bound <= self.target_years <= self.upper_bound:
            raise ValueError("experience bounds must satisfy lower ≤ target ≤ upper")
        return self


class Freshness(_Strict):
    prefer_hours: Annotated[int, Field(ge=1, le=720)] = 48
    flag_days: Annotated[int, Field(ge=1, le=365)] = 30
    exclude_days: Annotated[int, Field(ge=1, le=365)] = 60
    allow_stale: bool = False

    @model_validator(mode="after")
    def _ordered(self) -> Freshness:
        if not self.prefer_hours / 24 < self.flag_days < self.exclude_days:
            raise ValueError("freshness must satisfy prefer < flag < exclude")
        return self


class FitnessWeights(_Strict):
    skills: Weight = 30
    experience: Weight = 15
    role: Weight = 15
    domain: Weight = 10
    projects: Weight = 15
    leadership: Weight = 10
    education: Weight = 5

    @model_validator(mode="after")
    def _non_zero(self) -> FitnessWeights:
        if sum(self.model_dump().values()) <= 0:
            raise ValueError("fitness weights must not all be zero")
        return self

    def normalized(self) -> dict[str, float]:
        raw = self.model_dump()
        total = sum(raw.values())
        return {k: v / total for k, v in raw.items()}


class PriorityWeights(_Strict):
    fitness: Weight = 45
    location: Weight = 20
    compensation: Weight = 10
    freshness: Weight = 10
    eligibility: Weight = 10
    company: Weight = 5

    @model_validator(mode="after")
    def _non_zero(self) -> PriorityWeights:
        if sum(self.model_dump().values()) <= 0:
            raise ValueError("priority weights must not all be zero")
        return self

    def normalized(self) -> dict[str, float]:
        raw = self.model_dump()
        total = sum(raw.values())
        return {k: v / total for k, v in raw.items()}


class ProfileSignals(_Strict):
    """What the owner can evidence. Seeded privately; empty in the public repo."""

    skills: list[str] = []
    # The stack the owner wants to work in. When set, half of the skills score is whether
    # the job names any of these, so a broad skills list does not match every job.
    core_skills: list[str] = []
    domains: list[str] = []
    has_leadership: bool = False
    education: list[str] = []
    certifications: list[str] = []


COMPANY_CATEGORIES = (
    "product",
    "saas",
    "fintech",
    "banking_financial_services",
    "consulting",
    "it_services_outsourcing",
    "enterprise_software",
    "staffing_agency",
    "other",
)


class RelevanceWeights(_Strict):
    """Company Relevance (COMPANY_DISCOVERY.md §5). Normalized; unknown parts are excluded."""

    tech_stack: Weight = 25
    senior_activity: Weight = 20
    india: Weight = 20
    remote: Weight = 10
    compensation: Weight = 10
    category: Weight = 5
    credibility: Weight = 10

    @model_validator(mode="after")
    def _non_zero(self) -> RelevanceWeights:
        if sum(self.model_dump().values()) <= 0:
            raise ValueError("relevance weights must not all be zero")
        return self

    def normalized(self) -> dict[str, float]:
        raw = self.model_dump()
        total = sum(raw.values())
        return {k: v / total for k, v in raw.items()}


class Discovery(_Strict):
    """Company discovery workflow settings (COMPANY_DISCOVERY.md §7)."""

    suggest_threshold: Score = 60
    highlight_threshold: Score = 80
    max_probes_per_run: Annotated[int, Field(ge=0, le=2000)] = 300
    max_website_fetches_per_run: Annotated[int, Field(ge=0, le=2000)] = 200
    max_wikidata_lookups_per_run: Annotated[int, Field(ge=0, le=2000)] = 200
    max_signals_per_run: Annotated[int, Field(ge=1, le=100_000)] = 20_000
    max_board_lookups_per_run: Annotated[int, Field(ge=0, le=500)] = 40
    board_lookup_retry_days: Annotated[int, Field(ge=1, le=3650)] = 30
    websites: bool = True
    wikidata: bool = True
    category_scores: dict[str, Score] = {
        c: (40.0 if c == "staffing_agency" else 100.0) for c in COMPANY_CATEGORIES
    }
    weights: RelevanceWeights = RelevanceWeights()
    reject_suppression_days: Annotated[int, Field(ge=1, le=3650)] = 180
    suggestion_expiry_days: Annotated[int, Field(ge=1, le=3650)] = 60
    india_evidence_max_age_days: Annotated[int, Field(ge=1, le=3650)] = 90
    # JR-P1-03: companies the open registry places in these size tiers are added to the
    # Watchlist automatically, unless you already decided about them. [] turns it off.
    registry_auto_watch_tiers: list[Annotated[int, Field(ge=1, le=3)]] = [1, 2]

    @field_validator("category_scores")
    @classmethod
    def _known_categories(cls, value: dict[str, float]) -> dict[str, float]:
        unknown = set(value) - set(COMPANY_CATEGORIES)
        if unknown:
            raise ValueError(f"unknown company categories: {', '.join(sorted(unknown))}")
        return value

    @model_validator(mode="after")
    def _ordered(self) -> Discovery:
        if self.highlight_threshold < self.suggest_threshold:
            raise ValueError("highlight_threshold must be at least suggest_threshold")
        return self


class Alerts(_Strict):
    """Telegram alerts after each run (TELEGRAM_INTERFACE.md §2, rows 5.1-5.4)."""

    enabled: bool = True
    min_priority: Annotated[float, Field(ge=0, le=100)] = 70.0
    max_per_run: Annotated[int, Field(ge=0, le=50)] = 10
    run_summaries: bool = True


class ApplyAssist(_Strict):
    """Phase 8: open and fill an application form on this computer, never submit it.

    Off by default (spec rule 8). Even when on, each assist is started by the owner."""

    enabled: bool = False
    # How long the filled form stays open for the owner before the window is closed.
    hold_minutes: Annotated[int, Field(ge=5, le=240)] = 60


class Preferences(_Strict):
    schema_version: int = 1
    roles: RoleTargets = RoleTargets()
    locations: LocationTiers = LocationTiers()
    compensation: Compensation = Compensation()
    experience: Experience = Experience()
    freshness: Freshness = Freshness()
    fitness_weights: FitnessWeights = FitnessWeights()
    priority_weights: PriorityWeights = PriorityWeights()
    profile: ProfileSignals = ProfileSignals()
    discovery: Discovery = Discovery()
    alerts: Alerts = Alerts()
    apply_assist: ApplyAssist = ApplyAssist()
    low_evidence_coverage: Annotated[float, Field(ge=0, le=1)] = 0.6
