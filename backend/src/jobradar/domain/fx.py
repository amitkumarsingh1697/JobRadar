"""Reference exchange rates, as units of a currency per 1 USD (DATA_MODEL `fx_rate`).

The ECB publishes euro reference rates each working day; :func:`from_ecb` rebases them
on the dollar. Currencies pegged to the dollar that the ECB does not list come from
:data:`PEGS`. Rates are reference values for showing an approximate equivalent, never
for money movement: every conversion is labelled approximate with its rate and date
(DEC-10.9).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation

ECB_DAILY_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"

# Fixed by their central banks against the US dollar.
PEGS: dict[str, Decimal] = {
    "AED": Decimal("3.6725"),
    "SAR": Decimal("3.75"),
    "QAR": Decimal("3.64"),
    "OMR": Decimal("0.3845"),
    "BHD": Decimal("0.376"),
}
# Source preference when two sources give a rate for the same day: the owner's own
# entry first, then an admin's, then the published ones.
SOURCE_ORDER = ("owner", "admin", "ecb", "peg")


@dataclass(frozen=True, slots=True)
class Rate:
    quote: str
    rate: Decimal  # units of quote per 1 USD
    as_of: date
    source: str


class FxParseError(ValueError):
    pass


_DAY = re.compile(r"<Cube\s+time=['\"](\d{4}-\d{2}-\d{2})['\"]")
_ROW = re.compile(r"<Cube\s+currency=['\"]([A-Z]{3})['\"]\s+rate=['\"]([0-9.]+)['\"]")


def from_ecb(xml: str) -> list[Rate]:
    """USD-based rates from the ECB daily file (EUR-based, ``rate`` = units per EUR)."""
    day = _DAY.search(xml)
    rows = _ROW.findall(xml)
    if day is None or not rows:
        raise FxParseError("not an ECB reference rate file")
    as_of = date.fromisoformat(day.group(1))
    try:
        per_eur = {cur: Decimal(value) for cur, value in rows}
    except InvalidOperation as exc:
        raise FxParseError("bad rate in the ECB file") from exc
    usd = per_eur.get("USD")
    if usd is None or usd <= 0:
        raise FxParseError("the ECB file has no USD rate")
    rates = [Rate("EUR", _q(1 / usd), as_of, "ecb")]
    rates += [Rate(cur, _q(v / usd), as_of, "ecb") for cur, v in per_eur.items() if cur != "USD"]
    return rates


def pegs(as_of: date) -> list[Rate]:
    return [Rate(cur, value, as_of, "peg") for cur, value in PEGS.items()]


def _q(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.00000001"))
