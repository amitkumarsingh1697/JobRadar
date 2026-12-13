"""Free beta plan and usage (M5.6): API-AUTH-22/23, API-OPS-10; TC-BILL-06, PRD-BILL-002."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.bootstrap import Services
from jobradar.config.settings import Mode
from jobradar.infrastructure.db.models import AppUser, Notification
from jobradar.infrastructure.db.scope import user_scope
from jobradar.interfaces.api.app import create_app
from tests.integration.test_accounts import (
    PHRASE,
    _body,
    _h,
    saas_svc,  # noqa: F401 (fixture)
    web,  # noqa: F401 (fixture)
)
from tests.integration.test_api import ORIGIN, _headers, _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_editions import SAAS_ORIGIN

pytestmark = pytest.mark.integration


def _usage(client: TestClient) -> dict[str, dict[str, object]]:
    body = client.get("/api/v1/me/usage").json()["usage"]
    return {i["metric"]: i for i in body["items"]}


def test_beta_limits_apply_to_every_account(
    web: TestClient,  # noqa: F811
    saas_svc: Services,  # noqa: F811
    sessions: sessionmaker[Session],
) -> None:  # TC-BILL-06, PRD-BILL-002, PRD-BILL-006
    if saas_svc.plans.plan.key != "beta":
        pytest.skip("the SaaS leg builds the beta plan's services")
    web.post("/api/v1/auth/register", json=_body(), headers=_h(web))
    r = web.post("/api/v1/auth/session", json={"email": "asha@example.com",
                                               "password": PHRASE}, headers=_h(web))  # fmt: skip
    assert r.status_code == 200
    with sessions() as s:
        uid = s.scalar(select(AppUser.id).where(AppUser.email == "asha@example.com"))
    assert uid is not None

    plans = TestClient(create_app(saas_svc), base_url=SAAS_ORIGIN).get("/api/v1/plans")
    assert plans.status_code == 200 and plans.json()["plans"][0]["key"] == "beta"

    usage = web.get("/api/v1/me/usage").json()["usage"]
    assert usage["plan"] == "beta" and "Data export and account deletion" in usage["included"]

    for n in range(5):
        made = web.post("/api/v2/saved-searches", json={"name": f"S{n}", "filters": {}},
                        headers=_h(web))  # fmt: skip
        assert made.status_code in (200, 201), made.text
    sixth = web.post("/api/v2/saved-searches", json={"name": "S6", "filters": {}}, headers=_h(web))
    assert sixth.status_code == 429 and sixth.json()["error"]["code"] == "quota_exceeded"
    assert _usage(web)["saved_searches"]["used"] == 5

    # Telegram alerts beyond 20 a day are kept in the inbox but not sent.
    with user_scope(uid):
        for i in range(21):
            saas_svc.notifications.enqueue("job_alert", f"alert:{i}", {"job_id": "x"})
    with sessions() as s:
        statuses = s.scalars(select(Notification.status).where(Notification.user_id == uid)).all()
    assert statuses.count("suppressed") == 1 and len(statuses) == 21
    row = _usage(web)["instant_alerts"]
    assert row["used"] == 20 and row["limit"] == 20 and row["resets_at"]

    with TestClient(create_app(saas_svc), base_url=SAAS_ORIGIN) as admin:
        _login(admin, saas_svc)
        seen = admin.get(f"/api/v1/admin/users/{uid}/usage")
        assert seen.status_code == 200
        assert {i["metric"]: i["used"] for i in seen.json()["usage"]["items"]}[
            "saved_searches"
        ] == 5
        assert admin.get("/api/v1/admin/users/not-a-user/usage").status_code == 404
    assert web.get(f"/api/v1/admin/users/{uid}/usage").status_code in (403, 404)


def test_personal_edition_is_unlimited(api_svc: Services) -> None:  # noqa: F811
    if api_svc.settings.mode is Mode.SAAS:
        pytest.skip("this leg runs the SaaS edition")
    with TestClient(create_app(api_svc), base_url=ORIGIN) as c:
        _login(c, api_svc)
        usage = c.get("/api/v1/me/usage").json()["usage"]
        assert usage["plan"] == "self_hosted"
        assert all(i["limit"] is None for i in usage["items"])
        for n in range(6):
            made = c.post("/api/v2/saved-searches", json={"name": f"S{n}", "filters": {}},
                          headers=_headers(c))  # fmt: skip
            assert made.status_code in (200, 201), made.text
