"""Job search, saved, dismissed and seen jobs, and saved searches (M4.1; API-JOB-04,
06–11, API-SRCH-01..05; ADR-V2-005).

Search runs over every open job, with the signed-in user's match laid over it: a job the
user was never matched against still appears, with ``match`` null. Text search uses the
generated ``job.search_tsv`` (title weighted above description) and, for short queries
that full-text misses, a trigram similarity on the title. Every per-user read and write
is scoped with :func:`scope.mine`, because the personal edition connects as the tables'
owner and row-level security does not apply there.
"""

from __future__ import annotations

import base64
import json
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Float,
    Numeric,
    Select,
    and_,
    case,
    cast,
    exists,
    func,
    literal,
    literal_column,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import worth_look
from jobradar.application.compensation import latest_rate
from jobradar.application.dto import JobView
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.application.plans import PlanLimitError
from jobradar.application.runs import (
    LOCATION_GROUPS,
    _also_posted,
    _effective,
    _job_view,
    _my_application,
    _with_verdicts,
    effective_score,
)
from jobradar.domain import designation, salary_display, search_lens
from jobradar.domain import job_filter as jf
from jobradar.domain import matching as m
from jobradar.domain import taxonomy as tax
from jobradar.domain.contacts import posted_contacts
from jobradar.domain.search_lens import Lens
from jobradar.infrastructure.db.models import (
    Application,
    Company,
    Country,
    DedupeCandidate,
    Job,
    JobCompensation,
    JobEligibilityOverride,
    JobLocation,
    JobMatch,
    JobMatchScore,
    JobRoleMapping,
    JobSkill,
    SavedSearch,
    Skill,
    Source,
    SourceJobIdentity,
    SourceObservation,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

OPEN = ("open_verified", "open_unverified", "stale", "restricted")
DEFAULT_OPEN = ("open_verified", "open_unverified", "stale")
MAX_LIMIT = 100
MAX_SAVED_SEARCHES = 25
MAX_SEEN_BATCH = 200
TRIGRAM_MIN = 0.35
TITLE_SIMILAR = 0.6  # near spellings of a designation ("enginer"), not other roles
MAX_LISTING = 200
RUN_TOP = 5  # jobs shown when a saved search is run by hand
ALERT_MODES = ("none", "instant", "daily", "weekly")
CHANNELS = ("web", "telegram", "email")


@dataclass(frozen=True, slots=True)
class Page:
    items: list[dict[str, Any]]
    next_cursor: str | None
    applied_filters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Listing:
    """One page of the Jobs list, with how many jobs match in all."""

    items: list[JobView]
    total: int
    next_cursor: str | None
    applied_filters: dict[str, Any]


MAX_OFFSET = 5_000


def _cursor(offset: int) -> str:
    raw = json.dumps({"o": offset}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _uncursor(token: str | None) -> int:
    """Search results are ranked by expressions (text rank, rank score), so the cursor is
    an offset into the ranked list; a page may shift if jobs change between requests."""
    if not token:
        return 0
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        offset = json.loads(raw)["o"]
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        raise ValidationFailedError("the cursor is not valid; start again") from None
    if not isinstance(offset, int) or not 0 <= offset <= MAX_OFFSET:
        raise ValidationFailedError("the cursor is not valid; start again")
    return offset


def _num(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


class SearchService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        *,
        clock: Any = None,
        max_saved: int | None = MAX_SAVED_SEARCHES,
        match_source: str = "v1",
    ) -> None:
        self._new_match = match_source == "new"  # the score and verdict that lists show
        self._sessions = sessions
        self._max_saved = max_saved or MAX_SAVED_SEARCHES
        self._now = clock or (lambda: datetime.now(UTC))

    # ------------------------------------------------------------------ search

    def search(self, f: jf.JobFilter, *, limit: int = 25, cursor: str | None = None) -> Page:
        """API-JOB-04: open jobs matching ``f``, best first. With ``q`` the order is text
        rank, otherwise the user's rank score, then the newest."""
        limit = max(1, min(limit, MAX_LIMIT))
        offset = _uncursor(cursor)
        with self._sessions() as session:
            q, order = self._query(session, f)
            ids = list(
                session.scalars(
                    q.order_by(order.desc(), Job.first_seen_at.desc(), Job.id)
                    .offset(offset)
                    .limit(limit + 1)
                )
            )
            more = len(ids) > limit
            cards = _cards(session, ids[:limit])
        nxt = _cursor(offset + limit) if more and offset + limit <= MAX_OFFSET else None
        return Page(cards, nxt, f.to_json())

    def listing(
        self,
        f: jf.JobFilter,
        *,
        sort: str = "score",
        limit: int = 50,
        cursor: str | None = None,
        lens: Lens | None = None,
    ) -> Listing:
        """The Jobs screen's list (JR-P2-04): every filter on the server, best match or
        newest first, in the same shape and with the same score as every other list,
        unless ``lens`` (a saved search's focus and weights) scores them its own way."""
        if sort not in ("score", "recent"):
            raise ValidationFailedError("sort must be 'score' or 'recent'")
        limit = max(1, min(limit, MAX_LISTING))
        offset = _uncursor(cursor)
        with self._sessions() as session:
            matching = self._query(session, f, lens=lens)[0].cte("matching")
            total = session.scalar(select(func.count()).select_from(matching)) or 0
            elig, decided_by, salary = _effective(session, self._new_match)
            score, band = self._score(lens)
            order = (
                (score.desc().nulls_last(), Job.first_seen_at.desc(), Job.id)
                if sort == "score"
                else (Job.first_seen_at.desc(), Job.id)
            )
            rows = session.execute(
                _with_verdicts(
                    session,
                    select(
                        Job, Company.name, Application.status, elig, decided_by, salary, score, band
                    )
                    .join(Company, Company.id == Job.company_id)
                    .outerjoin(Application, _my_application(session))
                    .where(Job.id.in_(select(matching.c.id)))
                    .order_by(*order)
                    .offset(offset)
                    .limit(limit),
                    self._new_match,
                )
            ).all()
            ids = [r[0].id for r in rows]
            extra = _also_posted(session, ids)
            why = worth_look.reasons(session, ids) if f.worth_a_look else {}
        items = [
            replace(
                _job_view(job, company, status),
                also_posted=extra.get(job.id, 0),
                eligibility=verdict,
                eligibility_source=source,
                salary_status=pay,
                priority=None if points is None else float(points),
                band=band_name,
                worth_reasons=why.get(job.id, []),
            )
            for job, company, status, verdict, source, pay, points, band_name in rows
        ]
        more = offset + limit < total and offset + limit <= MAX_OFFSET
        return Listing(items, total, _cursor(offset + limit) if more else None, f.to_json())

    def worth_count(self) -> int:
        """How many jobs "Worth a look" holds that you have not acted on."""
        f = jf.JobFilter(worth_a_look=True, application_status=("untracked",))
        with self._sessions() as session:
            if scoped_user_id(session) is None or worth_look.limits(session) is None:
                return 0
            shown = self._query(session, f)[0].cte("shown")
            return session.scalar(select(func.count()).select_from(shown)) or 0

    def _score(self, lens: Lens | None) -> tuple[Any, Any]:
        """The score and band to show. A saved search with its own focus or weights
        re-weighs the stored parts of the match (domain/search_lens.py); parts the posting
        says nothing about count as half, exactly as in the match itself."""
        score, band = effective_score(self._new_match)
        if lens is None or not lens.reweighs or not self._new_match:
            return score, band
        parts: Any = literal(0.0)
        weights = lens.component_weights()
        for part, weight in weights.items():
            if part == "role_alignment" and lens.focus:  # every job shown is in the focus
                parts = parts + literal(weight)
                continue
            known = JobMatchScore.components[part].astext.cast(Float)
            parts = parts + literal(weight) * func.coalesce(known, m.UNKNOWN_RELEVANCE / 100)
        role_fit = 100 * parts / literal(sum(weights.values()))
        share = lens.relevance_share
        whole = func.round(
            cast(share * role_fit + (1 - share) * cast(JobMatch.preference_fit, Float), Numeric), 1
        )
        named = case((role_fit >= 80, "strong"), (role_fit >= 65, "good"),
                    (role_fit >= 50, "partial"), else_="weak")  # fmt: skip

        def of_match(value: Any) -> Any:
            return (
                select(value)
                .where(
                    JobMatchScore.user_id == JobMatch.user_id,
                    JobMatchScore.job_id == JobMatch.job_id,
                    JobMatchScore.scoring_version == JobMatch.scoring_version,
                    JobMatchScore.profile_version == JobMatch.profile_version,
                    JobMatchScore.prefs_revision == JobMatch.prefs_revision,
                )
                .correlate(JobMatch)
                .scalar_subquery()
            )

        return of_match(whole).label("match_score"), of_match(named).label("match_band")

    def options(self) -> dict[str, list[dict[str, Any]]]:
        """What the filter menus offer: values that open jobs you could apply to have,
        most common first, with how many jobs each would show."""
        with self._sessions() as session:
            shown = self._query(session, jf.JobFilter(include_dismissed=True))[0].cte("shown")
            ids = select(shown.c.id)
            n = func.count(func.distinct(Job.id))
            lower_type = func.lower(Job.employment_type)

            def top(value: Any, label: Any, query: Any, cap: int) -> list[dict[str, Any]]:
                rows = session.execute(
                    query.where(Job.id.in_(ids), value.is_not(None))
                    .group_by(value, label)
                    .order_by(n.desc(), label)
                    .limit(cap)
                ).all()
                return [{"value": v, "label": name, "count": int(c)} for v, name, c in rows]

            return {
                "country": top(
                    Country.code,
                    Country.name,
                    select(Country.code, Country.name, n)
                    .join(JobLocation, JobLocation.country_code == Country.code)
                    .join(Job, Job.id == JobLocation.job_id),
                    80,
                ),
                "city": top(
                    JobLocation.city,
                    JobLocation.city,
                    select(JobLocation.city, JobLocation.city, n).join(
                        Job, Job.id == JobLocation.job_id
                    ),
                    80,
                ),
                "skill": top(
                    Skill.slug,
                    Skill.name,
                    select(Skill.slug, Skill.name, n)
                    .join(JobSkill, JobSkill.skill_id == Skill.id)
                    .join(Job, Job.id == JobSkill.job_id),
                    120,
                ),
                "industry": top(
                    Company.industry,
                    Company.industry,
                    select(Company.industry, Company.industry, n).join(
                        Job, Job.company_id == Company.id
                    ),
                    60,
                ),
                "employment_type": top(
                    lower_type,
                    lower_type,
                    select(lower_type, lower_type, n).select_from(Job),
                    20,
                ),
            }

    def _query(
        self,
        session: Session,
        f: jf.JobFilter,
        *,
        matched_only: bool = False,
        lens: Lens | None = None,
    ) -> tuple[Select[Any], Any]:
        """Job ids passing ``f``, and the default order. ``matched_only`` (the feed) keeps
        jobs the user was scored against."""
        uid = scoped_user_id(session)
        match_on = and_(JobMatch.job_id == Job.id, mine(session, JobMatch.user_id))
        q: Select[Any] = (
            (select(Job.id).join(JobMatch, match_on).where(JobMatch.scoring_version != "none"))
            if matched_only
            else select(Job.id).outerjoin(JobMatch, match_on)
        )
        q = q.where(Job.is_fixture.is_(False), Job.merged_into_id.is_(None)).where(
            Job.lifecycle_status.in_(f.lifecycle or DEFAULT_OPEN)
        )
        q = q.outerjoin(
            JobEligibilityOverride,
            and_(
                JobEligibilityOverride.job_id == Job.id,
                mine(session, JobEligibilityOverride.user_id),
            ),
        )
        order: Any = func.coalesce(JobMatch.rank_score, 0)
        if f.q:
            tsq = func.websearch_to_tsquery(literal_column("'english'::regconfig"), f.q)
            similar = func.similarity(Job.normalized_title, f.q.lower())
            employer = exists().where(
                Company.id == Job.company_id,
                func.lower(Company.name).contains(f.q.lower(), autoescape=True),
            )
            q = q.where(or_(Job.search_tsv.op("@@")(tsq), similar >= TRIGRAM_MIN, employer))
            order = func.ts_rank_cd(Job.search_tsv, tsq) + similar
        if not f.include_dismissed:
            q = q.where(or_(JobMatch.user_state.is_(None), JobMatch.user_state != "dismissed"))
        if f.eligibility:  # as lists show it: your verdict, the matching, the old evaluator
            q = q.where(_effective(session, self._new_match)[0].in_(f.eligibility))
        elif uid is not None:
            # "ineligible" is hidden unless asked for; your own verdict wins
            verdict = JobEligibilityOverride.verdict
            q = q.where(
                or_(
                    verdict == "eligible",
                    and_(
                        verdict.is_(None),
                        or_(JobMatch.eligibility.is_(None), JobMatch.eligibility != "ineligible"),
                    ),
                )
            )
        if f.score_min is not None:
            q = q.where(self._score(lens)[0] >= f.score_min)
        if lens is not None and lens.focus:
            q = q.where(_in_families(search_lens.families_in(lens.focus)))
        if f.worth_a_look:
            verdict_now, _source, salary = _effective(session, self._new_match)
            q = q.where(
                worth_look.clause(
                    session,
                    eligibility=verdict_now,
                    salary_status=salary,
                    score=self._score(lens)[0],
                )
            )
        if f.title:
            q = q.where(or_(*(_title_clause(t, exact=f.title_exact) for t in f.title)))
        q = _more_filters(session, q, f)
        if f.geo_eligibility:
            q = q.where(JobMatch.geo_eligibility.in_(f.geo_eligibility))
        if f.band:
            q = q.where(JobMatch.band.in_(f.band))
        if f.relevance_min is not None:
            q = q.where(JobMatch.relevance >= f.relevance_min)
        if f.salary_status:
            q = q.where(JobMatch.salary_status.in_(f.salary_status))
        if f.section and f.section != "all":
            sid = uuid.UUID(f.section)
            q = q.where(
                exists().where(
                    JobRoleMapping.job_id == Job.id, JobRoleMapping.role_family_id == sid
                )
            )
        if f.arrangement:
            q = q.where(Job.work_arrangement.in_(f.arrangement))
        if f.remote_scope:
            q = q.where(Job.remote_scope.in_(f.remote_scope))
        if f.seniority:
            q = q.where(Job.seniority.in_(f.seniority))
        if f.employment_type:
            q = q.where(func.lower(Job.employment_type).in_([e.lower() for e in f.employment_type]))
        if f.employer_id:
            q = q.where(Job.company_id.in_([uuid.UUID(e) for e in f.employer_id]))
        if f.industry:
            q = q.where(
                exists().where(
                    Company.id == Job.company_id,
                    func.lower(Company.industry).in_([i.lower() for i in f.industry]),
                )
            )
        if f.country:
            q = q.where(
                exists().where(
                    JobLocation.job_id == Job.id, JobLocation.country_code.in_(f.country)
                )
            )
        if f.city:
            q = q.where(
                exists().where(
                    JobLocation.job_id == Job.id,
                    func.lower(JobLocation.city).in_([c.lower() for c in f.city]),
                )
            )
        if f.skill:
            q = q.where(
                exists().where(
                    JobSkill.job_id == Job.id,
                    JobSkill.skill_id == Skill.id,
                    Skill.slug.in_(f.skill),
                )
            )
        if f.salary_usd_min is not None or f.salary_usd_max is not None:
            pay = [JobCompensation.job_id == Job.id, JobCompensation.usd_annual_max.is_not(None)]
            if f.salary_usd_min is not None:
                pay.append(JobCompensation.usd_annual_max >= f.salary_usd_min)
            if f.salary_usd_max is not None:
                pay.append(JobCompensation.usd_annual_min <= f.salary_usd_max)
            q = q.where(exists().where(*pay))
        now = self._now()
        if f.posted_within_days is not None:
            since = now - timedelta(days=f.posted_within_days)
            q = q.where(func.coalesce(Job.posted_at, Job.first_seen_at) >= since)
        if f.first_seen_after is not None:
            q = q.where(Job.first_seen_at > f.first_seen_after)
        if f.verified_within_days is not None:
            q = q.where(Job.verification_checked_at >= now - timedelta(days=f.verified_within_days))
        return q, order

    # ----------------------------------------------------------- job states

    def set_state(self, job_id: str, state: str, *, reason: str | None = None) -> dict[str, Any]:
        """API-JOB-06..09: save, unsave, dismiss, undismiss. Unsave and undismiss return
        the job to "seen". Creates the user's match row when the job was never matched."""
        if state not in ("saved", "dismissed", "seen"):
            raise ValidationFailedError("unknown state")
        jid = _job_id(job_id)
        now = self._now()
        with transaction(self._sessions) as session:
            uid = _user(session)
            if session.scalar(select(Job.id).where(Job.id == jid)) is None:
                raise NotFoundError("No such job.")
            values: dict[str, Any] = {"user_state": state}
            if state == "dismissed":
                values["dismissed_at"] = now
            else:
                values["dismissed_at"] = None
            values["seen_at"] = func.coalesce(JobMatch.seen_at, now)
            session.execute(
                pg_insert(JobMatch)
                .values(
                    user_id=uid,
                    job_id=jid,
                    user_state=state,
                    seen_at=now,
                    dismissed_at=values["dismissed_at"],
                )
                .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values)
            )
        return {"job_id": str(jid), "user_state": state}

    def clear_state(self, job_id: str, state: str) -> dict[str, Any]:
        """DELETE save/dismiss: only undoes ``state`` if it is the current one."""
        jid = _job_id(job_id)
        with transaction(self._sessions) as session:
            row = session.scalar(
                select(JobMatch).where(JobMatch.job_id == jid, mine(session, JobMatch.user_id))
            )
            if row is not None and row.user_state == state:
                row.user_state = "seen"
                row.dismissed_at = None
            current = row.user_state if row is not None else "new"
        return {"job_id": str(jid), "user_state": current}

    def mark_seen(self, job_ids: list[str]) -> int:
        """API-JOB-10: mark up to 200 jobs seen; saved and dismissed stay as they are."""
        if len(job_ids) > MAX_SEEN_BATCH:
            raise ValidationFailedError(f"at most {MAX_SEEN_BATCH} jobs at a time")
        ids = list(dict.fromkeys(_job_id(j) for j in job_ids))
        if not ids:
            return 0
        with transaction(self._sessions) as session:
            uid = _user(session)
            result = session.execute(
                update(JobMatch)
                .where(
                    JobMatch.user_id == uid, JobMatch.job_id.in_(ids), JobMatch.user_state == "new"
                )
                .values(user_state="seen", seen_at=self._now())
            )
            return int(getattr(result, "rowcount", 0) or 0)

    def saved_jobs(self, *, limit: int = 50, cursor: str | None = None) -> Page:
        """API-JOB-11: saved jobs, closed ones included and labelled by lifecycle."""
        limit = max(1, min(limit, MAX_LIMIT))
        offset = _uncursor(cursor)
        with self._sessions() as session:
            ids = list(
                session.scalars(
                    select(Job.id)
                    .join(JobMatch, JobMatch.job_id == Job.id)
                    .where(mine(session, JobMatch.user_id), JobMatch.user_state == "saved")
                    .order_by(Job.first_seen_at.desc(), Job.id)
                    .offset(offset)
                    .limit(limit + 1)
                )
            )
            more = len(ids) > limit
            cards = _cards(session, ids[:limit])
        nxt = _cursor(offset + limit) if more and offset + limit <= MAX_OFFSET else None
        return Page(cards, nxt, {})

    # ------------------------------------------------------------- postings

    def detail(self, job_id: str) -> dict[str, Any]:
        """API-JOB-05 (PRD-UX-016): the fixed header (the card) plus what the tabs
        show: the description, every pay component through the shared salary
        formatter, required skills and this user's application status."""
        jid = _job_id(job_id)
        with self._sessions() as session:
            job = session.get(Job, jid)
            if job is None:
                raise NotFoundError("No such job.")
            card = _cards(session, [jid])[0]
            pay = [
                salary_display.describe(
                    salary_display.Pay(
                        component=c.component,
                        amount_min=c.amount_min,
                        amount_max=c.amount_max,
                        currency=c.currency,
                        period=c.period,
                        disclosure_type=c.disclosure_type,
                        usd_annual_min=c.usd_annual_min,
                        usd_annual_max=c.usd_annual_max,
                        fx_rate=c.fx_rate,
                        fx_as_of=c.fx_as_of,
                        fx_source=c.fx_source,
                    )
                )
                for c in session.scalars(
                    select(JobCompensation)
                    .where(JobCompensation.job_id == jid)
                    .order_by(JobCompensation.component != "base", JobCompensation.component)
                )
            ] or [salary_display.describe(None)]
            rank = {"required": 0, "preferred": 1, "mentioned": 2}
            skills = sorted(
                (
                    {"slug": slug, "name": name, "importance": importance}
                    for slug, name, importance in session.execute(
                        select(Skill.slug, Skill.name, JobSkill.importance)
                        .join(Skill, Skill.id == JobSkill.skill_id)
                        .where(JobSkill.job_id == jid)
                    ).all()
                ),
                key=lambda k: (rank.get(k["importance"], 3), k["name"]),
            )
            app = session.scalar(
                select(Application).where(
                    Application.job_id == jid, mine(session, Application.user_id)
                )
            )
        return {
            **card,
            "description": job.description_text,
            # Application emails the posting itself publishes (never guessed or looked up).
            "contacts": [
                {"email": c.email, "kind": c.kind}
                for c in posted_contacts(job.description_text, job.apply_url)
            ],
            "pay": pay,
            "skills": skills,
            "application": None
            if app is None
            else {
                "id": str(app.id),
                "status": app.status,
                "status_changed_at": app.status_changed_at,
            },
        }

    def postings(self, job_id: str) -> dict[str, Any]:
        """EB-074 (DEDUPLICATION §6): every posting merged into this job by a
        deterministic key, and the pending possible duplicates with their reason."""
        jid = _job_id(job_id)
        with self._sessions() as session:
            job = session.get(Job, jid)
            if job is None:
                raise NotFoundError("No such job.")
            latest = (
                select(
                    SourceObservation.source_key,
                    SourceObservation.source_job_id,
                    SourceObservation.url,
                    SourceObservation.fields,
                    SourceObservation.last_seen_at,
                    func.row_number()
                    .over(
                        partition_by=(
                            SourceObservation.source_key,
                            SourceObservation.source_job_id,
                        ),
                        order_by=SourceObservation.last_seen_at.desc(),
                    )
                    .label("n"),
                )
                .where(SourceObservation.job_id == jid)
                .subquery()
            )
            rows = session.execute(
                select(
                    SourceJobIdentity.source_key,
                    SourceJobIdentity.source_job_id,
                    SourceJobIdentity.first_seen_at,
                    Source.display_name,
                    latest.c.url,
                    latest.c.fields,
                    latest.c.last_seen_at,
                )
                .outerjoin(Source, Source.key == SourceJobIdentity.source_key)
                .outerjoin(
                    latest,
                    and_(
                        latest.c.source_key == SourceJobIdentity.source_key,
                        latest.c.source_job_id == SourceJobIdentity.source_job_id,
                        latest.c.n == 1,
                    ),
                )
                .where(SourceJobIdentity.job_id == jid)
                .order_by(SourceJobIdentity.first_seen_at)
            ).all()
            items = []
            for key, _sid, first, name, url, fields, last in rows:
                place = (fields or {}).get("locations") or (fields or {}).get("location")
                if isinstance(place, list):
                    place = ", ".join(str(p) for p in place[:3])
                items.append(
                    {
                        "source": key,
                        "source_name": name or key,
                        "url": url or job.canonical_url,
                        "location_as_posted": place or None,
                        "first_seen_at": first,
                        "last_seen_at": last,
                    }
                )
            pairs = (
                session.execute(
                    select(DedupeCandidate).where(
                        DedupeCandidate.status == "pending",
                        or_(DedupeCandidate.job_a == jid, DedupeCandidate.job_b == jid),
                    )
                )
                .scalars()
                .all()
            )
            others = {(p.job_b if p.job_a == jid else p.job_a): p for p in pairs}
            cards = _cards(session, list(others))
        possible = []
        for card in cards:
            p = others[uuid.UUID(card["job_id"])]
            same_place = bool((p.signals or {}).get("location_overlap"))
            possible.append(
                {
                    **card,
                    "similarity": float(p.similarity),
                    "reason": "Same company and title, "
                    + ("same place" if same_place else "a different place"),
                }
            )
        return {
            "job_id": str(jid),
            "postings": items,
            "also_posted": max(0, len(items) - 1),
            "possible_duplicates": possible,
            "note": "Possible duplicates are not merged. Each keeps its own card until reviewed.",
        }

    # --------------------------------------------------------- saved searches

    def saved_searches(self) -> list[dict[str, Any]]:
        with self._sessions() as session:
            rows = session.scalars(
                select(SavedSearch)
                .where(mine(session, SavedSearch.user_id))
                .order_by(SavedSearch.is_default.desc(), SavedSearch.name)
            ).all()
            return [_saved(r) for r in rows]

    def saved_search(self, search_id: str) -> dict[str, Any]:
        with self._sessions() as session:
            return _saved(self._own(session, search_id))

    def create_saved_search(self, body: dict[str, Any]) -> dict[str, Any]:
        clean = _clean_saved(body, partial=False)
        with transaction(self._sessions) as session:
            uid = _user(session)
            count = session.scalar(
                select(func.count()).select_from(SavedSearch).where(SavedSearch.user_id == uid)
            )
            if (count or 0) >= self._max_saved:
                raise PlanLimitError(f"You can keep {self._max_saved} saved searches.")
            if clean.get("is_default"):
                _clear_default(session, uid)
            row = SavedSearch(user_id=uid, **clean)
            session.add(row)
            try:
                session.flush()
            except IntegrityError:
                raise ConflictError("A saved search with that name exists.") from None
            return _saved(row)

    def update_saved_search(self, search_id: str, body: dict[str, Any]) -> dict[str, Any]:
        clean = _clean_saved(body, partial=True)
        with transaction(self._sessions) as session:
            row = self._own(session, search_id)
            if clean.get("is_default"):
                _clear_default(session, row.user_id, keep=row.id)
            if row.paused and clean.get("paused") is False:
                row.last_alert_at = self._now()  # resume from now, not with the backlog
            for k, v in clean.items():
                setattr(row, k, v)
            row.updated_at = self._now()
            try:
                session.flush()
            except IntegrityError:
                raise ConflictError("A saved search with that name exists.") from None
            return _saved(row)

    def delete_saved_search(self, search_id: str) -> None:
        with transaction(self._sessions) as session:
            row = self._own(session, search_id)
            session.delete(row)

    def lens(self, search_id: str) -> Lens:
        with self._sessions() as session:
            return lens_of(self._own(session, search_id))

    def duplicate_saved_search(self, search_id: str) -> dict[str, Any]:
        """A copy to change. Its alerts start switched off, so nothing is sent twice."""
        with self._sessions() as session:
            row = self._own(session, search_id)
            body = {
                "filters": row.filters, "grouping": row.grouping, "min_band": row.min_band,
                "channels": list(row.channels or []), "role_focus": list(row.role_focus or []),
                "weights": row.weights, "min_score": row.min_score,
            }  # fmt: skip
            taken = set(
                session.scalars(select(SavedSearch.name).where(SavedSearch.user_id == row.user_id))
            )
            base = row.name[:70]
        n = 1
        while (name := f"{base} (copy)" if n == 1 else f"{base} (copy {n})") in taken:
            n += 1
        return self.create_saved_search({**body, "name": name})

    def run_saved_search(self, search_id: str) -> dict[str, Any]:
        """Run one search now against the jobs already collected."""
        with transaction(self._sessions) as session:
            row = self._own(session, search_id)
            since, now = row.last_run_at or row.created_at, self._now()
            row.last_run_at = now
            f, lens, saved = _filters_of(row), lens_of(row), _saved(row)
        found = self.listing(f, limit=RUN_TOP, lens=lens)
        fresh = self.listing(replace(f, first_seen_after=since), limit=1, lens=lens)
        return {"saved_search": saved, "total": found.total, "new": fresh.total, "since": since,
                "jobs": found.items}  # fmt: skip

    def _own(self, session: Session, search_id: str) -> SavedSearch:
        try:
            sid = uuid.UUID(search_id)
        except ValueError:
            raise NotFoundError("No such saved search.") from None
        row = session.scalar(
            select(SavedSearch).where(SavedSearch.id == sid, mine(session, SavedSearch.user_id))
        )
        if row is None:
            raise NotFoundError("No such saved search.")
        return row


# ---------------------------------------------------------------- filters


def lens_of(row: SavedSearch) -> Lens:
    return Lens(tuple(row.role_focus or ()), dict(row.weights or {}))


def _filters_of(row: SavedSearch) -> jf.JobFilter:
    try:
        return jf.parse(row.filters or {})
    except jf.FilterError as exc:  # a filter this version no longer knows
        raise ValidationFailedError(f"“{row.name}” needs an update: {exc}") from None


def _in_families(slugs: list[str]) -> ColumnElement[bool]:
    return exists().where(
        JobRoleMapping.job_id == Job.id,
        JobRoleMapping.role_family_id.in_([tax.entity_id("family", s) for s in slugs]),
        JobRoleMapping.confidence >= designation.MIN_CONFIDENCE,
    )


def _title_clause(text: str, *, exact: bool) -> ColumnElement[bool]:
    """Jobs with this designation. ``exact``: the title says these words in this order.
    Otherwise also titles of the same role family, and near spellings, at a close level."""
    d = designation.parse(text)
    padded = literal(" ") + Job.normalized_title + literal(" ")
    if exact:
        return padded.contains(f" {d.phrase} ", autoescape=True)
    kinds: list[ColumnElement[bool]] = [
        padded.contains(f" {d.core} ", autoescape=True),
        func.similarity(Job.normalized_title, d.phrase) >= TITLE_SIMILAR,
    ]
    if d.families:
        kinds.append(_in_families(list(d.families)))
    clause = or_(*kinds)
    if not d.job_levels:
        return clause
    levels: list[ColumnElement[bool]] = [
        Job.seniority.in_([*d.job_levels, "unknown"]),
        padded.contains(f" {d.phrase} ", autoescape=True),
    ]
    if d.unlevelled_from is not None:
        levels.append(and_(Job.seniority == "mid", Job.experience_min >= d.unlevelled_from))
    return and_(clause, or_(*levels))


def _more_filters(session: Session, q: Select[Any], f: jf.JobFilter) -> Select[Any]:
    if f.experience_min is not None or f.experience_max is not None or f.experience_stated:
        stated = or_(Job.experience_min.is_not(None), Job.experience_max.is_not(None))
        # The two ranges overlap; a job asking "5+" has no upper end.
        overlap: list[ColumnElement[bool]] = [stated]
        if f.experience_max is not None:
            overlap.append(func.coalesce(Job.experience_min, 0) <= f.experience_max)
        if f.experience_min is not None:
            overlap.append(
                or_(Job.experience_max.is_(None), Job.experience_max >= f.experience_min)
            )
        q = q.where(and_(*overlap) if f.experience_stated else or_(~stated, and_(*overlap)))
    if f.application_status:
        named = [s for s in f.application_status if s != "untracked"]
        status = select(Application.status).where(_my_application(session)).scalar_subquery()
        clauses: list[ColumnElement[bool]] = [status.in_(named)] if named else []
        if "untracked" in f.application_status:
            clauses.append(func.coalesce(status, "new") == "new")
        q = q.where(or_(*clauses))
    if f.company_tier:
        tiers = [int(t) for t in f.company_tier if t != "unknown"]
        which: list[ColumnElement[bool]] = [Company.tier.in_(tiers)] if tiers else []
        if "unknown" in f.company_tier:
            which.append(Company.tier.is_(None))
        q = q.where(exists().where(Company.id == Job.company_id, or_(*which)))
    if f.location_fit:
        places = [t for k in f.location_fit if k != "unknown" for t in LOCATION_GROUPS[k]]
        fits: list[ColumnElement[bool]] = [Job.location_tier.in_(places)] if places else []
        if "unknown" in f.location_fit:
            fits.append(Job.location_tier.is_(None))
        q = q.where(or_(*fits))
    if f.source:
        q = q.where(Job.sources.overlap(list(f.source)))
    if f.salary_min is not None and f.salary_currency is not None:
        # Pay in the same currency is compared as posted; other currencies through USD at
        # the newest stored rate. Without a rate only the same currency can be compared.
        same = and_(
            JobCompensation.currency == f.salary_currency,
            JobCompensation.annual_max >= f.salary_min,
        )
        rate = latest_rate(session, f.salary_currency)
        pay = same
        if rate is not None and rate.rate > 0:
            pay = or_(
                same,
                and_(
                    JobCompensation.currency != f.salary_currency,
                    JobCompensation.usd_annual_max >= Decimal(f.salary_min) / rate.rate,
                ),
            )
        q = q.where(exists().where(JobCompensation.job_id == Job.id, pay))
    return q


# ---------------------------------------------------------------- helpers


def _job_id(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        raise NotFoundError("No such job.") from None


def _user(session: Session) -> uuid.UUID:
    uid = scoped_user_id(session)
    if uid is None:
        raise ValidationFailedError("sign in first")
    return uid


def _clear_default(session: Session, uid: uuid.UUID, keep: uuid.UUID | None = None) -> None:
    q = update(SavedSearch).where(SavedSearch.user_id == uid, SavedSearch.is_default)
    if keep is not None:
        q = q.where(SavedSearch.id != keep)
    session.execute(q.values(is_default=False))
    session.flush()


def _clean_saved(body: dict[str, Any], *, partial: bool) -> dict[str, Any]:
    allowed = {"name", "filters", "grouping", "alert_mode", "min_band", "channels", "is_default",
               "paused", "role_focus", "weights", "min_score"}  # fmt: skip
    unknown = set(body) - allowed
    if unknown:
        raise ValidationFailedError(f"unknown fields: {', '.join(sorted(unknown))}")
    out: dict[str, Any] = {}
    if "name" in body or not partial:
        name = " ".join(str(body.get("name") or "").split())
        if not 1 <= len(name) <= 80:
            raise ValidationFailedError("name: 1 to 80 characters")
        out["name"] = name
    if "filters" in body or not partial:
        raw = body.get("filters") or {}
        if not isinstance(raw, dict):
            raise ValidationFailedError("filters: an object")
        try:
            out["filters"] = jf.parse(raw).to_json()
        except jf.FilterError as exc:
            raise ValidationFailedError(f"filters: {exc}") from None
    if "grouping" in body:
        g = body.get("grouping") or {}
        if not isinstance(g, dict) or set(g) - {"group_by", "then_by"}:
            raise ValidationFailedError("grouping: group_by and then_by only")
        for key in ("group_by", "then_by"):
            if key in g and g[key] not in jf.GROUP_BY:
                raise ValidationFailedError(f"grouping.{key}: not one of {', '.join(jf.GROUP_BY)}")
        out["grouping"] = {k: v for k, v in g.items() if v}
    if "alert_mode" in body:
        if body["alert_mode"] not in ALERT_MODES:
            raise ValidationFailedError(f"alert_mode: not one of {', '.join(ALERT_MODES)}")
        out["alert_mode"] = body["alert_mode"]
    if "min_band" in body:
        if body["min_band"] is not None and body["min_band"] not in jf.BANDS:
            raise ValidationFailedError(f"min_band: not one of {', '.join(jf.BANDS)}")
        out["min_band"] = body["min_band"]
    if "channels" in body:
        ch = body["channels"]
        if not isinstance(ch, list) or any(c not in CHANNELS for c in ch):
            raise ValidationFailedError(f"channels: any of {', '.join(CHANNELS)}")
        out["channels"] = list(dict.fromkeys(ch))
    if "is_default" in body:
        if not isinstance(body["is_default"], bool):
            raise ValidationFailedError("is_default: true or false")
        out["is_default"] = body["is_default"]
    if "paused" in body:
        if not isinstance(body["paused"], bool):
            raise ValidationFailedError("paused: true or false")
        out["paused"] = body["paused"]
    try:
        if "role_focus" in body:
            out["role_focus"] = search_lens.clean_focus(body["role_focus"])
        if "weights" in body:
            out["weights"] = search_lens.clean_weights(body["weights"])
    except search_lens.LensError as exc:
        raise ValidationFailedError(str(exc)) from None
    if "min_score" in body:
        low = body["min_score"]
        if low is not None and (
            not isinstance(low, int) or isinstance(low, bool) or not 0 <= low <= 100
        ):
            raise ValidationFailedError("min_score: a whole number 0 to 100")
        out["min_score"] = low
    return out


def _saved(r: SavedSearch) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "name": r.name,
        "filters": r.filters,
        "grouping": r.grouping,
        "alert_mode": r.alert_mode,
        "min_band": r.min_band,
        "channels": list(r.channels or []),
        "is_default": r.is_default,
        "paused": r.paused,
        "role_focus": list(r.role_focus or []),
        "weights": dict(r.weights or {}),
        "min_score": r.min_score,
        "last_run_at": r.last_run_at,
        "created_at": r.created_at,
        "updated_at": r.updated_at,
    }


def _cards(session: Session, ids: list[uuid.UUID]) -> list[dict[str, Any]]:
    """JobCards (API_SPECIFICATION §2) for ``ids``, in that order."""
    if not ids:
        return []
    jobs = {
        j.id: (j, name)
        for j, name in session.execute(
            select(Job, Company.name)
            .join(Company, Company.id == Job.company_id)
            .where(Job.id.in_(ids))
        ).all()
    }
    matches = {
        m.job_id: m
        for m in session.scalars(
            select(JobMatch).where(JobMatch.job_id.in_(ids), mine(session, JobMatch.user_id))
        )
    }
    places: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for loc in session.scalars(
        select(JobLocation).where(JobLocation.job_id.in_(ids)).order_by(JobLocation.id)
    ):
        places.setdefault(loc.job_id, []).append(
            {"country_code": loc.country_code, "city": loc.city, "kind": loc.kind}
        )
    postings = dict(
        session.execute(
            select(SourceJobIdentity.job_id, func.count())
            .where(SourceJobIdentity.job_id.in_(ids))
            .group_by(SourceJobIdentity.job_id)
        ).all()
    )
    possible: dict[uuid.UUID, int] = {}
    for a, b in session.execute(
        select(DedupeCandidate.job_a, DedupeCandidate.job_b).where(
            DedupeCandidate.status == "pending",
            or_(DedupeCandidate.job_a.in_(ids), DedupeCandidate.job_b.in_(ids)),
        )
    ):
        for jid in (a, b):
            possible[jid] = possible.get(jid, 0) + 1
    pay: dict[uuid.UUID, JobCompensation] = {}
    for c in session.scalars(
        select(JobCompensation)
        .where(JobCompensation.job_id.in_(ids))
        .order_by(JobCompensation.job_id, (JobCompensation.component != "base"))
    ):
        pay.setdefault(c.job_id, c)
    out = []
    for jid in ids:
        if jid not in jobs:
            continue
        job, employer = jobs[jid]
        m = matches.get(jid)
        comp = pay.get(jid)
        out.append(
            {
                "job_id": str(job.id),
                "title": job.title,
                "employer": {"id": str(job.company_id), "name": employer},
                "locations": places.get(jid, [])[:5],
                "work_arrangement": job.work_arrangement,
                "remote_scope": job.remote_scope,
                "seniority": job.seniority,
                "employment_type": job.employment_type,
                "posted_at": job.posted_at,
                "posted_at_kind": job.posted_at_kind,
                "first_seen_at": job.first_seen_at,
                "lifecycle_status": job.lifecycle_status,
                "merged_into_id": str(job.merged_into_id) if job.merged_into_id else None,
                "url": job.apply_url or job.canonical_url,
                "salary": None
                if comp is None
                else {
                    "component": comp.component,
                    "min": _num(comp.amount_min),
                    "max": _num(comp.amount_max),
                    "currency": comp.currency,
                    "period": comp.period,
                    "usd_annual_min": _num(comp.usd_annual_min),
                    "usd_annual_max": _num(comp.usd_annual_max),
                },
                "match": None
                if m is None or m.scoring_version == "none"
                else {
                    "band": m.band,
                    "rank_score": _num(m.rank_score),
                    "relevance": _num(m.relevance),
                    "eligibility": m.eligibility,
                    "geo_eligibility": m.geo_eligibility,
                    "salary_status": m.salary_status,
                },
                "user_state": m.user_state if m is not None else "new",
                "also_posted": max(0, int(postings.get(jid, 1)) - 1),
                "possible_duplicates": possible.get(jid, 0),
            }
        )
    return out
