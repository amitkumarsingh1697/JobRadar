"""Company Directory: an open registry of real companies, linked to the employers JobRadar
already knows (JR-P1-03).

- The registry (``company_registry``) is reference data from Wikidata (CC0, free). Every
  row carries the official website the registry states; nothing is guessed.
- Recognition links an employer to one registry row when the name (or a registry alias)
  matches exactly one entry, or the employer's own domain matches. A link adds the size
  tier with its evidence and, only when the employer has no website yet, the registry's
  official website (``website_verified='registry'``). A known domain is never replaced.
- Directory, Watchlist, Suggestions and Rejected stay separate: the Directory is the
  registry; an employer enters your Watchlist only by your decision, or automatically for
  the tiers in ``discovery.registry_auto_watch_tiers`` (default Tier 1 and 2) when you have
  never decided about it. Each automatic move is a recorded decision you can change.
"""

from __future__ import annotations

import asyncio
import uuid
from collections import defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor, ActorKind
from jobradar.application.company_registry import OWNER_ACTORS, company_for, now, record_status
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.preferences import PreferenceService
from jobradar.domain.companies import registrable_domain
from jobradar.domain.company_tier import tier_for
from jobradar.domain.text import normalize_company_name
from jobradar.infrastructure.db.models import Company, CompanyDomain, CompanyRegistryEntry
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.enrich.wikidata_registry import (
    RegistryClient,
    RegistryRow,
    parse_file,
)
from jobradar.infrastructure.net.safe_fetch import SafeFetcher

SYSTEM = Actor(ActorKind.SYSTEM, "registry")
# Statuses the registry may move to "watch": never one you chose.
AUTO_FROM = ("discovered_low", "suggested", "dormant")
TRACK_STATUSES = ("priority", "approved", "watch")
MAX_PAGE = 200


@dataclass(frozen=True, slots=True)
class DirectoryItem:
    qid: str
    name: str
    website: str | None
    domain: str | None
    country: str | None
    industry: str | None
    employees: int | None
    listed: bool
    tier: int
    tier_evidence: dict[str, Any]
    company_id: str | None
    company_status: str | None


@dataclass(frozen=True, slots=True)
class DirectoryPage:
    items: list[DirectoryItem]
    total: int
    offset: int
    limit: int


@dataclass(frozen=True, slots=True)
class RegistryStats:
    entries: int
    by_tier: dict[int, int]
    linked_companies: int
    companies: int
    companies_with_website: int
    last_fetched_at: datetime | None


class CompanyDirectoryService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        fetcher_factory: Callable[[], SafeFetcher] | None = None,
        *,
        preferences: PreferenceService | None = None,
        saas: bool = False,
    ) -> None:
        self._sessions = sessions
        self._fetcher_factory = fetcher_factory
        self._preferences = preferences or PreferenceService(sessions)
        self._saas = saas

    # ----------------------------------------------------------- registry data

    def refresh(self, actor: Actor, queries: Sequence[str] | None = None) -> dict[str, Any]:
        """Fetch the registry from Wikidata, store it, then recognise employers."""
        if self._fetcher_factory is None:
            raise ValidationFailedError("fetching is not configured")
        factory = self._fetcher_factory

        async def fetch() -> tuple[list[RegistryRow], dict[str, Any]]:
            async with factory() as fetcher:
                return await RegistryClient(fetcher).fetch(queries)

        rows, report = asyncio.run(fetch())
        result = self.import_rows(actor, rows)
        return {"queries": report, **result}

    def import_file(self, actor: Actor, text: str) -> dict[str, Any]:
        """A saved query response (JSON), e.g. fetched on another network."""
        try:
            rows = parse_file(text)
        except ValueError as exc:  # json.JSONDecodeError is a ValueError
            raise ValidationFailedError("that file is not a query response in JSON") from exc
        return {"rows_read": len(rows), **self.import_rows(actor, rows)}

    def import_rows(
        self, actor: Actor, rows: Sequence[RegistryRow], source: str = "wikidata"
    ) -> dict[str, Any]:
        stored = 0
        skipped = 0
        values = []
        for row in rows:
            entry = _entry(row, source)
            if entry is None:
                skipped += 1
                continue
            values.append(entry)
        with transaction(self._sessions) as session:
            for start in range(0, len(values), 500):
                chunk = values[start : start + 500]
                stmt = pg_insert(CompanyRegistryEntry).values(chunk)
                session.execute(
                    stmt.on_conflict_do_update(
                        index_elements=["qid"],
                        set_={
                            c: stmt.excluded[c]
                            for c in (
                                "name",
                                "normalized_name",
                                "aliases",
                                "website",
                                "domain",
                                "country",
                                "industry",
                                "employees",
                                "listed",
                                "tier",
                                "tier_evidence",
                                "source",
                                "fetched_at",
                            )
                        },
                    )
                )
                stored += len(chunk)
            audit.record(
                session, actor, "registry.imported", "company_registry", None,
                stored=stored, skipped=skipped,
            )  # fmt: skip
        recognised = self.recognize(actor)
        return {"stored": stored, "skipped": skipped, **recognised}

    # ------------------------------------------------------------ recognition

    def recognize(self, actor: Actor, *, relink: bool = False) -> dict[str, int]:
        """Link employers to registry rows. Returns counts by outcome."""
        auto_tiers = self._auto_tiers()
        counts: dict[str, int] = defaultdict(int)
        with transaction(self._sessions) as session:
            index = _Index.load(session)
            if not index.by_qid:
                return {"linked": 0}
            query = select(Company)
            if not relink:
                query = query.where(Company.registry_qid.is_(None))
            for company in session.scalars(query):
                outcome = _link(session, company, index)
                counts[outcome] += 1
                if outcome == "linked":
                    counts["auto_watched"] += int(_auto_watch(session, company, auto_tiers, actor))
            session.flush()
        return {k: v for k, v in counts.items() if v}

    def _auto_tiers(self) -> set[int]:
        if self._saas:  # company statuses are shared in SaaS: an admin decides
            return set()
        return set(self._preferences.current().prefs.discovery.registry_auto_watch_tiers)

    # ------------------------------------------------------------ directory

    def directory(
        self,
        *,
        q: str | None = None,
        tier: int | None = None,
        country: str | None = None,
        tracked: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> DirectoryPage:
        if tier is not None and tier not in (1, 2, 3):
            raise ValidationFailedError("tier must be 1, 2 or 3")
        limit = max(1, min(limit, MAX_PAGE))
        offset = max(0, min(offset, 1_000_000))
        query = select(CompanyRegistryEntry, Company.id, Company.status).outerjoin(
            Company, Company.registry_qid == CompanyRegistryEntry.qid
        )
        if q and (term := " ".join(q.split())[:100]):
            key = normalize_company_name(term) or term.lower()
            like = f"%{_escape(key)}%"
            query = query.where(
                or_(
                    CompanyRegistryEntry.normalized_name.like(like, escape="\\"),
                    CompanyRegistryEntry.domain.like(f"%{_escape(term.lower())}%", escape="\\"),
                )
            )
        if tier is not None:
            query = query.where(CompanyRegistryEntry.tier == tier)
        if country:
            query = query.where(func.lower(CompanyRegistryEntry.country) == country.lower()[:100])
        if tracked is True:
            query = query.where(Company.status.in_(TRACK_STATUSES))
        elif tracked is False:
            query = query.where(or_(Company.id.is_(None), Company.status.not_in(TRACK_STATUSES)))
        with self._sessions() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
            rows = session.execute(
                query.order_by(
                    CompanyRegistryEntry.tier,
                    CompanyRegistryEntry.employees.desc().nulls_last(),
                    CompanyRegistryEntry.name,
                )
                .offset(offset)
                .limit(limit)
            ).all()
            items = [_directory_item(e, cid, status) for e, cid, status in rows]
        return DirectoryPage(items, int(total), offset, limit)

    def track(self, actor: Actor, qid: str, status: str = "watch") -> DirectoryItem:
        """Add a registry company to your companies with the status you chose."""
        if actor.kind not in OWNER_ACTORS:
            raise ValidationFailedError("only you can add a company to your list")
        if status not in TRACK_STATUSES:
            raise ValidationFailedError("status must be one of priority, approved, watch")
        with transaction(self._sessions) as session:
            entry = session.get(CompanyRegistryEntry, (qid or "").strip().upper()[:20])
            if entry is None:
                raise NotFoundError("that company is not in the directory")
            company = session.scalar(select(Company).where(Company.registry_qid == entry.qid))
            if company is None:
                company = company_for(session, entry.name, "registry")
                if company.registry_qid is None:
                    _apply_link(session, company, entry)
            if company.status != status:
                record_status(
                    session,
                    actor,
                    company,
                    status,
                    idempotency_key=f"{actor.kind.value}:{uuid.uuid4()}",
                    reason="directory",
                )
            session.flush()
            return _directory_item(entry, company.id, company.status)

    def stats(self) -> RegistryStats:
        with self._sessions() as session:
            by_tier = dict(
                session.execute(
                    select(CompanyRegistryEntry.tier, func.count()).group_by(
                        CompanyRegistryEntry.tier
                    )
                ).all()
            )
            return RegistryStats(
                entries=sum(by_tier.values()),
                by_tier={int(k): int(v) for k, v in sorted(by_tier.items())},
                linked_companies=session.scalar(
                    select(func.count()).where(Company.registry_qid.is_not(None))
                )
                or 0,
                companies=session.scalar(select(func.count()).select_from(Company)) or 0,
                companies_with_website=session.scalar(
                    select(func.count()).where(Company.domain.is_not(None))
                )
                or 0,
                last_fetched_at=session.scalar(select(func.max(CompanyRegistryEntry.fetched_at))),
            )


# ------------------------------------------------------------------ helpers


def _entry(row: RegistryRow, source: str) -> dict[str, Any] | None:
    key = normalize_company_name(row.name)
    domain = registrable_domain(row.website)
    if not key or domain is None:
        return None
    tier, evidence = tier_for(row.employees, row.exchanges, source=source)
    evidence["qid"] = row.qid
    aliases = sorted(
        {a for a in (normalize_company_name(x) for x in row.aliases) if a and a != key}
    )[:20]
    return {
        "qid": row.qid,
        "name": row.name[:200],
        "normalized_name": key[:200],
        "aliases": aliases,
        "website": row.website[:2000],
        "domain": domain,
        "country": row.country,
        "industry": row.industry,
        "employees": row.employees,
        "listed": bool(row.exchanges),
        "tier": tier,
        "tier_evidence": evidence,
        "source": source[:20],
        "fetched_at": now(),
    }


@dataclass(slots=True)
class _Index:
    by_qid: dict[str, CompanyRegistryEntry]
    by_name: dict[str, set[str]]
    by_domain: dict[str, set[str]]

    @classmethod
    def load(cls, session: Session) -> _Index:
        query = select(CompanyRegistryEntry)
        index = cls({}, defaultdict(set), defaultdict(set))
        for entry in session.scalars(query):
            index.by_qid[entry.qid] = entry
            index.by_name[entry.normalized_name].add(entry.qid)
            for alias in entry.aliases or []:
                index.by_name[alias].add(entry.qid)
            if entry.domain:
                index.by_domain[entry.domain].add(entry.qid)
        return index


def _link(session: Session, company: Company, index: _Index) -> str:
    """Pick the one registry row this employer is. Ambiguity links nothing."""
    by_domain = index.by_domain.get(company.domain or "", set())
    by_name = index.by_name.get(company.normalized_name, set())
    if company.domain:
        if len(by_domain) == 1:
            qid = next(iter(by_domain))
        elif by_domain:
            both = by_domain & by_name
            if len(both) != 1:
                return "ambiguous"
            qid = next(iter(both))
        elif by_name:
            # Same name, different website: two companies can share a name. Leave it.
            return "website_differs"
        else:
            return "not_found"
    else:
        if not by_name:
            return "not_found"
        if len(by_name) != 1:
            return "ambiguous"
        qid = next(iter(by_name))
    taken = session.scalar(
        select(Company.id).where(Company.registry_qid == qid, Company.id != company.id).limit(1)
    )
    if taken is not None:
        return "already_linked"
    _apply_link(session, company, index.by_qid[qid])
    return "linked"


def _apply_link(session: Session, company: Company, entry: CompanyRegistryEntry) -> None:
    company.registry_qid = entry.qid
    company.tier = entry.tier
    company.tier_evidence = dict(entry.tier_evidence or {})
    if company.industry is None and entry.industry:
        company.industry = entry.industry[:100]
    if company.hq_country is None and entry.country:
        company.hq_country = entry.country[:100]
    if company.domain is None and entry.domain:
        owner = session.get(CompanyDomain, entry.domain)
        if owner is None or owner.company_id == company.id:
            company.domain = entry.domain
            company.website_verified = "registry"
            if owner is None:
                session.add(
                    CompanyDomain(
                        domain=entry.domain,
                        company_id=company.id,
                        role="primary",
                        source="registry",
                        confidence="high",
                        verified_at=now(),
                    )
                )
    audit.record(
        session, SYSTEM, "company.registry_linked", "company", str(company.id),
        qid=entry.qid, tier=entry.tier,
    )  # fmt: skip
    session.flush()


def _auto_watch(session: Session, company: Company, tiers: set[int], actor: Actor) -> bool:
    if (
        company.tier not in tiers
        or company.status not in AUTO_FROM
        or company.decided_at is not None
    ):
        return False
    rule = (company.tier_evidence or {}).get("rule", "")
    return record_status(
        session,
        SYSTEM if actor.kind in OWNER_ACTORS else actor,
        company,
        "watch",
        idempotency_key=f"registry:auto_watch:{company.id}",
        reason="registry_tier",
        note=f"Tier {company.tier} in the open company registry ({rule}). "
        "Added automatically; change it any time.",
    )


def _directory_item(
    entry: CompanyRegistryEntry, company_id: uuid.UUID | None, status: str | None
) -> DirectoryItem:
    return DirectoryItem(
        qid=entry.qid,
        name=entry.name,
        website=entry.website,
        domain=entry.domain,
        country=entry.country,
        industry=entry.industry,
        employees=entry.employees,
        listed=bool(entry.listed),
        tier=int(entry.tier),
        tier_evidence=dict(entry.tier_evidence or {}),
        company_id=str(company_id) if company_id else None,
        company_status=status,
    )


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
