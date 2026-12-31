"""Manual intake parsing (JSON-LD, page text, pasted text) and spreadsheet safety."""

from __future__ import annotations

import io
import json

import pytest
from openpyxl import load_workbook

from jobradar.application.exports import COLUMNS, _csv, _xlsx, safe_cell
from jobradar.domain.intake import (
    from_pasted_text,
    parse_job_page,
    restricted_domain,
)
from jobradar.domain.jobs import PostedAtKind, RemoteType, SalaryPeriod


@pytest.mark.parametrize(
    ("url", "domain"),
    [
        ("https://www.linkedin.com/jobs/view/123", "linkedin.com"),
        ("https://in.linkedin.com/jobs/view/123", "linkedin.com"),
        ("https://www.naukri.com/job-listings-x", "naukri.com"),
        ("https://in.indeed.com/viewjob?jk=1", "indeed.com"),
        ("https://www.glassdoor.co.in/job-listing/x", "glassdoor.co.in"),
        ("https://LNKD.IN/abc", "lnkd.in"),
        ("https://notlinkedin.com/jobs", None),
        ("https://linkedin.com.evil.example/jobs", None),
        ("https://boards.greenhouse.io/acme/jobs/1", None),
    ],
)
def test_restricted_domains(url: str, domain: str | None) -> None:
    assert restricted_domain(url) == domain


def _page(ld: object, extra: str = "") -> str:
    return (
        "<html><head><title>Ignored title</title>"
        f'<script type="application/ld+json">{json.dumps(ld)}</script>{extra}</head>'
        "<body><p>Body text</p></body></html>"
    )


POSTING = {
    "@context": "https://schema.org",
    "@type": "JobPosting",
    "title": "  Lead Java Engineer ",
    "hiringOrganization": {"@type": "Organization", "name": "Acme Pay"},
    "description": "<p>Build <b>payments</b>.</p><ul><li>8+ years of experience</li></ul>",
    "datePosted": "2026-11-25",
    "validThrough": "2030-01-01T00:00:00Z",
    "jobLocationType": "TELECOMMUTE",
    "applicantLocationRequirements": [{"@type": "Country", "name": "India"}],
    "baseSalary": {
        "@type": "MonetaryAmount",
        "currency": "INR",
        "value": {
            "@type": "QuantitativeValue",
            "minValue": 7000000,
            "maxValue": "9,000,000",
            "unitText": "YEAR",
        },
    },
    "employmentType": ["FULL_TIME"],
}


def test_json_ld_job_posting() -> None:
    r = parse_job_page(_page(POSTING), "https://careers.acme.example/jobs/42")
    j = r.job
    assert r.method == "json-ld" and not r.warnings
    assert j.title == "Lead Java Engineer" and j.company_name == "Acme Pay"
    assert j.remote_type == RemoteType.REMOTE and j.allowed_regions == ["India"]
    assert j.eligibility_evidence[0].field == "applicantLocationRequirements"
    assert j.posted_at is not None and j.posted_at.tzinfo is not None
    assert j.posted_at_kind == PostedAtKind.ORIGINAL
    assert j.salary.min == 7000000 and j.salary.max == 9000000
    assert j.salary.currency == "INR" and j.salary.period == SalaryPeriod.YEAR
    assert "8+ years" in j.description_text and "<" not in j.description_text
    assert j.employment_type == "FULL_TIME" and j.source_key == "manual"


def test_json_ld_inside_graph_and_list() -> None:
    graph = {"@graph": [{"@type": "WebPage"}, {**POSTING, "@type": ["JobPosting"]}]}
    assert parse_job_page(_page(graph), "https://x.example/j").method == "json-ld"
    assert (
        parse_job_page(_page([{"@type": "Thing"}, POSTING]), "https://x.example/j").method
        == "json-ld"
    )


def test_json_ld_onsite_location_and_expired_warning() -> None:
    ld = {
        **POSTING,
        "jobLocationType": None,
        "validThrough": "2020-01-01",
        "jobLocation": [{"address": {"addressLocality": "Noida", "addressCountry": "IN"}}],
    }
    ld.pop("applicantLocationRequirements")
    r = parse_job_page(_page(ld), "https://x.example/j")
    assert r.job.locations == ["Noida, IN"] and r.job.remote_type == RemoteType.ONSITE
    assert any("closed on 2020-01-01" in w for w in r.warnings)


def test_company_hint_wins_and_bad_values_are_ignored() -> None:
    ld = {**POSTING, "datePosted": "yesterday", "baseSalary": {"currency": "₹₹", "value": "n/a"}}
    r = parse_job_page(_page(ld), "https://x.example/j", company_hint="Acme India")
    assert r.job.company_name == "Acme India" and r.job.posted_at is None
    assert not r.job.salary.is_known and any("datePosted" in w for w in r.warnings)


def test_falls_back_to_page_text_when_json_ld_is_broken() -> None:
    html = (
        '<html><head><meta property="og:title" content="Senior Backend Engineer">'
        '<meta property="og:site_name" content="Globex">'
        '<script type="application/ld+json">{not json</script></head>'
        "<body><h1>Senior Backend Engineer</h1><p>Hybrid role in Pune.</p>"
        "<script>steal()</script></body></html>"
    )
    r = parse_job_page(html, "https://jobs.globex.example/123")
    assert r.method == "page-text" and r.warnings
    assert r.job.title == "Senior Backend Engineer" and r.job.company_name == "Globex"
    assert r.job.remote_type == RemoteType.HYBRID and "steal" not in r.job.description_text


def test_page_without_title_is_refused() -> None:
    with pytest.raises(ValueError, match="no title"):
        parse_job_page("<html><body>hello</body></html>", "https://x.example/")


def test_host_label_used_when_no_company() -> None:
    r = parse_job_page(
        "<html><head><title>Engineer</title></head><body>x</body></html>",
        "https://careers.initech.example/jobs/1",
    )
    assert r.job.company_name == "Initech"


def test_pasted_text() -> None:
    j = from_pasted_text(
        "  Java   Lead ", " Acme ", "<p>Remote in India.</p><p>Spring</p>", None, "Noida"
    )
    assert j.title == "Java Lead" and j.company_name == "Acme" and j.locations == ["Noida"]
    assert j.url.startswith("manual://") and j.apply_url is None
    assert "<p>" not in j.description_text and j.remote_type == RemoteType.REMOTE
    again = from_pasted_text("Java Lead", "Acme", "<p>Remote in India.</p><p>Spring</p>", None)
    assert again.source_job_id == j.source_job_id  # stable id: same paste is the same job
    with_url = from_pasted_text("Java Lead", "Acme", "text", "https://x.example/j/1")
    assert with_url.url == "https://x.example/j/1"


@pytest.mark.parametrize(
    ("title", "company", "text", "msg"),
    [
        ("", "Acme", "x", "title"),
        ("x" * 301, "Acme", "x", "title"),
        ("Lead", " ", "x", "company"),
        ("Lead", "Acme", "x" * 100_001, "longer"),
    ],
)
def test_pasted_text_validation(title: str, company: str, text: str, msg: str) -> None:
    with pytest.raises(ValueError, match=msg):
        from_pasted_text(title, company, text, None)


# ------------------------------------------------------------------ exports


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ('=HYPERLINK("http://evil")', '\'=HYPERLINK("http://evil")'),
        ("+1+1", "'+1+1"),
        ("-2", "'-2"),
        ("@SUM(A1)", "'@SUM(A1)"),
        ("\tx", "'\tx"),
        ("Java Lead", "Java Lead"),
        (42, 42),
        (None, None),
    ],
)
def test_safe_cell(value: object, expected: object) -> None:
    assert safe_cell(value) == expected


def _row(**kw: object) -> dict[str, object]:
    row: dict[str, object] = {k: "" for k, _ in COLUMNS}
    row.update(kw)
    return row


def test_xlsx_and_csv_neutralize_formulas() -> None:
    rows = [_row(rank=1, priority=88.5, title='=cmd|"/c calc"!A1', company="Acme ₹")]
    wb = load_workbook(io.BytesIO(_xlsx(rows)))
    ws = wb["Jobs"]
    headers = [c.value for c in ws[1]]
    assert headers[:3] == ["Rank", "Match score", "Profile fit"]
    title = ws.cell(row=2, column=headers.index("Title") + 1)
    assert title.value == '\'=cmd|"/c calc"!A1' and title.data_type == "s"
    assert ws.cell(row=2, column=2).value == 88.5 and ws.freeze_panes == "A2"
    data = _csv(rows)
    assert data.startswith("﻿".encode())
    text = data.decode("utf-8-sig")
    assert "'=cmd" in text and "Acme ₹" in text and text.endswith("\r\n")
