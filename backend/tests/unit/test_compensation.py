"""Compensation parsing and FX (CANONICAL §6, PRD-SALARY-009/010; TC-SAL-*)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from jobradar.domain import fx
from jobradar.domain.compensation import (
    NOT_DISCLOSED,
    Basis,
    annualize,
    from_posting,
    from_structured,
    from_text,
    to_usd,
)

D = Decimal


def test_structured_salary_keeps_currency_code_and_period() -> None:
    comp = from_structured(
        {"min": "120000", "max": "150000", "currency": "usd", "period": "year", "kind": "base"}
    )
    assert comp is not None
    assert (comp.amount_min, comp.amount_max, comp.currency, comp.currency_basis) == (
        D(120000),
        D(150000),
        "USD",
        Basis.CODE,
    )
    assert (comp.period, comp.amount_kind, comp.confidence) == ("year", "range", "high")
    assert comp.annual == (D(120000), D(150000))


def test_unknown_period_is_never_annualized() -> None:  # PRD-SALARY-009
    comp = from_structured({"min": "5000", "currency": "EUR"})
    assert comp is not None and comp.period == "unknown" and comp.amount_kind == "min_only"
    assert comp.annual == (None, None)
    assert annualize(D(10), D(20), "unknown") == (None, None)
    assert annualize(D(50), None, "hour") == (D(104000), None)


def test_bad_currency_code_is_dropped_not_guessed() -> None:  # PRD-SALARY-010
    comp = from_structured({"min": "10", "max": "20", "currency": "dollars", "period": "hour"})
    assert comp is not None and comp.currency is None and comp.currency_basis is None
    assert comp.component == "hourly"


def test_swapped_structured_range_is_ordered() -> None:
    comp = from_structured({"min": "200", "max": "100", "currency": "GBP", "period": "day"})
    assert comp is not None and (comp.amount_min, comp.amount_max) == (D(100), D(200))


@pytest.mark.parametrize(
    ("text", "lo", "hi", "currency", "period", "kind"),
    [
        ("Salary: US$120k–150k annually", D(120000), D(150000), "USD", "year", "range"),
        ("CTC ₹30-40 LPA", D(3000000), D(4000000), "INR", "year", "range"),
        ("Pay range: €60k to €80k a year", D(60000), D(80000), "EUR", "year", "range"),
        ("Salary up to £90,000 per annum", None, D(90000), "GBP", "year", "max_only"),
        ("Compensation: 25 lakhs per annum", D(2500000), D(2500000), "INR", "year", "fixed"),
        ("Hourly pay USD 45/hour", D(45), D(45), "USD", "hour", "fixed"),
        ("base salary from $100k", D(100000), None, None, "unknown", "min_only"),
        ("Salary: $120,000 - $150,000 per year", D(120000), D(150000), None, "year", "range"),
    ],
)
def test_text_ranges(
    text: str,
    lo: Decimal | None,
    hi: Decimal | None,
    currency: str | None,
    period: str,
    kind: str,
) -> None:
    comp = from_text(text)
    assert comp is not None
    assert (comp.amount_min, comp.amount_max, comp.currency, comp.period, comp.amount_kind) == (
        lo,
        hi,
        currency,
        period,
        kind,
    )
    assert comp.confidence == "medium" and comp.source_text


def test_a_bare_dollar_gives_no_currency() -> None:  # many currencies use "$"
    comp = from_text("Salary $90k - $110k per year")
    assert comp is not None and comp.currency is None and comp.currency_basis is None


@pytest.mark.parametrize(
    "text",
    [
        "We raised $5M in our seed round and offer a 401k plan.",
        "Join 300+ engineers across 12 offices.",
        "Revenue grew to €20M last year.",
        "Salary: 10 - 5",
        "",
    ],
)
def test_text_without_pay_gives_nothing(text: str) -> None:
    assert from_text(text) is None


def test_negotiable_and_none() -> None:
    assert from_text("Salary is negotiable for the right person.") is not None
    assert from_posting({}, "Great team, great mission.") == NOT_DISCLOSED
    assert from_posting({"raw": "€70k-€90k per year salary"}, "").currency == "EUR"


def test_usd_conversion() -> None:
    assert to_usd(D(8400000), D("84")) == D(100000)
    assert to_usd(D(1), None) is None and to_usd(None, D(1)) is None


ECB = """<?xml version="1.0" encoding="UTF-8"?>
<gesmes:Envelope><Cube><Cube time='2026-12-08'>
<Cube currency='USD' rate='1.05'/><Cube currency='INR' rate='89.25'/>
<Cube currency='GBP' rate='0.84'/></Cube></Cube></gesmes:Envelope>"""


def test_ecb_file_is_rebased_on_the_dollar() -> None:
    rates = {r.quote: r for r in fx.from_ecb(ECB)}
    assert set(rates) == {"EUR", "INR", "GBP"}
    assert rates["INR"].rate == D("85.00000000") and rates["INR"].as_of == date(2026, 12, 8)
    assert rates["EUR"].rate == (1 / D("1.05")).quantize(D("0.00000001"))
    assert all(r.source == "ecb" for r in rates.values())


@pytest.mark.parametrize("bad", ["<html>maintenance</html>", ECB.replace("'USD'", "'XXX'")])
def test_unreadable_ecb_file_is_refused(bad: str) -> None:
    with pytest.raises(fx.FxParseError):
        fx.from_ecb(bad)


def test_pegs() -> None:
    assert {r.quote for r in fx.pegs(date(2026, 12, 8))} >= {"AED", "SAR"}
