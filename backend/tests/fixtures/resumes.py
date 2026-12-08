"""Synthetic resume golden set (RESUME_INTELLIGENCE §8). No real person's data.

``golden_set()`` builds 60 labelled resumes from a fixed seed: plain text, Word and PDF
(single and two-column), Indian, EU and US conventions, five date formats, four header
layouts, and the edge cases the extractor must handle (overlapping jobs, gaps, an
internship, a career change, an undated entry, no section headings). Every resume also
carries personal data (email, phone, date of birth, address, profile link) that must not
reach any extracted field.

The labels are what the generator wrote, so the set measures regressions in the
extractor; real-world accuracy is measured on a reviewed sample before Gate 2.
"""

from __future__ import annotations

import io
import random
import zlib
from dataclasses import dataclass, field
from datetime import date

TODAY = date(2026, 12, 8)
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LONG = ["January", "February", "March", "April", "May", "June", "July", "August",
        "September", "October", "November", "December"]  # fmt: skip

EMPLOYERS = ["Acme Payments", "Globex Systems", "Initech", "Umbrella Labs", "Hooli",
             "Stark Industries", "Wayne Analytics", "Cyberdyne", "Vandelay Tech",
             "Pied Piper", "Soylent Data", "Tyrell Cloud", "Wonka Retail", "Oscorp Health"]  # fmt: skip
CITIES = ["Bengaluru", "Pune", "Hyderabad", "London", "Berlin", "Austin", "Dublin", "Remote"]

# Track: titles from junior to senior, and the skills each entry may mention, by name.
TRACKS: dict[str, tuple[list[str], list[str]]] = {
    "java": (["Software Engineer", "Java Developer", "Senior Java Developer", "Tech Lead"],
             ["Java", "Spring Boot", "Hibernate", "Kafka", "PostgreSQL", "Microservices",
              "AWS", "Docker", "Kubernetes", "Redis"]),
    "ai": (["Software Engineer", "Machine Learning Engineer", "AI Engineer", "Senior AI Engineer"],
           ["Python", "PyTorch", "LLMs", "RAG", "LangChain", "FastAPI", "Docker",
            "Vector databases", "Embeddings", "AWS"]),
    "em": (["Software Engineer", "Senior Software Engineer", "Engineering Manager",
            "Senior Engineering Manager"],
           ["Java", "Go", "Kubernetes", "AWS", "Microservices", "Kafka", "PostgreSQL"]),
    "data": (["Data Analyst", "Data Engineer", "Senior Data Engineer", "Lead Data Engineer"],
             ["Python", "SQL", "Spark", "Airflow", "dbt", "Snowflake", "BigQuery", "Kafka"]),
    "frontend": (["UI Developer", "Frontend Engineer", "Senior Frontend Engineer",
                  "Staff Engineer"],
                 ["JavaScript", "TypeScript", "React", "Next.js", "GraphQL", "HTML", "Jest"]),
    "devops": (["Systems Engineer", "DevOps Engineer", "Site Reliability Engineer",
                "Senior SRE"],
               ["Linux", "Terraform", "Kubernetes", "AWS", "Prometheus", "Python", "Docker"]),
}  # fmt: skip
# Skill names above → taxonomy slugs (with the parents the extractor adds).
SLUGS = {
    "Java": {"java"}, "Spring Boot": {"spring_boot", "spring", "java"},
    "Hibernate": {"hibernate", "java"}, "Kafka": {"kafka"}, "PostgreSQL": {"postgresql"},
    "Microservices": {"microservices"}, "AWS": {"aws"}, "Docker": {"docker"},
    "Kubernetes": {"kubernetes"}, "Redis": {"redis"}, "Python": {"python"},
    "PyTorch": {"pytorch"}, "LLMs": {"llm"}, "RAG": {"rag"}, "LangChain": {"langchain"},
    "FastAPI": {"fastapi", "python"}, "Vector databases": {"vector_db"},
    "Embeddings": {"embeddings"}, "Go": set(), "SQL": {"sql"}, "Spark": {"spark"},
    "Airflow": {"airflow"}, "dbt": {"dbt"}, "Snowflake": {"snowflake"},
    "BigQuery": {"bigquery"}, "JavaScript": {"javascript"},
    "TypeScript": {"typescript"}, "React": {"react", "javascript"},
    "Next.js": {"nextjs", "react", "javascript"}, "GraphQL": {"graphql"},
    "HTML": {"html_css"}, "Jest": {"unit_testing"}, "Linux": {"linux"},
    "Terraform": {"terraform"}, "Prometheus": {"observability"},
}  # fmt: skip
# "Go" alone is never read as the language (it is an English word); "Golang" is.
SPELLING = {"Go": "Golang"}
SLUGS["Golang"] = {"go"}
SLUGS["performance reviews"] = {"people_management"}
SLUGS["Machine Learning"] = {"machine_learning"}

HEADINGS = {
    "summary": ["Summary", "PROFESSIONAL SUMMARY", "Profile", "About Me"],
    "experience": ["Experience", "WORK EXPERIENCE", "Professional Experience", "Employment History"],
    "education": ["Education", "EDUCATION", "Academic Background"],
    "skills": ["Skills", "TECHNICAL SKILLS", "Core Skills", "Tech Stack"],
    "certifications": ["Certifications", "CERTIFICATIONS"],
}  # fmt: skip
DEGREES = [
    ("B.Tech", "B.Tech in Computer Science", "National Institute of Technology Calicut"),
    ("B.E.", "B.E. Information Technology", "Pune Institute of Computer Technology"),
    ("BSc", "BSc Computer Science", "University of Manchester"),
    ("MSc", "MSc Data Science", "Technical University of Munich"),
    ("Bachelor of Science", "Bachelor of Science in Computer Engineering", "University of Texas"),
    ("M.Tech", "M.Tech Software Systems", "BITS Pilani"),
]


@dataclass(frozen=True, slots=True)
class Entry:
    title: str
    employer: str
    start: tuple[int, int]
    end: tuple[int, int] | None  # None = present
    intern: bool = False
    dated: bool = True


@dataclass(slots=True)
class Golden:
    name: str
    fmt: str  # text | docx | pdf | pdf2 (two-column)
    text: str
    data: bytes
    entries: list[Entry]
    total_months: int
    skills: set[str]
    degree: str
    pii: list[str] = field(default_factory=list)


def _fmt_point(p: tuple[int, int] | None, style: int) -> str:
    if p is None:
        return ["Present", "Present", "Current", "Present", "Till date"][style]
    y, m = p
    return [f"{MONTHS[m - 1]} {y}", f"{y}-{m:02d}", f"{m:02d}/{y}", f"{LONG[m - 1]} {y}",
            f"{MONTHS[m - 1]} {y}"][style]  # fmt: skip


def _range(e: Entry, style: int, sep: str) -> str:
    return f"{_fmt_point(e.start, style)}{sep}{_fmt_point(e.end, style)}"


def _months(entries: list[Entry]) -> int:
    spans = []
    for e in entries:
        if e.intern or not e.dated:
            continue
        end = e.end or (TODAY.year, TODAY.month)
        spans.append((e.start[0] * 12 + e.start[1] - 1, end[0] * 12 + end[1] - 1))
    total, cur = 0, None
    for s, t in sorted(spans):
        if cur is None or s > cur[1] + 1:
            if cur:
                total += cur[1] - cur[0] + 1
            cur = [s, t]
        else:
            cur[1] = max(cur[1], t)
    return total + (cur[1] - cur[0] + 1 if cur else 0)


def _career(rng: random.Random, track: str, case: str) -> list[Entry]:
    titles = TRACKS[track][0]
    n = rng.choice([2, 3, 3, 4])
    year, month = TODAY.year - rng.randint(5, 14), rng.randint(1, 12)
    employers = rng.sample(EMPLOYERS, n + 2)
    entries: list[Entry] = []
    if case == "intern":
        entries.append(Entry("Software Engineering Intern", employers[-1],
                             (year - 1, 1), (year - 1, 6), intern=True))  # fmt: skip
    for i in range(n):
        length = rng.randint(14, 40)
        end_i = year * 12 + month - 1 + length
        last = i == n - 1
        end = None if last else (end_i // 12, end_i % 12 + 1)
        if end is not None and (end[0] * 12 + end[1]) > TODAY.year * 12 + TODAY.month - 2:
            end = None
        title = titles[min(i, len(titles) - 1)]
        if case == "career_change" and i == 0:
            title = "QA Engineer"
        entries.append(Entry(title, employers[i], (year, month), end))
        if end is None:
            break
        gap = rng.randint(4, 9) if case == "gap" and i == 0 else 1
        nxt = end[0] * 12 + end[1] - 1 + gap
        year, month = nxt // 12, nxt % 12 + 1
    if case == "overlap" and len(entries) >= 2:
        e = entries[0]
        entries.insert(1, Entry("Freelance Developer", employers[-2],
                                (e.start[0], e.start[1]), (e.start[0] + 1, e.start[1])))  # fmt: skip
    if case == "undated":
        entries.append(Entry("Junior Developer", employers[-2], (0, 0), (0, 0), dated=False))
    return entries


def _resume(seed: int, fmt: str, case: str) -> Golden:
    rng = random.Random(seed)  # noqa: S311 - reproducible test data, not secrets
    track = rng.choice(sorted(TRACKS))
    entries = _career(rng, track, case)
    pool = TRACKS[track][1]
    style, layout = rng.randrange(5), rng.randrange(4)
    sep = rng.choice([" – ", " - ", " to ", " — "])
    first = rng.choice(["Asha", "Ravi", "Lena", "Marco", "Priya", "Tom", "Ines", "Kenji"])
    last = rng.choice(["Iyer", "Schmidt", "Rao", "Novak", "Silva", "Brown", "Khan"])
    headings = {k: rng.choice(v) for k, v in HEADINGS.items()}
    no_headings = case == "no_headings"
    pii = ["email", "phone", "date_of_birth", "address", "link"]
    lines = [
        f"{first} {last}",
        f"{first.lower()}.{last.lower()}{seed}@example.com | +91 98{seed:03d}{rng.randint(10000, 99999)} "
        f"| linkedin.com/in/{first.lower()}{seed}",
        f"Address: {rng.randint(1, 99)} MG Road, {rng.choice(CITIES)}",
        f"Date of Birth: {rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/19{rng.randint(80, 99)}",
        "",
    ]  # fmt: skip
    used: set[str] = set()
    if not no_headings:
        lines += [headings["summary"],
                  f"Engineer with experience across {', '.join(rng.sample(pool, 2))}.", ""]  # fmt: skip
        used |= {s for s in pool if s in lines[-2]}
        lines.append(headings["experience"])
    for e in sorted(entries, key=lambda x: x.start, reverse=True):
        city = rng.choice(CITIES)
        if not e.dated:
            lines += [f"{e.title} — {e.employer}", "- Maintained internal tools", ""]
            continue
        rng_text = _range(e, style, sep)
        if layout == 0:
            lines += [f"{e.title} — {e.employer}, {city}", rng_text]
        elif layout == 1:
            lines += [f"{e.employer}, {city}    {rng_text}", e.title]
        elif layout == 2:
            lines += [f"{e.title} at {e.employer} | {rng_text}"]
        else:
            lines += [f"{e.title}, {e.employer} ({rng_text})"]
        bullets = rng.sample(pool, rng.randint(2, 4))
        for b in bullets:
            name = SPELLING.get(b, b)
            used.add(name)
            lines.append(
                f"- Built services using {name} for {rng.choice(['payments', 'search', 'onboarding', 'reporting'])}"
            )
        if "Manager" in e.title:
            lines.append(f"- Managed {rng.randint(5, 12)} engineers and ran performance reviews")
            used.add("performance reviews")
        lines.append(f"- Improved throughput by {rng.randint(10, 60)}%")
        lines.append("")
    degree = rng.choice(DEGREES)
    grad = min(e.start[0] for e in entries if e.dated) - rng.randint(0, 1)
    listed = rng.sample(pool, rng.randint(3, len(pool)))
    listed_names = [SPELLING.get(s, s) for s in listed]
    if not no_headings:
        used |= set(listed_names)
    used |= {t for e in entries for t in ("Machine Learning",) if t in e.title}
    if not no_headings:
        lines += [headings["education"]]
    lines += [f"{degree[1]}, {degree[2]}, {grad - 4} – {grad}", ""]
    if not no_headings:
        lines += [headings["skills"], ", ".join(listed_names), ""]
    if rng.random() < 0.4 and not no_headings:
        lines += [headings["certifications"], "AWS Certified Developer – Associate", ""]
        used.add("AWS")
    text = "\n".join(lines)
    skills: set[str] = set()
    for name in used:
        skills |= SLUGS.get(name, set())
    dated = [e for e in entries if e.dated]
    data = (_docx(lines) if fmt == "docx" else _pdf(lines, two_column=fmt == "pdf2")
            if fmt.startswith("pdf") else text.encode("utf-8"))  # fmt: skip
    return Golden(
        name=f"{seed:02d}-{fmt}-{case}-{track}",
        fmt=fmt,
        text=text,
        data=data,
        entries=dated,
        total_months=_months(entries),
        skills=skills,
        degree=degree[0],
        pii=pii,
    )


CASES = ["plain"] * 4 + ["overlap", "gap", "intern", "career_change", "undated", "no_headings"]


def golden_set() -> list[Golden]:
    out: list[Golden] = []
    for i in range(60):
        fmt = "text" if i < 30 else "docx" if i < 45 else "pdf" if i < 53 else "pdf2"
        out.append(_resume(1000 + i, fmt, CASES[i % len(CASES)]))
    return out


# --------------------------------------------------------------------------- writers


def _docx(lines: list[str]) -> bytes:
    import docx

    d = docx.Document()
    for line in lines:
        d.add_paragraph(line)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _pdf_escape(s: str) -> str:
    s = s.replace("–", "-").replace("—", "-").replace("•", "-")
    s = s.encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _pdf(lines: list[str], *, two_column: bool = False) -> bytes:
    """A minimal valid PDF (Helvetica text). Two-column: skills/education on the left."""
    ops: list[str] = ["BT", "/F1 9 Tf", "11 TL"]
    if two_column:
        split = next((i for i, ln in enumerate(lines) if ln.lower().startswith(
            ("education", "academic"))), len(lines))  # fmt: skip
        left, right = lines[split:], lines[:split]
        for x, col in ((40, left), (230, right)):
            ops += [f"1 0 0 1 {x} 800 Tm"] + [f"({_pdf_escape(ln)}) Tj T*" for ln in col]
    else:
        ops += ["1 0 0 1 40 800 Tm"] + [f"({_pdf_escape(ln)}) Tj T*" for ln in lines]
    ops.append("ET")
    stream = zlib.compress("\n".join(ops).encode("latin-1"))
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % n + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(
        b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    )
    return out.getvalue()
