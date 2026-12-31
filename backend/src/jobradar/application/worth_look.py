""" "Worth a look" (JR-P2-03): strong matches that pay a little under the person's minimum.

A job qualifies when the person can apply, its match score is high (80 unless changed),
the employer states pay below the minimum but within a set limit (30% unless changed), and
at least one fact speaks for it: a large or mid-size company, a company they follow, or a
step up in level. Company size says how big a company is, never how good. A job without
stated pay never qualifies, because nothing is known to be below the minimum.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, and_, case, exists, false, func, or_, select
from sqlalchemy.orm import Session

from jobradar.application.compensation import latest_rate
from jobradar.domain import matching as m
from jobradar.infrastructure.db.models import (
    CandidateProfile,
    Company,
    Job,
    JobCompensation,
    UserEmployerPreference,
    UserSearchPreference,
)
from jobradar.infrastructure.db.scope import mine

BELOW = ("near_floor", "below_floor")
# ``job.seniority`` values that say a level; "mid" only means the title names none.
JOB_LEVELS = {"junior": 1.0, "senior": 3.0, "lead": 3.5, "staff": 4.0, "manager": 4.0}


@dataclass(frozen=True, slots=True)
class Limits:
    floor: m.Floor
    pct: int
    min_score: int
    level: float | None  # the person's own level on the RANK scale


def limits(session: Session) -> Limits | None:
    """None when there is no minimum salary to be under, or the view is turned off."""
    p = session.scalar(
        select(UserSearchPreference).where(mine(session, UserSearchPreference.user_id))
    )
    if p is None or not p.worth_look_pct or p.salary_floor_amount is None:
        return None
    if not p.salary_floor_currency or not p.salary_floor_period:
        return None
    floor = m.Floor(p.salary_floor_amount, p.salary_floor_currency, p.salary_floor_period,
                    p.salary_floor_component)  # fmt: skip
    rate = latest_rate(session, floor.currency)
    if rate is not None and rate.rate > 0:
        floor = replace(floor, usd_annual=floor.annual / rate.rate)
    prof = session.scalar(select(CandidateProfile).where(mine(session, CandidateProfile.user_id)))
    level = m.RANK.get(prof.seniority_level or "") if prof else None
    if level is None and prof is not None and prof.total_experience_months is not None:
        level = m.RANK[m.level_for_years(prof.total_experience_months / 12)]
    return Limits(floor, p.worth_look_pct, p.worth_look_min_score, level)


def _share(floor: m.Floor) -> Any:
    """Stated yearly pay as a share of the minimum (same rows as the salary check)."""
    top = func.coalesce(JobCompensation.annual_max, JobCompensation.annual_min)
    whens: list[Any] = [(JobCompensation.currency == floor.currency, top / floor.annual)]
    if floor.usd_annual:
        whens.append((
            and_(JobCompensation.currency.is_not(None),
                 JobCompensation.usd_annual_max.is_not(None)),
            JobCompensation.usd_annual_max / floor.usd_annual,
        ))  # fmt: skip
    return case(*whens, else_=None)


def _stated(floor: m.Floor) -> list[ColumnElement[bool]]:
    wanted = ("base",) if floor.component == "base" else ("total", "base")
    return [
        JobCompensation.disclosure_type == "employer_disclosed",
        JobCompensation.component.in_(wanted),
        JobCompensation.period != "unknown",
    ]


def _above(level: float | None) -> list[str]:
    return [] if level is None else [k for k, rank in JOB_LEVELS.items() if rank > level]


def clause(
    session: Session, *, eligibility: Any, salary_status: Any, score: Any
) -> ColumnElement[bool]:
    lim = limits(session)
    if lim is None:
        return false()
    lowest = (Decimal(100) - lim.pct) / Decimal(100)
    followed = select(UserEmployerPreference.employer_id).where(
        mine(session, UserEmployerPreference.user_id), UserEmployerPreference.preference == "follow"
    )
    why: list[ColumnElement[bool]] = [
        exists().where(Company.id == Job.company_id, Company.tier.in_((1, 2))),
        Job.company_id.in_(followed),
    ]
    if higher := _above(lim.level):
        why.append(Job.seniority.in_(higher))
    return and_(
        eligibility == "eligible",
        salary_status.in_(BELOW),
        score >= lim.min_score,
        exists().where(
            JobCompensation.job_id == Job.id, *_stated(lim.floor), _share(lim.floor) >= lowest
        ),
        or_(*why),
    )


def reasons(session: Session, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    """Why each job is in the view, in plain words: the pay gap first, then what speaks for it."""
    lim = limits(session)
    if lim is None or not ids:
        return {}
    pay: dict[uuid.UUID, Any] = {
        job_id: share
        for job_id, share in session.execute(
            select(JobCompensation.job_id, func.max(_share(lim.floor)))
            .where(JobCompensation.job_id.in_(ids), *_stated(lim.floor))
            .group_by(JobCompensation.job_id)
        )
    }
    followed = set(
        session.scalars(
            select(UserEmployerPreference.employer_id).where(
                mine(session, UserEmployerPreference.user_id),
                UserEmployerPreference.preference == "follow",
            )
        )
    )
    higher = set(_above(lim.level))
    out: dict[uuid.UUID, list[str]] = {}
    for job_id, company_id, seniority, tier in session.execute(
        select(Job.id, Job.company_id, Job.seniority, Company.tier)
        .join(Company, Company.id == Job.company_id)
        .where(Job.id.in_(ids))
    ):
        lines: list[str] = []
        share = pay.get(job_id)
        if share is not None and share < 1:
            gap = max(1, round((1 - float(share)) * 100))
            lines.append(f"Top pay is {gap}% below your minimum")
        if tier in (1, 2):
            lines.append("Large company" if tier == 1 else "Mid-size company")
        if company_id in followed:
            lines.append("You follow this company")
        if seniority in higher:
            lines.append("A step up in level")
        out[job_id] = lines
    return out
