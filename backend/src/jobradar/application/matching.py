"""Per-user matching on the stored facts, kept beside the v1 scores (M3.4b; EB-036).

``MatchService.run`` evaluates the scope's user against the open jobs with
``domain.matching`` and writes ``job_match_score`` rows: one per job and set of versions
(scoring, profile, preferences), updated in place only when a value changed
(JOB_MATCHING_ENGINE §4). Since the switch-over (M3.4d, ``JR_MATCH_SOURCE=new``) each
run also writes its results into ``job_match``, which the lists show; with
``JR_MATCH_SOURCE=v1`` the v1 evaluation keeps writing it instead.

``compare`` sets the two side by side for the owner: eligibility and band agreement,
the overlap of the top of each ranking, and the rank correlation of v1 fitness with
the new relevance. Each comparison can be appended to ``<data>/shadow/match_compare.jsonl``.

Every query on user tables names the user (``scope.mine``): the personal edition's
connection owns the tables, so row-level security does not filter it.
"""

from __future__ import annotations

import json
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.compensation import latest_rate
from jobradar.application.tasks import TaskQueue
from jobradar.domain import career
from jobradar.domain import match as vocab
from jobradar.domain import matching as m
from jobradar.domain import taxonomy as tax
from jobradar.domain.lifecycle import SHOWN
from jobradar.domain.remote_evidence import remote_evidence
from jobradar.infrastructure.db.models import (
    CandidateProfile,
    CandidateRole,
    CandidateSkill,
    Company,
    Country,
    Job,
    JobCompensation,
    JobLocation,
    JobMatch,
    JobMatchScore,
    JobRemoteEligibility,
    JobRoleMapping,
    JobScore,
    JobSkill,
    PreferenceRevision,
    UserEmployerPreference,
    UserLocationPreference,
    UserSearchPreference,
)
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

BATCH = 500
RESCORE = "match.user_rescore"
JOBS = "match.jobs"
QUEUE = "match"
DEBOUNCE = timedelta(seconds=60)  # JOB_MATCHING_ENGINE §4: coalesce bursts of edits
TOP = 50
SHOWN_VALUES = tuple(str(s) for s in SHOWN)


@dataclass(slots=True)
class RunResult:
    jobs: int = 0
    written: int = 0  # new or changed rows
    eligibility: dict[str, int] = field(default_factory=dict)
    bands: dict[str, int] = field(default_factory=dict)


@dataclass(slots=True)
class MatchComparison:
    at: datetime
    jobs: int
    eligibility: dict[str, int] = field(default_factory=dict)  # "v1 → m2": jobs
    bands: dict[str, int] = field(default_factory=dict)
    eligibility_agreement: float | None = None
    band_agreement: float | None = None
    top_overlap: float | None = None  # share of v1's top TOP also in m2's top TOP
    spearman: float | None = None  # v1 fitness vs m2 relevance, where both are known

    def to_json(self) -> dict[str, Any]:
        data = asdict(self)
        data["at"] = self.at.isoformat()
        return data


class MatchService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        data_dir: Path,
        *,
        taxonomy: Callable[[], tax.Taxonomy] = tax.load,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        publish: bool = False,
        priority_step: float = 0.0,
        require_family: bool = False,
        family_gate: bool = False,
        max_required_years: float | None = None,
    ) -> None:
        self._sessions = sessions
        self._priority_step = priority_step  # JR_ROLE_PRIORITY_STEP (0: priorities ignored)
        self._require_family = require_family  # JR_REQUIRE_ROLE_FAMILY
        self._family_gate = family_gate  # JR_ROLE_FAMILY_GATE
        self._max_required_years = max_required_years  # JR_EXPERIENCE_MAX_YEARS
        # M3.4d: also write each result into ``job_match``, which the lists show.
        self._publish = publish
        self._log = data_dir / "shadow" / "match_compare.jsonl"
        self._taxonomy = taxonomy
        self._now = now
        self._queue = TaskQueue(sessions)

    # --------------------------------------------------------------- triggers

    def request_rescore_in(self, session: Session) -> None:
        """Queue a rescore of the scope's user in the caller's transaction.

        One open task per user (the key), starting a minute later, so a burst of edits
        to the profile, role families or preferences becomes one rescore.
        """
        uid = scoped_user_id(session)
        if uid is None:
            return
        self._queue.enqueue_in(
            session, QUEUE, RESCORE, {}, user_id=uid, idempotency_key=f"rescore:{uid}",
            run_after=self._now() + DEBOUNCE, max_attempts=3,
        )  # fmt: skip

    def request_rescore(self) -> None:
        with transaction(self._sessions) as session:
            self.request_rescore_in(session)

    def candidates(self, job_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[uuid.UUID]]:
        """Users worth matching against these jobs (``match_candidates``, §3)."""
        out: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        if not job_ids:
            return out
        with self._sessions() as session, session.begin():
            rows = session.execute(
                text("SELECT user_id, job_id FROM match_candidates(CAST(:ids AS uuid[]))"),
                {"ids": [str(j) for j in job_ids]},
            ).all()
        for user_id, job_id in rows:
            out[user_id].append(job_id)
        return dict(out)

    def enqueue_jobs(self, job_ids: list[uuid.UUID]) -> int:
        """Queue matching of new or changed jobs for each candidate user. Returns tasks."""
        tasks = 0
        with transaction(self._sessions) as session:
            for uid, jobs in self.candidates(job_ids).items():
                for start in range(0, len(jobs), BATCH):
                    chunk = sorted(str(j) for j in jobs[start : start + BATCH])
                    self._queue.enqueue_in(session, QUEUE, JOBS, {"job_ids": chunk},
                                           user_id=uid, max_attempts=3)  # fmt: skip
                    tasks += 1
        return tasks

    # -------------------------------------------------------------------- run

    def run(self, job_ids: Iterable[uuid.UUID] | None = None) -> RunResult:
        """Evaluate the scope's user against open jobs (all, or the given ones)."""
        t = self._taxonomy()
        result = RunResult()
        elig: Counter[str] = Counter()
        bands: Counter[str] = Counter()
        with self._sessions() as session, session.begin():
            uid = scoped_user_id(session)
            if uid is None:
                return result
            candidate = self._candidate(session, uid, t)
            wants = self._wants(session, uid)
            query = select(Job.id).where(Job.lifecycle_status.in_(SHOWN_VALUES))
            if job_ids is not None:
                query = query.where(Job.id.in_(list(job_ids)))
            ids = list(session.scalars(query.order_by(Job.id)))
        for start in range(0, len(ids), BATCH):
            chunk = ids[start : start + BATCH]
            with self._sessions() as session, session.begin():
                postings = self._postings(session, chunk, t)
                now = self._now()
                rows = []
                shown: list[dict[str, Any]] = []
                for job_id, posting in postings.items():
                    r = m.evaluate(t, candidate, wants, posting, now)
                    elig[r.eligibility] += 1
                    bands[r.band] += 1
                    rows.append(_row(uid, job_id, r, candidate, wants))
                    if self._publish:
                        shown.append(_shown(uid, job_id, r, candidate, wants, now))
                result.jobs += len(rows)
                result.written += self._write(session, rows)
                if shown:
                    _publish(session, shown)
        result.eligibility, result.bands = dict(elig), dict(bands)
        return result

    def run_unscored(self, job_ids: Iterable[uuid.UUID]) -> int:
        """Score those of ``job_ids`` that have no published match yet. Returns how many
        were scored. New jobs get their score at once instead of with the next rescore."""
        ids = list(dict.fromkeys(job_ids))
        missing: list[uuid.UUID] = []
        with self._sessions() as session, session.begin():
            if scoped_user_id(session) is None:
                return 0
            for start in range(0, len(ids), BATCH):
                chunk = ids[start : start + BATCH]
                scored = set(
                    session.scalars(
                        select(JobMatch.job_id).where(
                            mine(session, JobMatch.user_id),
                            JobMatch.job_id.in_(chunk),
                            JobMatch.scoring_version.startswith("m"),
                        )
                    )
                )
                missing += [j for j in chunk if j not in scored]
        return self.run(missing).jobs if missing else 0

    def title_gate(self) -> Callable[[str], bool] | None:
        """JR_ROLE_FAMILY_GATE: a title check for the scope's user, or None when it is off,
        there is no user, or no family is approved yet (then every title is kept)."""
        if not self._family_gate:
            return None
        t = self._taxonomy()
        with self._sessions() as session, session.begin():
            uid = scoped_user_id(session)
            if uid is None:
                return None
            candidate = self._candidate(session, uid, t)
        if not candidate.approved:
            return None
        return lambda title: m.title_in_families(t, candidate, title)

    def explain(self, job_id: uuid.UUID) -> dict[str, Any] | None:
        """``show`` when the matching is what the lists show, else None (the caller then
        explains the old evaluator's score)."""
        return self.show(job_id) if self._publish else None

    def show(self, job_id: uuid.UUID) -> dict[str, Any] | None:
        """The newest stored match of one job, with its explanation as sentences."""
        with self._sessions() as session, session.begin():
            row = session.scalar(
                select(JobMatchScore)
                .where(mine(session, JobMatchScore.user_id), JobMatchScore.job_id == job_id)
                .order_by(JobMatchScore.computed_at.desc())
                .limit(1)
            )
            if row is None:
                return None
            return {
                "job_id": str(job_id), "scoring_version": row.scoring_version,
                "profile_version": row.profile_version, "prefs_revision": row.prefs_revision,
                "eligibility": row.eligibility, "rules": row.rules,
                "relevance": None if row.relevance is None else float(row.relevance),
                "coverage": float(row.coverage), "components": row.components,
                "preference_fit": float(row.preference_fit), "rank_score": float(row.rank_score),
                "band": row.band, "confidence": row.confidence, "low_evidence": row.low_evidence,
                "salary_status": row.salary_status, "role_families": list(row.role_families),
                "explanation": [m.render(x) for x in row.explanation if x["key"] in m.TEMPLATES],
                "gaps": list(row.gaps),
                "reasons": [{"text": m.render(x), "tone": m.tone(x["key"], x.get("params"))}
                            for x in row.explanation if x["key"] in m.TEMPLATES],
                "score_parts": _score_parts(row),
            }  # fmt: skip

    # ---------------------------------------------------------------- compare

    def compare(self, *, record: bool = False) -> MatchComparison:
        """The scope's user's newest m2.0 matches against the v1 scores of the same jobs."""
        with self._sessions() as session, session.begin():
            latest = (
                select(
                    JobMatchScore.job_id, JobMatchScore.eligibility, JobMatchScore.band,
                    JobMatchScore.relevance, JobMatchScore.rank_score,
                    func.row_number().over(
                        partition_by=JobMatchScore.job_id,
                        order_by=JobMatchScore.computed_at.desc(),
                    ).label("n"),
                )
                .where(mine(session, JobMatchScore.user_id),
                       JobMatchScore.scoring_version == m.SCORING_VERSION)
                .subquery()
            )  # fmt: skip
            rows = session.execute(
                select(
                    latest.c.eligibility, latest.c.band, latest.c.relevance, latest.c.rank_score,
                    Job.eligibility, JobScore.fitness, Job.priority,
                )
                .join(Job, Job.id == latest.c.job_id)
                .outerjoin(JobScore, JobScore.id == Job.current_score_id)
                .where(latest.c.n == 1, Job.lifecycle_status.in_(SHOWN_VALUES))
            ).all()  # fmt: skip
        report = MatchComparison(self._now(), len(rows))
        if not rows:
            return report
        elig: Counter[str] = Counter()
        bands: Counter[str] = Counter()
        same_e = same_b = 0
        pairs: list[tuple[float, float]] = []
        for e2, b2, rel, _rank, e1_raw, fit1, _prio in rows:
            e1 = vocab.eligibility(e1_raw)
            b1 = vocab.band(fit1)
            elig[f"{e1} → {e2}"] += 1
            bands[f"{b1} → {b2}"] += 1
            same_e += e1 == e2 or {e1, e2} <= {"eligible", "likely_eligible"}
            same_b += b1 == b2
            if rel is not None and fit1 is not None:
                pairs.append((float(fit1), float(rel)))
        report.eligibility = dict(sorted(elig.items()))
        report.bands = dict(sorted(bands.items()))
        report.eligibility_agreement = round(same_e / len(rows), 3)
        report.band_agreement = round(same_b / len(rows), 3)
        open1 = [r for r in rows if vocab.eligibility(r[4]) != "ineligible"]
        open2 = [r for r in rows if r[0] != "ineligible"]
        top1 = {id(r) for r in sorted(open1, key=lambda r: -float(r[6] or 0))[:TOP]}
        top2 = {id(r) for r in sorted(open2, key=lambda r: -float(r[3]))[:TOP]}
        if top1:
            report.top_overlap = round(len(top1 & top2) / len(top1), 3)
        report.spearman = _spearman(pairs)
        if record:
            self._log.parent.mkdir(parents=True, exist_ok=True)
            with self._log.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(report.to_json(), ensure_ascii=False) + "\n")
        return report

    def review(self, n: int = 25) -> dict[str, list[dict[str, Any]]]:
        """Side by side for a person to judge (M3.4f): the top ``n`` open jobs by the new
        rank and by today's priority, each with both verdicts and the new top reasons.
        Jobs today's scoring rules out, or the new matching rules out, are left out of
        that side's list, as each would show them."""
        with self._sessions() as session, session.begin():
            latest = (
                select(
                    JobMatchScore.job_id, JobMatchScore.eligibility, JobMatchScore.band,
                    JobMatchScore.rank_score, JobMatchScore.explanation,
                    func.row_number().over(
                        partition_by=JobMatchScore.job_id,
                        order_by=JobMatchScore.computed_at.desc(),
                    ).label("n"),
                )
                .where(mine(session, JobMatchScore.user_id),
                       JobMatchScore.scoring_version == m.SCORING_VERSION)
                .subquery()
            )  # fmt: skip
            rows = session.execute(
                select(
                    Job.id, Job.title, Company.name, latest.c.eligibility, latest.c.band,
                    latest.c.rank_score, latest.c.explanation, Job.eligibility,
                    JobScore.fitness, Job.priority,
                )
                .join(Job, Job.id == latest.c.job_id)
                .join(Company, Company.id == Job.company_id)
                .outerjoin(JobScore, JobScore.id == Job.current_score_id)
                .where(latest.c.n == 1, Job.lifecycle_status.in_(SHOWN_VALUES))
            ).all()  # fmt: skip

        def item(r: Any) -> dict[str, Any]:
            reasons = [x for x in (r[6] or []) if isinstance(x, dict) and "key" in x]
            return {
                "job_id": str(r[0]), "title": r[1], "company": r[2],
                "new": {"eligibility": r[3], "band": r[4], "rank": float(r[5])},
                "today": {"eligibility": vocab.eligibility(r[7]), "band": vocab.band(r[8]),
                          "priority": float(r[9] or 0)},
                "why": [m.render(x) for x in reasons[:3]],
            }  # fmt: skip

        new = sorted((r for r in rows if r[3] != "ineligible"), key=lambda r: -float(r[5]))
        today = sorted(
            (r for r in rows if vocab.eligibility(r[7]) != "ineligible"),
            key=lambda r: -float(r[9] or 0),
        )
        return {"new": [item(r) for r in new[:n]], "today": [item(r) for r in today[:n]]}

    def history(self, limit: int = 14) -> list[dict[str, Any]]:
        if not self._log.exists():
            return []
        lines = self._log.read_text(encoding="utf-8").splitlines()[-limit:]
        return [json.loads(line) for line in lines if line.strip()]

    # ------------------------------------------------------------------ facts

    def _candidate(self, session: Session, uid: uuid.UUID, t: tax.Taxonomy) -> m.Candidate:
        slug_of = {s.id: s.slug for s in t.skills.values()}
        family_of = {f.id: f.slug for f in t.families.values()}
        skills: dict[str, m.SkillFact] = {}
        for row in session.scalars(
            select(CandidateSkill).where(
                mine(session, CandidateSkill.user_id), CandidateSkill.removed_by_user.is_(False)
            )
        ):
            slug = slug_of.get(row.skill_id) if row.skill_id else None
            if slug is None:
                continue
            fact = m.SkillFact(
                tier=row.tier,
                last_used_year=row.last_used_year,
                usable=career.usable(
                    row.provenance, None if row.confidence is None else float(row.confidence)
                ),
            )
            if slug not in skills or (fact.usable and not skills[slug].usable):
                skills[slug] = fact
        approved: dict[str, m.FamilyChoice] = {}
        rejected: set[str] = set()
        for r in session.scalars(select(CandidateRole).where(mine(session, CandidateRole.user_id))):
            slug = family_of.get(r.role_family_id)
            if slug is None:
                continue
            if r.state == "approved":
                approved[slug] = m.FamilyChoice(
                    r.priority, r.seniority_min, r.seniority_max, tuple(r.excluded_titles)
                )
            elif r.state == "rejected":
                rejected.add(slug)
        prof = session.scalar(
            select(CandidateProfile).where(mine(session, CandidateProfile.user_id))
        )
        return m.Candidate(
            skills=skills,
            approved=approved,
            rejected=frozenset(rejected),
            seniority=prof.seniority_level if prof else None,
            experience_months=prof.total_experience_months if prof else None,
            leadership=prof.leadership_level if prof else None,
            profile_version=prof.version if prof else 0,
            priority_step=self._priority_step,
            require_family=self._require_family,
            family_gate=self._family_gate,
            max_required_years=self._max_required_years,
        )

    @staticmethod
    def _wants(session: Session, uid: uuid.UUID) -> m.Wants:
        places = tuple(
            m.Place(
                country=r.country_code, city=r.city, priority=r.priority,
                arrangements=frozenset(r.arrangements), relocate=r.willing_to_relocate,
                needs_sponsorship=r.needs_sponsorship, authorized=r.work_authorized,
            )
            for r in session.scalars(
                select(UserLocationPreference).where(
                    mine(session, UserLocationPreference.user_id), UserLocationPreference.enabled
                ).order_by(UserLocationPreference.priority)
            )
        )  # fmt: skip
        search = session.scalar(
            select(UserSearchPreference).where(mine(session, UserSearchPreference.user_id))
        )
        employers = session.execute(
            select(UserEmployerPreference.employer_id, UserEmployerPreference.preference).where(
                mine(session, UserEmployerPreference.user_id)
            )
        ).all()
        regions = {
            c.code: frozenset(c.region_codes)
            for c in session.scalars(
                select(Country).where(Country.code.in_({p.country for p in places}))
            )
        }
        revision = session.scalar(
            select(PreferenceRevision.revision).where(
                mine(session, PreferenceRevision.user_id), PreferenceRevision.is_current
            )
        )
        floor = None
        if search and search.salary_floor_amount is not None:
            currency, period = search.salary_floor_currency, search.salary_floor_period
            if currency and period:
                floor = m.Floor(search.salary_floor_amount, currency, period,
                                search.salary_floor_component,
                                target=search.salary_target_amount,
                                flex_pct=search.salary_flex_pct or 0)  # fmt: skip
                rate = latest_rate(session, currency)
                if rate is not None and rate.rate > 0:
                    floor = replace(floor, usd_annual=floor.annual / rate.rate)
        base = m.Wants(places=places, country_regions=regions, floor=floor,
                       prefs_revision=revision or 0)  # fmt: skip
        if search is None:
            return base
        return m.Wants(
            places=places, remote_mode=search.remote_mode,
            excluded_locations=tuple(search.excluded_locations), floor=floor,
            include_undisclosed_salary=search.include_undisclosed_salary,
            employment_types=frozenset(search.employment_types),
            freshness_max_days=search.freshness_max_days,
            followed=frozenset(str(e) for e, p in employers if p == "follow"),
            excluded_employers=frozenset(str(e) for e, p in employers if p == "exclude"),
            country_regions=regions, prefs_revision=revision or 0,
        )  # fmt: skip

    @staticmethod
    def _postings(
        session: Session, ids: list[uuid.UUID], t: tax.Taxonomy
    ) -> dict[uuid.UUID, m.Posting]:
        slug_of = {s.id: s.slug for s in t.skills.values()}
        family_of = {f.id: f.slug for f in t.families.values()}
        skills: dict[uuid.UUID, dict[str, str]] = defaultdict(dict)
        for job_id, skill_id, importance in session.execute(
            select(JobSkill.job_id, JobSkill.skill_id, JobSkill.importance).where(
                JobSkill.job_id.in_(ids)
            )
        ):
            if skill_id in slug_of:
                skills[job_id][slug_of[skill_id]] = importance
        families: dict[uuid.UUID, list[tax.Mapping]] = defaultdict(list)
        for row in session.scalars(
            select(JobRoleMapping)
            .where(JobRoleMapping.job_id.in_(ids))
            .order_by(JobRoleMapping.confidence.desc())
        ):
            if row.role_family_id in family_of:
                families[row.job_id].append(
                    tax.Mapping(family_of[row.role_family_id], float(row.confidence), row.method)
                )
        offices: dict[uuid.UUID, list[m.Office]] = defaultdict(list)
        for loc in session.scalars(
            select(JobLocation).where(JobLocation.job_id.in_(ids), JobLocation.kind == "office")
        ):
            offices[loc.job_id].append(m.Office(loc.country_code, loc.city, loc.raw))
        remote: dict[uuid.UUID, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
        for job_id, kind, value in session.execute(
            select(
                JobRemoteEligibility.job_id, JobRemoteEligibility.kind, JobRemoteEligibility.value
            ).where(JobRemoteEligibility.job_id.in_(ids))
        ):
            remote[job_id][kind].add(value)
        pay: dict[uuid.UUID, list[m.Pay]] = defaultdict(list)
        for c in session.scalars(select(JobCompensation).where(JobCompensation.job_id.in_(ids))):
            pay[c.job_id].append(
                m.Pay(c.component, c.disclosure_type, c.currency, c.period,
                      c.annual_min, c.annual_max, c.usd_annual_max)
            )  # fmt: skip
        out: dict[uuid.UUID, m.Posting] = {}
        for job in session.scalars(select(Job).where(Job.id.in_(ids))):
            r = remote.get(job.id, {})
            out[job.id] = m.Posting(
                title=job.title,
                employer_id=str(job.company_id),
                skills=skills.get(job.id, {}),
                families=tuple(families.get(job.id, ())),
                experience_min=None if job.experience_min is None else float(job.experience_min),
                employment_type=job.employment_type,
                lifecycle=job.lifecycle_status,
                first_seen_at=job.first_seen_at,
                posted_at=job.posted_at,
                offices=tuple(offices.get(job.id, ())),
                arrangement=job.work_arrangement or "unknown",
                remote_scope=job.remote_scope or "unknown",
                remote_countries=frozenset(r.get("country", set())),
                remote_regions=frozenset(r.get("region", set())),
                visa=job.visa_sponsorship or "unknown",
                pay=tuple(pay.get(job.id, ())),
                evidence=remote_evidence(
                    job.title, " / ".join(job.locations or []), job.description_text
                ),
            )
        return out

    # ------------------------------------------------------------------ write

    @staticmethod
    def _write(session: Session, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0
        stmt = pg_insert(JobMatchScore).values(rows)
        changing = ("eligibility", "rules", "relevance", "coverage", "components",
                    "preference_fit", "rank_score", "band", "confidence", "low_evidence",
                    "salary_status", "role_families", "explanation", "gaps")  # fmt: skip
        target = JobMatchScore.__table__
        stmt = stmt.on_conflict_do_update(
            constraint="uq_job_match_score_versions",
            set_={**{c: stmt.excluded[c] for c in changing}, "computed_at": func.now()},
            where=func.row(*(target.c[c] for c in changing)).is_distinct_from(
                func.row(*(stmt.excluded[c] for c in changing))
            ),
        )
        return session.execute(stmt.returning(JobMatchScore.id)).all().__len__()


def _row(
    uid: uuid.UUID, job_id: uuid.UUID, r: m.Result, c: m.Candidate, w: m.Wants
) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "user_id": uid,
        "job_id": job_id,
        "scoring_version": r.scoring_version,
        "profile_version": c.profile_version,
        "prefs_revision": w.prefs_revision,
        "eligibility": r.eligibility,
        "rules": r.rules,
        "relevance": None if r.relevance is None else Decimal(str(r.relevance)),
        "coverage": Decimal(str(r.coverage)),
        "components": r.components,
        "preference_fit": Decimal(str(r.preference_fit)),
        "rank_score": Decimal(str(r.rank_score)),
        "band": r.band,
        "confidence": r.confidence,
        "low_evidence": r.low_evidence,
        "salary_status": r.salary_status,
        "role_families": list(r.families),
        "explanation": [x.to_json() for x in r.reasons],
        "gaps": [x.params["skill"] for x in r.reasons if x.key == "core_skills.missing_required"],
    }


_GEO = {"pass": "eligible", "unknown": "unknown", "fail": "ineligible"}


def _shown(
    uid: uuid.UUID, job_id: uuid.UUID, r: m.Result, c: m.Candidate, w: m.Wants, now: datetime
) -> dict[str, Any]:
    """The ``job_match`` values for one result (what the lists show after M3.4d)."""
    return {
        "user_id": uid,
        "job_id": job_id,
        "eligibility": r.eligibility,
        "eligibility_reasons": {"rules": r.rules},
        "geo_eligibility": _GEO.get(r.rules.get("location", "unknown"), "unknown"),
        "relevance": None if r.relevance is None else Decimal(str(r.relevance)),
        "coverage": Decimal(str(r.coverage)),
        "preference_fit": Decimal(str(r.preference_fit)),
        "rank_score": Decimal(str(r.rank_score)),
        "band": r.band,
        "confidence": r.confidence,
        "salary_status": r.salary_status,
        "scoring_version": r.scoring_version,
        "profile_version": c.profile_version,
        "prefs_revision": w.prefs_revision,
        "computed_at": now,
    }


def _score_parts(row: JobMatchScore) -> dict[str, Any]:
    """How the match score is built: the role fit's parts and the two shares."""
    coverage = float(row.coverage)
    fit = m.UNKNOWN_RELEVANCE if row.relevance is None else float(row.relevance)
    return {
        "role_fit": round(fit * coverage + m.UNKNOWN_RELEVANCE * (1 - coverage), 1),
        "role_fit_share": m.RELEVANCE_SHARE,
        "preferences": float(row.preference_fit),
        "preferences_share": round(1 - m.RELEVANCE_SHARE, 2),
        "components": [
            {"key": k, "weight": w, "score": None if v is None else round(100 * float(v), 1)}
            for k, w in m.WEIGHTS.items()
            for v in [(row.components or {}).get(k)]
        ],
    }


def _publish(session: Session, rows: list[dict[str, Any]]) -> None:
    """Upsert ``job_match``; the person's own state (seen, saved, dismissed) is kept."""
    stmt = pg_insert(JobMatch).values([{**r, "first_matched_at": r["computed_at"]} for r in rows])
    keep = {"user_id", "job_id"}
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "job_id"],
        set_={k: stmt.excluded[k] for k in rows[0] if k not in keep},
    )
    session.execute(stmt)


def _ranks(values: list[float]) -> list[float]:
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def _spearman(pairs: list[tuple[float, float]]) -> float | None:
    """Spearman's rank correlation with ties averaged; None below three pairs."""
    if len(pairs) < 3:
        return None
    a = _ranks([p[0] for p in pairs])
    b = _ranks([p[1] for p in pairs])
    ma, mb = sum(a) / len(a), sum(b) / len(b)
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b, strict=True))
    va = sum((x - ma) ** 2 for x in a) ** 0.5
    vb = sum((y - mb) ** 2 for y in b) ** 0.5
    return round(cov / (va * vb), 3) if va and vb else None
