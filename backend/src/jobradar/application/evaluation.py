"""Evaluation: eligibility, hard filters, Fitness / Priority / Confidence (spec §6, ADR-012).

The domain functions are pure; this module loads the inputs, stores the results and builds
explanations. It runs inside a discovery run (stages ``eligibility`` and ``score``), after a
manual intake, and for every open job when preferences change.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.preferences import PreferencesView, _current
from jobradar.domain import match
from jobradar.domain.eligibility import (
    JobFacts,
    experience_requirement,
    hard_filters,
    india_eligibility,
    location_tier,
    seniority_from_title,
)
from jobradar.domain.preferences import SCORING_VERSION
from jobradar.domain.scoring import (
    compensation_score,
    confidence,
    fitness,
    freshness_score,
    normalize_pay,
    priority,
)
from jobradar.infrastructure.db.models import Company, Job, JobMatch, JobScore
from jobradar.infrastructure.db.scope import scoped_user_id
from jobradar.infrastructure.db.session import transaction

log = structlog.get_logger(__name__)
BATCH = 200


@dataclass(frozen=True, slots=True)
class Explanation:
    job_id: str
    title: str
    company: str
    eligibility: str
    reasons: list[str]
    uncertainties: list[str]
    flags: list[str]
    india_eligibility: str
    india_evidence: list[dict[str, str]]
    location_tier: int | None
    seniority: str
    experience: dict[str, Any]
    fitness: float | None
    fitness_coverage: float
    low_evidence: bool
    fitness_components: list[dict[str, Any]]
    priority: float
    priority_parts: dict[str, dict[str, Any]]
    confidence: str
    confidence_value: float
    confidence_missing: list[str]
    gaps: list[str]
    prefs_revision: int
    scoring_version: str
    computed_at: datetime | None
    verification_state: str
    is_fixture: bool = False
    notes: list[str] = field(default_factory=list)


def source_kind_for(sources: list[str], kinds: Mapping[str, str]) -> str:
    """Most reliable kind among the sources that listed the job."""
    order = ["ats", "board", "manual", "aggregator"]
    found = [kinds.get(s, "aggregator") for s in sources] or ["aggregator"]
    return min(found, key=lambda k: order.index(k) if k in order else len(order))


def evaluate(
    session: Session,
    job: Job,
    company_status: str | None,
    prefs: PreferencesView,
    kinds: Mapping[str, str],
    now: datetime,
    *,
    mirror_match: bool = True,
) -> str:
    """Evaluate one job and store the results. Returns the eligibility value.

    ``mirror_match``: copy the result into the user's ``job_match`` (what the lists show).
    Off once the new matching is shown (M3.4d, ``JR_MATCH_SOURCE=new``)."""
    p = prefs.prefs
    salary = job.salary or {}
    facts = JobFacts(
        title=job.title,
        company_status=company_status,
        remote_type=job.remote_type,
        locations=tuple(job.locations or ()),
        allowed_regions=tuple(job.allowed_regions or ()),
        evidence_quotes=tuple(
            str(i.get("quote", "")) for i in (job.eligibility_evidence or {}).get("items", [])
        ),
        description=job.description_text or "",
        posted_at=job.posted_at,
        salary_currency=salary.get("currency"),
    )
    india, india_ev = india_eligibility(facts, p)
    tier = location_tier(facts, india, p)
    exp = experience_requirement(facts.description)
    filt = hard_filters(facts, india, tier, exp, p, now)
    fit = fitness(job.title, facts.description, exp, p)
    pay = normalize_pay(
        _dec(salary.get("min")),
        _dec(salary.get("max")),
        salary.get("currency"),
        str(salary.get("period") or "unknown"),
        p,
    )
    comp = compensation_score(pay, salary.get("currency"), p)
    fresh = freshness_score(job.posted_at, now, p)
    pri = priority(fit.fitness, tier, comp, fresh, india, company_status, p, fit.coverage)
    kind = source_kind_for(list(job.sources or []), kinds)
    conf_label, conf_value, conf_missing = confidence(
        source_kind=kind,
        has_posted_at=job.posted_at is not None,
        salary_known=pay.known,
        india=india,
        description_len=len(facts.description),
        experience_known=exp.min_years is not None,
        coverage=fit.coverage,
    )

    components = {
        "fitness": [
            {
                "name": c.name,
                "score": None if c.score is None else round(c.score * 100, 1),
                "weight": round(c.weight, 4),
                "evidence": c.evidence,
            }
            for c in fit.components
        ],
        "priority": {
            name: {"score": round(score, 1), "weight": round(weight, 4), "why": why}
            for name, (score, weight, why) in pri.parts.items()
        },
        "confidence_missing": conf_missing,
        "source_kind": kind,
        "pay": {
            "inr_annual_max": None if pay.inr_annual_max is None else str(pay.inr_annual_max),
            "usd_annual_max": None if pay.usd_annual_max is None else str(pay.usd_annual_max),
            "fx_note": pay.fx_note,
        },
    }
    result = session.execute(
        pg_insert(JobScore)
        .values(
            id=uuid.uuid4(),
            job_id=job.id,
            prefs_revision=prefs.revision,
            scoring_version=SCORING_VERSION,
            fitness=None if fit.fitness is None else Decimal(str(fit.fitness)),
            fitness_coverage=Decimal(str(fit.coverage)),
            low_evidence=fit.low_evidence,
            priority=Decimal(str(pri.priority)),
            confidence=conf_label,
            confidence_value=Decimal(str(conf_value)),
            components=components,
            gaps=fit.gaps[:50],
            computed_at=now,
        )
        .on_conflict_do_update(
            index_elements=["job_id", "prefs_revision", "scoring_version"],
            set_={
                "fitness": None if fit.fitness is None else Decimal(str(fit.fitness)),
                "fitness_coverage": Decimal(str(fit.coverage)),
                "low_evidence": fit.low_evidence,
                "priority": Decimal(str(pri.priority)),
                "confidence": conf_label,
                "confidence_value": Decimal(str(conf_value)),
                "components": components,
                "gaps": fit.gaps[:50],
                "computed_at": now,
            },
        )
        .returning(JobScore.id)
    )
    score_id = result.scalar_one()

    job.seniority = seniority_from_title(job.title).value
    job.experience_min = None if exp.min_years is None else Decimal(str(exp.min_years))
    job.experience_max = None if exp.max_years is None else Decimal(str(exp.max_years))
    job.experience_evidence = exp.evidence
    job.india_eligibility = india.value
    job.location_tier = tier
    job.eligibility = filt.eligibility.value
    job.eligibility_reasons = {
        "rejected": filt.reasons,
        "uncertain": filt.uncertainties,
        "flags": filt.flags,
        "india_evidence": [{"quote": e.quote, "source": e.source} for e in india_ev],
        "experience_ambiguous": exp.ambiguous,
    }
    job.priority = Decimal(str(pri.priority))
    job.current_score_id = score_id
    if not mirror_match:
        return filt.eligibility.value
    _write_match(
        session,
        job,
        relevance=None if fit.fitness is None else Decimal(str(fit.fitness)),
        coverage=Decimal(str(fit.coverage)),
        preference_fit=Decimal(str(pri.priority)),
        confidence=conf_label,
        prefs_revision=prefs.revision,
        computed_at=now,
    )
    return filt.eligibility.value


def _write_match(
    session: Session,
    job: Job,
    *,
    relevance: Decimal | None,
    coverage: Decimal,
    preference_fit: Decimal,
    confidence: str,
    prefs_revision: int,
    computed_at: datetime,
) -> None:
    """Dual-write (0016b): the scope's user's ``job_match`` mirrors the v1 job columns.

    The user's own state (seen, dismissed, saved) and first match time are kept.
    """
    uid = scoped_user_id(session)
    if uid is None:
        return
    values = {
        "eligibility": match.eligibility(job.eligibility),
        "eligibility_reasons": job.eligibility_reasons,
        "geo_eligibility": match.geo_eligibility(job.india_eligibility),
        "relevance": relevance,
        "coverage": coverage,
        "preference_fit": preference_fit,
        "rank_score": job.priority if job.priority is not None else Decimal(0),
        "band": match.band(relevance),
        "confidence": confidence,
        "scoring_version": SCORING_VERSION,
        "prefs_revision": prefs_revision,
        "computed_at": computed_at,
    }
    session.execute(
        pg_insert(JobMatch)
        .values(user_id=uid, job_id=job.id, first_matched_at=computed_at, **values)
        .on_conflict_do_update(index_elements=["user_id", "job_id"], set_=values)
    )


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


class EvaluationService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        source_kinds: Mapping[str, str],
        *,
        mirror_match: bool = True,
    ) -> None:
        self._sessions = sessions
        self._kinds = dict(source_kinds)
        self._mirror = mirror_match
        self._match: Callable[[list[uuid.UUID]], object] | None = None

    def use_matching(self, score: Callable[[list[uuid.UUID]], object]) -> None:
        """Also give jobs the per-user matching has not seen yet their match score, so a
        run's alerts and export, and a job you add by hand, show the same score as every
        list. The full rescore after a run still follows."""
        self._match = score

    @property
    def source_kinds(self) -> dict[str, str]:
        return dict(self._kinds)

    def evaluate_ids(
        self,
        job_ids: Iterable[uuid.UUID],
        now: datetime | None = None,
        beat: Callable[[], None] | None = None,
    ) -> dict[str, int]:
        """Evaluate the given jobs in batches. Returns counts per eligibility value.
        ``beat`` is called between batches, so a run shows that it is still working."""
        now = now or datetime.now(UTC)
        ids = list(dict.fromkeys(job_ids))
        counts: dict[str, int] = {}
        for start in range(0, len(ids), BATCH):
            if beat is not None:
                beat()
            chunk = ids[start : start + BATCH]
            with transaction(self._sessions) as session:
                prefs = _current(session)
                rows = session.execute(
                    select(Job, Company.status)
                    .join(Company, Company.id == Job.company_id)
                    .where(Job.id.in_(chunk))
                )
                for job, status in rows:
                    value = evaluate(session, job, status, prefs, self._kinds, now,
                                     mirror_match=self._mirror)  # fmt: skip
                    counts[value] = counts.get(value, 0) + 1
        if self._match is not None and ids:
            try:
                self._match(ids)
            except Exception as exc:  # the rescore after the run tries again
                log.warning("evaluation.match_failed", jobs=len(ids), error=type(exc).__name__)
        return counts

    def reevaluate_open(self, actor: Actor) -> dict[str, int]:
        """After a preference change: every job not closed is evaluated again."""
        with self._sessions() as session:
            ids = list(session.scalars(select(Job.id).where(Job.verification_state != "closed")))
        counts = self.evaluate_ids(ids)
        with transaction(self._sessions) as session:
            audit.record(session, actor, "jobs.reevaluated", None, None, counts=counts)
        return counts

    def explain(self, job_id: str) -> Explanation:
        jid = _job_uuid(job_id)
        with self._sessions() as session:
            row = session.execute(
                select(Job, Company.name)
                .join(Company, Company.id == Job.company_id)
                .where(Job.id == jid)
            ).first()
            if row is None:
                raise NotFoundError("job not found")
            job, company = row
            score = session.get(JobScore, job.current_score_id) if job.current_score_id else None
            if score is None:
                raise ValidationFailedError("job has not been evaluated yet")
            reasons = job.eligibility_reasons or {}
            comps = score.components or {}
            notes = []
            if score.low_evidence:
                notes.append(
                    f"low evidence: only {float(score.fitness_coverage):.0%} of the fitness weight "
                    "could be judged"
                )
            if job.is_fixture:
                notes.append("FIXTURE data: not a live posting")
            return Explanation(
                job_id=str(job.id),
                title=job.title,
                company=company,
                eligibility=job.eligibility,
                reasons=list(reasons.get("rejected", [])),
                uncertainties=list(reasons.get("uncertain", [])),
                flags=list(reasons.get("flags", [])),
                india_eligibility=job.india_eligibility,
                india_evidence=list(reasons.get("india_evidence", [])),
                location_tier=job.location_tier,
                seniority=job.seniority,
                experience={
                    "min": None if job.experience_min is None else float(job.experience_min),
                    "max": None if job.experience_max is None else float(job.experience_max),
                    "evidence": job.experience_evidence,
                    "ambiguous": bool(reasons.get("experience_ambiguous")),
                },
                fitness=None if score.fitness is None else float(score.fitness),
                fitness_coverage=float(score.fitness_coverage),
                low_evidence=score.low_evidence,
                fitness_components=list(comps.get("fitness", [])),
                priority=float(score.priority),
                priority_parts=dict(comps.get("priority", {})),
                confidence=score.confidence,
                confidence_value=float(score.confidence_value),
                confidence_missing=list(comps.get("confidence_missing", [])),
                gaps=list(score.gaps),
                prefs_revision=score.prefs_revision,
                scoring_version=score.scoring_version,
                computed_at=score.computed_at,
                verification_state=job.verification_state,
                is_fixture=job.is_fixture,
                notes=notes,
            )


def _job_uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError as exc:
        raise ValidationFailedError("invalid job id") from exc
