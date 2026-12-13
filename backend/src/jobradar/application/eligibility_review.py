"""Why a job needs your review, and your own verdict on it (JR-P1-01).

``explain`` gathers, for one job: the verdict lists show and who decided it, the
matching's rule outcomes and sentences, what is missing, the text signals about who may
take a remote job, a confidence, and the recommended next step. ``decide`` stores your
own verdict ("I can apply" / "not for me") with an optional note; ``undo`` hands the job
back to the matching. Both are audited. Your verdict survives every matching re-run.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.matching import MatchService
from jobradar.application.runs import RunService
from jobradar.domain.remote_evidence import LABEL, remote_evidence
from jobradar.infrastructure.db.models import Job, JobEligibilityOverride
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction

VERDICTS = ("eligible", "ineligible")
NOTE_MAX = 500

# What an unknown rule means you should check, in plain words.
MISSING = {
    "location": "Where you can work from: the posting doesn't say which countries it hires in",
    "authorization": "Whether you need a visa or work permit for this job",
    "seniority": "The level the job is for",
    "employment_type": "Whether it is full-time, contract or part-time",
    "exclusion": "Whether it matches a title or company you excluded",
    "freshness": "When it was posted",
}


class EligibilityReviewService:
    def __init__(
        self, sessions: sessionmaker[Session], runs: RunService, matching: MatchService
    ) -> None:
        self._sessions = sessions
        self._runs = runs
        self._matching = matching

    def explain(self, job_id: str) -> dict[str, Any]:
        key = _uuid(job_id)
        view = self._runs.get_job(job_id)
        match = self._matching.show(key)
        with self._sessions() as session:
            job = session.get(Job, key)
            if job is None:
                raise NotFoundError("job not found")
            override = session.scalar(
                select(JobEligibilityOverride).where(
                    JobEligibilityOverride.job_id == key,
                    mine(session, JobEligibilityOverride.user_id),
                )
            )
            ev = remote_evidence(job.title, " / ".join(job.locations or []), job.description_text)
        rules: dict[str, str] = dict(match["rules"]) if match else {}
        missing = [MISSING[r] for r, v in rules.items() if v == "unknown" and r in MISSING]
        failed = sorted(r for r, v in rules.items() if v == "fail")
        return {
            "job_id": job_id,
            "eligibility": view.eligibility,  # as lists show it
            "decided_by": view.eligibility_source,  # you | matching | v1
            "matching": None
            if match is None
            else {
                "eligibility": match["eligibility"],
                "confidence": match["confidence"],
                "rules": rules,
                "explanation": match["explanation"],
                "computed_with": match["scoring_version"],
            },
            "failed": failed,
            "missing": missing,
            "evidence": {
                "against": [LABEL[k] for k in ev.negative],
                "for": [LABEL[k] for k in ev.positive],
            },
            "confidence": _confidence(view.eligibility_source, match),
            "recommended_action": _action(view.eligibility, view.eligibility_source, missing),
            "your_verdict": None
            if override is None
            else {
                "verdict": override.verdict,
                "note": override.note,
                "updated_at": override.updated_at.isoformat(),
            },
        }

    def decide(
        self, actor: Actor, job_id: str, verdict: str, note: str | None = None
    ) -> dict[str, Any]:
        key = _uuid(job_id)
        if verdict not in VERDICTS:
            raise ValidationFailedError("verdict must be 'eligible' or 'ineligible'")
        clean = " ".join((note or "").split()) or None
        if clean is not None and len(clean) > NOTE_MAX:
            raise ValidationFailedError(f"note must be at most {NOTE_MAX} characters")
        with transaction(self._sessions) as session:
            if session.get(Job, key) is None:
                raise NotFoundError("job not found")
            uid = scoped_user_id(session)
            if uid is None:
                raise ValidationFailedError("sign in to record a verdict")
            before = session.scalar(
                select(JobEligibilityOverride.verdict).where(
                    JobEligibilityOverride.job_id == key, JobEligibilityOverride.user_id == uid
                )
            )
            now = datetime.now(UTC)
            stmt = pg_insert(JobEligibilityOverride).values(
                user_id=uid, job_id=key, verdict=verdict, note=clean,
                created_at=now, updated_at=now,
            )  # fmt: skip
            session.execute(
                stmt.on_conflict_do_update(
                    index_elements=["user_id", "job_id"],
                    set_={"verdict": verdict, "note": clean, "updated_at": now},
                )
            )
            audit.record(
                session, actor, "job.eligibility_set", "job", job_id,
                verdict=verdict, previous=before, with_note=clean is not None,
            )  # fmt: skip
        return self.explain(job_id)

    def undo(self, actor: Actor, job_id: str) -> dict[str, Any]:
        key = _uuid(job_id)
        with transaction(self._sessions) as session:
            before = session.scalar(
                select(JobEligibilityOverride.verdict).where(
                    JobEligibilityOverride.job_id == key,
                    mine(session, JobEligibilityOverride.user_id),
                )
            )
            if before is not None:
                session.execute(
                    delete(JobEligibilityOverride).where(
                        JobEligibilityOverride.job_id == key,
                        mine(session, JobEligibilityOverride.user_id),
                    )
                )
                audit.record(
                    session, actor, "job.eligibility_cleared", "job", job_id, previous=before
                )
        return self.explain(job_id)


def _uuid(job_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(job_id)
    except ValueError as exc:
        raise NotFoundError("job not found") from exc


def _confidence(source: str, match: dict[str, Any] | None) -> str:
    if source == "you":
        return "high"
    if match is None:
        return "low"
    return str(match["confidence"])


def _action(eligibility: str, source: str, missing: list[str]) -> str:
    if source == "you":
        return "You decided this. Undo it to let matching decide again."
    if eligibility == "eligible":
        return "Looks like you can apply. Open the posting and check the details."
    if eligibility == "rejected":
        return "Not for you as things stand. Mark it if you know otherwise."
    if missing:
        return "Open the posting, check where they hire, then mark it: I can apply, or not for me."
    return "Check the posting and mark it."
