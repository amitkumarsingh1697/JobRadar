"""Reviewed duplicates (M5.4c; SCR-28, API-OPS-13/14, PRD-JOB-006/007, DEDUPLICATION §5).

Fuzzy similarity never merges on its own: collection only proposes a
``dedupe_candidate``. Here an operator decides.

* **Merge**: the survivor is the job seen first, unless the operator keeps the other.
  The merged job's source postings move to the survivor, so future collection lands
  there; every person's saved state and applications follow it (the database function
  ``jobradar_merge_user_rows``, migration 0024). The merged job is kept with
  ``merged_into_id`` and hidden from lists. Both jobs get a ``merged`` event.
* **Distinct**: the pair is closed and stops showing as "possible duplicate".
* **Split** (undo a merge): the postings move back and the job is listed again.
  Applications and saved state stay on the survivor, where people last saw them.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.orm import Session, aliased, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.infrastructure.db.models import (
    Company,
    DedupeCandidate,
    Job,
    JobEvent,
    SourceJobIdentity,
    SourceObservation,
)
from jobradar.infrastructure.db.session import transaction

STATUSES = ("pending", "merged", "distinct")


@dataclass(frozen=True, slots=True)
class JobSide:
    id: str
    title: str
    company: str | None
    locations: list[str]
    first_seen_at: datetime
    lifecycle_status: str
    postings: int
    url: str | None
    merged_into_id: str | None


@dataclass(frozen=True, slots=True)
class CandidateRow:
    id: str
    similarity: float
    same_place: bool
    status: str
    a: JobSide
    b: JobSide
    survivor_id: str | None
    created_at: datetime


class DuplicateReviewService:
    def __init__(
        self, sessions: sessionmaker[Session], clock: Callable[[], datetime] | None = None
    ) -> None:
        self._sessions = sessions
        self._now = clock or (lambda: datetime.now(UTC))

    def queue(self, status: str = "pending", limit: int = 100) -> list[CandidateRow]:
        """API-OPS-13: most similar first. Pending pairs whose job was already merged
        elsewhere are left out; they are settled by that merge."""
        if status not in STATUSES:
            raise ValidationFailedError("Unknown status.")
        with self._sessions() as session:
            ja, jb = aliased(Job), aliased(Job)
            q = (
                select(DedupeCandidate)
                .join(ja, ja.id == DedupeCandidate.job_a)
                .join(jb, jb.id == DedupeCandidate.job_b)
                .where(DedupeCandidate.status == status)
            )
            if status == "pending":
                q = q.where(ja.merged_into_id.is_(None), jb.merged_into_id.is_(None))
                q = q.order_by(DedupeCandidate.similarity.desc(), DedupeCandidate.created_at)
            else:
                q = q.order_by(DedupeCandidate.created_at.desc())
            rows = session.scalars(q.limit(limit)).all()
            sides = _sides(session, {r.job_a for r in rows} | {r.job_b for r in rows})
            return [_row(r, sides) for r in rows]

    def decide(
        self, actor: Actor, candidate_id: str, decision: str, *, keep: str | None = None
    ) -> CandidateRow:
        """API-OPS-14: ``merge`` (optionally ``keep`` one job id) or ``distinct``."""
        if decision not in ("merge", "distinct"):
            raise ValidationFailedError("Decision must be merge or distinct.")
        cid = _uuid(candidate_id)
        with transaction(self._sessions) as session:
            cand = session.get(DedupeCandidate, cid, with_for_update=True)
            if cand is None:
                raise NotFoundError("No such duplicate pair.")
            if cand.status != "pending":
                raise ConflictError(f"This pair is already {cand.status}.")
            if decision == "distinct":
                cand.status = "distinct"
                audit.record(session, actor, "admin.duplicate_distinct", "dedupe_candidate",
                             str(cid))  # fmt: skip
            else:
                self._merge(session, actor, cand, keep)
            session.flush()
            sides = _sides(session, {cand.job_a, cand.job_b})
            return _row(cand, sides)

    def split(self, actor: Actor, candidate_id: str) -> CandidateRow:
        """Undo a merge made here."""
        cid = _uuid(candidate_id)
        with transaction(self._sessions) as session:
            cand = session.get(DedupeCandidate, cid, with_for_update=True)
            if cand is None:
                raise NotFoundError("No such duplicate pair.")
            if cand.status != "merged":
                raise ConflictError("Only a merged pair can be split.")
            signals = dict(cand.signals or {})
            survivor_id = uuid.UUID(str(signals["survivor"]))
            loser_id = cand.job_b if survivor_id == cand.job_a else cand.job_a
            loser = session.get(Job, loser_id, with_for_update=True)
            if loser is None or loser.merged_into_id != survivor_id:
                raise ConflictError("That job was changed since the merge; split it by hand.")
            keys = [tuple(k) for k in signals.get("moved", [])]
            _move_postings(session, keys, survivor_id, loser_id)
            now = self._now()
            loser.merged_into_id = None
            loser.merged_at = None
            for jid, other in ((loser_id, survivor_id), (survivor_id, loser_id)):
                detail = {"other": str(other), "candidate": str(cid)}
                session.add(JobEvent(job_id=jid, at=now, kind="split", detail=detail))
            cand.status = "distinct"
            signals["split_at"] = now.isoformat()
            cand.signals = signals
            audit.record(session, actor, "admin.duplicate_split", "dedupe_candidate", str(cid),
                         job=str(loser_id))  # fmt: skip
            session.flush()
            return _row(cand, _sides(session, {cand.job_a, cand.job_b}))

    def _merge(
        self, session: Session, actor: Actor, cand: DedupeCandidate, keep: str | None
    ) -> None:
        jobs = {
            j.id: j
            for j in session.scalars(
                select(Job).where(Job.id.in_([cand.job_a, cand.job_b])).with_for_update()
            )
        }
        a, b = jobs.get(cand.job_a), jobs.get(cand.job_b)
        if a is None or b is None:  # pragma: no cover - FK cascade removes the pair
            raise NotFoundError("No such job.")
        if a.merged_into_id or b.merged_into_id:
            raise ConflictError("One of these jobs was already merged into another job.")
        if keep is not None:
            if keep not in (str(a.id), str(b.id)):
                raise ValidationFailedError("keep must be one of the two jobs.")
            survivor = a if keep == str(a.id) else b
        else:
            survivor = a if (a.first_seen_at, str(a.id)) <= (b.first_seen_at, str(b.id)) else b
        loser = b if survivor is a else a
        keys = [
            (k, s)
            for k, s in session.execute(
                select(SourceJobIdentity.source_key, SourceJobIdentity.source_job_id).where(
                    SourceJobIdentity.job_id == loser.id
                )
            )
        ]
        _move_postings(session, keys, loser.id, survivor.id)
        moved = session.scalar(select(func.jobradar_merge_user_rows(loser.id, survivor.id)))
        now = self._now()
        loser.merged_into_id = survivor.id
        loser.merged_at = now
        for jid, other in ((loser.id, survivor.id), (survivor.id, loser.id)):
            session.add(JobEvent(job_id=jid, at=now, kind="merged",
                                 detail={"other": str(other), "survivor": str(survivor.id),
                                         "candidate": str(cand.id)}))  # fmt: skip
        cand.status = "merged"
        cand.signals = {**(cand.signals or {}), "survivor": str(survivor.id),
                        "moved": [list(k) for k in keys], "merged_at": now.isoformat()}  # fmt: skip
        audit.record(session, actor, "admin.duplicate_merged", "dedupe_candidate", str(cand.id),
                     survivor=str(survivor.id), merged=str(loser.id),
                     applications=int(moved or 0))  # fmt: skip


# ------------------------------------------------------------------ helpers


def _move_postings(
    session: Session,
    keys: Sequence[tuple[Any, ...]],
    source: uuid.UUID,
    target: uuid.UUID,
) -> None:
    if not keys:
        return
    pairs = tuple_(SourceJobIdentity.source_key, SourceJobIdentity.source_job_id).in_(keys)
    session.execute(
        update(SourceJobIdentity)
        .where(SourceJobIdentity.job_id == source, pairs)
        .values(job_id=target)
    )
    obs = tuple_(SourceObservation.source_key, SourceObservation.source_job_id).in_(keys)
    session.execute(
        update(SourceObservation)
        .where(SourceObservation.job_id == source, obs)
        .values(job_id=target)
    )


def _sides(session: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, JobSide]:
    if not ids:
        return {}
    counts = dict(
        session.execute(
            select(SourceJobIdentity.job_id, func.count())
            .where(SourceJobIdentity.job_id.in_(ids))
            .group_by(SourceJobIdentity.job_id)
        ).all()
    )
    out = {}
    for job, company in session.execute(
        select(Job, Company.name)
        .outerjoin(Company, Company.id == Job.company_id)
        .where(Job.id.in_(ids))
    ):
        out[job.id] = JobSide(
            str(job.id), job.title, company, list(job.locations or [])[:5], job.first_seen_at,
            job.lifecycle_status, int(counts.get(job.id, 0)), job.apply_url or job.canonical_url,
            str(job.merged_into_id) if job.merged_into_id else None,
        )  # fmt: skip
    return out


def _row(c: DedupeCandidate, sides: dict[uuid.UUID, JobSide]) -> CandidateRow:
    signals = c.signals or {}
    survivor = signals.get("survivor") if c.status == "merged" else None
    return CandidateRow(
        str(c.id), float(c.similarity), bool(signals.get("location_overlap")), c.status,
        sides[c.job_a], sides[c.job_b], survivor, c.created_at,
    )  # fmt: skip


def _uuid(value: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise NotFoundError("No such duplicate pair.") from None
