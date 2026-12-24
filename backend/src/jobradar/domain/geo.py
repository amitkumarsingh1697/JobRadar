"""Where a job is and who may do it remotely (CANONICAL §7, PRD-GEO-001..003, 005).

* :func:`parse_location` turns one posting location ("Bengaluru, India; London, UK",
  "Austin, TX", "Remote - EMEA") into places with an ISO country where the text names
  one. A city name used in more than one country gives no country (PRD-GEO-003).
* :func:`remote_scope` decides a remote job's scope from its locations, the source's
  allowed regions and its description. A restriction beats worldwide wording (TC-GEO-02);
  no evidence is ``unknown``, never worldwide (G-1); one country named on a remote job
  is that country (G-2).
* :func:`visa_sponsorship` and :func:`relocation` read what the posting says, else
  ``unknown``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from jobradar.domain.geo_data import (
    CA_PROVINCES,
    CITIES,
    COUNTRIES,
    COUNTRY_ALIASES,
    REGIONS,
    US_STATE_NAMES,
    US_STATES,
)

_BY_NAME: dict[str, str] = {name.lower(): code for code, name in COUNTRIES.items()}
_BY_NAME.update(COUNTRY_ALIASES)
_REGION_WORDS: dict[str, str] = {
    "emea": "EMEA",
    "europe": "EUROPE",
    "european union": "EU",
    "eu": "EU",
    "apac": "APAC",
    "asia pacific": "APAC",
    "asia-pacific": "APAC",
    "asia": "APAC",
    "latam": "LATAM",
    "latin america": "LATAM",
    "south america": "LATAM",
    "north america": "NA",
    "americas": "AMERICAS",
    "dach": "DACH",
    "nordics": "NORDICS",
    "gcc": "GCC",
    "middle east": "EMEA",
}
_REMOTE = re.compile(
    r"\b(remote|anywhere|work from home|wfh|distributed|telecommute|home[- ]based)\b", re.I
)
_SPLIT = re.compile(r"\s*(?:;|\||\n|\s/\s|\s+or\s+)\s*", re.I)
_TRIM = re.compile(r"^[\s\-–—:,()\[\]]+|[\s\-–—:,()\[\]]+$")
SCOPES = ("worldwide", "countries", "region", "timezone_band", "unknown")
ARRANGEMENTS = ("remote", "hybrid", "onsite", "unknown")
OFFERED = ("offered", "not_offered", "unknown")


@dataclass(frozen=True, slots=True)
class Place:
    raw: str
    country_code: str | None = None
    region: str | None = None
    city: str | None = None
    geo_region_code: str | None = None
    kind: str = "office"  # office, remote_eligibility, hiring_region
    confidence: float = 0.0


@dataclass(frozen=True, slots=True)
class Eligibility:
    kind: str  # country, region, timezone_band, worldwide
    value: str
    evidence: str
    confidence: float


@dataclass(frozen=True, slots=True)
class Scope:
    arrangement: str
    scope: str | None  # None unless remote
    eligibility: tuple[Eligibility, ...] = ()


def _clean(text: str) -> str:
    return _TRIM.sub("", " ".join(text.split()))


_DOTTED = re.compile(r"(?:[a-z]\.){2,3}[a-z]?")  # "u.s.", "u.s.a.", "u.k"


def _country(token: str) -> str | None:
    t = token.strip().lower()
    t = t.replace(".", "") if _DOTTED.fullmatch(t) else t.rstrip(".")
    if t in _BY_NAME:
        return _BY_NAME[t]
    if t in _BY_NAME or len(t) != 2:
        return None
    code = t.upper()
    return code if code in COUNTRIES and code not in US_STATES | CA_PROVINCES else None


def _region(text: str) -> str | None:
    t = text.strip().lower()
    return _REGION_WORDS.get(t)


def parse_location(raw: str) -> list[Place]:
    """Every place named in one posting location string."""
    places: list[Place] = []
    for part in _SPLIT.split(raw or ""):
        piece = _clean(part)
        if not piece:
            continue
        remote = bool(_REMOTE.search(piece))
        rest = _clean(_REMOTE.sub(" ", piece)) if remote else piece
        kind = "remote_eligibility" if remote else "office"
        if not rest:
            places.append(Place(piece, kind=kind))
            continue
        places.append(_place(piece, rest, kind))
    return places


def _place(raw: str, text: str, kind: str) -> Place:
    if (code := _region(text)) is not None:
        return Place(raw, geo_region_code=code, kind=kind, confidence=0.7)
    if (country := _country(text)) is not None:
        return Place(raw, country_code=country, kind=kind, confidence=0.95)
    parts = [p.strip() for p in text.split(",") if p.strip()]
    city = parts[0] if parts else None
    country = state = None
    for part in reversed(parts[1:]):
        if (country := _country(part)) is not None:
            break
        if part.upper() in US_STATES and len(part) == 2:
            country, state = "US", part.upper()
            break
        if part.upper() in CA_PROVINCES and len(part) == 2:
            country, state = "CA", part.upper()
            break
        if (code := _region(part)) is not None:
            return Place(raw, city=city, geo_region_code=code, kind=kind, confidence=0.6)
    if country is not None:
        if len(parts) >= 3 and state is None:
            state = parts[1]
        return Place(raw, country, state, city, kind=kind, confidence=0.95)
    if city is not None and city.lower() in CITIES:
        return Place(raw, CITIES[city.lower()], None, city, kind=kind, confidence=0.8)
    if (found := _loose(raw, text, kind)) is not None:
        return found
    return Place(raw, city=city, kind=kind, confidence=0.0)


_CHUNKS = re.compile(r"\s*(?:\s[-–—]\s|[-–—]{2,}|[()\[\],]|\bzone\s*\d+\b)\s*", re.I)


def _loose(raw: str, text: str, kind: str) -> Place | None:
    """Labels like "UK - Remote Zone 1", "USA - Remote - CA", "Remote - California" or
    "Remote-Friendly US": try each chunk, then each word (M3.4e)."""
    chunks = [c.strip(" -–—") for c in _CHUNKS.split(text) if c and c.strip(" -–—")]
    for chunk in chunks:
        if (code := _region(chunk)) is not None:
            return Place(raw, geo_region_code=code, kind=kind, confidence=0.6)
        if (country := _country(chunk)) is not None:
            return Place(raw, country, kind=kind, confidence=0.8)
        if (country := CITIES.get(chunk.lower())) is not None:  # "Hybrid - San Francisco"
            return Place(raw, country, None, chunk, kind=kind, confidence=0.75)
        if (state := US_STATE_NAMES.get(chunk.lower())) is not None:
            return Place(raw, "US", state, kind=kind, confidence=0.85)
    for chunk in chunks:
        for token in chunk.split():
            word = token.strip(".-–—")
            if len(word) <= 3 and not word.isupper():
                continue
            if (country := _country(word)) is not None:
                return Place(raw, country, kind=kind, confidence=0.6)
    return None


# ---------------------------------------------------------------- remote scope

_COUNTRY_NAMES = "|".join(
    re.escape(n) for n in sorted(_BY_NAME, key=len, reverse=True) if len(n) > 2
)
_REGION_NAMES = "|".join(re.escape(n) for n in sorted(_REGION_WORDS, key=len, reverse=True))
_PLACE = rf"({_COUNTRY_NAMES}|{_REGION_NAMES}|US|UK|EU|UAE)"
_RESTRICT = re.compile(
    r"(?:must|need to|required to|should)\s+(?:be\s+)?(?:based|located|residing|reside|live)"
    rf"\s+(?:in|within)\s+(?:the\s+)?{_PLACE}\b"
    rf"|(?:only|exclusively)\s+(?:open\s+to\s+)?(?:candidates|applicants|people|residents)?"
    rf"\s*(?:in|from|based in|located in)\s+(?:the\s+)?{_PLACE}\b"
    rf"|remote\s*(?:\(|-|–|,)?\s*(?:within|in|across)?\s*(?:the\s+)?{_PLACE}\s*(?:only)?\b"
    rf"|\b{_PLACE}\s+(?:only|residents only|based candidates only)\b"
    rf"|(?:open|available)\s+to\s+(?:candidates|applicants)\s+(?:in|from)\s+(?:the\s+)?{_PLACE}\b",
    re.I,
)
_TIMEZONE = re.compile(
    r"\b(?:UTC|GMT)\s?[+\-−±]\s?\d{1,2}(?::?\d{2})?(?:\s?(?:to|-|–)\s?(?:UTC|GMT)?\s?[+\-−]\s?\d{1,2})?"
    r"|\b(?:US|European|EU|IST|CET|EST|PST|Eastern|Pacific|Central)\s+time\s?zones?\b"
    r"|\boverlap\s+with\s+(?:the\s+)?(?:US|EU|European|IST|CET|EST|PST)\b",
    re.I,
)
_WORLDWIDE = re.compile(
    r"\b(worldwide|anywhere in the world|from anywhere|work from anywhere|any country|"
    r"fully distributed|globally remote|remote[- ]global|global remote)\b",
    re.I,
)


def _resolve(place: str) -> Eligibility | None:
    if (code := _region(place)) is not None:
        return Eligibility("region", code, place, 0.8)
    if (country := _country(place)) is not None:
        return Eligibility("country", country, place, 0.9)
    return None


# Where the company sits, not who may apply: "Headquarters: Remote, US" (WWR) (M3.4e)
_HQ_LINE = re.compile(
    r"^[ \t]*(?:headquarters|hq|head office|company (?:location|hq)|company based in)\b"
    r"[^\n]*$",
    re.I | re.M,
)


def _snippet(text: str, m: re.Match[str]) -> str:
    return " ".join(text[max(0, m.start() - 40) : m.end() + 40].split())[:300]


_TITLE_CHUNKS = re.compile(r"\s*(?:[|()\[\],@/]|\s[-–—]\s|\b(?:remote|based)\b)\s*", re.I)
_COASTS = re.compile(r"^(?:us\s+)?(?:west|east)\s+coast(?:\s+preferred)?$", re.I)


def title_places(title: str) -> list[Eligibility]:
    """Places a job title restricts the role to: "Engineer | USA | Remote", "US Remote",
    "Engineer (Chile)", "Remote @ Florida", "West Coast Preferred" (M3.4g). Only whole
    chunks that name a country, region or US state count, so ordinary words never do."""
    found: list[Eligibility] = []
    for chunk in _TITLE_CHUNKS.split(title or ""):
        piece = chunk.strip(" -–—:.")
        if not piece:
            continue
        if (code := _region(piece)) is not None:
            found.append(Eligibility("region", code, f"title: {title}"[:300], 0.85))
        elif (country := _country(piece)) is not None:
            found.append(Eligibility("country", country, f"title: {title}"[:300], 0.85))
        elif piece.lower() in US_STATE_NAMES or _COASTS.match(piece):
            found.append(Eligibility("country", "US", f"title: {title}"[:300], 0.85))
    return found


def remote_scope(
    remote_type: str,
    locations: list[str],
    allowed_regions: list[str] | None = None,
    description: str = "",
    title: str = "",
) -> Scope:
    places = [p for raw in locations for p in parse_location(raw)]
    arrangement = remote_type if remote_type in ARRANGEMENTS else "unknown"
    if arrangement == "unknown" and any(p.kind == "remote_eligibility" for p in places):
        arrangement = "remote"
    if arrangement != "remote":
        return Scope(arrangement, None)

    description = _HQ_LINE.sub("", description or "")
    found: dict[tuple[str, str], Eligibility] = {}

    def add(e: Eligibility | None) -> None:
        if e is not None:
            found.setdefault((e.kind, e.value), e)

    for restriction in title_places(title):  # the employer's own words in the title
        add(restriction)
    for p in places:
        if p.kind != "remote_eligibility":
            continue
        if p.country_code:
            add(Eligibility("country", p.country_code, p.raw, 0.9))
        elif p.geo_region_code:
            add(Eligibility("region", p.geo_region_code, p.raw, 0.8))
    for region in allowed_regions or []:
        for p in parse_location(region):
            if p.country_code:
                add(Eligibility("country", p.country_code, region, 0.9))
            elif p.geo_region_code:
                add(Eligibility("region", p.geo_region_code, region, 0.8))
    for m in _RESTRICT.finditer(description or ""):
        place = next(g for g in m.groups() if g)
        e = _resolve(place)
        if e is not None:
            add(Eligibility(e.kind, e.value, _snippet(description, m), 0.8))
    if not found:
        for m in _TIMEZONE.finditer(description or ""):
            value = " ".join(m.group(0).split())[:40]
            add(Eligibility("timezone_band", value, _snippet(description, m), 0.7))
    if not found:  # G-2: one country named on a remote job is that country
        countries = {p.country_code for p in places if p.country_code}
        if len(countries) == 1:
            (only,) = countries
            add(Eligibility("country", only, "; ".join(locations)[:300], 0.6))
    if not found:
        for source in (description or "", " ".join(locations)):
            if (hit := _WORLDWIDE.search(source)) is not None:
                add(Eligibility("worldwide", "*", _snippet(source, hit), 0.7))
                break

    rows = tuple(found.values())
    kinds = {e.kind for e in rows}
    if "country" in kinds:
        scope = "countries"
    elif "region" in kinds:
        scope = "region"
    elif "timezone_band" in kinds:
        scope = "timezone_band"
    elif "worldwide" in kinds:
        scope = "worldwide"
    else:
        scope = "unknown"  # G-1: never treated as worldwide
    return Scope("remote", scope, rows)


def region_countries(code: str) -> set[str]:
    return set(REGIONS.get(code, ("", set()))[1])


# ---------------------------------------------------------------- visa, relocation

_VISA_NO = re.compile(
    r"(?:no|not|unable to|cannot|can't|can not|do not|don't|won't|will not|are not able to)"
    r"\s+(?:\w+\s+){0,3}?sponsor"
    r"|without\s+(?:the\s+need\s+for\s+)?(?:\w+\s+)?(?:visa\s+)?sponsorship"
    r"|sponsorship\s+(?:is\s+)?not\s+(?:available|provided|offered)",
    re.I,
)
_VISA_YES = re.compile(
    r"(?:visa\s+)?sponsorship\s+(?:is\s+)?(?:available|provided|offered|possible)"
    r"|(?:we|will|can)\s+(?:\w+\s+){0,2}?sponsor\s+(?:\w+\s+){0,2}?visas?"
    r"|visa\s+support\s+(?:is\s+)?(?:available|provided|offered)",
    re.I,
)
_RELO_NO = re.compile(
    r"no\s+relocation|relocation\s+(?:assistance\s+|support\s+|package\s+)?(?:is\s+)?not\s+"
    r"(?:available|provided|offered)|(?:unable|not able)\s+to\s+(?:offer|provide)\s+relocation",
    re.I,
)
_RELO_YES = re.compile(
    r"relocation\s+(?:assistance|support|package|bonus|help)"
    r"|(?:offer|provide|include)s?\s+relocation"
    r"|relocation\s+(?:is\s+)?(?:available|provided|offered)",
    re.I,
)


def visa_sponsorship(description: str) -> str:
    if _VISA_NO.search(description or ""):
        return "not_offered"
    return "offered" if _VISA_YES.search(description or "") else "unknown"


def relocation(description: str) -> str:
    if _RELO_NO.search(description or ""):
        return "not_offered"
    return "offered" if _RELO_YES.search(description or "") else "unknown"
