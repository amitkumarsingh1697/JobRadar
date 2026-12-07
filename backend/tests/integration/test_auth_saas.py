"""SaaS sign-in hardening against PostgreSQL and the API: AUTH review F-4 and F-7."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.auth import DbFailureLimiter, RateLimitedError
from jobradar.bootstrap import Services
from jobradar.config.settings import Mode
from jobradar.infrastructure.db.models import AuthFailure
from jobradar.interfaces.api.app import create_app
from tests.integration.test_api import _login
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_editions import SAAS_ORIGIN, _in

pytestmark = pytest.mark.integration
PHRASE = "violet-harbor-71-quietly-folds"  # not on the breached list
T0 = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def limiter(sessions: sessionmaker[Session], clock: Clock) -> DbFailureLimiter:
    return DbFailureLimiter(sessions, clock=clock)


def _fail(limiter: DbFailureLimiter, ip: str, account: str, times: int) -> None:
    for _ in range(times):
        limiter.check(ip, account)
        limiter.fail(ip, account)


def test_five_failures_lock_that_account_from_that_network_only(
    limiter: DbFailureLimiter, clock: Clock
) -> None:  # F-4, RL-AUTH
    _fail(limiter, "198.51.100.7", "Asha@Example.com", 5)
    with pytest.raises(RateLimitedError) as exc:
        limiter.check("198.51.100.99", "asha@example.com")  # same /24, same account
    assert 0 < exc.value.retry_after_s <= 15 * 60 + 1
    limiter.check("198.51.100.7", "ravi@example.com")  # others on that network still may
    limiter.check("203.0.113.5", "asha@example.com")  # and the owner elsewhere: no lockout
    clock.now += timedelta(minutes=15, seconds=1)
    limiter.check("198.51.100.7", "asha@example.com")


def test_twenty_failures_an_hour_lock_the_network(limiter: DbFailureLimiter) -> None:
    for n in range(4):
        _fail(limiter, "198.51.100.7", f"user{n}@example.com", 5)
    with pytest.raises(RateLimitedError):
        limiter.check("198.51.100.8", "new@example.com")
    limiter.check("2001:db8:1:200::1", "new@example.com")  # another network is fine


def test_success_clears_the_account_and_old_rows_go(
    limiter: DbFailureLimiter, clock: Clock, sessions: sessionmaker[Session]
) -> None:
    _fail(limiter, "198.51.100.7", "asha@example.com", 4)
    limiter.reset("198.51.100.7", "asha@example.com")
    _fail(limiter, "198.51.100.7", "asha@example.com", 4)  # counting starts again
    clock.now += timedelta(hours=2)
    limiter.fail("203.0.113.5", "x@example.com")  # a write also purges expired rows
    with sessions() as s:
        keys = s.scalars(select(AuthFailure.key)).all()
        assert len(keys) == 2 and all("203.0.113.0/24" in k for k in keys)
        assert not any("asha" in k for k in keys)  # accounts are stored hashed


def test_limiter_is_shared_between_processes(sessions: sessionmaker[Session], clock: Clock) -> None:
    one, two = DbFailureLimiter(sessions, clock=clock), DbFailureLimiter(sessions, clock=clock)
    _fail(one, "198.51.100.7", "asha@example.com", 3)
    _fail(two, "198.51.100.7", "asha@example.com", 2)
    with pytest.raises(RateLimitedError):
        one.check("198.51.100.7", "asha@example.com")
    with sessions() as s:
        assert s.scalar(select(func.count()).select_from(AuthFailure)) == 10


@pytest.fixture
def saas(api_svc: Services) -> Iterator[TestClient]:  # noqa: F811
    with TestClient(create_app(_in(api_svc, Mode.SAAS)), base_url=SAAS_ORIGIN) as c:
        yield c


def test_saas_cookies_are_host_prefixed_secure_and_lax(
    saas: TestClient,
    api_svc: Services,  # noqa: F811
) -> None:  # F-7
    _login(saas, api_svc)
    session = saas.cookies.get("__Host-jr_session")
    assert session and saas.cookies.get("__Host-jr_csrf")
    assert saas.cookies.get("jr_session") is None
    me = saas.get("/api/v1/auth/me")
    assert me.status_code == 200
    raw = me.request.headers.get("cookie", "")
    assert "__Host-jr_session=" in raw


def test_saas_login_sets_cookie_attributes(saas: TestClient, api_svc: Services) -> None:  # noqa: F811
    api_svc.auth.set_password(Actor.cli(), "owner", PHRASE)
    token = saas.get("/api/v1/auth/csrf").json()["csrf_token"]
    r = saas.post(
        "/api/v1/auth/session",
        json={"email": "owner@localhost", "password": PHRASE},
        headers={"Origin": SAAS_ORIGIN, "X-CSRF-Token": token},
    )
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    session = next(c for c in cookies if c.startswith("__Host-jr_session="))
    assert "Secure" in session and "HttpOnly" in session
    assert "SameSite=lax" in session and "Path=/" in session and "Domain" not in session
