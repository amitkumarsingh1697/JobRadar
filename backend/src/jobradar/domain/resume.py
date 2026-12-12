"""Deterministic resume extraction (RESUME_INTELLIGENCE §3–§4, PRD-RESUME-*, EB-030).

``extract(text)`` turns the plain text of a resume into structured, explainable facts:
sections, experience entries (title, employer, dates), total experience, skills (from the
taxonomy dictionary, with years, last use and primary/secondary), leadership, education,
certifications and achievements. Every fact carries a confidence and the line it came
from.

Personal data never reaches a field: the text is redacted first (email, phone, date of
birth, gender, nationality, marital status, street address, links other than portfolio
sites), and only the *kinds* of personal data found are reported. The original file keeps
them; the profile does not (RESUME_INTELLIGENCE §4, last row).

Pure functions; no model is called here. Optional LLM assist (§5) builds on ``redact``.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

from jobradar.domain import taxonomy as tax
from jobradar.domain.text import fold

EXTRACTOR_VERSION = "det-2"
MIN_TEXT_CHARS = 300

# --------------------------------------------------------------------------- redaction

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\w/.-])(\+?\d[\d ()-]{7,}\d)(?![\w/.-])")
_URL = re.compile(
    r"\b(?:https?://|www\.)[^\s<>()]+|\b(?:linkedin\.com|facebook\.com|instagram\.com)/[^\s<>()]*",
    re.I,
)
_PORTFOLIO = re.compile(
    r"(github\.com|gitlab\.com|bitbucket\.org|behance\.net|dribbble\.com|kaggle\.com)", re.I
)
_PERSONAL_LINE = {
    "date_of_birth": re.compile(r"\b(date of birth|d\.?o\.?b\.?|born on|birth ?date)\b", re.I),
    "gender": re.compile(r"\b(gender|sex)\s*[:\-]", re.I),
    "nationality": re.compile(r"\b(nationality|citizenship)\s*[:\-]", re.I),
    "marital_status": re.compile(r"\b(marital status)\b", re.I),
    "address": re.compile(
        r"\b(address\s*[:\-]|permanent address|current address|"
        r"\d+[,]?\s+\w+\s+(street|st\.|road|rd\.|lane|avenue|ave\.|nagar|marg)\b|"
        r"pin ?code|zip ?code)",
        re.I,
    ),
    "passport": re.compile(r"\b(passport (no|number)|aadhaar|aadhar|pan (no|number|card))\b", re.I),
}
_PLACEHOLDER = {
    "email": "[email]",
    "phone": "[phone]",
    "link": "[link]",
}


@dataclass(frozen=True, slots=True)
class Redaction:
    text: str
    found: tuple[str, ...]  # kinds of personal data seen (never their values)


def redact(text: str) -> Redaction:
    """Remove personal identifiers. Lines that state DOB, gender, address… are dropped."""
    found: set[str] = set()
    out: list[str] = []
    for line in text.splitlines():
        dropped = False
        for kind, pattern in _PERSONAL_LINE.items():
            if pattern.search(line):
                found.add(kind)
                dropped = True
        if dropped:
            out.append("")
            continue

        def _link(m: re.Match[str]) -> str:
            if _PORTFOLIO.search(m.group(0)):
                return m.group(0)
            found.add("link")
            return _PLACEHOLDER["link"]

        clean, n = _EMAIL.subn(_PLACEHOLDER["email"], line)
        if n:
            found.add("email")
        clean = _URL.sub(_link, clean)
        clean = _PHONE.sub(lambda m: _phone(m, found), clean)
        out.append(clean)
    return Redaction("\n".join(out), tuple(sorted(found)))


def _phone(m: re.Match[str], found: set[str]) -> str:
    digits = re.sub(r"\D", "", m.group(0))
    # Year ranges ("2019 - 2021") and short numbers are not phone numbers.
    if len(digits) < 10 or _RANGE.search(m.group(0)) or re.search(rf"\b{_YEAR}[-/.]\d", m.group(0)):
        return m.group(0)
    found.add("phone")
    return _PLACEHOLDER["phone"]


# --------------------------------------------------------------------------- sections

SECTIONS = (
    "summary",
    "experience",
    "education",
    "skills",
    "certifications",
    "projects",
    "achievements",
    "publications",
    "other",
)
_HEADINGS: dict[str, str] = {}
for _section, _names in {
    "summary": "summary|professional summary|profile|professional profile|about me|about|"
    "objective|career objective|career summary|executive summary|overview",
    "experience": "experience|work experience|professional experience|employment|"
    "employment history|work history|career history|relevant experience|career",
    "education": "education|academic background|academics|academic qualifications|"
    "educational qualifications|education and training",
    "skills": "skills|technical skills|core skills|key skills|skills summary|technologies|"
    "tech stack|technical expertise|core competencies|competencies|tools and technologies|"
    "skills and tools|areas of expertise|expertise",
    "certifications": "certifications|certificates|certification|licenses and certifications|"
    "licences and certifications|courses and certifications",
    "projects": "projects|key projects|personal projects|selected projects|side projects",
    "achievements": "achievements|awards|accomplishments|honors|honours|awards and honors|"
    "key achievements",
    "publications": "publications|papers|talks|publications and talks",
    "other": "interests|hobbies|languages|personal details|personal information|references|"
    "volunteering|extracurricular activities|declaration",
}.items():
    for _name in _names.split("|"):
        _HEADINGS[_name] = _section


def _heading(line: str) -> str | None:
    key = re.sub(r"[^a-z ]", " ", fold(line).replace("&", " and "))
    key = " ".join(key.split())
    if not key or len(key.split()) > 5:
        return None
    return _HEADINGS.get(key)


@dataclass(frozen=True, slots=True)
class Section:
    name: str
    start: int  # line index of the first content line
    end: int  # exclusive
    heading: str | None


def sections(lines: list[str]) -> list[Section]:
    """Split lines into sections by heading (§3). No heading → one ``other`` section."""
    marks = [(i, s, line.strip()) for i, line in enumerate(lines) if (s := _heading(line))]
    if not marks:
        return [Section("other", 0, len(lines), None)]
    out: list[Section] = []
    if marks[0][0] > 0:
        out.append(Section("header", 0, marks[0][0], None))
    for n, (i, name, raw) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(lines)
        out.append(Section(name, i + 1, end, raw))
    return out


# --------------------------------------------------------------------------- dates

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}  # fmt: skip
_MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_YEAR = r"(?:19[7-9]\d|20\d\d)"
_POINT = (
    rf"(?:{_MONTH}\.?,?\s*'?{_YEAR}|{_MONTH}\.?\s*'\d\d|{_YEAR}[-/.](?:1[0-2]|0?[1-9])(?!\d)|"
    rf"(?:1[0-2]|0?[1-9])[-/.]{_YEAR}|{_YEAR})"
)
_NOW = r"(?:present|current|now|till date|to date|today|ongoing)"
_RANGE = re.compile(
    rf"(?P<start>{_POINT})\s*(?:-|–|—|to|until|till|→)\s*(?P<end>{_POINT}|{_NOW})", re.I
)


@dataclass(frozen=True, slots=True)
class Point:
    year: int
    month: int
    month_known: bool

    @property
    def index(self) -> int:
        return self.year * 12 + (self.month - 1)


def _point(raw: str, *, end: bool) -> Point | None:
    s = fold(raw).strip(" .,")
    m = re.fullmatch(rf"({_MONTH})\.?,?\s*'?(\d{{2,4}})", s)
    if m:
        year = int(m.group(2))
        year = year + 2000 if year < 100 else year
        return Point(
            year, _MONTHS[m.group(1)[:4] if m.group(1).startswith("sept") else m.group(1)[:3]], True
        )
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})", s)
    if m:
        return Point(int(m.group(1)), int(m.group(2)), True)
    m = re.fullmatch(r"(\d{1,2})[-/.](\d{4})", s)
    if m:
        return Point(int(m.group(2)), int(m.group(1)), True)
    m = re.fullmatch(r"(\d{4})", s)
    if m:
        return Point(int(m.group(1)), 12 if end else 1, False)
    return None


@dataclass(frozen=True, slots=True)
class DateRange:
    start: Point
    end: Point
    current: bool
    raw: str

    @property
    def months(self) -> int:
        return max(0, self.end.index - self.start.index + 1)

    @property
    def confidence(self) -> float:
        if not (self.start.month_known and (self.end.month_known or self.current)):
            return 0.7
        return 0.8 if self.current else 0.9


def find_range(line: str, today: date) -> tuple[DateRange, re.Match[str]] | None:
    for m in _RANGE.finditer(line):
        start = _point(m.group("start"), end=False)
        if start is None:
            continue
        end_raw = m.group("end")
        current = re.fullmatch(_NOW, fold(end_raw).strip(), re.I) is not None
        end = Point(today.year, today.month, True) if current else _point(end_raw, end=True)
        if end is None or end.index < start.index:
            continue
        if start.year < 1970 or end.index > today.year * 12 + today.month:  # §5 bounds
            continue
        return DateRange(start, end, current, m.group(0).strip()), m
    return None


# --------------------------------------------------------------------------- experience

_ROLE_WORDS = re.compile(
    r"\b(engineer|developer|programmer|architect|manager|lead|director|head|vp|"
    r"vice president|cto|scientist|analyst|consultant|intern|trainee|apprentice|sde|swe|"
    r"specialist|administrator|designer|officer|founder|co-founder|associate|member of "
    r"technical staff|mts|researcher|devops|sre|qa|tester|fellow)\b",
    re.I,
)
_INTERN = re.compile(r"\b(intern|internship|trainee|apprentice)\b", re.I)
_SPLIT = re.compile(r"\s+(?:at|@)\s+|\s*[|•·,]\s*|\s+[-–—]\s+")
_BULLET = re.compile(r"^\s*(?:[-*•·▪◦‣–]|\d+[.)])\s+")
_EMPLOYMENT_NOISE = re.compile(
    r"\b(full[- ]time|part[- ]time|contract|remote|hybrid|on-?site|permanent)\b", re.I
)


@dataclass(frozen=True, slots=True)
class Fact:
    value: Any
    confidence: float
    evidence: str


@dataclass(slots=True)
class Experience:
    title: str | None
    employer: str | None
    dates: DateRange
    lines: list[str] = field(default_factory=list)
    internship: bool = False

    @property
    def confidence(self) -> float:
        named = (
            1.0 if self.title and self.employer else 0.85 if (self.title or self.employer) else 0.7
        )
        return round(self.dates.confidence * named, 2)


def _pieces(text: str) -> list[str]:
    cleaned = _EMPLOYMENT_NOISE.sub(" ", text)
    # "Engineer (Mumbai)": a bracketed part is its own piece, so a city never joins a title
    cleaned = re.sub(r"[(\[]([^()\[\]]*)[)\]]", r" | \1 | ", cleaned)
    cleaned = re.sub(r"[()\[\]]", " ", cleaned)
    return [p.strip(" -–—|,:") for p in _SPLIT.split(cleaned) if p and p.strip(" -–—|,:")]


def _is_header_candidate(line: str) -> bool:
    s = line.strip()
    return bool(s) and not _BULLET.match(s) and len(s) <= 120 and not s.endswith(".")


def _name_entry(pieces: list[str]) -> tuple[str | None, str | None]:
    """Choose a title (has a role word) and an employer (the other piece) from header text."""
    pieces = [p for p in pieces if len(p) >= 2 and not re.fullmatch(r"[\d\s/.-]+", p)]
    title = next((p for p in pieces if _ROLE_WORDS.search(p)), None)
    employer = next((p for p in pieces if p != title and not _looks_like_place(p)), None)
    employer = _without_place(employer) if employer else None
    return (title[:160] if title else None), (employer[:160] if employer else None)


_PLACES = re.compile(
    r"^(remote|bengaluru|bangalore|mumbai|pune|hyderabad|chennai|delhi|new delhi|gurgaon|"
    r"gurugram|noida|kolkata|ahmedabad|kochi|london|berlin|amsterdam|dublin|singapore|"
    r"dubai|new york|san francisco|seattle|toronto|sydney|india|usa|uk|germany)"
    r"(,\s*[a-z .]+)?$",
    re.I,
)


def _looks_like_place(text: str) -> bool:
    return bool(_PLACES.match(text.strip()))


_CITIES = [c for c in _PLACES.pattern[2:].split(")")[0].split("|")
           if c not in {"remote", "india", "usa", "uk", "germany"}]  # fmt: skip
_TRAILING_PLACE = re.compile(r"(?<!\bof)(?<!&)\s+(?:" + "|".join(_CITIES) + r")$", re.I)


def _without_place(employer: str) -> str:
    """ "Acme Technology Noida" -> "Acme Technology" (a city run into the name, det-2)."""
    return _TRAILING_PLACE.sub("", employer).strip() or employer


def experiences(lines: list[str], today: date) -> list[Experience]:
    """Experience entries anchored on date ranges (§4, first row)."""
    anchors: list[tuple[int, DateRange, re.Match[str]]] = []
    for i, line in enumerate(lines):
        if _BULLET.match(line) or _DEGREE.search(line) or _INSTITUTION.search(line):
            continue  # education years are not work experience
        hit = find_range(line, today)
        if hit:
            anchors.append((i, hit[0], hit[1]))
    entries: list[Experience] = []
    for n, (i, dates, m) in enumerate(anchors):
        same = (lines[i][: m.start()] + " " + lines[i][m.end() :]).strip()
        pieces = _pieces(same)
        prev_end = anchors[n - 1][0] if n else -1
        # Header lines above the range (up to two, not past the previous entry's body).
        above = [
            lines[j]
            for j in range(max(prev_end + 1, i - 2), i)
            if _is_header_candidate(lines[j]) and not find_range(lines[j], today)
        ]
        if n and above:
            # The previous entry's last bullet-less lines are its body, not our header:
            # keep only lines directly above that look like a header.
            above = above[-2:]
        title, employer = _name_entry(pieces + [p for line in above for p in _pieces(line)])
        nxt = anchors[n + 1][0] if n + 1 < len(anchors) else len(lines)
        body_start = i + 1
        if (title is None or employer is None) and body_start < nxt:
            below = lines[body_start]
            if _is_header_candidate(below) and not _BULLET.match(below):
                t2, e2 = _name_entry(_pieces(below))
                if title is None and t2:
                    title, body_start = t2, body_start + 1
                elif employer is None and e2 and not _ROLE_WORDS.search(below):
                    employer, body_start = e2, body_start + 1
        body = [ln for ln in lines[body_start:nxt] if ln.strip()]
        # A following entry's header lines are not this entry's body.
        if n + 1 < len(anchors):
            while (
                body
                and _is_header_candidate(body[-1])
                and not _BULLET.match(body[-1])
                and any(_BULLET.match(b) for b in body)
            ):
                body.pop()
        if employer is None and entries and not entries[-1].lines and not above:
            # Stacked titles under one company (a promotion): the role directly above,
            # with no body of its own, names the employer (det-2)
            employer = entries[-1].employer
        internship = bool(_INTERN.search(" ".join(filter(None, [title, same]))))
        entries.append(Experience(title, employer, dates, body, internship))
    return entries


def total_months(entries: list[Experience]) -> tuple[int, list[tuple[Point, Point]]]:
    """Months covered by non-intern entries (overlaps once) and gaps of 3+ months."""
    spans = sorted((e.dates.start.index, e.dates.end.index) for e in entries if not e.internship)
    merged: list[list[int]] = []
    for s, e in spans:
        if merged and s <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    months = sum(e - s + 1 for s, e in merged)
    gaps = [
        (_from_index(a[1] + 1), _from_index(b[0] - 1))
        for a, b in itertools.pairwise(merged)
        if b[0] - a[1] - 1 >= 3
    ]
    return months, gaps


def _from_index(i: int) -> Point:
    return Point(i // 12, i % 12 + 1, True)


# --------------------------------------------------------------------------- skills


@dataclass(frozen=True, slots=True)
class SkillFact:
    skill: str
    confidence: float
    tier: str  # primary | secondary
    in_skills_section: bool
    entries: int
    years: float | None
    last_used: str | None  # YYYY-MM
    evidence: str


def skills(
    skill_lines: list[str],
    entries: list[Experience],
    other_lines: list[str],
    today: date,
    taxonomy: tax.Taxonomy | None = None,
) -> list[SkillFact]:
    t = taxonomy or tax.load()

    def found(text: str) -> set[str]:
        # A framework implies its language: Spring Boot experience is Java experience.
        out: set[str] = set()
        for h in tax.extract_skills("", text, t):
            slug: str | None = h.skill
            while slug is not None and slug not in out:
                out.add(slug)
                slug = t.skills[slug].parent
        return out

    listed: dict[str, str] = {}
    for line in skill_lines:
        for s in found(line):
            listed.setdefault(s, line.strip())
    used: dict[str, list[Experience]] = {}
    evidence: dict[str, str] = {}
    for e in entries:
        text = "\n".join([e.title or "", *e.lines])
        for s in found(text):
            used.setdefault(s, []).append(e)
            evidence.setdefault(s, next((ln.strip() for ln in [e.title or "", *e.lines]
                                         if s in found(ln)), e.title or ""))  # fmt: skip
    elsewhere: dict[str, str] = {}
    for line in other_lines:
        for s in found(line):
            elsewhere.setdefault(s, line.strip())
    out: list[SkillFact] = []
    for s in sorted(set(listed) | set(used) | set(elsewhere)):
        es = used.get(s, [])
        spans = sorted({(e.dates.start.index, e.dates.end.index) for e in es})
        months = _union(spans)
        years = round(months / 12, 1) if es else None
        last = max((e.dates.end for e in es), key=lambda p: p.index) if es else None
        last_used = f"{last.year:04d}-{last.month:02d}" if last else None
        recent = last is not None and (today.year * 12 + today.month) - last.index <= 24
        primary = len(es) >= 2 or (years or 0) >= 3 or (recent and (years or 0) >= 1)
        places = (s in listed) + bool(es)
        conf = 0.9 if places == 2 else 0.75 if places == 1 else 0.6
        out.append(
            SkillFact(
                skill=s,
                confidence=conf,
                tier="primary" if primary else "secondary",
                in_skills_section=s in listed,
                entries=len(es),
                years=years,
                last_used=last_used,
                evidence=(listed.get(s) or evidence.get(s) or elsewhere.get(s) or "")[:300],
            )
        )
    return out


def _union(spans: list[tuple[int, int]]) -> int:
    total, cur = 0, None
    for s, e in sorted(spans):
        if cur is None or s > cur[1] + 1:
            if cur:
                total += cur[1] - cur[0] + 1
            cur = [s, e]
        else:
            cur[1] = max(cur[1], e)
    if cur:
        total += cur[1] - cur[0] + 1
    return total


# --------------------------------------------------------------------------- leadership

LEADERSHIP_LEVELS = ("none", "mentor", "tech_lead", "people_manager", "manager_of_managers")
_WORDNUM = {
    "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20,
}  # fmt: skip
_N = r"(\d{1,3}|" + "|".join(_WORDNUM) + r")\+?"
_MANAGED = re.compile(
    rf"\b(managed|managing|manage|manager of|leading and managing)\b[^.]*?\b{_N}\s*"
    r"(?:\w+\s+){0,2}(engineers|developers|people|reports|members|direct reports|testers|"
    r"data scientists|managers)\b",
    re.I,
)
_LED = re.compile(rf"\b(led|leading|lead)\b[^.]*?\bteam of\s+{_N}", re.I)
_REPORTS = re.compile(r"\b(direct reports|performance reviews|appraisals|1:1s|one-on-ones)\b", re.I)
_MOM = re.compile(r"\b(manager of managers|managed (\w+ )?(engineering )?managers|"
                  r"(\d+|several|multiple) (engineering )?managers report)\b", re.I)  # fmt: skip
_MENTOR = re.compile(r"\b(mentor(ed|ing)?|coached|coaching)\b", re.I)
_TECH_LEAD = re.compile(r"\b(tech(nical)? lead|team lead|led (the |a )?(team|development|design)|"
                        r"lead engineer|lead developer)\b", re.I)  # fmt: skip


def _num(raw: str) -> int:
    raw = raw.rstrip("+").lower()
    return int(raw) if raw.isdigit() else _WORDNUM.get(raw, 0)


def leadership(entries: list[Experience], other_lines: list[str]) -> tuple[Fact, Fact | None]:
    """Leadership level and the largest team managed (§4). Never above tech_lead unless the
    text says "managed …" or names reports/performance reviews."""
    level, evidence, team, team_ev = "none", "", 0, ""
    texts = [ln for e in entries for ln in [e.title or "", *e.lines]] + other_lines

    def raise_to(new: str, line: str) -> None:
        nonlocal level, evidence
        if LEADERSHIP_LEVELS.index(new) > LEADERSHIP_LEVELS.index(level):
            level, evidence = new, line.strip()

    for line in texts:
        if not line.strip():
            continue
        if _MOM.search(line):
            raise_to("manager_of_managers", line)
        for m in _MANAGED.finditer(line):
            raise_to("people_manager", line)
            if _num(m.group(2)) > team:
                team, team_ev = _num(m.group(2)), line.strip()
        for m in re.finditer(rf"\b{_N}\s+(?:\w+\s+)?(engineers|developers|people|reports)\b", line):
            if _MANAGED.search(line) and _num(m.group(1)) > team:
                team, team_ev = _num(m.group(1)), line.strip()
        if _REPORTS.search(line):
            raise_to("people_manager", line)
        led = _LED.search(line)
        if led:
            raise_to("tech_lead", line)
            if _num(led.group(2)) > team:
                team, team_ev = _num(led.group(2)), line.strip()
        if _TECH_LEAD.search(line):
            raise_to("tech_lead", line)
        if _MENTOR.search(line):
            raise_to("mentor", line)
    conf = 0.7 if level != "none" else 0.6
    return (
        Fact(level, conf, evidence[:300]),
        Fact(team, 0.7, team_ev[:300]) if team else None,
    )


# --------------------------------------------------------------------------- education

_DEGREE = re.compile(
    r"\b(b\.?\s?tech|b\.?\s?e\.?(?=\s|,|$)|b\.?\s?sc|bachelor(?:'s)?(?: of)?(?: [a-z]+){0,3}|"
    r"b\.?\s?c\.?\s?a|m\.?\s?c\.?\s?a|b\.?\s?com|m\.?\s?tech|m\.?\s?e\.?(?=\s|,|$)|m\.?\s?sc|"
    r"m\.?\s?s\.?(?=\s|,|$)|master(?:'s)?(?: of)?(?: [a-z]+){0,3}|mba|pgdm|ph\.?\s?d|"
    r"doctorate|diploma(?: in [a-z ]+)?)",
    re.I,
)
_INSTITUTION = re.compile(
    r"\b(university|universit[a-z]+|institute|college|school|iit|nit|iiit|bits|iim|"
    r"polytechnic|academy)\b",
    re.I,
)
_YEARS = re.compile(rf"\b{_YEAR}\b")


@dataclass(frozen=True, slots=True)
class Education:
    degree: str
    institution: str | None
    start_year: int | None
    end_year: int | None
    evidence: str
    confidence: float = 0.85


def education(lines: list[str]) -> list[Education]:
    out: list[Education] = []
    for i, line in enumerate(lines):
        m = _DEGREE.search(line)
        if not m or (_BULLET.match(line) and not _INSTITUTION.search(line + " " + _near(lines, i))):
            continue
        near = [line, *(lines[j] for j in (i - 1, i + 1) if 0 <= j < len(lines))]
        institution = next(
            (
                p.strip(" ,-–|")
                for text in near
                for p in re.split(r"[,|–—]| - ", text)
                if _INSTITUTION.search(p)
            ),
            None,
        )
        years = [int(y) for text in near[:2] for y in _YEARS.findall(text)]
        out.append(
            Education(
                degree=m.group(0).strip()[:120],
                institution=institution[:200] if institution else None,
                start_year=min(years) if len(years) >= 2 else None,
                end_year=max(years) if years else None,
                evidence=line.strip()[:300],
            )
        )
    return out


def _near(lines: list[str], i: int) -> str:
    return " ".join(lines[j] for j in (i - 1, i + 1) if 0 <= j < len(lines))


# --------------------------------------------------------------------------- certifications

_CERT = re.compile(
    r"\b(aws certified[\w \-]*|google cloud (certified )?professional[\w \-]*|"
    r"(microsoft )?(certified: )?azure[\w \-]*(associate|expert|fundamentals)|"
    r"cka|ckad|cks|certified kubernetes[\w \-]*|pmp|prince2|csm|certified scrum master|"
    r"safe? agilist|oracle certified[\w \-]*|ocpjp|ocajp|ocp|terraform associate|"
    r"hashicorp certified[\w \-]*|cissp|ceh|comptia[\w +\-]*|itil[\w \-]*|"
    r"databricks certified[\w \-]*|snowflake[\w ]*certification|certified [a-z][\w \-]{2,60})",
    re.I,
)


def certifications(cert_lines: list[str], other_lines: list[str]) -> list[Fact]:
    seen: dict[str, Fact] = {}
    for line in cert_lines:
        s = _BULLET.sub("", line).strip()
        if len(s) >= 3:
            key = fold(s)[:200]
            seen.setdefault(key, Fact(s[:200], 0.85, line.strip()[:300]))
    for line in other_lines:
        for m in _CERT.finditer(line):
            s = m.group(0).strip(" -")
            key = fold(s)[:200]
            if not any(key in k or k in key for k in seen):
                seen[key] = Fact(s[:200], 0.75, line.strip()[:300])
    return list(seen.values())


# --------------------------------------------------------------------------- achievements

_METRIC = re.compile(
    r"(\d+(\.\d+)?\s?%|\$\s?\d|₹\s?\d|\b\d+(\.\d+)?\s?x\b|\b\d+x faster|"
    r"\b\d+(\.\d+)?\s?(ms|seconds|s|rps|qps|tps|k\+? users|m\+? users|million|crore|lakh)\b|"
    r"\b(reduced|improved|increased|cut|saved|grew)\b[^.]*\b\d)",
    re.I,
)


def achievements(lines: list[str]) -> list[Fact]:
    return [
        Fact(_BULLET.sub("", ln).strip()[:300], 0.7, ln.strip()[:300])
        for ln in lines
        if _METRIC.search(ln) and len(ln.strip()) > 15
    ][:40]


# --------------------------------------------------------------------------- result


@dataclass(slots=True)
class Extraction:
    """``ResumeExtractionV1``: what a resume states, with confidence and evidence."""

    version: str
    sections: list[dict[str, Any]]
    experience: list[dict[str, Any]]
    total_experience_months: Fact | None
    gaps: list[dict[str, str]]
    skills: list[SkillFact]
    leadership_level: Fact
    team_size_managed_max: Fact | None
    education: list[Education]
    certifications: list[Fact]
    achievements: list[Fact]
    summary: Fact | None
    current_title: Fact | None
    seniority: Fact | None
    personal_data_found: tuple[str, ...]
    warnings: list[str]

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def extract(text: str, *, today: date, taxonomy: tax.Taxonomy | None = None) -> Extraction:
    """Extract structured facts from resume text. Raises ValueError if it is too short."""
    if len(text.strip()) < MIN_TEXT_CHARS:
        raise ValueError("no_text")
    t = taxonomy or tax.load()
    red = redact(text)
    lines = [ln.rstrip() for ln in red.text.splitlines()]
    secs = sections(lines)
    has_headings = any(s.heading for s in secs)
    warnings: list[str] = []
    if not has_headings:
        warnings.append("no_sections_found")

    def lines_of(*names: str) -> list[str]:
        return [ln for s in secs if s.name in names for ln in lines[s.start : s.end]]

    if any(s.name == "experience" for s in secs):
        exp_lines = lines_of("experience")
    else:
        exp_lines = [
            ln
            for s in secs
            if s.name not in ("education", "certifications")
            for ln in lines[s.start : s.end]
        ]
    entries = experiences(exp_lines, today)
    if not entries:
        warnings.append("no_experience_dates")
    months, gaps = total_months(entries)
    all_precise = all(e.dates.start.month_known and (e.dates.end.month_known or e.dates.current)
                      for e in entries)  # fmt: skip
    cap = 1.0 if has_headings else 0.6

    def c(value: float) -> float:
        return round(min(value, cap), 2)

    skill_facts = skills(
        lines_of("skills"),
        entries,
        lines_of("summary", "projects", "certifications", "achievements", "other", "header"),
        today,
        t,
    )
    skill_facts = [SkillFact(**{**asdict(s), "confidence": c(s.confidence)}) for s in skill_facts]
    other = lines_of("summary", "projects", "achievements", "other")
    lead, team = leadership(entries, other)
    summary_lines = [ln.strip() for ln in lines_of("summary") if ln.strip()]
    current = max(entries, key=lambda e: (e.dates.current, e.dates.end.index), default=None)
    current_title = current.title if current else None
    level = tax.seniority(current_title) if current_title else None
    return Extraction(
        version=EXTRACTOR_VERSION,
        sections=[
            {"name": s.name, "heading": s.heading, "start_line": s.start, "end_line": s.end}
            for s in secs
        ],
        experience=[
            {
                "title": e.title,
                "employer": e.employer,
                "start": f"{e.dates.start.year:04d}-{e.dates.start.month:02d}",
                "end": None
                if e.dates.current
                else f"{e.dates.end.year:04d}-{e.dates.end.month:02d}",
                "current": e.dates.current,
                "month_precision": e.dates.start.month_known and e.dates.end.month_known,
                "months": e.dates.months,
                "internship": e.internship,
                "confidence": c(e.confidence),
                "evidence": e.dates.raw,
                "families": [m.family for m in tax.classify(e.title or "", None, t)],
            }
            for e in entries
        ],
        total_experience_months=(
            Fact(months, c(0.9 if all_precise else 0.7), f"{len(entries)} dated entries")
            if entries
            else None
        ),
        gaps=[
            {"from": f"{a.year:04d}-{a.month:02d}", "to": f"{b.year:04d}-{b.month:02d}"}
            for a, b in gaps
        ],
        skills=skill_facts,
        leadership_level=Fact(lead.value, c(lead.confidence), lead.evidence),
        team_size_managed_max=team,
        education=[
            Education(**{**asdict(e), "confidence": c(e.confidence)})
            for e in education(lines_of("education") or lines)
        ],
        certifications=certifications(
            lines_of("certifications"), lines_of("other", "summary", "achievements")
        ),
        achievements=achievements(exp_lines + lines_of("achievements", "projects")),
        summary=Fact(" ".join(summary_lines)[:1000], c(0.8), "summary section")
        if summary_lines
        else None,
        current_title=Fact(current_title, c(current.confidence), current.dates.raw)
        if current and current_title
        else None,
        seniority=Fact(level, c(0.7), current_title or "") if level else None,
        personal_data_found=red.found,
        warnings=warnings,
    )
