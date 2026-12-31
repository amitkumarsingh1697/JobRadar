"""The one salary formatter for web, bot and email (PRD-SALARY-009/010, DEC-10.8/10.9).

Rules kept here, so every screen says the same thing:

* The original amount and currency come first, as posted. No currency is "Currency not
  disclosed"; it is never taken from the location.
* No stated period is "pay period not stated": the amount is shown but never turned
  into a yearly figure, and the job is "not comparable" for bands and floor checks.
* A conversion is a second, separate line, labelled approximate, with the rate, its
  date and its source.
* Components are named (base, total pay, hourly, …) and never added together.
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from datetime import date
from decimal import Decimal
from typing import Any

SYMBOLS = {"USD": "$", "EUR": "€", "GBP": "£", "INR": "₹", "JPY": "¥", "AUD": "A$",
           "CAD": "C$", "SGD": "S$"}  # fmt: skip
PERIOD_TEXT = {"year": "a year", "month": "a month", "week": "a week", "day": "a day",
               "hour": "an hour"}  # fmt: skip
COMPONENT_TEXT = {
    "base": "Base pay",
    "total_cash": "Total cash",
    "total_comp": "Total pay",
    "equity": "Equity",
    "hourly": "Hourly rate",
    "contract_rate": "Contract rate",
    "commission": "Commission",
}
NOT_DISCLOSED = "Salary not disclosed"
NO_CURRENCY = "Currency not disclosed"
NO_PERIOD = "pay period not stated"


@dataclass(frozen=True, slots=True)
class Pay:
    component: str
    amount_min: Decimal | None
    amount_max: Decimal | None
    currency: str | None
    period: str
    disclosure_type: str = "employer_disclosed"
    usd_annual_min: Decimal | None = None
    usd_annual_max: Decimal | None = None
    fx_rate: Decimal | None = None  # units of ``currency`` per 1 USD
    fx_as_of: date | None = None
    fx_source: str | None = None


def pay_of(row: Any) -> Pay:
    """The display facts of a stored ``job_compensation`` row."""
    return Pay(**{f.name: getattr(row, f.name) for f in fields(Pay)})


def _unit(currency: str | None) -> tuple[str, str]:
    """(prefix, suffix) around a number."""
    if currency is None:
        return "", ""
    symbol = SYMBOLS.get(currency)
    return (symbol, "") if symbol else ("", f" {currency}")


def _short(value: Decimal, currency: str | None) -> tuple[str, str]:
    """A compact number and its unit word: lakh and crore for rupees, k and M otherwise."""
    v = float(value)
    if currency == "INR":
        if v >= 1e7:
            return _trim(v / 1e7), " crore"
        if v >= 1e5:
            return _trim(v / 1e5), " lakh"
        return f"{v:,.0f}", ""
    if v >= 1e6:
        return _trim(v / 1e6), "M"
    if v >= 1e4:
        return _trim(v / 1e3), "k"
    return (f"{v:,.2f}".rstrip("0").rstrip(".") if v < 100 else f"{v:,.0f}"), ""


def _trim(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def amount(lo: Decimal | None, hi: Decimal | None, currency: str | None) -> str:
    """ "₹40–60 lakh", "$120k–150k", "from €70k", "up to 90,000 CHF"."""
    pre, post = _unit(currency)
    if lo is not None and hi is not None and lo != hi:
        a, ua = _short(lo, currency)
        b, ub = _short(hi, currency)
        if ua == ub and ua.strip() in ("lakh", "crore", ""):
            middle = f"{a}–{b}{ub}"
        elif ua == ub:
            middle = f"{a}{ua}–{b}{ub}"
        else:
            middle = f"{a}{ua}–{pre}{b}{ub}"
        return f"{pre}{middle}{post}"
    value = lo if lo is not None else hi
    if value is None:
        return ""
    n, u = _short(value, currency)
    text = f"{pre}{n}{u}{post}"
    if lo is None:
        return f"up to {text}"
    if hi is None:
        return f"from {text}"
    return text


def describe(p: Pay | None) -> dict[str, str | None]:
    """``label`` (component), ``text`` (as posted), ``converted`` (approximate, or None)
    and ``status`` (``disclosed``, ``no_currency``, ``no_period``, ``not_disclosed``)."""
    if (
        p is None
        or p.disclosure_type == "not_disclosed"
        or (p.amount_min is None and p.amount_max is None)
    ):
        return {"label": None, "text": NOT_DISCLOSED, "converted": None, "status": "not_disclosed"}
    label = COMPONENT_TEXT.get(p.component, p.component.replace("_", " ").capitalize())
    text = amount(p.amount_min, p.amount_max, p.currency)
    status = "disclosed"
    if p.period in PERIOD_TEXT:
        text = f"{text} {PERIOD_TEXT[p.period]}"
    else:
        text = f"{text}, {NO_PERIOD}"
        status = "no_period"
    if p.currency is None:
        text = f"{text} ({NO_CURRENCY})"
        status = "no_currency"
    if p.disclosure_type == "third_party_estimated":
        text = f"{text} (estimate by the source, not the employer)"
    converted = None
    if (
        p.currency not in (None, "USD")
        and p.period in PERIOD_TEXT
        and (p.usd_annual_min is not None or p.usd_annual_max is not None)
        and p.fx_rate is not None
    ):
        usd = amount(p.usd_annual_min, p.usd_annual_max, "USD")
        when = f" on {p.fx_as_of.isoformat()}" if p.fx_as_of else ""
        source = f", {p.fx_source.upper()}" if p.fx_source else ""
        rate = f"{float(p.fx_rate):,.4f}".rstrip("0").rstrip(".")
        converted = f"≈ {usd} a year, approximate (1 USD = {rate} {p.currency}{when}{source})"
    return {"label": label, "text": text, "converted": converted, "status": status}
