"""Resume reading and deterministic extraction (M3.2a, EB-030; RESUME_INTELLIGENCE §2–§4, §8)."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

from jobradar.domain import resume as R
from jobradar.infrastructure.resume import reader
from tests.fixtures.resumes import TODAY, _docx, _pdf, golden_set

SAMPLE = """Asha Verma
asha.verma@example.com | +91 98765 43210 | linkedin.com/in/ashav | github.com/ashav
Date of Birth: 01/02/1990
Gender: Female
Address: 12 MG Road, Bengaluru 560001

Professional Summary
Backend engineer with 9 years building payment systems.

Experience
Senior Software Engineer — Acme Payments, Bengaluru
Mar 2021 – Present
- Led a team of 6 engineers building the ledger service on Kafka and PostgreSQL
- Reduced p99 latency by 40% by moving to gRPC
- Mentored 3 junior developers

Software Engineer at Globex | Jun 2017 - Feb 2021
- Built REST APIs with Spring Boot and Hibernate on AWS
- Migrated 12 services to Kubernetes

Infosys
Systems Engineer Trainee
07/2015 - 05/2017
- Maintenance work

Education
B.Tech in Computer Science, National Institute of Technology Trichy, 2011 – 2015

Skills
Spring Boot, Kafka, PostgreSQL, AWS, Docker, Kubernetes, Python

Certifications
AWS Certified Solutions Architect – Associate
"""


def test_golden_set_meets_the_launch_targets() -> None:
    """Skill F1 ≥ 0.85, entry recall ≥ 0.9, total experience within ±6 months for ≥ 90 %,
    and no personal identifier in any extracted field (RESUME_INTELLIGENCE §8)."""
    tp = fp = fn = found = entries = within = 0
    resumes = golden_set()
    assert len(resumes) == 60
    assert {g.fmt for g in resumes} == {"text", "docx", "pdf", "pdf2"}
    for g in resumes:
        result = R.extract(reader.read(g.data).text, today=TODAY)
        got = {s.skill for s in result.skills}
        tp, fp, fn = tp + len(got & g.skills), fp + len(got - g.skills), fn + len(g.skills - got)
        for e in g.entries:
            entries += 1
            start = f"{e.start[0]:04d}-{e.start[1]:02d}"
            found += any(
                x["start"] == start and x["title"] == e.title and x["employer"] == e.employer
                for x in result.experience
            )
        months = result.total_experience_months.value if result.total_experience_months else 0
        within += abs(months - g.total_months) <= 6
        blob = json.dumps(result.to_json(), default=str)
        for leak in ("@example.com", "+91", "MG Road", "linkedin", "Date of Birth"):
            assert leak not in blob, (g.name, leak)
        assert set(result.personal_data_found) >= {"email", "phone", "date_of_birth", "address"}
    precision, recall = tp / (tp + fp), tp / (tp + fn)
    assert 2 * precision * recall / (precision + recall) >= 0.85
    assert found / entries >= 0.9
    assert within / len(resumes) >= 0.9


def test_sample_resume() -> None:
    r = R.extract(SAMPLE, today=date(2026, 12, 8))
    assert [(e["title"], e["employer"], e["start"], e["end"]) for e in r.experience] == [
        ("Senior Software Engineer", "Acme Payments", "2021-03", None),
        ("Software Engineer", "Globex", "2017-06", "2021-02"),
        ("Systems Engineer Trainee", "Infosys", "2015-07", "2017-05"),
    ]
    assert r.experience[2]["internship"] is True  # trainee
    assert r.total_experience_months is not None
    assert r.total_experience_months.value == 70 + 45  # trainee months not counted
    assert (
        r.leadership_level.value,
        r.team_size_managed_max and r.team_size_managed_max.value,
    ) == (
        "tech_lead",  # "led a team" never makes a people manager by itself
        6,
    )
    skills = {s.skill: s for s in r.skills}
    assert skills["java"].tier == "primary"  # Spring Boot and Hibernate are Java work
    assert skills["kafka"].confidence == 0.9  # skills section and experience
    assert skills["grpc"].confidence == 0.75 and not skills["grpc"].in_skills_section
    assert skills["python"].tier == "secondary" and skills["python"].years is None
    assert skills["aws"].last_used == "2021-02"
    assert r.education[0].degree == "B.Tech"
    assert r.education[0].institution == "National Institute of Technology Trichy"
    assert (r.education[0].start_year, r.education[0].end_year) == (2011, 2015)
    assert [c.value for c in r.certifications] == ["AWS Certified Solutions Architect – Associate"]
    assert [a.value for a in r.achievements] == ["Reduced p99 latency by 40% by moving to gRPC"]
    assert r.current_title is not None and r.current_title.value == "Senior Software Engineer"
    assert r.seniority is not None and r.seniority.value == "senior"
    assert r.experience[0]["families"] == []  # "Senior Software Engineer" names no family
    assert set(r.personal_data_found) == {
        "email", "phone", "link", "date_of_birth", "gender", "address",
    }  # fmt: skip
    blob = json.dumps(r.to_json(), default=str)
    assert "Female" not in blob and "560001" not in blob and "98765" not in blob
    assert "github.com/ashav" not in blob  # the header is not a field; portfolio links stay
    assert r.warnings == []


@pytest.mark.parametrize(
    ("line", "start", "end", "current", "confidence"),
    [
        ("Mar 2019 – Present", (2019, 3), (2026, 12), True, 0.8),
        ("2019-03 to 2021-11", (2019, 3), (2021, 11), False, 0.9),
        ("03/2019 - 11/2021", (2019, 3), (2021, 11), False, 0.9),
        ("2019 – 2021", (2019, 1), (2021, 12), False, 0.7),
        ("September 2018 — June 2020", (2018, 9), (2020, 6), False, 0.9),
        ("Sept 2018 - Current", (2018, 9), (2026, 12), True, 0.8),
        ("Jan '20 – Dec '21", (2020, 1), (2021, 12), False, 0.9),
        ("2018-12 - 2020-01", (2018, 12), (2020, 1), False, 0.9),
    ],
)
def test_date_ranges(
    line: str, start: tuple[int, int], end: tuple[int, int], current: bool, confidence: float
) -> None:
    hit = R.find_range(line, date(2026, 12, 8))
    assert hit is not None
    rng = hit[0]
    assert ((rng.start.year, rng.start.month), (rng.end.year, rng.end.month)) == (start, end)
    assert (rng.current, rng.confidence) == (current, confidence)


@pytest.mark.parametrize("line", ["2021 – 2019", "1965 - 1969", "Mar 2027 – Present", "no dates"])
def test_impossible_ranges_are_ignored(line: str) -> None:
    assert R.find_range(line, date(2026, 12, 8)) is None


def test_redaction_keeps_dates_and_portfolio_links() -> None:
    red = R.redact(
        "Call +44 20 7946 0958 or +91-98765-43210\n2019-03 - 2021-11\n"
        "github.com/me and https://www.linkedin.com/in/me\nNationality: Indian\n"
        "Passport No: X1234567\nMarital Status: Single"
    )
    assert "[phone]" in red.text and "7946" not in red.text and "98765" not in red.text
    assert "2019-03 - 2021-11" in red.text
    assert "github.com/me" in red.text and "linkedin" not in red.text
    assert "Indian" not in red.text and "X1234567" not in red.text and "Single" not in red.text
    assert set(red.found) == {"phone", "link", "nationality", "passport", "marital_status"}


def test_no_headings_caps_confidence() -> None:
    text = "\n".join(
        ["Backend Engineer at Initech | Jan 2020 - Present", "- Java and Kafka work"] * 1
        + ["Java Developer, Hooli (Feb 2016 - Dec 2019)", "- Spring Boot services"]
        + ["filler line about projects and teams"] * 12
    )
    r = R.extract(text, today=date(2026, 12, 8))
    assert r.warnings == ["no_sections_found"]
    assert all(e["confidence"] <= 0.6 for e in r.experience)
    assert all(s.confidence <= 0.6 for s in r.skills)
    assert len(r.experience) == 2


@pytest.mark.parametrize(
    ("bullets", "level", "team"),
    [
        (["- Mentored two interns"], "mentor", None),
        (["- Tech lead for the payments squad"], "tech_lead", None),
        (["- Managed 8 engineers across two squads"], "people_manager", 8),
        (["- Ran performance reviews and hiring for the team"], "people_manager", None),
        (["- Managed four engineering managers and 40 engineers"], "manager_of_managers", 40),
        (["- Wrote code"], "none", None),
    ],
)
def test_leadership(bullets: list[str], level: str, team: int | None) -> None:
    text = "\n".join(
        [
            "Experience",
            "Engineer at Initech | Jan 2020 - Present",
            *bullets,
            "",
            "Skills",
            "Java, Kafka",
        ]
        + ["Other words to pass the minimum length of a resume."] * 8
    )
    r = R.extract(text, today=date(2026, 12, 8))
    assert r.leadership_level.value == level
    assert (r.team_size_managed_max.value if r.team_size_managed_max else None) == team


def test_overlaps_count_once_and_gaps_are_reported() -> None:
    text = "\n".join(
        [
            "Experience",
            "Engineer at A | Jan 2015 - Dec 2016",
            "- Java",
            "Consultant at B | Jun 2016 - Mar 2017",
            "- Java",
            "Engineer at C | Jan 2018 - Dec 2018",
            "- Java",
            "Intern at D | Jan 2014 - Jun 2014",
            "- Java",
        ]
        + ["Some more words so the resume is long enough to read."] * 8
    )
    r = R.extract(text, today=date(2026, 12, 8))
    assert r.total_experience_months is not None
    assert r.total_experience_months.value == 27 + 12  # 2015-01..2017-03, then 2018
    assert r.gaps == [{"from": "2017-04", "to": "2017-12"}]


def test_stacked_titles_keep_the_company_and_cities_stay_out() -> None:  # det-2
    text = "\n".join(
        [
            "Experience",
            "Globex Systems | Client: Initech                Pune, India",
            "Lead Engineer                                   Apr 2023 - Oct 2024",
            "Senior Engineer (Mumbai)                        Sep 2021 - Apr 2023",
            "- Built the order service in Java",
            "Hooli Labs Noida",
            "Engineer                                        Mar 2019 - Aug 2021",
            "- Wrote tests",
        ]
        + ["Some more words so the resume is long enough to read."] * 8
    )
    got = [(e.title, e.employer) for e in R.experiences(text.splitlines()[1:], date(2026, 12, 8))]
    assert got == [
        ("Lead Engineer", "Globex Systems"),
        ("Senior Engineer", "Globex Systems"),  # promoted: the company is the one above
        ("Engineer", "Hooli Labs"),  # a city run into the company name is dropped
    ]
    assert R.EXTRACTOR_VERSION == "det-2"


def test_too_little_text() -> None:
    with pytest.raises(ValueError, match="no_text"):
        R.extract("Java developer", today=date(2026, 12, 8))


# --------------------------------------------------------------------------- reader


def test_reader_detects_types_by_content() -> None:
    assert reader.read(SAMPLE.encode()).mime_type == reader.TEXT
    assert reader.read("﻿".encode() + SAMPLE.encode()).text.startswith("Asha")
    lines = SAMPLE.splitlines()
    assert reader.read(_docx(lines)).mime_type == reader.DOCX
    pdf = reader.read(_pdf(lines))
    assert (pdf.mime_type, pdf.page_count) == (reader.PDF, 1)
    assert "Acme Payments" in pdf.text


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"\x89PNG\r\n\x1a\n" + b"\x00" * 400, "bad_type"),
        (b"", "no_text"),
        (b"short text", "no_text"),
        (b"x" * (5 * 1024 * 1024 + 1), "too_large"),
        (b"%PDF-1.4 not really a pdf" + b" " * 400, "bad_type"),
        (b"PK\x03\x04 not a zip" + b" " * 400, "bad_type"),
    ],
)
def test_reader_refuses(data: bytes, reason: str) -> None:
    with pytest.raises(reader.ResumeRejected) as err:
        reader.read(data)
    assert err.value.reason == reason


def _rezip(
    data: bytes, extra: dict[str, bytes], *, replace: dict[str, bytes] | None = None
) -> bytes:
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            z.writestr(info, (replace or {}).get(info.filename, src.read(info)))
        for name, body in extra.items():
            z.writestr(name, body)
    return out.getvalue()


def test_reader_refuses_unsafe_word_files() -> None:
    base = _docx(SAMPLE.splitlines())
    with pytest.raises(reader.ResumeRejected) as err:
        reader.read(_rezip(base, {"word/vbaProject.bin": b"macro"}))
    assert err.value.reason == "unsafe_document"
    with pytest.raises(reader.ResumeRejected) as err:
        reader.read(_rezip(base, {"word/bomb.xml": b"0" * (8 * 1024 * 1024)}))
    assert err.value.reason == "unsafe_document"
    rels = (
        b'<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/'
        b'package/2006/relationships"><Relationship Id="rId9" Type="http://schemas.'
        b'openxmlformats.org/officeDocument/2006/relationships/attachedTemplate" '
        b'Target="http://example.invalid/t.dotm" TargetMode="External"/></Relationships>'
    )
    with pytest.raises(reader.ResumeRejected) as err:
        reader.read(_rezip(base, {"word/_rels/settings.xml.rels": rels}))
    assert err.value.reason == "unsafe_document"


def test_reader_refuses_encrypted_long_and_image_only_pdfs() -> None:
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(_pdf(SAMPLE.splitlines()))))
    writer.encrypt("secret")
    buf = io.BytesIO()
    writer.write(buf)
    with pytest.raises(reader.ResumeRejected) as err:
        reader.read(buf.getvalue())
    assert err.value.reason == "encrypted_pdf"

    long = PdfWriter()
    for _ in range(11):
        long.add_blank_page(595, 842)
    buf = io.BytesIO()
    long.write(buf)
    with pytest.raises(reader.ResumeRejected) as err:
        reader.read(buf.getvalue())
    assert err.value.reason == "too_many_pages"

    blank = PdfWriter()
    blank.add_blank_page(595, 842)
    buf = io.BytesIO()
    blank.write(buf)
    with pytest.raises(reader.ResumeRejected) as err:
        reader.read(buf.getvalue())
    assert err.value.reason == "no_text"


def test_cli_resume_check(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from jobradar.interfaces.cli.main import app

    path = tmp_path / "cv.docx"
    path.write_bytes(_docx(SAMPLE.splitlines()))
    result = CliRunner().invoke(app, ["resume", "check", str(path)])
    assert result.exit_code == 0, result.output
    assert "Senior Software Engineer at Acme Payments" in result.output
    assert "Personal data seen and left out:" in result.output
    assert "asha.verma" not in result.output and "98765" not in result.output
    full = CliRunner().invoke(app, ["resume", "check", "--json", str(path)])
    assert full.exit_code == 0 and json.loads(full.output)["version"] == R.EXTRACTOR_VERSION
    bad = tmp_path / "x.png"
    bad.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 500)
    refused = CliRunner().invoke(app, ["resume", "check", str(bad)])
    assert refused.exit_code == 1 and "bad_type" in refused.output
