"""Compensation from a posting (CANONICAL §6, PRD-SALARY-009/010).

Rules this module keeps:

* The pay period is never guessed: no stated period means ``unknown``, and an unknown
  period is never annualized.
* The currency comes only from an ISO code or a symbol that names one currency (₹ € £
  ¥ and written forms like ``US$``). A bare ``$`` names many currencies, so it gives
  no currency; the location never does (``Currency not disclosed``).
* Components (base, hourly...) are kept apart and never summed.
* Amounts stay in the original currency; conversion is a separate, labelled step.

Pure functions: :func:`from_structured` reads an adapter's salary field,
:func:`from_text` finds a stated range in posting text, :func:`annualize` and
:func:`to_usd` do the arithmetic.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import Any

PERIOD_FACTOR: dict[str, int] = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}
PERIODS = (*PERIOD_FACTOR, "unknown")
COMPONENTS = (
    "base",
    "total_cash",
    "total_comp",
    "equity",
    "hourly",
    "contract_rate",
    "commission",
)
DISCLOSURES = ("employer_disclosed", "third_party_estimated", "inferred", "not_disclosed")
AMOUNT_KINDS = ("range", "fixed", "min_only", "max_only", "negotiable", "unspecified")
CONFIDENCES = ("high", "medium", "low")
SNIPPET = 300


class Basis(StrEnum):
    CODE = "code"
    SYMBOL = "symbol"


@dataclass(frozen=True, slots=True)
class Compensation:
    component: str = "base"
    disclosure_type: str = "employer_disclosed"
    amount_min: Decimal | None = None
    amount_max: Decimal | None = None
    currency: str | None = None
    currency_basis: Basis | None = None
    period: str = "unknown"
    amount_kind: str = "unspecified"
    confidence: str = "high"
    source_text: str | None = None

    @property
    def annual(self) -> tuple[Decimal | None, Decimal | None]:
        return annualize(self.amount_min, self.amount_max, self.period)


NOT_DISCLOSED = Compensation(
    disclosure_type="not_disclosed", amount_kind="unspecified", confidence="low"
)

_ISO = re.compile(r"^[A-Z]{3}$")
_COMPONENT = {"base": "base", "salary": "base", "total": "total_comp", "hourly": "hourly"}


def amount_kind(lo: Decimal | None, hi: Decimal | None) -> str:
    if lo is not None and hi is not None:
        return "fixed" if lo == hi else "range"
    if lo is not None:
        return "min_only"
    return "max_only" if hi is not None else "unspecified"


def annualize(
    lo: Decimal | None, hi: Decimal | None, period: str
) -> tuple[Decimal | None, Decimal | None]:
    """Yearly amounts in the original currency; ``(None, None)`` when the period is unknown."""
    factor = PERIOD_FACTOR.get(period)
    if factor is None:
        return None, None
    return (
        lo * factor if lo is not None else None,
        hi * factor if hi is not None else None,
    )


def to_usd(amount: Decimal | None, quote_per_usd: Decimal | None) -> Decimal | None:
    """Convert with a rate in units of the currency per 1 USD (``fx_rate.rate``)."""
    if amount is None or quote_per_usd is None or quote_per_usd <= 0:
        return None
    return (amount / quote_per_usd).quantize(Decimal("0.01"))


def _decimal(value: Any) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None
    return num if num.is_finite() and num > 0 else None


def from_structured(salary: dict[str, Any] | None) -> Compensation | None:
    """The salary an adapter read from the employer's structured field, if any."""
    if not salary:
        return None
    lo, hi = _decimal(salary.get("min")), _decimal(salary.get("max"))
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    raw = salary.get("raw")
    if lo is None and hi is None:
        return from_text(raw) if isinstance(raw, str) else None
    code = str(salary.get("currency") or "").strip().upper()
    currency = code if _ISO.match(code) else None
    period = str(salary.get("period") or "unknown")
    if period not in PERIODS:
        period = "unknown"
    kind = str(salary.get("kind") or "base").lower()
    return Compensation(
        component="hourly"
        if period == "hour" and kind != "total"
        else _COMPONENT.get(kind, "base"),
        amount_min=lo,
        amount_max=hi,
        currency=currency,
        currency_basis=Basis.CODE if currency else None,
        period=period,
        amount_kind=amount_kind(lo, hi),
        confidence="high",
        source_text=(raw[:SNIPPET] if isinstance(raw, str) and raw else None),
    )


# ---------------------------------------------------------------- free text

# Longest first, so "US$" wins over "$". A bare "$" is deliberately absent.
_SYMBOLS: dict[str, str] = {
    "us$": "USD",
    "usd": "USD",
    "c$": "CAD",
    "ca$": "CAD",
    "cad": "CAD",
    "a$": "AUD",
    "au$": "AUD",
    "aud": "AUD",
    "s$": "SGD",
    "sgd": "SGD",
    "nz$": "NZD",
    "hk$": "HKD",
    "inr": "INR",
    "rs.": "INR",
    "rs": "INR",
    "₹": "INR",
    "eur": "EUR",
    "€": "EUR",
    "gbp": "GBP",
    "£": "GBP",
    "chf": "CHF",
    "aed": "AED",
    "jpy": "JPY",
    "pln": "PLN",
    "sek": "SEK",
}
_CUR = "|".join(re.escape(s) for s in sorted(_SYMBOLS, key=len, reverse=True))
_NUM = r"\d{1,3}(?:[,\s]\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_SUFFIX = r"k|K|lpa|LPA|lakhs?|lacs?|L|cr|crores?|m|M"


def _amount(i: int) -> str:
    return (
        rf"(?:(?P<c{i}>{_CUR})\s?|(?P<d{i}>\$)\s?)?"
        rf"(?P<n{i}>{_NUM})\s?(?P<s{i}>{_SUFFIX})?\b"
    )


_RANGE = re.compile(
    _amount(1) + r"(?:\s*(?:-|–|—|to)\s*" + _amount(2) + r")?",
    re.IGNORECASE,
)
_PERIOD_WORDS: tuple[tuple[str, str], ...] = (
    (
        r"lpa|lakhs? per annum|per annum|p\.?a\.?|per year|a year|/\s?year|/\s?yr|annual(?:ly)?",
        "year",
    ),
    (r"per month|a month|/\s?month|/\s?mo\b|monthly|p\.?m\.?\b", "month"),
    (r"per week|a week|/\s?week|weekly", "week"),
    (r"per day|a day|/\s?day|daily", "day"),
    (r"per hour|an hour|/\s?hour|/\s?hr\b|hourly", "hour"),
)
_PAY_WORDS = re.compile(
    r"salary|compensation|pay range|base pay|ctc|package|lpa|per annum|per year|per hour|"
    r"per month|annual|hourly|stipend",
    re.IGNORECASE,
)
_MULTIPLIER = {
    "k": Decimal(1_000),
    "m": Decimal(1_000_000),
    "l": Decimal(100_000),
    "lpa": Decimal(100_000),
    "lakh": Decimal(100_000),
    "lakhs": Decimal(100_000),
    "lac": Decimal(100_000),
    "lacs": Decimal(100_000),
    "cr": Decimal(10_000_000),
    "crore": Decimal(10_000_000),
    "crores": Decimal(10_000_000),
}
_INDIAN_UNITS = {"lpa", "lakh", "lakhs", "lac", "lacs", "l", "cr", "crore", "crores"}
_NEGOTIABLE = re.compile(r"(salary|pay|ctc)[^.\n]{0,30}\bnegotiable\b", re.IGNORECASE)


def _value(number: str, suffix: str | None) -> Decimal | None:
    base = _decimal(re.sub(r"[,\s]", "", number))
    if base is None:
        return None
    return base * _MULTIPLIER.get((suffix or "").lower(), Decimal(1))


def from_text(text: str | None) -> Compensation | None:
    """A pay range stated in posting text, with medium confidence.

    Only a currency-marked amount near a pay word counts, so "$5M seed round" or
    "401k" is not read as pay. Returns the first such statement.
    """
    if not text:
        return None
    for m in _RANGE.finditer(text):
        marker = m.group("c1") or m.group("c2")
        bare_dollar = bool(m.group("d1") or m.group("d2"))
        suffix = (m.group("s1") or m.group("s2") or "").lower()
        indian = suffix in _INDIAN_UNITS
        if not (marker or bare_dollar or indian):
            continue
        window = text[max(0, m.start() - 80) : m.end() + 40]
        if not _PAY_WORDS.search(window):
            continue
        lo = _value(m.group("n1"), m.group("s1") or m.group("s2"))
        hi = _value(m.group("n2"), m.group("s2") or m.group("s1")) if m.group("n2") else None
        if lo is None:
            continue
        if hi is not None and lo > hi:
            continue  # "10 - 5" is not a range; better none than a wrong one
        currency = _SYMBOLS.get(marker.lower()) if marker else None
        if currency is None and indian and not bare_dollar:
            currency = "INR"  # lakh/crore amounts are rupees by the unit itself, not the place
        after = text[m.end() : m.end() + 30].lower()
        period = "year" if suffix == "lpa" else "unknown"
        if period == "unknown":
            for pattern, name in _PERIOD_WORDS:
                if re.match(rf"\s*(?:{pattern})", after):
                    period = name
                    break
        snippet = " ".join(window.split())[:SNIPPET]
        before = text[max(0, m.start() - 14) : m.start()].lower()
        low: Decimal | None = lo
        high: Decimal | None = hi if hi is not None else lo
        if hi is None and re.search(r"up to\s*$", before):
            low, high = None, lo
        elif hi is None and re.search(r"(from|starting at|at least|minimum)\s*$", before):
            low, high = lo, None
        comp = Compensation(
            component="hourly" if period == "hour" else "base",
            amount_min=low,
            amount_max=high,
            currency=currency,
            currency_basis=Basis.SYMBOL if currency else None,
            period=period,
            confidence="medium",
            source_text=snippet,
        )
        return replace(comp, amount_kind=amount_kind(comp.amount_min, comp.amount_max))
    if _NEGOTIABLE.search(text):
        return Compensation(amount_kind="negotiable", confidence="medium")
    return None


def from_posting(salary: dict[str, Any] | None, description: str | None) -> Compensation:
    """The best statement of pay for a posting: structured field, then text, else none."""
    return from_structured(salary) or from_text(description) or NOT_DISCLOSED
