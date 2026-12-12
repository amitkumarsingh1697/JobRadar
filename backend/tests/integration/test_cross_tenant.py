"""Cross-tenant suite over the API (Gate 1, G1-4; AT-25, TC-ISO-01..03).

Two SaaS users sign in to an app whose database role owns nothing and cannot bypass
row-level security, the way a SaaS deployment connects. Each user-owned endpoint the
SaaS edition offers must show a user only their own data.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.accounts import AccountService
from jobradar.application.actor import Actor
from jobradar.application.auth import hash_password
from jobradar.application.identity import MultiUserIdentity
from jobradar.application.mail import OutboxMailer
from jobradar.application.taxonomy import TaxonomyService
from jobradar.bootstrap import Services, build_services
from jobradar.config.settings import Mode, Settings
from jobradar.infrastructure.db.models import AppUser, UserIdentity
from jobradar.infrastructure.db.scope import configure_scope
from jobradar.infrastructure.db.session import get_engine
from jobradar.interfaces.api.app import create_app
from tests.integration.test_api import _job
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_editions import SAAS_ORIGIN
from tests.integration.test_isolation import PROBE
from tests.integration.test_isolation import probe as probe_sessions  # noqa: F401 (fixture)

pytestmark = pytest.mark.integration
PHRASE = "violet-harbor-71-quietly-folds"  # not on the breached list
USERS = ("asha@example.com", "ravi@example.com")


@pytest.fixture
def tenant_svc(
    migrated: str,
    tmp_path: Path,
    sessions: sessionmaker[Session],
    probe_sessions: sessionmaker[Session],  # noqa: F811 (creates the probe role)
) -> Iterator[Services]:
    """SaaS services whose engine runs as the probe role (RLS applies to every query)."""
    with get_engine(migrated).begin() as conn:
        conn.execute(text(f"GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {PROBE}"))
    url = migrated + ("&" if "?" in migrated else "?") + "application_name=jr_tenant_probe"
    engine = get_engine(url)

    @event.listens_for(engine, "connect")
    def _as_probe(dbapi_connection: Any, record: Any) -> None:
        with dbapi_connection.cursor() as cur:
            cur.execute(f"SET ROLE {PROBE}")
        dbapi_connection.commit()

    engine.dispose()  # no connection made before the listener may stay in the pool
    settings = Settings(
        mode=Mode.SAAS,
        database_url=url,  # type: ignore[arg-type]
        data_dir=tmp_path / "tenant-data",
        llm_enabled=False,
        api_public_origin=SAAS_ORIGIN,
    )
    services = build_services(settings)
    accounts = AccountService(
        services.auth._sessions,
        OutboxMailer(tmp_path / "tenant-outbox"),
        services.auth.limiter,
        public_origin=SAAS_ORIGIN,
    )
    with sessions.begin() as s:  # identity tables have no RLS; write them as the owner
        for email in USERS:
            user = AppUser(email=email, status="active", role="user", email_verified_at=None)
            s.add(user)
            s.flush()
            s.add(
                UserIdentity(
                    user_id=user.id,
                    provider="password",
                    subject=email,
                    password_hash=hash_password(PHRASE),
                )
            )
    try:
        yield dataclasses.replace(
            services, accounts=accounts, identity=MultiUserIdentity(services.auth, accounts)
        )
    finally:
        engine.dispose()
        configure_scope(fallback="owner")


def _client(svc: Services, email: str) -> TestClient:
    client = TestClient(create_app(svc), base_url=SAAS_ORIGIN)
    token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    r = client.post(
        "/api/v1/auth/session",
        json={"email": email, "password": PHRASE},
        headers={"Origin": SAAS_ORIGIN, "X-CSRF-Token": token},
    )
    assert r.status_code == 200, r.text
    return client


def _h(client: TestClient) -> dict[str, str]:
    return {"Origin": SAAS_ORIGIN, "X-CSRF-Token": client.cookies.get("__Host-jr_csrf") or ""}


def test_two_users_see_only_their_own_data(
    tenant_svc: Services,
    api_svc: Services,  # noqa: F811
) -> None:  # G1-4, AT-25
    shared_job = _job(api_svc)  # jobs are a shared catalogue; tracking them is personal
    other_job = str(
        api_svc.intake.from_text(
            Actor.cli(),
            title="Staff Backend Engineer",
            company="Globex",
            text="Remote in India. 10+ years with Java.",
            location="Remote, India",
        ).job_id
    )
    asha, ravi = (_client(tenant_svc, e) for e in USERS)
    with asha, ravi:
        # Asha tracks a job and changes a preference.
        r = asha.post(
            f"/api/v1/jobs/{shared_job}/status", json={"status": "applied"}, headers=_h(asha)
        )
        assert r.status_code == 200, r.text
        before = ravi.get("/api/v1/preferences").json()
        r = asha.patch(
            "/api/v1/preferences",
            json={"path": "freshness.flag_days", "value": "9"},
            headers=_h(asha),
        )
        assert r.status_code == 200, r.text

        # Ravi sees none of it, on every endpoint that shows personal data.
        assert ravi.get("/api/v1/applications").json()["items"] == []
        seen = ravi.get(f"/api/v1/jobs/{shared_job}").json()["application"]
        assert seen is None or (seen["status"] == "new" and seen["history"] == [])  # untracked
        assert ravi.get("/api/v1/dashboard/summary").json()["applications_by_status"] == {}
        assert ravi.get("/api/v1/preferences").json() == before

        # Ravi's own tracking stays his, and Asha's stays hers.
        r = ravi.post(
            f"/api/v1/jobs/{other_job}/status", json={"status": "shortlisted"}, headers=_h(ravi)
        )
        assert r.status_code == 200, r.text
        mine = {i["job_id"]: i["status"] for i in asha.get("/api/v1/applications").json()["items"]}
        his = {i["job_id"]: i["status"] for i in ravi.get("/api/v1/applications").json()["items"]}
        assert mine == {shared_job: "applied"} and his == {other_job: "shortlisted"}
        assert asha.get("/api/v1/preferences").json()["preferences"]["freshness"]["flag_days"] == 9
        assert ravi.get("/api/v1/preferences").json()["preferences"]["freshness"]["flag_days"] != 9

        # Sessions and account data are per user too.
        asha_sessions = {s["id"] for s in asha.get("/api/v1/me/sessions").json()["sessions"]}
        ravi_sessions = {s["id"] for s in ravi.get("/api/v1/me/sessions").json()["sessions"]}
        assert asha_sessions and ravi_sessions and not asha_sessions & ravi_sessions
        target = next(iter(asha_sessions))
        assert ravi.delete(f"/api/v1/me/sessions/{target}", headers=_h(ravi)).status_code == 404
        assert ravi.get("/api/v1/me").json()["user"]["email"] == USERS[1]

        # Saved jobs, hidden jobs and saved searches (M4.1, 0019) are per user.
        assert asha.post(f"/api/v2/jobs/{shared_job}/save", headers=_h(asha)).status_code == 200
        assert asha.post(f"/api/v2/jobs/{other_job}/dismiss", headers=_h(asha)).status_code == 200
        created = asha.post(
            "/api/v2/saved-searches", json={"name": "Mine"}, headers=_h(asha)
        ).json()["saved_search"]
        assert ravi.get("/api/v2/saved-jobs").json()["items"] == []
        assert ravi.get("/api/v2/saved-searches").json()["saved_searches"] == []
        assert ravi.get(f"/api/v2/saved-searches/{created['id']}").status_code == 404
        assert (
            ravi.delete(f"/api/v2/saved-searches/{created['id']}", headers=_h(ravi)).status_code
            == 404
        )
        his_view = {
            i["job_id"]: i["user_state"] for i in ravi.get("/api/v2/jobs/search").json()["items"]
        }
        assert his_view.get(other_job) != "dismissed" and his_view.get(shared_job) != "saved"
        assert [i["job_id"] for i in asha.get("/api/v2/saved-jobs").json()["items"]] == [shared_job]


def test_the_probe_role_really_cannot_bypass_rls(tenant_svc: Services) -> None:  # G1-5
    with tenant_svc.auth._sessions() as s:
        row = s.execute(
            text(
                "SELECT current_user, rolbypassrls, rolsuper FROM pg_roles "
                "WHERE rolname = current_user"
            )
        ).one()
    assert row == (PROBE, False, False)


def test_tracking_a_job_another_user_tracks(
    tenant_svc: Services,
    api_svc: Services,  # noqa: F811
) -> None:  # KI-10, closed by 0016a (M2.2a)
    job = _job(api_svc)
    asha, ravi = (_client(tenant_svc, e) for e in USERS)
    with asha, ravi:
        url = f"/api/v1/jobs/{job}/status?idempotency_key=same-key"
        r = asha.post(url, json={"status": "applied"}, headers=_h(asha))
        assert r.status_code == 200, r.text
        # The same job and the same idempotency key are another user's own business.
        r = ravi.post(url, json={"status": "rejected"}, headers=_h(ravi))
        assert r.status_code == 200, r.text
        assert r.json()["changed"] is True
        assert asha.get("/api/v1/applications").json()["items"][0]["status"] == "applied"
        mine = ravi.get("/api/v1/applications").json()["items"]
        assert [a["status"] for a in mine] == ["rejected"]
        assert [h["to_status"] for h in mine[0]["history"]] == ["rejected"]
        assert ravi.get(f"/api/v1/jobs/{job}").json()["application"]["status"] == "rejected"
        assert asha.get(f"/api/v1/jobs/{job}").json()["application"]["status"] == "applied"


def test_resumes_stay_with_their_owner(tenant_svc: Services) -> None:  # G1-4, TC-ISO-02
    from jobradar.infrastructure.crypto import init_data_key
    from tests.fixtures.resumes import golden_set

    init_data_key(tenant_svc.settings.data_dir)
    data = next(g for g in golden_set() if g.fmt == "docx").data
    asha, ravi = (_client(tenant_svc, e) for e in USERS)
    with asha, ravi:
        r = asha.post(
            "/api/v1/resumes",
            files={"file": ("cv.docx", data, "application/octet-stream")},
            headers=_h(asha),
        )
        assert r.status_code == 201, r.text
        rid = r.json()["resume"]["id"]
        assert ravi.get("/api/v1/resumes").json()["items"] == []
        for path in ("", "/extraction", "/file"):
            assert ravi.get(f"/api/v1/resumes/{rid}{path}").status_code == 404
        assert ravi.delete(f"/api/v1/resumes/{rid}", headers=_h(ravi)).status_code == 404
        assert ravi.post(f"/api/v1/resumes/{rid}/primary", headers=_h(ravi)).status_code == 404
        # The same file is Ravi's own resume when he uploads it, not a duplicate of Asha's.
        r = ravi.post(
            "/api/v1/resumes",
            files={"file": ("cv.docx", data, "application/octet-stream")},
            headers=_h(ravi),
        )
        assert r.status_code == 201 and r.json()["duplicate"] is False
        assert [i["id"] for i in asha.get("/api/v1/resumes").json()["items"]] == [rid]
        assert asha.get(f"/api/v1/resumes/{rid}/file").content == data


def test_career_profiles_stay_with_their_owner(tenant_svc: Services) -> None:  # G1-4
    asha, ravi = (_client(tenant_svc, e) for e in USERS)
    with asha, ravi:
        r = asha.post("/api/v1/career/skills", json={"name": "Kotlin"}, headers=_h(asha))
        assert r.status_code == 201, r.text
        sid = r.json()["skill"]["id"]
        r = asha.post("/api/v1/career/experience", json={"title": "SRE"}, headers=_h(asha))
        assert r.status_code == 201
        eid = r.json()["entry"]["id"]
        theirs = ravi.get("/api/v1/career/profile").json()["profile"]
        assert theirs["skills"] == [] and theirs["experience"] == [] and theirs["version"] == 0
        assert ravi.delete(f"/api/v1/career/skills/{sid}", headers=_h(ravi)).status_code == 404
        r = ravi.patch(f"/api/v1/career/experience/{eid}", json={"title": "x"}, headers=_h(ravi))
        assert r.status_code == 404
        assert ravi.get("/api/v1/career/profile/history").json()["items"] == []
        r = ravi.post("/api/v1/career/skills", json={"name": "Kotlin"}, headers=_h(ravi))
        assert r.status_code == 201  # his own copy
        assert asha.get("/api/v1/career/profile").json()["profile"]["version"] == 2


def test_role_families_stay_with_their_owner(tenant_svc: Services) -> None:  # G1-4
    asha, ravi = (_client(tenant_svc, e) for e in USERS)
    with asha, ravi:
        r = asha.post("/api/v1/career/roles", json={"family": "data_engineering"}, headers=_h(asha))
        assert r.status_code == 201, r.text
        rid = r.json()["role"]["id"]
        assert ravi.get("/api/v1/career/roles").json()["items"] == []
        assert ravi.get("/api/v1/career/search-strategy").json()["items"] == []
        r = ravi.patch(f"/api/v1/career/roles/{rid}", json={"state": "rejected"}, headers=_h(ravi))
        assert r.status_code == 404
        assert asha.get("/api/v1/career/roles").json()["items"][0]["state"] == "approved"


def test_search_preferences_stay_with_their_owner(tenant_svc: Services) -> None:  # G1-4
    asha, ravi = (_client(tenant_svc, e) for e in USERS)
    with asha, ravi:
        r = asha.put("/api/v1/preferences/locations", headers=_h(asha),
                     json=[{"country_code": "IN", "city": "Pune"}])  # fmt: skip
        assert r.status_code == 200, r.text
        r = asha.patch("/api/v1/preferences/search", headers=_h(asha), json={"min_relevance": 80})
        assert r.status_code == 200
        theirs = ravi.get("/api/v1/preferences").json()
        assert theirs["locations"] == [] and theirs["search"] is None
        r = ravi.put("/api/v1/preferences/locations", headers=_h(ravi), json=[])
        assert r.status_code == 200  # replaces only his own list
        mine = asha.get("/api/v1/preferences").json()
        assert [p["city"] for p in mine["locations"]] == ["Pune"]
        assert mine["search"]["min_relevance"] == 80


def test_candidate_selection_crosses_users_but_reads_nothing_else(
    tenant_svc: Services,
    api_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # G1-4: match_candidates is the only cross-user read, and it returns ids only
    job = uuid.UUID(_job(api_svc))
    TaxonomyService(sessions).backfill()
    asha, ravi = (_client(tenant_svc, e) for e in USERS)
    with asha, ravi:
        r = asha.post("/api/v1/career/roles", json={"family": "java_backend"}, headers=_h(asha))
        assert r.status_code == 201, r.text
        r = ravi.post("/api/v1/career/roles", json={"family": "frontend"}, headers=_h(ravi))
        assert r.status_code == 201
    with tenant_svc.matching._sessions() as s:  # the probe role, no user in scope
        assert s.scalar(text("SELECT count(*) FROM candidate_role")) == 0  # RLS hides rows
    found = tenant_svc.matching.candidates([job])
    with sessions() as s:
        asha_id = s.scalar(select(AppUser.id).where(AppUser.email == USERS[0]))
    assert found == {asha_id: [job]}
