"""Your data (M5.1): export (API-AUTH-17..19) and account deletion (API-AUTH-20..21).

TC-PRIV-02 export holds your records and no secrets; TC-PRIV-03 once-only download;
TC-PRIV-04 deletion needs the password, can be cancelled, and erases after the grace
period; TC-PRIV-05 the personal edition has no account deletion.
"""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.accounts import DELETION_GRACE
from jobradar.application.schedules import ScheduleService
from jobradar.application.worker import ACCOUNT_TASK, Worker
from jobradar.bootstrap import Services
from jobradar.config.settings import Mode
from jobradar.infrastructure.db.models import (
    AppUser,
    DataExport,
    Task,
    UserConsent,
    UserIdentity,
    WebSession,
)
from jobradar.interfaces.api.app import create_app
from tests.integration.test_accounts import (
    PHRASE,
    _body,
    _h,
    _user,
    saas_svc,  # noqa: F401 (fixture)
    web,  # noqa: F401 (fixture)
)
from tests.integration.test_api import ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_editions import SAAS_ORIGIN
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns

pytestmark = pytest.mark.integration


def _sign_up_and_in(client: TestClient, email: str = "asha@example.com") -> None:
    client.post("/api/v1/auth/register", json=_body(email), headers=_h(client))
    r = client.post(
        "/api/v1/auth/session", json={"email": email, "password": PHRASE}, headers=_h(client)
    )
    assert r.status_code == 200, r.text


def _zip(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        return {n: zf.read(n).decode("utf-8", "replace") for n in zf.namelist()}


# ------------------------------------------------------------------------ export


def test_export_holds_your_records_once_and_never_secrets(
    web: TestClient,  # noqa: F811
    saas_svc: Services,  # noqa: F811
) -> None:  # TC-PRIV-02, TC-PRIV-03
    _sign_up_and_in(web)
    web.post("/api/v1/me/consents", json={"kind": "marketing", "granted": True}, headers=_h(web))

    made = web.post("/api/v1/me/export", headers=_h(web))
    assert made.status_code == 201, made.text
    export = made.json()["export"]
    assert export["status"] == "ready" and export["size_bytes"] > 0
    again = web.post("/api/v1/me/export", headers=_h(web))
    assert again.status_code == 429 and again.json()["error"]["code"] == "rate_limited"
    assert [e["id"] for e in web.get("/api/v1/me/exports").json()["items"]] == [export["id"]]

    got = web.get(f"/api/v1/me/export/{export['id']}/download")
    assert got.status_code == 200
    assert got.headers["content-type"] == "application/zip"
    assert "no-store" in got.headers["cache-control"]
    files = _zip(got.content)
    assert {"account.json", "consents.json", "README.txt"} <= set(files)
    assert "asha@example.com" in files["account.json"]
    assert '"marketing"' in files["consents.json"]
    blob = "\n".join(files.values())
    for secret in ("password_hash", "token_hash", "$argon2", "ciphertext"):
        assert secret not in blob

    gone = web.get(f"/api/v1/me/export/{export['id']}/download")
    assert gone.status_code == 410 and gone.json()["error"]["code"] == "token_expired"
    assert web.get("/api/v1/me/exports").json()["items"][0]["status"] == "downloaded"


def test_an_export_belongs_to_its_owner_and_expires(
    web: TestClient,  # noqa: F811
    saas_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-PRIV-03, cross-tenant
    _sign_up_and_in(web)
    export = web.post("/api/v1/me/export", headers=_h(web)).json()["export"]

    with TestClient(create_app(saas_svc), base_url=SAAS_ORIGIN) as other:
        _sign_up_and_in(other, "bina@example.com")
        assert other.get("/api/v1/me/exports").json()["items"] == []
        theirs = other.get(f"/api/v1/me/export/{export['id']}/download")
        assert theirs.status_code == 404
        assert other.get("/api/v1/me/export/not-a-uuid/download").status_code == 404

    with sessions() as s:
        s.execute(update(DataExport).values(expires_at=datetime.now(UTC) - timedelta(minutes=1)))
        s.commit()
    assert saas_svc.account_data.expire() == 1
    assert saas_svc.account_data.expire() == 0
    late = web.get(f"/api/v1/me/export/{export['id']}/download")
    assert late.status_code == 410
    assert not list((saas_svc.settings.data_dir / "exports").glob("*.zip"))


def test_personal_edition_exports_but_never_deletes_the_owner(
    api_svc: Services,  # noqa: F811
) -> None:  # TC-PRIV-05
    if api_svc.settings.mode is Mode.SAAS:
        pytest.skip("this leg runs the SaaS edition")
    with TestClient(create_app(api_svc), base_url=ORIGIN) as client:
        _login(client, api_svc)
        made = client.post("/api/v1/me/export", headers=_headers(client))
        assert made.status_code == 201, made.text
        r = client.request(
            "DELETE", "/api/v1/me", json={"password": "x" * 12}, headers=_headers(client)
        )
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_available_in_mode"


# ---------------------------------------------------------------------- deletion


def test_deletion_needs_the_password_and_can_be_cancelled(
    web: TestClient,  # noqa: F811
) -> None:  # TC-PRIV-04, API-AUTH-20..21
    _sign_up_and_in(web)
    wrong = web.request(
        "DELETE", "/api/v1/me", json={"password": "not-the-password-at-all"}, headers=_h(web)
    )
    assert wrong.status_code == 403 and wrong.json()["error"]["code"] == "reauth_required"
    assert web.get("/api/v1/me").json()["user"]["deletion_requested_at"] is None

    asked = web.request("DELETE", "/api/v1/me", json={"password": PHRASE}, headers=_h(web))
    assert asked.status_code == 202, asked.text
    when = datetime.fromisoformat(asked.json()["purge_after"])
    assert timedelta(days=13) < when - datetime.now(UTC) <= DELETION_GRACE
    me = web.get("/api/v1/me")
    assert me.status_code == 200  # still signed in during the grace period
    assert me.json()["user"]["deletion_requested_at"] is not None

    kept = web.post("/api/v1/me/deletion/cancel", headers=_h(web))
    assert kept.status_code == 200 and kept.json() == {"deletion_requested": False}
    assert web.get("/api/v1/me").json()["user"]["deletion_requested_at"] is None
    assert web.post("/api/v1/me/deletion/cancel", headers=_h(web)).status_code == 409


def test_an_account_is_erased_after_the_grace_period(
    web: TestClient,  # noqa: F811
    saas_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-PRIV-04
    _sign_up_and_in(web)
    web.post("/api/v1/me/export", headers=_h(web))
    with TestClient(create_app(saas_svc), base_url=SAAS_ORIGIN) as other:
        _sign_up_and_in(other, "bina@example.com")
    assert web.request("DELETE", "/api/v1/me", json={"password": PHRASE},
                       headers=_h(web)).status_code == 202  # fmt: skip
    uid = _user(sessions).id

    # Not yet due: nothing happens.
    assert saas_svc.accounts.purge_due(saas_svc.account_data.purge_user) == []
    with sessions() as s:
        s.execute(
            update(AppUser)
            .where(AppUser.id == uid)
            .values(deleted_at=datetime.now(UTC) - DELETION_GRACE - timedelta(hours=1))
        )
        s.commit()
    assert saas_svc.accounts.purge_due(saas_svc.account_data.purge_user) == [str(uid)]

    with sessions() as s:
        user = s.get(AppUser, uid)
        assert user is not None and user.status == "deleted"
        assert user.email.endswith("@deleted.invalid") and user.display_name is None
        for model in (DataExport, WebSession, UserIdentity):
            left = s.scalar(select(func.count()).select_from(model).where(model.user_id == uid))
            assert left == 0, model.__name__
        # The consent log is kept as the record of what was agreed, now anonymous.
        assert s.scalar(select(func.count()).select_from(UserConsent)
                        .where(UserConsent.user_id == uid))  # fmt: skip
        bina = s.scalar(select(AppUser).where(AppUser.email == "bina@example.com"))
        assert bina is not None and bina.status == "pending_verification"
    assert not list((saas_svc.settings.data_dir / "exports").glob("*.zip"))
    assert web.get("/api/v1/me").status_code == 401
    r = web.post(
        "/api/v1/auth/session",
        json={"email": "asha@example.com", "password": PHRASE},
        headers=_h(web),
    )
    assert r.status_code == 401


def test_the_worker_queues_account_upkeep_once_a_day(
    sessions: sessionmaker[Session],
) -> None:
    calls: list[int] = []

    def upkeep() -> dict[str, int]:
        calls.append(1)
        return {"exports_expired": 0, "accounts_erased": 0}

    worker = Worker(
        sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), ScheduleService(sessions),
        tick_s=60, account_upkeep=upkeep,
    )  # fmt: skip
    worker._stop.set()  # queue only
    try:
        worker._queue_account_upkeep(datetime(2026, 12, 13, 1, 0, tzinfo=UTC))
        worker._queue_account_upkeep(datetime(2026, 12, 13, 9, 0, tzinfo=UTC))
        with sessions() as s:
            keys = [t.idempotency_key for t in s.query(Task).filter(Task.kind == ACCOUNT_TASK)]
        assert keys == ["account-upkeep:2026-12-13"]
        assert worker._run_account_upkeep(None, {}) == {  # type: ignore[arg-type]
            "exports_expired": 0,
            "accounts_erased": 0,
        }
        assert calls == [1]
    finally:
        worker.stop()
