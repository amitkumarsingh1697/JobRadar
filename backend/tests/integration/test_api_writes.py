"""Web API write endpoints: runs, background tasks, schedules, preferences, companies."""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.worker import Worker, wait_for
from jobradar.bootstrap import Services
from jobradar.infrastructure.crypto import init_data_key
from jobradar.infrastructure.db.models import AuditEvent
from jobradar.interfaces.api.app import create_app
from tests.integration.helpers import fake_fetcher_factory
from tests.integration.test_api import (  # noqa: F401
    _SAAS,
    ORIGIN,
    _headers,
    _job,
    _login,
    svc,
)
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns
from tests.unit.test_feeds import item, rss

pytestmark = pytest.mark.integration
API = "/api/v1"


@pytest.fixture
def runs() -> FakeRuns:
    return FakeRuns()


@pytest.fixture
def app_svc(svc: Services, sessions: sessionmaker[Session], runs: FakeRuns) -> Iterator[Services]:  # noqa: F811
    worker = Worker(sessions, runs, FakeDiscovery(), FakeMaterials(), svc.schedules)  # type: ignore[arg-type]
    yield dataclasses.replace(svc, worker=worker)
    worker.stop(wait=True)


@pytest.fixture
def owner(app_svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(app_svc), base_url=ORIGIN) as c:
        _login(c, app_svc)
        yield c


def _post(c: TestClient, path: str, body: Any = None) -> Any:
    return c.post(API + path, json=body, headers=_headers(c))


# ------------------------------------------------------------------ guards


@pytest.mark.personal
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/runs"),
        ("post", f"/runs/{uuid.uuid4()}/cancel"),
        ("post", "/discovery/runs"),
        ("post", f"/jobs/{uuid.uuid4()}/materials"),
        ("post", "/schedules"),
        ("post", "/schedules/preview"),
        ("patch", f"/schedules/{uuid.uuid4()}"),
        ("delete", f"/schedules/{uuid.uuid4()}"),
        ("patch", "/preferences"),
        ("post", "/companies"),
        ("post", f"/companies/{uuid.uuid4()}/decision"),
        ("post", f"/jobs/{uuid.uuid4()}/apply-assist"),
        ("post", f"/apply-assist/{uuid.uuid4()}/stop"),
        ("post", f"/materials/{uuid.uuid4()}/review"),
    ],
)
def test_writes_need_csrf_and_a_session(app_svc: Services, method: str, path: str) -> None:
    with TestClient(create_app(app_svc), base_url=ORIGIN) as c:
        assert getattr(c, method)(API + path).status_code == 403  # no CSRF token
        r = c.request(method.upper(), API + path, json={}, headers=_headers(c))
        assert r.status_code == 401  # CSRF fine, but nobody is signed in


@pytest.mark.personal
@pytest.mark.parametrize(
    "path",
    [
        "/schedules",
        f"/schedules/{uuid.uuid4()}",
        "/preferences",
        f"/tasks/{'a' * 32}",
        "/apply-assist",
        f"/apply-assist/{uuid.uuid4()}",
        f"/apply-assist/{uuid.uuid4()}/screenshot",
        f"/jobs/{uuid.uuid4()}/apply-assist",
    ],
)
def test_reads_need_a_session(app_svc: Services, path: str) -> None:
    with TestClient(create_app(app_svc), base_url=ORIGIN) as c:
        assert c.get(API + path).status_code == 401


# -------------------------------------------------------------------- runs


def test_start_run_now(owner: TestClient, runs: FakeRuns, app_svc: Services) -> None:
    r = _post(owner, "/runs", {"sources": ["greenhouse"]})
    assert r.status_code == 202 and r.json()["status"] == "queued"
    assert runs.started == [("manual_web", None)]
    assert _post(owner, "/runs").status_code == 202  # no body is fine
    runs.busy = True
    r = _post(owner, "/runs")
    assert r.status_code == 409 and r.json()["error"]["code"] == "run_already_active"


@pytest.mark.parametrize(
    "body",
    [{"sources": ["Bad Source"]}, {"sources": "greenhouse"}, {"extra": 1}, {"sources": ["a"] * 51}],
)
def test_start_run_validates(owner: TestClient, body: Any) -> None:
    assert _post(owner, "/runs", body).status_code == 422


def test_cancel_unknown_run(owner: TestClient) -> None:
    assert _post(owner, f"/runs/{uuid.uuid4()}/cancel").status_code == 404
    assert _post(owner, "/runs/not-a-uuid/cancel").status_code == 422


def test_cancel_a_queued_run(owner: TestClient, app_svc: Services) -> None:
    rid = app_svc.runs.start_run(dataclasses.replace(_cli()), "cli")
    r = _post(owner, f"/runs/{rid}/cancel")
    assert r.status_code == 200 and r.json()["run"]["status"] == "cancelled"


def _cli() -> Any:
    from jobradar.application.actor import Actor

    return Actor.cli()


# ------------------------------------------------------------------- tasks


@pytest.mark.personal
def test_generate_materials_returns_a_task(owner: TestClient, app_svc: Services) -> None:
    job_id = _job(app_svc)
    r = _post(owner, f"/jobs/{job_id}/materials", {"kind": "resume_in"})
    assert r.status_code == 202
    task = r.json()["task"]
    assert task["status"] in ("queued", "running", "succeeded")
    wait_for(app_svc.worker, task["id"], 5)
    got = owner.get(f"{API}/tasks/{task['id']}").json()["task"]
    assert got["status"] == "succeeded" and got["result"]["material_id"] == "m1"


@pytest.mark.personal
@pytest.mark.parametrize(
    "body", [{"kind": "resume"}, {"kind": "resume_in; drop"}, {}, {"kind": "resume_in", "x": 1}]
)
def test_generate_validates(owner: TestClient, body: Any) -> None:
    assert _post(owner, f"/jobs/{uuid.uuid4()}/materials", body).status_code == 422


@pytest.mark.parametrize(("task_id", "status"), [("a" * 32, 404), ("../etc", 404), ("Z" * 32, 422)])
def test_unknown_or_bad_task(owner: TestClient, task_id: str, status: int) -> None:
    assert owner.get(f"{API}/tasks/{task_id}").status_code == status


def test_discovery_now(owner: TestClient) -> None:
    r = _post(owner, "/discovery/runs")
    assert r.status_code == 202 and r.json()["task"]["kind"] == "company_discovery"


# --------------------------------------------------------------- schedules


def test_schedule_lifecycle(owner: TestClient, sessions: sessionmaker[Session]) -> None:
    r = _post(owner, "/schedules", {"name": "Morning", "kind": "pipeline", "cron": "daily_9am"})
    assert r.status_code == 201, r.text
    sid = r.json()["schedule"]["id"]
    listing = owner.get(f"{API}/schedules").json()
    assert [s["id"] for s in listing["items"]] == [sid]
    assert "every_6_hours" in listing["presets"]

    r = owner.patch(f"{API}/schedules/{sid}", json={"cron": "0 18 * * *"}, headers=_headers(owner))
    assert r.json()["schedule"]["cron"] == "0 18 * * *"
    assert _post(owner, f"/schedules/{sid}/pause").json()["schedule"]["enabled"] is False
    assert _post(owner, f"/schedules/{sid}/resume").json()["schedule"]["enabled"] is True
    detail = owner.get(f"{API}/schedules/{sid}").json()
    assert [e["kind"] for e in detail["events"]] == ["resumed", "paused"]
    assert owner.delete(f"{API}/schedules/{sid}", headers=_headers(owner)).json() == {
        "deleted": True
    }
    assert owner.get(f"{API}/schedules/{sid}").status_code == 404
    with sessions() as db:
        audited = list(
            db.scalars(select(AuditEvent.actor_kind).where(AuditEvent.action.like("schedule.%")))
        )
    assert audited and set(audited) == {"web"}


@pytest.mark.parametrize(
    "body",
    [
        {"name": "x", "kind": "pipeline", "cron": "* * * * *"},
        {"name": "x", "kind": "pipeline", "cron": "not cron"},
        {"name": "x", "kind": "pipeline", "cron": "hourly", "timezone": "Nowhere/City"},
        {"name": "x", "kind": "evil", "cron": "hourly"},
        {"name": "<b>x</b>", "kind": "pipeline", "cron": "hourly"},
        {"name": "x", "kind": "pipeline", "cron": "hourly", "params": {"sql": "1;--"}},
        {"name": "x", "kind": "pipeline", "cron": "hourly", "unexpected": True},
        {"kind": "pipeline", "cron": "hourly"},
    ],
)
def test_schedule_validation(owner: TestClient, body: Any) -> None:
    r = _post(owner, "/schedules", body)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_failed"


def test_schedule_preview(owner: TestClient) -> None:
    r = _post(owner, "/schedules/preview", {"cron": "twice_daily"})
    assert r.status_code == 200 and len(r.json()["next"]) == 5
    assert _post(owner, "/schedules/preview", {"cron": "*/1 * * * *"}).status_code == 422


def test_unknown_schedule_actions_are_404(owner: TestClient) -> None:
    sid = uuid.uuid4()
    assert _post(owner, f"/schedules/{sid}/pause").status_code == 404
    r = owner.patch(f"{API}/schedules/{sid}", json={"name": "y"}, headers=_headers(owner))
    assert r.status_code == 404


# ------------------------------------------------------------- preferences


def test_preferences_read_and_set(owner: TestClient) -> None:
    before = owner.get(f"{API}/preferences").json()
    assert "preferences" in before and isinstance(before["revision"], int)
    r = owner.patch(
        f"{API}/preferences",
        json={"path": "freshness.flag_days", "value": "21"},
        headers=_headers(owner),
    )
    assert r.status_code == 200, r.text
    assert r.json()["preferences"]["freshness"]["flag_days"] == 21
    assert r.json()["revision"] == before["revision"] + 1


@pytest.mark.parametrize(
    "body",
    [
        {"path": "freshness.flag_days", "value": "not a number"},
        {"path": "no.such.path", "value": "1"},
        {"path": "freshness.flag_days'; DROP TABLE job;--", "value": "1"},
        {"path": "FRESHNESS.flag_days", "value": "1"},
        {"path": "freshness.flag_days", "value": "x" * 2001},
    ],
)
def test_preference_validation(owner: TestClient, body: Any) -> None:
    r = owner.patch(f"{API}/preferences", json=body, headers=_headers(owner))
    assert r.status_code == 422


# --------------------------------------------------------------- companies


def test_company_decision(owner: TestClient, app_svc: Services) -> None:
    from jobradar.application.company_registry import company_for
    from jobradar.infrastructure.db.session import transaction

    with transaction(app_svc.discovery._sessions) as db:
        cid = str(company_for(db, "Acme Robotics", "manual").id)
    r = _post(owner, f"/companies/{cid}/decision?idempotency_key=k1", {"status": "approved"})
    assert r.status_code == 200, r.text
    assert r.json()["result"]["company"]["status"] == "approved"
    again = _post(owner, f"/companies/{cid}/decision?idempotency_key=k1", {"status": "approved"})
    assert again.json()["result"]["applied"] is False
    detail = owner.get(f"{API}/companies/{cid}").json()["company"]
    assert detail["company"]["name"] == "Acme Robotics"
    bad = _post(owner, f"/companies/{cid}/decision", {"status": "rejected", "reason": "meh"})
    assert bad.status_code == 422


@pytest.mark.parametrize(
    "body",
    [{"status": "deleted"}, {"status": "approved", "note": "x" * 1001}, {}, {"status": "APPROVED"}],
)
def test_company_decision_validation(owner: TestClient, body: Any) -> None:
    assert _post(owner, f"/companies/{uuid.uuid4()}/decision", body).status_code == 422


def test_company_decision_unknown_company(owner: TestClient) -> None:
    r = _post(owner, f"/companies/{uuid.uuid4()}/decision", {"status": "approved"})
    assert r.status_code == 404


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:5544/", "file:///etc/passwd", "javascript:alert(1)", "http://10.0.0.1/x"],
)
def test_add_company_refuses_unsafe_urls(owner: TestClient, url: str) -> None:
    r = _post(owner, "/companies", {"url": url})
    assert r.status_code == 422, r.text


# ------------------------------------------------------------------- page


def test_head_on_the_page(owner: TestClient) -> None:
    r = owner.head("/")
    assert r.status_code == 200
    assert r.headers["x-frame-options"] == "DENY"


# ------------------------------------------------------------------ telegram


@pytest.fixture
def tg_owner(app_svc: Services, sessions: sessionmaker[Session]) -> Iterator[TestClient]:
    from jobradar.application.telegram import TelegramService
    from tests.integration.test_telegram import KEY, Bots

    services = dataclasses.replace(
        app_svc,
        telegram=TelegramService(sessions, lambda: KEY, Bots()),  # type: ignore[arg-type]
    )
    with TestClient(create_app(services), base_url=ORIGIN) as c:
        _login(c, services)
        yield c


@pytest.mark.personal
def test_telegram_token_needs_the_password_and_is_never_returned(tg_owner: TestClient) -> None:
    from tests.integration.test_api import PASSWORD
    from tests.integration.test_telegram import TOKEN

    st = tg_owner.get(f"{API}/integrations/telegram").json()
    assert st["telegram"]["status"] == "not_configured"
    wrong = _post(tg_owner, "/integrations/telegram/token", {"token": TOKEN, "password": "nope"})
    assert wrong.status_code == 403 and wrong.json()["error"]["code"] == "password_incorrect"
    assert TOKEN not in wrong.text
    bad = _post(tg_owner, "/integrations/telegram/token", {"token": "x", "password": PASSWORD})
    assert bad.status_code == 422 and "x" not in bad.json()["error"]["message"].split()
    ok = _post(tg_owner, "/integrations/telegram/token", {"token": TOKEN, "password": PASSWORD})
    assert ok.status_code == 200, ok.text
    assert ok.json()["telegram"]["bot_username"] == "amit_jobradar_bot"
    for r in (ok, tg_owner.get(f"{API}/integrations/telegram")):
        assert TOKEN not in r.text and "AAEhBP0av" not in r.text
    assert "AAEhBP0av" not in tg_owner.get(f"{API}/openapi.json").text


@pytest.mark.personal
def test_telegram_pairing_over_the_api(tg_owner: TestClient) -> None:
    from tests.integration.test_api import PASSWORD
    from tests.integration.test_telegram import TOKEN

    _post(tg_owner, "/integrations/telegram/token", {"token": TOKEN, "password": PASSWORD})
    assert _post(tg_owner, "/integrations/telegram/pairing", {"password": "no"}).status_code == 403
    r = _post(tg_owner, "/integrations/telegram/pairing", {"password": PASSWORD})
    assert r.status_code == 200 and r.json()["pairing"]["link"].startswith("https://t.me/")
    assert (
        _post(tg_owner, f"/integrations/telegram/pairing/{uuid.uuid4()}/confirm").status_code == 404
    )
    assert _post(tg_owner, "/integrations/telegram/test").status_code == 409
    assert _post(tg_owner, "/integrations/telegram/unlink").json() == {"unlinked": False}
    gone = tg_owner.delete(f"{API}/integrations/telegram", headers=_headers(tg_owner))
    assert gone.json()["telegram"]["status"] == "disconnected"


@pytest.mark.personal
@pytest.mark.parametrize(
    "path",
    [
        "/integrations/telegram/token",
        "/integrations/telegram/pairing",
        "/integrations/telegram/test",
    ],
)
def test_telegram_endpoints_are_private(app_svc: Services, path: str) -> None:
    with TestClient(create_app(app_svc), base_url=ORIGIN) as c:
        assert c.post(API + path, json={}, headers=_headers(c)).status_code == 401


# ------------------------------------------------------------------- Gmail


@pytest.mark.personal
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/integrations/gmail"),
        ("put", "/integrations/gmail/filters"),
        ("delete", "/integrations/gmail"),
        ("post", "/integrations/gmail/sync"),
        ("get", "/emails"),
        ("get", f"/emails/{uuid.uuid4()}"),
        ("post", f"/emails/{uuid.uuid4()}/accept"),
        ("post", f"/emails/{uuid.uuid4()}/dismiss"),
        ("post", f"/emails/{uuid.uuid4()}/undo"),
        ("post", f"/emails/{uuid.uuid4()}/kind"),
        ("post", f"/emails/{uuid.uuid4()}/done"),
    ],
)
def test_gmail_endpoints_are_private(app_svc: Services, method: str, path: str) -> None:
    with TestClient(create_app(app_svc), base_url=ORIGIN) as c:
        r = c.request(method.upper(), API + path, json={}, headers=_headers(c))
        assert r.status_code == 401


@pytest.mark.personal
def test_gmail_api_status_filters_and_validation(owner: TestClient) -> None:
    st = owner.get(f"{API}/integrations/gmail").json()["gmail"]
    assert st["status"] == "not_configured" and st["pending_review"] == 0
    put = owner.put(
        f"{API}/integrations/gmail/filters",
        json={"senders": ["alerts@example.com"], "lookback_days": 14},
        headers=_headers(owner),
    )
    assert put.status_code == 200, put.text
    assert put.json()["gmail"]["filters"]["senders"] == ["alerts@example.com"]
    accounts = owner.get(f"{API}/integrations/gmail").json()["accounts"]
    assert [(a["id"], a["can_draft"]) for a in accounts] == [(1, False)]
    other = f"{API}/integrations/gmail?account_id=7"
    assert owner.delete(other, headers=_headers(owner)).status_code == 404
    for body in (
        {"lookback_days": 0},
        {"senders": ["a b"]},
        {"label": 'x"y'},
        {"unknown": 1},
        {"senders": ["a@b.co"] * 51},
    ):
        r = owner.put(f"{API}/integrations/gmail/filters", json=body, headers=_headers(owner))
        assert r.status_code == 422, body
    assert _post(owner, "/integrations/gmail/sync").status_code == 409  # not connected
    assert owner.get(f"{API}/emails").json() == {"emails": []}
    assert owner.get(f"{API}/emails?kind=nonsense").status_code == 422
    assert owner.get(f"{API}/emails?kind=x';--").status_code == 422
    assert owner.get(f"{API}/emails?review=maybe").status_code == 422
    assert owner.get(f"{API}/emails/{uuid.uuid4()}").status_code == 404
    assert owner.get(f"{API}/emails/not-a-uuid").status_code == 422
    assert _post(owner, f"/emails/{uuid.uuid4()}/dismiss").status_code == 404
    assert _post(owner, f"/emails/{uuid.uuid4()}/accept", {"status": "<script>"}).status_code == 404
    # JR-P1-02
    assert owner.get(f"{API}/emails?view=action").json() == {"emails": []}
    assert owner.get(f"{API}/emails?view=inbox").status_code == 422
    assert _post(owner, f"/emails/{uuid.uuid4()}/undo").status_code == 404
    assert _post(owner, f"/emails/{uuid.uuid4()}/done").status_code == 404
    assert _post(owner, f"/emails/{uuid.uuid4()}/kind", {"kind": "x';--"}).status_code == 422


@pytest.mark.personal
def test_apply_assist_api(owner: TestClient, app_svc: Services) -> None:
    job = _job(app_svc)
    r = owner.get(f"{API}/jobs/{job}/apply-assist")
    assert r.status_code == 200
    ready = r.json()["readiness"]
    assert ready["enabled"] is False and ready["resumes"] == [] and ready["active"] is None
    r = _post(owner, f"/jobs/{job}/apply-assist", {})
    assert r.status_code == 422 and "off" in r.json()["error"]["message"]
    r = _post(owner, f"/jobs/{job}/apply-assist", {"resume_id": "nope"})
    assert r.status_code == 422
    r = _post(owner, f"/jobs/{job}/apply-assist", {"extra": 1})
    assert r.status_code == 422
    assert owner.get(f"{API}/apply-assist").json()["items"] == []
    assert owner.get(f"{API}/apply-assist/{uuid.uuid4()}").status_code == 404
    assert owner.get(f"{API}/apply-assist/{uuid.uuid4()}/screenshot").status_code == 404
    assert _post(owner, f"/apply-assist/{uuid.uuid4()}/stop").status_code == 404
    assert _post(owner, f"/materials/{uuid.uuid4()}/review", {"reviewed": True}).status_code == 404


def test_bulk_company_decisions_and_paging(owner: TestClient, app_svc: Services) -> None:
    from jobradar.application.company_registry import company_for
    from jobradar.infrastructure.db.session import transaction

    with transaction(app_svc.discovery._sessions) as db:
        ids = []
        for i in range(3):
            c = company_for(db, f"Bulk API {i}", "manual")
            c.status = "suggested"
            ids.append(str(c.id))
    page = owner.get(f"{API}/companies", params={"status": "suggested", "limit": 2}).json()
    assert page["total"] == 3 and len(page["items"]) == 2
    both = owner.get(f"{API}/companies", params={"status": "suggested,approved", "q": "api 1"})
    assert [c["name"] for c in both.json()["items"]] == ["Bulk API 1"]
    missing = str(uuid.uuid4())
    r = _post(owner, "/companies/decisions?idempotency_key=b1",
              {"ids": [*ids, missing], "status": "rejected", "reason": "services"})  # fmt: skip
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert (result["applied"], result["failed"]) == (3, 1)
    assert [x["id"] for x in result["results"] if not x["ok"]] == [missing]
    assert owner.get(f"{API}/companies", params={"status": "suggested"}).json()["total"] == 0
    assert (
        _post(owner, "/companies/decisions", {"ids": [], "status": "approved"}).status_code == 422
    )
    too_many = {"ids": [str(uuid.uuid4()) for _ in range(201)], "status": "approved"}
    assert _post(owner, "/companies/decisions", too_many).status_code == 422
    bad = owner.get(f"{API}/companies", params={"status": "suggested,deleted"})
    assert bad.status_code == 422


def test_company_directory_api(owner: TestClient, app_svc: Services) -> None:
    from jobradar.application.actor import Actor
    from jobradar.infrastructure.enrich.wikidata_registry import RegistryRow

    app_svc.directory.import_rows(
        Actor.cli(),
        [RegistryRow("Q42", "Acme Corp", "https://acme.io", 20_000, "India")],
    )
    r = owner.get(f"{API}/companies/directory", params={"q": "acme"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] == 1 and body["items"][0]["tier"] == 1
    assert body["stats"]["entries"] == 1
    t = _post(owner, "/companies/directory/Q42/track", {"status": "priority"})
    assert t.status_code == 200, t.text
    assert t.json()["item"]["company_status"] == "priority"
    assert _post(owner, "/companies/directory/Q43/track", {}).status_code == 404
    assert _post(owner, "/companies/directory/x;drop/track", {}).status_code in (404, 422)
    assert owner.get(f"{API}/companies/directory", params={"tier": 9}).status_code == 422


@pytest.mark.personal
def test_application_review_and_submission_api(owner: TestClient, app_svc: Services) -> None:
    job, v2 = _job(app_svc), API.replace("v1", "v2")
    h = _headers(owner)
    url = f"{v2}/jobs/{job}/application"
    r = owner.get(url).json()["review"]
    assert r["route"] == "manual" and "no application link" in r["route_note"]
    assert owner.get(f"{v2}/jobs/{uuid.uuid4()}/application").status_code == 404
    assert owner.patch(url, json={"answers": {"x": "y"}}, headers=h).status_code == 422
    assert owner.patch(url, json={"extra": 1}, headers=h).status_code == 422
    approve = f"{url}/approve"
    assert owner.post(approve, json={"fingerprint": "x"}, headers=h).status_code == 422
    assert owner.post(approve, json={"fingerprint": r["fingerprint"]}, headers=h).status_code == 422

    # Not an email application, so there is nothing to draft.
    assert owner.post(f"{url}/draft", headers=h).status_code == 422
    assert owner.patch(url, json={"email": {"to": "x@y.example"}}, headers=h).status_code == 422
    assert owner.patch(url, json={"email": {"cc": "x"}}, headers=h).status_code == 422

    made = owner.post(f"{v2}/answers", json={"topic": "notice_period", "answer": "60 days"},
                      headers=h)  # fmt: skip
    assert made.status_code == 201
    got = owner.get(f"{v2}/answers").json()
    assert got["answers"][0]["answer"] == "60 days" and len(got["topics"]) == 8
    one = f"{v2}/answers/{made.json()['answer']['id']}"
    assert owner.delete(one, headers=h).status_code == 204
    assert owner.delete(one, headers=h).status_code == 404

    sent = owner.post(f"{v2}/jobs/{job}/submission", json={"via": "email", "reference": "R-1"},
                      headers=h).json()["application"]  # fmt: skip
    assert (sent["status"], sent["applied_via"], sent["applied_reference"]) == (
        "applied",
        "email",
        "R-1",
    )
    assert (
        owner.post(f"{v2}/jobs/{job}/submission", json={"via": "x"}, headers=h).status_code == 422
    )


@pytest.mark.skipif(_SAAS, reason="personal edition only")
def test_ai_provider_settings(owner: TestClient, app_svc: Services) -> None:  # JR-P2-05
    init_data_key(app_svc.settings.data_dir)
    v2, h = "/api/v2/ai", _headers(owner)
    ai = owner.get(v2).json()["ai"]
    assert ai["active"] is None and len(ai["providers"]) == 5  # llm_enabled=False here
    key = "sk-only-here"
    saved = owner.put(f"{v2}/providers/claude", json={"api_key": key, "model": "m-1"}, headers=h)
    assert saved.status_code == 200, saved.text
    assert saved.json()["provider"]["has_key"] is True
    assert key not in saved.text and key not in owner.get(v2).text
    # An invalid body must not echo the key back.
    bad = owner.put(f"{v2}/providers/claude", json={"api_key": key * 60}, headers=h)
    assert bad.status_code == 422 and key not in bad.text
    assert owner.put(f"{v2}/providers/claude", json={"monthly_token_limit": 5}, headers=h
                     ).status_code == 422  # fmt: skip
    untested = owner.post(f"{v2}/active", json={"provider": "claude", "agreed": True}, headers=h)
    assert untested.status_code == 409 and "Test Claude first" in untested.text
    assert owner.put(f"{v2}/providers/claude", json={"model": "x"}).status_code == 403  # CSRF
    assert owner.delete(f"{v2}/providers/claude", headers=h).status_code == 200
    assert owner.delete(f"{v2}/providers/claude", headers=h).status_code == 404
    assert owner.get(f"{v2}/providers/claude/models").status_code == 409


@pytest.mark.skipif(_SAAS, reason="personal edition only")
def test_own_sources_and_single_jobs(owner: TestClient, app_svc: Services) -> None:  # JR-P2-08
    v2, h = "/api/v2/sources", _headers(owner)
    pages = {
        "feeds.example/f": rss(item("Java Engineer at Acme")),
        "one.example/job": b'<title>Dev</title><script type="application/ld+json">'
        b'{"@type":"JobPosting","title":"Dev","hiringOrganization":{"name":"Acme"},'
        b'"description":"Java and Spring"}</script>',
    }

    def web(request: httpx.Request) -> httpx.Response:
        body = pages.get(request.headers["host"] + request.url.path)
        kind = {"content-type": "text/html"}
        return httpx.Response(200 if body else 404, content=body or b"", headers=kind)

    app_svc.own_sources._fetcher_factory = fake_fetcher_factory(web)
    app_svc.intake._fetcher_factory = fake_fetcher_factory(web)
    body = {"url": "https://feeds.example/f"}
    assert owner.post(v2, json=body).status_code == 403  # CSRF
    checked = owner.post(f"{v2}/check", json=body, headers=h).json()["check"]
    assert (checked["level"], checked["jobs"]) == ("partly", 1)
    assert owner.get(f"{v2}/feeds").json() == {"feeds": []}  # a check adds nothing
    assert owner.post(v2, json=body, headers=h).status_code == 201
    assert owner.post(v2, json=body, headers=h).status_code == 409
    refused = owner.post(v2, json={"url": "https://www.linkedin.com/jobs"}, headers=h)
    assert refused.status_code == 422 and "alert emails" in refused.text
    inside = owner.post(f"{v2}/check", json={"url": "http://127.0.0.1:8765/"}, headers=h)
    assert inside.status_code == 422
    (feed,) = owner.get(f"{v2}/feeds").json()["feeds"]
    path = f"{v2}/feeds/{feed['id']}"
    assert owner.patch(path, json={"paused": True}, headers=h).json()["feed"]["paused"] is True
    assert owner.delete(path, headers=h).status_code == 200
    assert owner.delete(path, headers=h).status_code == 404
    # One job, by link and by text.
    by_link = owner.post(f"{v2}/jobs", json={"url": "https://one.example/job"}, headers=h)
    assert by_link.status_code == 201 and by_link.json()["job"]["is_new"] is True
    text = {"title": "Lead", "company": "Globex", "text": "Java lead role in Pune"}
    assert owner.post(f"{v2}/jobs", json=text, headers=h).status_code == 201
    assert owner.post(f"{v2}/jobs", json={"text": "only text"}, headers=h).status_code == 422
    assert owner.post(f"{v2}/jobs", json={}, headers=h).status_code == 422
