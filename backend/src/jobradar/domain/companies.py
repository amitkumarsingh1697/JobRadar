"""Company discovery rules (COMPANY_DISCOVERY.md §4–§5). Pure functions, no I/O.

- Identity: the registrable domain is the primary key; ATS, job-board, social and
  shortener domains can never become a company's domain.
- India evidence is a ladder; the highest level with evidence wins, and every level keeps
  the quote it came from. "Remote" alone is never India.
- Company Relevance is computed over known components only and reports its coverage. A
  score judged on little evidence is pulled toward the neutral 50, as job Priority is.
- Nothing here approves a company. Approval is an owner action in the application layer.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import StrEnum
from functools import lru_cache
from urllib.parse import urljoin, urlsplit

import tldextract
from rapidfuzz import fuzz
from selectolax.lexbor import LexborHTMLParser as HTMLParser

from jobradar.domain.eligibility import Evidence, IndiaEligibility, Seniority, seniority_from_title
from jobradar.domain.intake import restricted_domain
from jobradar.domain.preferences import Preferences
from jobradar.domain.text import fold
from jobradar.domain.urls import AtsBoard, detect_ats

RELEVANCE_VERSION = "1.0.0"

# ------------------------------------------------------------------ names and domains

_LEGAL_SUFFIXES = re.compile(
    r"\b(inc|incorporated|llc|ltd|limited|pvt|private|plc|gmbh|ag|sa|bv|corp|corporation|co|"
    r"llp|pte|oy|ab|srl|sas|kk)\b"
)
_PUNCT = re.compile(r"[^\w\s]+")
_SPACES = re.compile(r"\s+")


def name_key(name: str) -> str:
    """Discovery name key: NFKC, casefold, no punctuation or legal suffixes.

    Meaningful words such as "Technologies", "Labs" or "Systems" are kept.
    """
    text = unicodedata.normalize("NFKC", name).casefold().replace("&", " and ")
    text = _PUNCT.sub(" ", text)
    text = _LEGAL_SUFFIXES.sub(" ", text)
    return _SPACES.sub(" ", text).strip()


_TOKEN_SAFE = re.compile(r"^[a-z0-9][a-z0-9-]{1,63}$")


def board_token_guesses(name: str, limit: int = 3) -> list[str]:
    """Likely public ATS board tokens for a company name, most likely first.

    "Grafana Labs" -> ["grafanalabs", "grafana-labs", "grafana"]. A guess is only a
    hint: the caller must corroborate any board it finds before trusting it.
    """
    words = [w for w in fold_ascii(name_key(name)).split() if w]
    if not words:
        return []
    guesses = ["".join(words), "-".join(words)]
    if len(words) > 1 and len(words[0]) >= 4:
        guesses.append(words[0])
    out: list[str] = []
    for guess in guesses:
        if len(guess) >= 3 and _TOKEN_SAFE.match(guess) and guess not in out:
            out.append(guess)
    return out[: max(0, limit)]


def fold_ascii(text: str) -> str:
    """Drop accents and anything that is not a-z, 0-9 or a space."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _SPACES.sub(" ", re.sub(r"[^a-z0-9 ]+", " ", plain)).strip()


# Domains that host many companies (ATS, job boards, link shorteners, social and
# restricted sites). They can never be a company's own domain.
NON_COMPANY_DOMAINS = frozenset(
    {
        "greenhouse.io",
        "lever.co",
        "ashbyhq.com",
        "workable.com",
        "myworkdayjobs.com",
        "myworkdaysite.com",
        "workday.com",
        "smartrecruiters.com",
        "icims.com",
        "taleo.net",
        "successfactors.com",
        "successfactors.eu",
        "jobvite.com",
        "bamboohr.com",
        "recruitee.com",
        "teamtailor.com",
        "breezy.hr",
        "jazzhr.com",
        "applytojob.com",
        "personio.de",
        "personio.com",
        "rippling.com",
        "dover.com",
        "wellfound.com",
        "angel.co",
        "himalayas.app",
        "remoteok.com",
        "remoteok.io",
        "remotive.com",
        "remotive.io",
        "weworkremotely.com",
        "ycombinator.com",
        "workatastartup.com",
        "google.com",
        "forms.gle",
        "typeform.com",
        "notion.site",
        "notion.so",
        "github.com",
        "gitlab.com",
        "bit.ly",
        "t.co",
        "lnkd.in",
        "tinyurl.com",
        "goo.gl",
        "ow.ly",
        "buff.ly",
        "twitter.com",
        "x.com",
        "facebook.com",
        "instagram.com",
        "youtube.com",
        "medium.com",
        "substack.com",
        "gmail.com",
        "outlook.com",
        "hotmail.com",
        "yahoo.com",
        "proton.me",
        "protonmail.com",
    }
)


@lru_cache(maxsize=1)
def _extractor() -> tldextract.TLDExtract:
    # Bundled public-suffix snapshot only: no network access, no cache writes.
    return tldextract.TLDExtract(
        suffix_list_urls=(), cache_dir=None, include_psl_private_domains=True
    )


def registrable_domain(url_or_host: str | None) -> str | None:
    """eTLD+1 of a URL or host name, or None for IPs, unknown suffixes and shared hosts."""
    if not url_or_host:
        return None
    text = url_or_host.strip().lower()
    host = urlsplit(text).hostname if "://" in text else text.split("/")[0].split(":")[0]
    if not host or host.replace(".", "").isdigit() or ":" in host:
        return None
    parts = _extractor()(host)
    if not parts.domain or not parts.suffix:
        return None
    domain = f"{parts.domain}.{parts.suffix}"
    if domain in NON_COMPANY_DOMAINS or restricted_domain(f"https://{domain}/"):
        return None
    return domain


def company_domain_from(
    company_domain: str | None, apply_url: str | None, careers_url: str | None
) -> tuple[str | None, str]:
    """Best candidate domain from a signal, with where it came from."""
    for value, origin in (
        (company_domain, "source_field"),
        (careers_url, "careers_url"),
        (apply_url, "apply_url"),
    ):
        domain = registrable_domain(value)
        if domain:
            return domain, origin
    return None, ""


def name_similarity(a: str, b: str) -> float:
    return float(fuzz.token_set_ratio(name_key(a), name_key(b)))


# ------------------------------------------------------------------ page inspection

_CAREERS_TEXT = re.compile(r"\b(careers?|jobs?|join (us|our team)|open (roles|positions)|hiring)\b")
_CAREERS_PATH = re.compile(r"/(careers?|jobs?|join-us|work-with-us|open-positions)(/|$|\?)")


@dataclass(frozen=True, slots=True)
class PageFacts:
    title: str | None = None
    meta_description: str | None = None
    org_name: str | None = None
    org_url: str | None = None
    org_country: str | None = None
    careers_links: tuple[str, ...] = ()
    ats_boards: tuple[AtsBoard, ...] = ()
    text_excerpt: str = ""


def inspect_page(markup: str, base_url: str) -> PageFacts:
    """Read a homepage or careers page without executing anything.

    Finds the title, meta description, schema.org Organization, links to a careers page
    on the same registrable domain, and ATS boards linked or embedded on the page.
    """
    tree = HTMLParser(markup)
    title_node = tree.css_first("title")
    title = _clean(title_node.text()) if title_node is not None else None
    meta = tree.css_first('meta[name="description"]') or tree.css_first(
        'meta[property="og:description"]'
    )
    description = _clean(meta.attributes.get("content") or "") if meta is not None else None
    org_name = org_url = org_country = None
    for node in tree.css('script[type="application/ld+json"]'):
        for obj in _jsonld_objects(node.text()):
            kind = obj.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if any(k in ("Organization", "Corporation", "LocalBusiness") for k in kinds):
                org_name = org_name or _str(obj.get("name"))
                org_url = org_url or _str(obj.get("url"))
                address = obj.get("address")
                if isinstance(address, list):
                    address = address[0] if address else None
                if isinstance(address, dict):
                    country = address.get("addressCountry")
                    if isinstance(country, dict):
                        country = country.get("name")
                    org_country = org_country or _str(country)
    own = registrable_domain(base_url)
    careers: list[str] = []
    boards: dict[tuple[str, str], AtsBoard] = {}
    for node in tree.css("a[href], script[src], iframe[src], link[href]"):
        ref = node.attributes.get("href") or node.attributes.get("src") or ""
        if not ref or ref.startswith(("javascript:", "mailto:", "tel:", "#", "data:")):
            continue
        absolute = urljoin(base_url, ref.strip())
        if not absolute.startswith(("https://", "http://")):
            continue
        board = detect_ats(absolute) or _embed_board(absolute)
        if board is not None:
            boards.setdefault((board.ats, board.board_token), board)
            continue
        if node.tag != "a":
            continue
        label = fold(node.text() or "")
        if registrable_domain(absolute) == own and (
            _CAREERS_TEXT.search(label) or _CAREERS_PATH.search(urlsplit(absolute).path.lower())
        ):
            careers.append(absolute.split("#")[0])
    for node in tree.css("script, style, noscript, template"):
        node.decompose()
    body = tree.body
    excerpt = _clean(body.text(separator=" ")) if body is not None else ""
    return PageFacts(
        title=title,
        meta_description=description,
        org_name=org_name,
        org_url=org_url,
        org_country=org_country,
        careers_links=tuple(dict.fromkeys(careers))[:5],
        ats_boards=tuple(boards.values()),
        text_excerpt=(excerpt or "")[:2000],
    )


_GH_EMBED = re.compile(r"[?&]for=([A-Za-z0-9._-]+)")


def _embed_board(url: str) -> AtsBoard | None:
    """Embed scripts that ``detect_ats`` does not read from a path."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io") and "embed" in parts.path:
        match = _GH_EMBED.search("?" + parts.query)
        return AtsBoard("greenhouse", match.group(1).lower(), True) if match else None
    return None


def _jsonld_objects(raw: str) -> Iterable[dict[str, object]]:
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    items = data if isinstance(data, list) else [data]
    out: list[dict[str, object]] = []
    for item in items:
        if isinstance(item, dict):
            graph = item.get("@graph")
            if isinstance(graph, list):
                out.extend(g for g in graph if isinstance(g, dict))
            out.append(item)
    return out


def _str(value: object) -> str | None:
    return _clean(value) if isinstance(value, str) and value.strip() else None


def _clean(text: str) -> str:
    return _SPACES.sub(" ", text).strip()


def website_matches_company(facts: PageFacts, company_name: str) -> str | None:
    """Return the quote that ties the page to the company, or None."""
    for candidate in (facts.org_name, facts.title):
        if candidate and _names_agree(candidate, company_name):
            return candidate[:200]
    return None


def _names_agree(page_name: str, company_name: str) -> bool:
    key = name_key(company_name)
    page = name_key(page_name)
    if not key or not page:
        return False
    if re.search(rf"(?<!\w){re.escape(key)}(?!\w)", page):
        return True
    return fuzz.token_set_ratio(key, page) >= 90 and len(key) >= 4


# ------------------------------------------------------------------ classification

_CATEGORY_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "staffing_agency",
        re.compile(
            r"\b(staff(ing)? augmentation|staffing (agency|firm|company|solutions)|"
            r"recruitment (agency|firm)|on behalf of (our|a) client|our client is|"
            r"talent solutions|contract staffing|rpo)\b"
        ),
    ),
    (
        "it_services_outsourcing",
        re.compile(
            r"\b(it services|outsourcing|offshore development|digital transformation partner|"
            r"software development services|managed services|nearshore|systems integrator)\b"
        ),
    ),
    ("consulting", re.compile(r"\b(consultancy|consulting (firm|company|services))\b")),
    (
        "banking_financial_services",
        re.compile(r"\b(bank|banking|insurance|asset management|wealth management|nbfc)\b"),
    ),
    (
        "fintech",
        re.compile(r"\b(fintech|payments?|payment infrastructure|neobank|lending platform)\b"),
    ),
    ("saas", re.compile(r"\b(saas|software as a service|b2b software|cloud platform)\b")),
    ("enterprise_software", re.compile(r"\b(enterprise software|erp|crm platform)\b")),
)


@dataclass(frozen=True, slots=True)
class Classification:
    category: str | None
    quote: str | None
    source: str | None
    is_staffing: bool


def classify(texts: Sequence[tuple[str, str]]) -> Classification:
    """Keyword rules over (text, source) pairs, most specific category first.

    Returns ``None`` as the category when no rule matched: unknown is never guessed.
    """
    for category, pattern in _CATEGORY_RULES:
        for text, source in texts:
            folded = fold(text)
            match = pattern.search(folded)
            if match:
                start = max(0, match.start() - 60)
                quote = folded[start : match.end() + 60].strip()
                return Classification(category, quote[:300], source, category == "staffing_agency")
    return Classification(None, None, None, False)


# ------------------------------------------------------------------ roles and India ladder


class IndiaLevel(StrEnum):
    INDIA_CONFIRMED = "india_confirmed"
    INDIA_REMOTE_EXPLICIT = "india_remote_explicit"
    REMOTE_WORLDWIDE_STRUCTURED = "remote_worldwide_structured"
    REMOTE_REGION_UNCLEAR = "remote_region_unclear"
    EXCLUDED_REGIONS_ONLY = "excluded_regions_only"
    UNKNOWN = "unknown"


INDIA_LEVEL_RANK = {
    IndiaLevel.INDIA_CONFIRMED: 5,
    IndiaLevel.INDIA_REMOTE_EXPLICIT: 4,
    IndiaLevel.REMOTE_WORLDWIDE_STRUCTURED: 3,
    IndiaLevel.REMOTE_REGION_UNCLEAR: 2,
    IndiaLevel.EXCLUDED_REGIONS_ONLY: 1,
    IndiaLevel.UNKNOWN: 0,
}
INDIA_LEVEL_SCORE: dict[IndiaLevel, float | None] = {
    IndiaLevel.INDIA_CONFIRMED: 100.0,
    IndiaLevel.INDIA_REMOTE_EXPLICIT: 90.0,
    IndiaLevel.REMOTE_WORLDWIDE_STRUCTURED: 60.0,
    IndiaLevel.REMOTE_REGION_UNCLEAR: 30.0,
    IndiaLevel.EXCLUDED_REGIONS_ONLY: 0.0,
    IndiaLevel.UNKNOWN: None,
}


@dataclass(frozen=True, slots=True)
class RoleObs:
    """One open role seen for a company (from an ATS probe or a job-source listing)."""

    title: str
    remote: bool
    india: IndiaEligibility
    india_evidence: tuple[Evidence, ...]
    description: str = ""
    pay_floor_ratio: float | None = None  # best published pay ÷ the owner's floor
    observed_at: datetime | None = None
    url: str | None = None


@dataclass(frozen=True, slots=True)
class IndiaVerdict:
    level: IndiaLevel
    quote: str | None
    source: str | None
    role_title: str | None


def india_ladder(roles: Sequence[RoleObs], now: datetime, max_age_days: int) -> IndiaVerdict:
    """Company-level India evidence from its open roles (§4.8). Old evidence decays."""
    cutoff = now - timedelta(days=max_age_days)
    fresh = [r for r in roles if r.observed_at is None or r.observed_at >= cutoff]
    best = IndiaVerdict(IndiaLevel.UNKNOWN, None, None, None)
    if not fresh:
        return best
    for role in fresh:
        level = _role_level(role)
        if INDIA_LEVEL_RANK[level] > INDIA_LEVEL_RANK[best.level]:
            ev = role.india_evidence[0] if role.india_evidence else None
            best = IndiaVerdict(
                level, ev.quote[:300] if ev else None, ev.source if ev else None, role.title
            )
    if best.level == IndiaLevel.EXCLUDED_REGIONS_ONLY and not all(
        r.india == IndiaEligibility.EXCLUDED for r in fresh
    ):
        # Some roles are excluded, the others say nothing: that is not "excluded only".
        return IndiaVerdict(IndiaLevel.UNKNOWN, None, None, None)
    return best


def _role_level(role: RoleObs) -> IndiaLevel:
    source = role.india_evidence[0].source if role.india_evidence else ""
    if role.india == IndiaEligibility.CONFIRMED:
        return (
            IndiaLevel.INDIA_CONFIRMED if source == "location" else IndiaLevel.INDIA_REMOTE_EXPLICIT
        )
    if role.india == IndiaEligibility.LIKELY:
        if source == "allowed_regions":
            return IndiaLevel.REMOTE_WORLDWIDE_STRUCTURED
        return IndiaLevel.REMOTE_REGION_UNCLEAR
    if role.india == IndiaEligibility.EXCLUDED:
        return IndiaLevel.EXCLUDED_REGIONS_ONLY
    return IndiaLevel.REMOTE_REGION_UNCLEAR if role.remote else IndiaLevel.UNKNOWN


_SENIOR = {Seniority.SENIOR, Seniority.LEAD, Seniority.STAFF, Seniority.MANAGER}


def matches_target_role(title: str, prefs: Preferences) -> bool:
    t = f" {fold(title)} "
    for phrases in prefs.roles.excluded_families.values():
        for phrase in phrases:
            if fold(phrase).strip() and re.search(rf"\b{re.escape(fold(phrase).strip())}\b", t):
                return False
    for phrases in prefs.roles.families.values():
        for phrase in phrases:
            words = fold(phrase).split()
            if words and all(re.search(rf"\b{re.escape(w)}\b", t) for w in words):
                return True
    return False


@dataclass(frozen=True, slots=True)
class SnapshotCounts:
    total_open: int
    matching: int
    senior_matching: int
    remote_matching: int
    india_matching: int
    pay_published: int


def snapshot_counts(roles: Sequence[RoleObs], prefs: Preferences) -> SnapshotCounts:
    matching = [r for r in roles if matches_target_role(r.title, prefs)]
    return SnapshotCounts(
        total_open=len(roles),
        matching=len(matching),
        senior_matching=sum(1 for r in matching if seniority_from_title(r.title) in _SENIOR),
        remote_matching=sum(1 for r in matching if r.remote),
        india_matching=sum(
            1 for r in matching if r.india in (IndiaEligibility.CONFIRMED, IndiaEligibility.LIKELY)
        ),
        pay_published=sum(1 for r in matching if r.pay_floor_ratio is not None),
    )


# ------------------------------------------------------------------ relevance


@dataclass(frozen=True, slots=True)
class Credibility:
    website: str | None  # high / medium / low / None
    ats_verified: bool
    wikidata: bool
    careers_on_official_domain: bool


@dataclass(frozen=True, slots=True)
class RelevancePart:
    name: str
    score: float | None
    weight: float
    why: str

    @property
    def known(self) -> bool:
        return self.score is not None


@dataclass(frozen=True, slots=True)
class RelevanceResult:
    relevance: float
    raw: float | None
    coverage: float
    confidence: str
    parts: list[RelevancePart] = field(default_factory=list)


_TECH_WORD = re.compile(r"[a-z0-9.+#/-]+")


def relevance(
    roles: Sequence[RoleObs],
    india: IndiaVerdict,
    category: str | None,
    credibility: Credibility,
    prefs: Preferences,
    *,
    snapshot_age_days: float | None,
) -> RelevanceResult:
    """Company Relevance 0–100 over known components (§5)."""
    settings = prefs.discovery
    w = settings.weights.normalized()
    matching = [r for r in roles if matches_target_role(r.title, prefs)]
    parts: list[RelevancePart] = []

    # Tech-stack fit: share of matching roles that mention one of the owner's skills.
    skills = [fold(s) for s in prefs.profile.skills if s.strip()]
    if not skills:
        parts.append(RelevancePart("tech_stack", None, w["tech_stack"], "no profile skills yet"))
    elif not matching:
        parts.append(RelevancePart("tech_stack", None, w["tech_stack"], "no matching roles"))
    else:
        hits = [r for r in matching if _mentions_any(f"{r.title}\n{r.description}", skills)]
        share = len(hits) / len(matching)
        parts.append(
            RelevancePart(
                "tech_stack",
                round(100 * share, 1),
                w["tech_stack"],
                f"{len(hits)} of {len(matching)} matching roles mention your skills",
            )
        )

    # Senior-role hiring activity.
    if roles:
        n = sum(1 for r in matching if seniority_from_title(r.title) in _SENIOR)
        parts.append(
            RelevancePart(
                "senior_activity",
                round(min(100.0, 40 * math.log2(1 + n)), 1),
                w["senior_activity"],
                f"{n} senior/lead/staff/manager roles match your targets",
            )
        )
    else:
        parts.append(
            RelevancePart("senior_activity", None, w["senior_activity"], "no open roles seen")
        )

    # India evidence.
    india_score = INDIA_LEVEL_SCORE[india.level]
    india_why = india.level.value + (f': "{india.quote}"' if india.quote else "")
    parts.append(RelevancePart("india", india_score, w["india"], india_why))

    # Remote availability.
    if matching:
        remote = sum(1 for r in matching if r.remote)
        parts.append(
            RelevancePart(
                "remote",
                round(100 * remote / len(matching), 1),
                w["remote"],
                f"{remote} of {len(matching)} matching roles are remote",
            )
        )
    else:
        parts.append(RelevancePart("remote", None, w["remote"], "no matching roles"))

    # Compensation transparency and alignment with the floor.
    paid = [r.pay_floor_ratio for r in matching if r.pay_floor_ratio is not None]
    if paid:
        alignment = min(1.0, max(paid))
        parts.append(
            RelevancePart(
                "compensation",
                round(50 + 50 * alignment, 1),
                w["compensation"],
                f"{len(paid)} matching roles publish pay; best is {alignment:.0%} of your floor",
            )
        )
    else:
        parts.append(RelevancePart("compensation", None, w["compensation"], "no published pay"))

    # Business category fit.
    if category:
        score = settings.category_scores.get(category, 100.0)
        parts.append(RelevancePart("category", score, w["category"], category))
    else:
        parts.append(RelevancePart("category", None, w["category"], "category unknown"))

    # Credibility from official-source verification (never popularity or size).
    cred = (
        {"high": 40, "medium": 40, "low": 15}.get(credibility.website or "", 0)
        + (30 if credibility.ats_verified else 0)
        + (15 if credibility.wikidata else 0)
        + (15 if credibility.careers_on_official_domain else 0)
    )
    cred_why = ", ".join(
        x
        for x in (
            f"website {credibility.website}" if credibility.website else "website unverified",
            "ATS verified" if credibility.ats_verified else "",
            "Wikidata entity" if credibility.wikidata else "",
            "careers page on official domain" if credibility.careers_on_official_domain else "",
        )
        if x
    )
    parts.append(RelevancePart("credibility", float(cred), w["credibility"], cred_why))

    known = [p for p in parts if p.known]
    coverage = sum(p.weight for p in known)
    raw = sum(p.weight * (p.score or 0) for p in known) / coverage if coverage else None
    threshold = prefs.low_evidence_coverage
    trust = min(1.0, coverage / threshold) if threshold else 1.0
    final = 50.0 if raw is None else 50 + (raw - 50) * trust
    return RelevanceResult(
        relevance=round(final, 1),
        raw=round(raw, 1) if raw is not None else None,
        coverage=round(coverage, 3),
        confidence=_confidence(credibility, coverage, snapshot_age_days),
        parts=parts,
    )


def _mentions_any(text: str, skills: Sequence[str]) -> bool:
    folded = fold(text)
    return any(re.search(rf"(?<![a-z0-9]){re.escape(s)}(?![a-z0-9])", folded) for s in skills)


def _confidence(cred: Credibility, coverage: float, snapshot_age_days: float | None) -> str:
    fresh = snapshot_age_days is not None and snapshot_age_days <= 14
    points = (
        (cred.website in ("high", "medium"))
        + cred.ats_verified
        + cred.wikidata
        + fresh
        + (coverage >= 0.6)
    )
    return "high" if points >= 4 else "medium" if points >= 2 else "low"


# ------------------------------------------------------------------ trend


def hiring_trend(points: Sequence[tuple[datetime, int]], now: datetime) -> dict[str, int] | None:
    """Change in matching open roles over 4 and 12 weeks; None with fewer than 4 snapshots."""
    if len(points) < 4:
        return None
    ordered = sorted(points)
    latest = ordered[-1][1]

    def at(weeks: int) -> int:
        cutoff = now - timedelta(weeks=weeks)
        older = [count for taken, count in ordered if taken <= cutoff]
        return older[-1] if older else ordered[0][1]

    return {"latest": latest, "change_4w": latest - at(4), "change_12w": latest - at(12)}
