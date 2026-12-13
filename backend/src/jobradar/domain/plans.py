"""Plans and fair-use limits (PRD §25, PRD-BILL-002/006, DEC-07).

During alpha and beta every online account is on one free ``beta`` plan. Its limits
exist only to stop abuse and keep within the cost ceiling; they are the same for
everyone. The personal edition has no limits. Security, privacy, export and deletion
are never limited. There is no checkout: paid plans need Amit's approval.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Period = Literal["total", "day"]


@dataclass(frozen=True, slots=True)
class Limit:
    metric: str
    label: str
    limit: int | None  # None: unlimited
    period: Period


@dataclass(frozen=True, slots=True)
class Plan:
    key: str
    name: str
    limits: tuple[Limit, ...]
    included: tuple[str, ...]  # always unlimited, shown as text

    def limit(self, metric: str) -> int | None:
        for item in self.limits:
            if item.metric == metric:
                return item.limit
        raise KeyError(metric)


ALWAYS = ("Application tracking", "Search and filters", "Daily and weekly digests",
          "Data export and account deletion")  # fmt: skip

BETA = Plan(
    "beta",
    "Free beta",
    (
        Limit("resumes", "Stored resumes", 3, "total"),
        Limit("saved_searches", "Saved searches", 5, "total"),
        Limit("instant_alerts", "New-job alerts on Telegram", 20, "day"),
    ),
    ALWAYS,
)

PERSONAL = Plan(
    "self_hosted",
    "Personal edition",
    tuple(Limit(i.metric, i.label, None, i.period) for i in BETA.limits),
    ALWAYS,
)

# "Run discovery" 10 a day (PRD §25) joins when people can start a refresh themselves in
# SaaS; today only operators can, and operators are not limited.
# What the personal edition keeps as plain safety caps (not plan limits).
PERSONAL_SAVED_SEARCHES = 25
