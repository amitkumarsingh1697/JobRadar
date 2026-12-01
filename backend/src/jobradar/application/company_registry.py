"""Shared company lookups and owner decisions, used by job runs, the catalog and discovery."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from jobradar.application import audit
from jobradar.application.actor import Actor, ActorKind
from jobradar.domain.text import normalize_company_name
from jobradar.infrastructure.db.models import Company, CompanyAlias, CompanyDecision

# Statuses only the owner can set. Discovery moves companies only between
# discovered_low, suggested and dormant.
OWNER_STATUSES = ("approved", "priority", "watch", "rejected", "blocked")
OWNER_ACTORS = (ActorKind.CLI, ActorKind.WEB, ActorKind.TELEGRAM)


def now() -> datetime:
    return datetime.now(UTC)


def find_company(session: Session, raw_name: str) -> Company | None:
    key = normalize_company_name(" ".join(raw_name.split())[:200])
    if not key:
        return None
    company = session.scalar(select(Company).where(Company.normalized_name == key))
    if company is None:
        alias = session.get(CompanyAlias, key)
        if alias is not None:
            company = session.get(Company, alias.company_id)
    return company


def company_for(session: Session, raw_name: str, source_key: str = "unknown") -> Company:
    """Find the company by name or alias, or record it as ``discovered_low``.

    Never approved automatically: a discovery run may move it to the review queue, and
    only the owner can approve it.
    """
    name = " ".join(raw_name.split())[:200] or "Unknown company"
    key = normalize_company_name(name) or "unknown company"
    company = find_company(session, name)
    if company is None:
        session.execute(
            pg_insert(Company)
            .values(
                id=uuid.uuid4(),
                name=name,
                normalized_name=key,
                status="discovered_low",
                first_discovered_at=now(),
                discovered_via=source_key[:40],
            )
            .on_conflict_do_nothing(index_elements=["normalized_name"])
        )
        company = session.scalar(select(Company).where(Company.normalized_name == key))
    if company is None:
        raise RuntimeError("company row missing after insert")
    return company


def record_status(
    session: Session,
    actor: Actor,
    company: Company,
    to_status: str,
    *,
    idempotency_key: str,
    reason: str | None = None,
    note: str | None = None,
) -> bool:
    """Change a company's status with a decision record and an audit event.

    Returns False when the key was already used (the change is not applied twice).
    """
    if session.scalar(
        select(CompanyDecision.id).where(CompanyDecision.idempotency_key == idempotency_key)
    ):
        return False
    previous = company.status
    session.add(
        CompanyDecision(
            company_id=company.id,
            from_status=previous,
            to_status=to_status,
            actor_kind=actor.kind.value,
            actor_ref=actor.ref,
            reason=reason,
            note=(note or None) and note[:1000],
            relevance_at_decision=company.relevance,
            idempotency_key=idempotency_key[:200],
        )
    )
    company.status = to_status
    if actor.kind in OWNER_ACTORS:
        company.decided_at = now()
    audit.record(
        session,
        actor,
        "company.status_changed",
        "company",
        str(company.id),
        old=previous,
        new=to_status,
        reason=reason,
    )
    return True
