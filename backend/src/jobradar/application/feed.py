"""The personalised feed: role sections, grouping and facets (M4.2; API-JOB-01..03,
API_SPECIFICATION §3.7).

The feed is the user's scored jobs (``job_match``) that pass JobFilterV1, best first.
Grouping works on one or two dimensions; each (sub)group carries its count, its first
items and a cursor that pages it alone. A job appears once per view: where a dimension
can have several values (a job with offices in two countries) the job's first value is
its group. Facet counts use the same keys, so a facet click lands on the counted jobs.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Select, Text, case, cast, func, literal, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import ValidationFailedError
from jobradar.application.search import SearchService, _cards, _cursor, _uncursor
from jobradar.domain import job_filter as jf
from jobradar.infrastructure.db.models import (
    CandidateRole,
    Company,
    Country,
    Job,
    JobCompensation,
    JobLocation,
    JobMatch,
    JobRoleMapping,
    RoleFamily,
)
from jobradar.infrastructure.db.scope import mine

PER_GROUP = 5
MAX_GROUPS = 30
FACETS = ("country", "salary_band", "remote", "seniority", "employer", "industry")
FACET_TOP = 15
REMOTE_LABELS = {
    "remote": "Remote",
    "hybrid": "Hybrid",
    "onsite": "On-site",
    "unknown": "Not stated",
}
BAND_LABELS = {
    "<50k": "Under $50k", "50-100k": "$50k–100k", "100-150k": "$100k–150k",
    "150-200k": "$150k–200k", "200-300k": "$200k–300k", "300k+": "$300k and more",
    "not_disclosed": "Not disclosed", "not_comparable": "Not comparable",
}  # fmt: skip
UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Grouping:
    group_by: str = "none"
    then_by: str = "none"


def grouping(group_by: str | None, then_by: str | None) -> Grouping:
    g = Grouping(group_by or "none", then_by or "none")
    for name, value in (("group_by", g.group_by), ("then_by", g.then_by)):
        if value not in jf.GROUP_BY:
            raise ValidationFailedError(f"{name}: not one of {', '.join(jf.GROUP_BY)}")
    if g.group_by == "none" and g.then_by != "none":
        raise ValidationFailedError("then_by needs group_by")
    if g.group_by != "none" and g.group_by == g.then_by:
        raise ValidationFailedError("then_by must differ from group_by")
    return g


def _key(dimension: str) -> Any:
    """SQL for a job's group key on ``dimension`` (text; never null)."""
    if dimension == "country":
        first = (
            select(JobLocation.country_code)
            .where(JobLocation.job_id == Job.id, JobLocation.country_code.is_not(None))
            .order_by(JobLocation.id)
            .limit(1)
            .scalar_subquery()
        )
        remote = case((Job.work_arrangement == "remote", literal("remote")), else_=literal(UNKNOWN))
        return func.coalesce(first, remote)
    if dimension == "city":
        first_city = (
            select(JobLocation.city)
            .where(JobLocation.job_id == Job.id, JobLocation.city.is_not(None))
            .order_by(JobLocation.id)
            .limit(1)
            .scalar_subquery()
        )
        return func.coalesce(first_city, literal(UNKNOWN))
    if dimension == "remote":
        return Job.work_arrangement
    if dimension == "seniority":
        return Job.seniority
    if dimension == "employment_type":
        return func.coalesce(func.lower(Job.employment_type), literal(UNKNOWN))
    if dimension == "employer":
        return cast(Job.company_id, Text)
    if dimension == "industry":
        industry = select(Company.industry).where(Company.id == Job.company_id).scalar_subquery()
        return func.coalesce(func.lower(industry), literal(UNKNOWN))
    if dimension == "role":
        return func.coalesce(cast(JobMatch.primary_role_family_id, Text), UNKNOWN)
    if dimension == "salary_band":
        usd = (
            select(func.coalesce(JobCompensation.usd_annual_max, JobCompensation.usd_annual_min))
            .where(JobCompensation.job_id == Job.id)
            .order_by(JobCompensation.component != "base", JobCompensation.id)
            .limit(1)
            .scalar_subquery()
        )
        return case(
            (JobMatch.salary_status == "not_comparable", literal("not_comparable")),
            (usd.is_(None), literal("not_disclosed")),
            (usd < 50_000, literal("<50k")),
            (usd < 100_000, literal("50-100k")),
            (usd < 150_000, literal("100-150k")),
            (usd < 200_000, literal("150-200k")),
            (usd < 300_000, literal("200-300k")),
            else_=literal("300k+"),
        )
    raise ValidationFailedError(f"cannot group by {dimension}")


class FeedService:
    def __init__(self, sessions: sessionmaker[Session], search: SearchService) -> None:
        self._sessions = sessions
        self._search = search

    # ---------------------------------------------------------------- sections

    def sections(self) -> list[dict[str, Any]]:
        """API-JOB-01: "all" plus the user's approved role families, with counts."""
        with self._sessions() as session:
            base, _ = self._search._query(session, jf.JobFilter(), matched_only=True)
            ids = base.subquery()
            totals = self._counts(session, select(ids.c.id))
            out = [{"id": "all", "name": "All roles", **totals}]
            families = session.execute(
                select(RoleFamily.id, RoleFamily.name)
                .join(CandidateRole, CandidateRole.role_family_id == RoleFamily.id)
                .where(mine(session, CandidateRole.user_id), CandidateRole.state == "approved")
                .order_by(CandidateRole.priority.nulls_last(), RoleFamily.name)
            ).all()
            for fid, name in families:
                in_family = select(ids.c.id).where(
                    select(JobRoleMapping.job_id)
                    .where(JobRoleMapping.job_id == ids.c.id, JobRoleMapping.role_family_id == fid)
                    .exists()
                )
                out.append({"id": str(fid), "name": name, **self._counts(session, in_family)})
        return out

    def _counts(self, session: Session, ids: Select[Any]) -> dict[str, int]:
        sub = ids.subquery()
        row = session.execute(
            select(
                func.count(),
                func.count().filter(JobMatch.user_state == "new"),
                func.count().filter(JobMatch.band == "strong"),
            )
            .select_from(sub)
            .join(JobMatch, JobMatch.job_id == sub.c.id)
            .where(mine(session, JobMatch.user_id))
        ).one()
        return {"total": int(row[0]), "new": int(row[1]), "strong": int(row[2])}

    # -------------------------------------------------------------------- feed

    def feed(
        self,
        f: jf.JobFilter,
        g: Grouping,
        *,
        group: str | None = None,
        subgroup: str | None = None,
        limit: int = PER_GROUP,
        cursor: str | None = None,
    ) -> dict[str, Any]:
        """API-JOB-02. Without ``group`` the answer is the group tree with the first
        ``limit`` items of each leaf; with ``group`` (and ``subgroup``) one leaf pages
        on from ``cursor``."""
        limit = max(1, min(limit, 50))
        with self._sessions() as session:
            q, order = self._search._query(session, f, matched_only=True)
            k1 = (
                _key(g.group_by).label("k1") if g.group_by != "none" else literal("all").label("k1")
            )
            k2 = _key(g.then_by).label("k2") if g.then_by != "none" else literal("").label("k2")
            rows = q.add_columns(k1, k2, order.label("o"), Job.first_seen_at.label("fs")).subquery()
            if group is not None:
                return self._leaf(session, rows, g, group, subgroup, limit, cursor, f)
            counts = session.execute(
                select(rows.c.k1, rows.c.k2, func.count())
                .group_by(rows.c.k1, rows.c.k2)
                .order_by(func.count().desc())
            ).all()
            ranked = (
                select(
                    rows.c.id,
                    rows.c.k1,
                    rows.c.k2,
                    func.row_number()
                    .over(
                        partition_by=(rows.c.k1, rows.c.k2),
                        order_by=(rows.c.o.desc(), rows.c.fs.desc(), rows.c.id),
                    )
                    .label("n"),
                )
            ).subquery()
            firsts = session.execute(
                select(ranked.c.id, ranked.c.k1, ranked.c.k2)
                .where(ranked.c.n <= limit)
                .order_by(ranked.c.k1, ranked.c.k2, ranked.c.n)
            ).all()
            cards = {c["job_id"]: c for c in _cards(session, [r[0] for r in firsts])}
            labels = _labels(session, g, {r[0] for r in counts}, {r[1] for r in counts})
            stale = session.scalar(
                select(func.count())
                .select_from(rows)
                .join(Job, Job.id == rows.c.id)
                .where(Job.lifecycle_status == "stale")
            )
        items: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for jid, a, b in firsts:
            if str(jid) in cards:
                items.setdefault((a, b), []).append(cards[str(jid)])
        tree: dict[str, dict[str, Any]] = {}
        for a, b, n in counts:
            node = tree.setdefault(
                a, {"key": a, "label": labels[0].get(a, a), "count": 0, "subgroups": []}
            )
            node["count"] += n
            leaf = {
                "key": b,
                "label": labels[1].get(b, b),
                "count": n,
                "items": items.get((a, b), []),
                "next_cursor": _cursor(limit) if n > limit else None,
            }
            if g.then_by == "none":
                node.update(items=leaf["items"], next_cursor=leaf["next_cursor"])
            else:
                node["subgroups"].append(leaf)
        groups = sorted(tree.values(), key=lambda x: (-x["count"], x["label"]))[:MAX_GROUPS]
        if g.then_by == "none":
            for node in groups:
                node.pop("subgroups")
        return {
            "group_by": g.group_by,
            "then_by": g.then_by,
            "groups": groups,
            "total": sum(n for _, _, n in counts),
            "freshness": {
                "stale_jobs": int(stale or 0),
                "notice": (
                    f"{stale} of these jobs could not be checked recently; they are marked."
                    if stale
                    else None
                ),
                "as_of": datetime.now(UTC),
            },
            "applied_filters": f.to_json(),
        }

    def _leaf(
        self,
        session: Session,
        rows: Any,
        g: Grouping,
        group: str,
        subgroup: str | None,
        limit: int,
        cursor: str | None,
        f: jf.JobFilter,
    ) -> dict[str, Any]:
        if g.then_by != "none" and subgroup is None:
            raise ValidationFailedError("subgroup is needed when then_by is set")
        offset = _uncursor(cursor)
        q = select(rows.c.id).where(rows.c.k1 == group)
        if g.then_by != "none":
            q = q.where(rows.c.k2 == subgroup)
        ids = list(
            session.scalars(
                q.order_by(rows.c.o.desc(), rows.c.fs.desc(), rows.c.id)
                .offset(offset)
                .limit(limit + 1)
            )
        )
        more = len(ids) > limit
        return {
            "group": group,
            "subgroup": subgroup,
            "items": _cards(session, ids[:limit]),
            "next_cursor": _cursor(offset + limit) if more else None,
            "applied_filters": f.to_json(),
        }

    # ------------------------------------------------------------------ facets

    def facets(self, f: jf.JobFilter) -> dict[str, list[dict[str, Any]]]:
        """API-JOB-03: counts per value of each facet for the current filters."""
        out: dict[str, list[dict[str, Any]]] = {}
        with self._sessions() as session:
            q, _ = self._search._query(session, f, matched_only=True)
            for facet in FACETS:
                key = _key(facet).label("k")
                sub = q.add_columns(key).subquery()
                rows = session.execute(
                    select(sub.c.k, func.count())
                    .group_by(sub.c.k)
                    .order_by(func.count().desc(), sub.c.k)
                    .limit(FACET_TOP)
                ).all()
                g = Grouping(facet)
                labels, _ = _labels(session, g, {r[0] for r in rows}, set())
                out[facet] = [
                    {"value": v, "label": labels.get(v, v), "count": int(n)} for v, n in rows
                ]
        return out


def _labels(
    session: Session, g: Grouping, first: set[str], second: set[str]
) -> tuple[dict[str, str], dict[str, str]]:
    return _labels_for(session, g.group_by, first), _labels_for(session, g.then_by, second)


def _labels_for(session: Session, dimension: str, keys: set[str]) -> dict[str, str]:
    out: dict[str, str] = {UNKNOWN: "Not stated"}
    if dimension == "none":
        return {"all": "All jobs", "": ""}
    if dimension == "country":
        codes = [k for k in keys if len(k) == 2]
        out.update(dict(session.execute(select(Country.code, Country.name).where(
            Country.code.in_(codes))).all()))  # fmt: skip
        out["remote"] = "Remote, no country stated"
    elif dimension == "remote":
        out.update(REMOTE_LABELS)
    elif dimension == "salary_band":
        out.update(BAND_LABELS)
    elif dimension == "seniority":
        out.update({k: k.replace("_", " ").capitalize() for k in keys if k != UNKNOWN})
    elif dimension == "employer":
        ids = [uuid.UUID(k) for k in keys if _is_uuid(k)]
        out.update({str(i): n for i, n in session.execute(
            select(Company.id, Company.name).where(Company.id.in_(ids))).all()})  # fmt: skip
    elif dimension == "role":
        ids = [uuid.UUID(k) for k in keys if _is_uuid(k)]
        names = select(RoleFamily.id, RoleFamily.name).where(RoleFamily.id.in_(ids))
        out.update({str(i): n for i, n in session.execute(names).all()})
        out[UNKNOWN] = "No role family"
    else:
        out.update({k: k.capitalize() for k in keys if k != UNKNOWN})
    return out


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True
