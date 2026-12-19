"""Jobs whose postings publish an application email (Phase 3 groundwork).

Read-only: it lists addresses the postings themselves contain, for the user's own
open, non-dismissed jobs. Nothing is sent from here.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.domain.contacts import Contact, posted_contacts
from jobradar.domain.lifecycle import SHOWN
from jobradar.infrastructure.db.models import Company, Job, JobMatch
from jobradar.infrastructure.db.scope import mine

SHOWN_VALUES = [str(s) for s in SHOWN]


@dataclass(frozen=True, slots=True)
class JobContacts:
    job_id: str
    title: str
    company: str
    eligibility: str
    band: str
    rank_score: float
    url: str
    contacts: tuple[Contact, ...]


class ContactService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def jobs_with_contacts(
        self, *, include_ineligible: bool = False, limit: int = 200
    ) -> list[JobContacts]:
        """The user's shown jobs that publish an email, best match first."""
        with self._sessions() as session:
            query = (
                select(Job, Company.name, JobMatch)
                .join(Company, Company.id == Job.company_id)
                .join(JobMatch, JobMatch.job_id == Job.id)
                .where(
                    mine(session, JobMatch.user_id),
                    JobMatch.user_state != "dismissed",
                    Job.lifecycle_status.in_(SHOWN_VALUES),
                    Job.is_fixture.is_(False),
                    or_(Job.description_text.contains("@"), Job.apply_url.ilike("mailto:%")),
                )
                .order_by(JobMatch.rank_score.desc(), Job.id)
            )
            if not include_ineligible:
                query = query.where(JobMatch.eligibility != "ineligible")
            out: list[JobContacts] = []
            for job, company, match in session.execute(query):
                contacts = posted_contacts(job.description_text, job.apply_url)
                if not contacts:
                    continue
                out.append(
                    JobContacts(
                        job_id=str(job.id),
                        title=job.title,
                        company=company,
                        eligibility=match.eligibility,
                        band=match.band,
                        rank_score=float(match.rank_score),
                        url=job.apply_url or job.canonical_url,
                        contacts=tuple(contacts),
                    )
                )
                if len(out) >= limit:
                    break
        return out
