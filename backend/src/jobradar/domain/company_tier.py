"""Company size tiers from open evidence (JR-P1-03).

A tier is a rough size band, never a judgement of quality. It is derived only from facts
an open registry states (head count, stock-exchange listing), and the facts used are kept
with the tier so the UI can show why.

- Tier 1: at least 10,000 employees, or listed with at least 5,000.
- Tier 2: at least 1,000 employees, or listed.
- Tier 3: anything else the registry knows.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

TIER_1_EMPLOYEES = 10_000
TIER_1_LISTED_EMPLOYEES = 5_000
TIER_2_EMPLOYEES = 1_000

TIER_LABEL = {1: "Tier 1 (large)", 2: "Tier 2 (mid-size)", 3: "Tier 3 (smaller or unknown)"}


def tier_for(
    employees: int | None, exchanges: Sequence[str] = (), *, source: str = "wikidata"
) -> tuple[int, dict[str, Any]]:
    """Return (tier, evidence). The evidence names the rule and the facts behind it."""
    staff = employees if employees is not None and employees > 0 else None
    listed = sorted({e for e in exchanges if e})[:5]
    evidence: dict[str, Any] = {"source": source}
    if staff is not None:
        evidence["employees"] = staff
    if listed:
        evidence["listed_on"] = listed
    if staff is not None and staff >= TIER_1_EMPLOYEES:
        rule = f"{TIER_1_EMPLOYEES:,}+ employees"
        tier = 1
    elif listed and staff is not None and staff >= TIER_1_LISTED_EMPLOYEES:
        rule = f"listed, {TIER_1_LISTED_EMPLOYEES:,}+ employees"
        tier = 1
    elif staff is not None and staff >= TIER_2_EMPLOYEES:
        rule = f"{TIER_2_EMPLOYEES:,}+ employees"
        tier = 2
    elif listed:
        rule = "listed on a stock exchange"
        tier = 2
    else:
        rule = "no size evidence" if staff is None else f"under {TIER_2_EMPLOYEES:,} employees"
        tier = 3
    evidence["rule"] = rule
    return tier, evidence
