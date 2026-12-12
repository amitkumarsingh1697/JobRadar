"""The shared salary formatter (PRD-SALARY-009/010; M4.4)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal as D

from jobradar.domain import salary_display as S


def _pay(**kw: object) -> S.Pay:
    base: dict[str, object] = {"component": "base", "amount_min": None, "amount_max": None,
                               "currency": None, "period": "year"}  # fmt: skip
    base.update(kw)
    return S.Pay(**base)  # type: ignore[arg-type]


def test_rupees_in_lakh_and_crore() -> None:
    d = S.describe(_pay(amount_min=D(4_000_000), amount_max=D(6_000_000), currency="INR"))
    assert d["text"] == "₹40–60 lakh a year" and d["status"] == "disclosed"
    assert S.amount(D(9_000_000), D(12_000_000), "INR") == "₹90 lakh–₹1.2 crore"


def test_dollars_euros_and_unknown_symbols() -> None:
    assert S.amount(D(120_000), D(150_000), "USD") == "$120k–150k"
    assert S.amount(D(70_000), None, "EUR") == "from €70k"
    assert S.amount(None, D(90_000), "CHF") == "up to 90k CHF"
    assert S.amount(D(45), D(60), "GBP") == "£45–60"


def test_no_currency_is_never_guessed() -> None:
    d = S.describe(_pay(amount_min=D(100_000), amount_max=D(120_000)))
    assert d["text"] == "100k–120k a year (Currency not disclosed)"
    assert d["status"] == "no_currency" and d["converted"] is None


def test_no_period_is_never_annualised() -> None:
    d = S.describe(
        _pay(
            amount_min=D(50),
            amount_max=D(70),
            currency="USD",
            period="unknown",
            usd_annual_min=D(104_000),
            fx_rate=D(1),
        )
    )
    assert d["text"] == "$50–70, pay period not stated"
    assert d["status"] == "no_period" and d["converted"] is None


def test_conversion_is_separate_and_labelled() -> None:
    d = S.describe(
        _pay(
            amount_min=D(4_000_000),
            amount_max=D(6_000_000),
            currency="INR",
            usd_annual_min=D(48_000),
            usd_annual_max=D(72_000),
            fx_rate=D("83.25"),
            fx_as_of=date(2026, 12, 10),
            fx_source="ecb",
        )
    )
    assert d["text"].startswith("₹40–60 lakh")
    assert d["converted"] == (
        "≈ $48k–72k a year, approximate (1 USD = 83.25 INR on 2026-12-10, ECB)"
    )
    usd = S.describe(_pay(amount_min=D(1), currency="USD", usd_annual_min=D(1), fx_rate=D(1)))
    assert usd["converted"] is None  # nothing to convert


def test_components_and_estimates_are_named() -> None:
    d = S.describe(
        _pay(
            component="hourly",
            amount_min=D(80),
            currency="USD",
            period="hour",
            disclosure_type="third_party_estimated",
        )
    )
    assert d["label"] == "Hourly rate"
    assert d["text"] == "from $80 an hour (estimate by the source, not the employer)"
    assert S.describe(None)["text"] == "Salary not disclosed"
    assert S.describe(_pay(disclosure_type="not_disclosed"))["status"] == "not_disclosed"
