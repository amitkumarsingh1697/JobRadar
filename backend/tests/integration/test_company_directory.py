"""Company Directory, recognition, auto-watch and bulk decisions (JR-P1-03, JR-P1-04)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.company_directory import CompanyDirectoryService
from jobradar.application.company_registry import company_for
from jobradar.application.discovery import DiscoveryService
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.preferences import PreferenceService
from jobradar.infrastructure.db.models import (
    AuditEvent,
    Company,
    CompanyDecision,
    CompanyDomain,
    CompanyRegistryEntry,
)
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.enrich.wikidata_registry import RegistryRow
from jobradar.infrastructure.sources.registry import all_adapters
from tests.integration.helpers import ACTOR, fake_fetcher_factory

pytestmark = pytest.mark.integration
WEB = Actor(ActorKind.WEB, "owner")

ROWS = [
    RegistryRow("Q100", "Infosys", "https://www.infosys.com/", 300_000, "India", "IT services",
                ("NSE", "NYSE"), ("Infosys Limited",)),
    RegistryRow("Q101", "Zeta", "https://zeta.tech", 1_500, "India", "fintech"),
    RegistryRow("Q102", "Tiny Labs", "https://tinylabs.io", 30, "India"),
    RegistryRow("Q103", "Mercury", "https://mercury.com", 800),
    RegistryRow("Q104", "Mercury", "https://mercury-insurance.com", 4_000),
    RegistryRow("Q105", "Wipro", "https://wipro.com", 230_000, "India"),
    RegistryRow("Q106", "No Domain", "https://localhost/"),
]  # fmt: skip


def directory(sessions: sessionmaker[Session], **kw: object) -> CompanyDirectoryService:
    return CompanyDirectoryService(sessions, preferences=PreferenceService(sessions), **kw)  # type: ignore[arg-type]


def make(sessions: sessionmaker[Session], name: str, **values: object) -> uuid.UUID:
    with transaction(sessions) as s:
        c = company_for(s, name, "test")
        for k, v in values.items():
            setattr(c, k, v)
        return c.id


def get(sessions: sessionmaker[Session], cid: uuid.UUID) -> Company:
    with sessions() as s:
        c = s.get(Company, cid)
        assert c is not None
        return c


def test_import_recognise_and_auto_watch(sessions: sessionmaker[Session]) -> None:
    infosys = make(sessions, "Infosys Limited")  # alias match
    zeta = make(sessions, "Zeta")
    tiny = make(sessions, "Tiny Labs")
    mercury = make(sessions, "Mercury")  # two registry rows share the name
    wipro = make(sessions, "Wipro", domain="wipro-other.com")  # site differs: no link
    decided = make(sessions, "Zeta Two")
    with transaction(sessions) as s:
        s.add(CompanyRegistryEntry(qid="Q900", name="Zeta Two", normalized_name="zeta two",
                                   tier=1, tier_evidence={}, domain="zeta2.io"))  # fmt: skip
        row = s.get(Company, decided)
        assert row is not None
        row.status, row.decided_at = "rejected", row.first_discovered_at

    result = directory(sessions).import_rows(ACTOR, ROWS)
    assert result["stored"] == 6 and result["skipped"] == 1  # localhost has no real domain
    assert result["linked"] == 4
    assert result["ambiguous"] == 1 and result["website_differs"] == 1

    inf = get(sessions, infosys)
    assert (inf.registry_qid, inf.tier) == ("Q100", 1)
    assert inf.tier_evidence["rule"] == "10,000+ employees"
    assert inf.domain == "infosys.com" and inf.website_verified == "registry"
    assert inf.status == "watch"  # Tier 1, never decided: added to the Watchlist
    assert get(sessions, zeta).status == "watch"  # Tier 2
    assert get(sessions, tiny).status == "discovered_low"  # Tier 3 is not auto-watched
    assert get(sessions, tiny).tier == 3
    assert get(sessions, mercury).registry_qid is None
    w = get(sessions, wipro)
    assert w.registry_qid is None and w.domain == "wipro-other.com"  # never replaced
    d = get(sessions, decided)
    assert d.registry_qid == "Q900" and d.status == "rejected"  # your decision stands

    with sessions() as s:
        decision = s.scalar(select(CompanyDecision).where(CompanyDecision.company_id == infosys))
        assert decision is not None
        assert (decision.actor_kind, decision.reason) == ("system", "registry_tier")
        assert "Tier 1" in (decision.note or "")
        assert s.get(CompanyDomain, "infosys.com") is not None
        assert s.scalar(select(AuditEvent).where(AuditEvent.action == "registry.imported"))

    # Re-import is idempotent and keeps links
    again = directory(sessions).import_rows(ACTOR, ROWS)
    assert again["stored"] == 6 and "linked" not in again
    assert get(sessions, infosys).status == "watch"


def test_auto_watch_can_be_turned_off(sessions: sessionmaker[Session]) -> None:
    PreferenceService(sessions).set_value(ACTOR, "discovery.registry_auto_watch_tiers", "[]")
    cid = make(sessions, "Infosys")
    directory(sessions).import_rows(ACTOR, ROWS[:1])
    c = get(sessions, cid)
    assert c.tier == 1 and c.status == "discovered_low"


def test_saas_never_auto_watches(sessions: sessionmaker[Session]) -> None:
    cid = make(sessions, "Infosys")
    directory(sessions, saas=True).import_rows(ACTOR, ROWS[:1])
    assert get(sessions, cid).status == "discovered_low"


def test_domain_link_wins_over_a_shared_name(sessions: sessionmaker[Session]) -> None:
    cid = make(sessions, "Mercury", domain="mercury.com")
    directory(sessions).import_rows(ACTOR, ROWS)
    assert get(sessions, cid).registry_qid == "Q103"


def test_directory_search_filters_and_paging(sessions: sessionmaker[Session]) -> None:
    svc = directory(sessions)
    svc.import_rows(ACTOR, ROWS)
    page = svc.directory(limit=2)
    assert page.total == 6 and len(page.items) == 2
    assert [i.tier for i in page.items] == [1, 1]
    assert svc.directory(tier=3).total == 2
    assert [i.name for i in svc.directory(q="infos").items] == ["Infosys"]
    assert svc.directory(q="wipro.com").total == 1
    assert svc.directory(q="100%_\\").total == 0  # taken literally
    assert svc.directory(country="india").total == 4
    assert svc.directory(tracked=True).total == 0
    with pytest.raises(ValidationFailedError):
        svc.directory(tier=4)


def test_track_adds_a_directory_company(sessions: sessionmaker[Session]) -> None:
    svc = directory(sessions)
    svc.import_rows(ACTOR, ROWS)
    item = svc.track(WEB, "Q102", "approved")
    assert item.company_status == "approved" and item.company_id
    c = get(sessions, uuid.UUID(item.company_id))
    assert (c.registry_qid, c.domain, c.website_verified) == ("Q102", "tinylabs.io", "registry")
    assert svc.directory(tracked=True).total == 1
    assert svc.track(WEB, "Q102", "approved").company_id == item.company_id  # no duplicate
    with pytest.raises(NotFoundError):
        svc.track(WEB, "Q999", "watch")
    with pytest.raises(ValidationFailedError):
        svc.track(WEB, "Q102", "rejected")
    with pytest.raises(ValidationFailedError):
        svc.track(Actor(ActorKind.SYSTEM, "x"), "Q102", "watch")
    stats = svc.stats()
    assert stats.entries == 6 and stats.by_tier == {1: 2, 2: 2, 3: 2}
    assert stats.linked_companies == 1


def discovery(sessions: sessionmaker[Session]) -> DiscoveryService:
    return DiscoveryService(
        sessions,
        all_adapters(),
        fake_fetcher_factory(lambda r: None),  # type: ignore[arg-type,return-value]
        user_agent="test",
        preferences=PreferenceService(sessions),
    )


def test_bulk_decisions_report_each_company(sessions: sessionmaker[Session]) -> None:
    ids = [make(sessions, f"Bulk {i}", status="suggested") for i in range(3)]
    missing = str(uuid.uuid4())
    d = discovery(sessions)
    result = d.decide_many(WEB, [*map(str, ids), missing, "not-a-uuid", str(ids[0])], "approved",
                           idempotency_key="batch1")  # fmt: skip
    assert (result.applied, result.unchanged, result.failed) == (3, 0, 2)
    by_id = {r.id: r for r in result.results}
    assert by_id[missing].error == "company not found"
    assert not by_id["not-a-uuid"].ok
    assert all(get(sessions, i).status == "approved" for i in ids)
    # Retrying the same batch applies nothing twice
    again = d.decide_many(WEB, [str(i) for i in ids], "approved", idempotency_key="batch1")
    assert (again.applied, again.unchanged, again.failed) == (0, 3, 0)
    with sessions() as s:
        assert (
            len(s.scalars(select(CompanyDecision).where(CompanyDecision.company_id.in_(ids))).all())
            == 3
        )
        assert s.scalar(select(AuditEvent).where(AuditEvent.action == "company.bulk_decision"))


def test_bulk_decision_rules(sessions: sessionmaker[Session]) -> None:
    d = discovery(sessions)
    cid = str(make(sessions, "Rule Co", status="suggested"))
    with pytest.raises(ValidationFailedError):
        d.decide_many(WEB, [], "approved")
    with pytest.raises(ValidationFailedError):
        d.decide_many(WEB, [str(uuid.uuid4()) for _ in range(201)], "approved")
    with pytest.raises(ValidationFailedError):
        d.decide_many(WEB, [cid], "rejected", reason="meh")
    with pytest.raises(ValidationFailedError):
        d.decide_many(Actor(ActorKind.SYSTEM, "x"), [cid], "approved")
    with pytest.raises(ValidationFailedError):
        d.decide_many(WEB, [cid], "suggested")
    ok = d.decide_many(WEB, [cid], "rejected", reason="services")
    assert ok.applied == 1 and get(sessions, uuid.UUID(cid)).status == "rejected"


def test_server_side_company_paging(sessions: sessionmaker[Session]) -> None:
    for i in range(7):
        make(sessions, f"Page Co {i}", status="suggested", relevance=50 + i)
    make(sessions, "Other_Co", status="suggested", domain="other.io", tier=1)
    make(sessions, "Approved Co", status="approved")
    d = discovery(sessions)
    page = d.page_companies(["suggested"], limit=3)
    assert page.total == 8 and [c.name for c in page.items] == [
        "Page Co 6",
        "Page Co 5",
        "Page Co 4",
    ]
    assert [c.name for c in d.page_companies(["suggested"], offset=6, limit=3).items] == [
        "Page Co 0", "Other_Co",
    ]  # fmt: skip
    assert d.page_companies(["suggested"], q="page co").total == 7
    assert d.page_companies(["suggested"], q="other.io").total == 1
    assert d.page_companies(["suggested"], q="%").total == 0
    assert d.page_companies(["suggested"], tier=1).items[0].tier == 1
    assert d.page_companies(["suggested", "approved"]).total == 9


def test_discovery_run_links_new_companies(sessions: sessionmaker[Session]) -> None:
    svc = directory(sessions)
    svc.import_rows(ACTOR, ROWS)
    cid = make(sessions, "Wipro")
    with transaction(sessions) as s:
        s.execute(update(Company).where(Company.id == cid).values(registry_qid=None))
    d = DiscoveryService(
        sessions,
        all_adapters(),
        fake_fetcher_factory(lambda r: None),  # type: ignore[arg-type,return-value]
        user_agent="test",
        preferences=PreferenceService(sessions),
        recognize=svc.recognize,
    )
    run = d.run(ACTOR, websites=False, wikidata=False, max_probes=0, board_lookup=False)
    assert run.totals["score"]["registry"]["linked"] == 1
    assert get(sessions, cid).registry_qid == "Q105"
