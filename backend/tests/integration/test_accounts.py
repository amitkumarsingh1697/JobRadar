"""SaaS accounts (EB-017, PRD-AUTH-001..008): TC-AUTH-01..09 against PostgreSQL and the API.

Emails go to the local outbox (no provider is approved), so the tests read links there.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.accounts import (
    PRIVACY_VERSION,
    SIGNUPS_PER_HOUR,
    TERMS_VERSION,
    AccountService,
    Consents,
    Profile,
    TokenGoneError,
    normalize_email,
)
from jobradar.application.auth import DbFailureLimiter, NotAuthenticatedError, RateLimitedError
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.identity import MultiUserIdentity
from jobradar.application.mail import OutboxMailer
from jobradar.bootstrap import Services
from jobradar.config.settings import Mode
from jobradar.infrastructure.db.models import AppUser, UserConsent, WebSession
from jobradar.interfaces.api.app import create_app
from tests.integration.test_api import ORIGIN
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_editions import SAAS_ORIGIN

pytestmark = pytest.mark.integration
PHRASE = "violet-harbor-71-quietly-folds"  # not on the breached list
OTHER = "amber-lantern-38-slowly-drifts"
CONSENTS = Consents(TERMS_VERSION, PRIVACY_VERSION, ai_processing=True)
T0 = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
IP = "198.51.100.7"


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def outbox(tmp_path: Path) -> OutboxMailer:
    return OutboxMailer(tmp_path / "outbox")


@pytest.fixture
def accounts(sessions: sessionmaker[Session], outbox: OutboxMailer, clock: Clock) -> AccountService:
    return AccountService(
        sessions,
        outbox,
        DbFailureLimiter(sessions, clock=clock),
        public_origin=SAAS_ORIGIN,
        clock=clock,
    )


def _link_token(outbox: OutboxMailer, kind: str) -> str:
    mail = [m for m in outbox.messages() if m.kind == kind][-1]
    match = re.search(r"#token=([A-Za-z0-9_-]+)", mail.text)
    assert match, mail.text
    return match.group(1)


def _register(accounts: AccountService, email: str = "asha@example.com", ip: str = IP) -> None:
    accounts.register(email=email, password=PHRASE, consents=CONSENTS, client=ip)


def _user(sessions: sessionmaker[Session], email: str = "asha@example.com") -> AppUser:
    with sessions() as s:
        user = s.scalar(select(AppUser).where(AppUser.email == email))
        assert user is not None
        s.expunge(user)
        return user


# ------------------------------------------------------------ TC-AUTH-01..03


def test_registration_creates_a_pending_account_and_sends_a_link(
    accounts: AccountService, outbox: OutboxMailer, sessions: sessionmaker[Session]
) -> None:  # TC-AUTH-01, TC-AUTH-03
    accounts.register(
        email="Asha@Example.COM",
        password=PHRASE,
        consents=CONSENTS,
        client=IP,
        display_name="Asha",
        timezone="Asia/Kolkata",
        country_code="in",
    )
    user = _user(sessions, "Asha@example.com")  # the domain is lower-cased
    assert user.status == "pending_verification" and user.email_verified_at is None
    assert (user.timezone, user.country_code) == ("Asia/Kolkata", "IN")
    with sessions() as s:
        kinds = dict(
            s.execute(
                select(UserConsent.kind, UserConsent.granted).where(UserConsent.user_id == user.id)
            ).all()
        )
    assert kinds == {"terms": True, "privacy": True, "ai_processing": True, "marketing": False}
    [mail] = outbox.messages()
    assert mail.kind == "verify_email" and mail.to == "Asha@example.com"
    assert f"{SAAS_ORIGIN}/verify-email#token=" in mail.text

    assert accounts.verify_email(_link_token(outbox, "verify_email")) == str(user.id)
    user = _user(sessions, "Asha@example.com")
    assert user.status == "active" and user.email_verified_at == T0


@pytest.mark.parametrize(
    ("password", "consents"),
    [
        ("short", CONSENTS),  # under 12 characters
        ("password1234", CONSENTS),  # on the breached list
        ("asha@example.com", CONSENTS),  # the email itself
        (PHRASE, Consents("2020-01", PRIVACY_VERSION)),  # an old Terms version
    ],
)
def test_registration_refuses_bad_passwords_and_stale_consents(
    accounts: AccountService,
    outbox: OutboxMailer,
    sessions: sessionmaker[Session],
    password: str,
    consents: Consents,
) -> None:  # TC-AUTH-02
    with pytest.raises(ValidationFailedError):
        accounts.register(email="asha@example.com", password=password, consents=consents, client=IP)
    with sessions() as s:
        assert (
            s.scalar(select(func.count()).select_from(AppUser).where(AppUser.role == "user")) == 0
        )
    assert outbox.messages() == []


@pytest.mark.parametrize(
    "email", ["", "no-at-sign", "a@b", "two@@example.com", "x" * 250 + "@a.io"]
)
def test_email_addresses_are_validated(email: str) -> None:
    with pytest.raises(ValidationFailedError):
        normalize_email(email)


def test_verification_links_expire_work_once_and_are_replaced(
    accounts: AccountService, outbox: OutboxMailer, sessions: sessionmaker[Session], clock: Clock
) -> None:  # TC-AUTH-03
    _register(accounts)
    first = _link_token(outbox, "verify_email")
    uid = str(_user(sessions).id)
    accounts.resend_verification(uid)
    second = _link_token(outbox, "verify_email")
    assert first != second
    with pytest.raises(TokenGoneError):
        accounts.verify_email(first)  # replaced by the newer link
    clock.now = T0 + timedelta(hours=24, seconds=1)
    with pytest.raises(TokenGoneError):
        accounts.verify_email(second)  # expired
    accounts.resend_verification(uid)
    third = _link_token(outbox, "verify_email")
    accounts.verify_email(third)
    with pytest.raises(TokenGoneError):
        accounts.verify_email(third)  # single use
    for bad in ("", "x" * 101, "not-a-token"):
        with pytest.raises(TokenGoneError):
            accounts.verify_email(bad)


def test_resend_is_limited_and_silent_once_verified(
    accounts: AccountService, outbox: OutboxMailer, sessions: sessionmaker[Session]
) -> None:
    _register(accounts)
    uid = str(_user(sessions).id)
    for _ in range(3):
        accounts.resend_verification(uid)
    with pytest.raises(RateLimitedError):
        accounts.resend_verification(uid)
    _register(accounts, "ravi@example.com", "192.0.2.1")
    accounts.verify_email(_link_token(outbox, "verify_email"))
    sent = len(outbox.messages())
    accounts.resend_verification(str(_user(sessions, "ravi@example.com").id))
    assert len(outbox.messages()) == sent  # already verified: nothing to send


# ------------------------------------------------------------------ TC-AUTH-04


def test_registration_and_reset_never_reveal_whether_an_email_exists(
    accounts: AccountService, outbox: OutboxMailer, sessions: sessionmaker[Session]
) -> None:  # TC-AUTH-04, PRD-AUTH-003
    _register(accounts)
    assert _register(accounts) is None  # same quiet answer for a known address
    with sessions() as s:
        assert (
            s.scalar(select(func.count()).select_from(AppUser).where(AppUser.role == "user")) == 1
        )
    assert [m.kind for m in outbox.messages()] == ["verify_email", "register_existing"]
    assert "#token=" not in outbox.messages()[-1].text

    assert accounts.forgot_password("nobody@example.com", client=IP) is None
    assert accounts.forgot_password("not an email", client=IP) is None
    assert len(outbox.messages()) == 2  # nothing sent for an unknown address
    accounts.forgot_password("asha@example.com", client=IP)
    assert outbox.messages()[-1].kind == "reset_password"


def test_sign_ups_are_limited_per_network(accounts: AccountService) -> None:  # RL-SIGNUP
    for n in range(SIGNUPS_PER_HOUR):
        _register(accounts, f"user{n}@example.com", "203.0.113.10")
    with pytest.raises(RateLimitedError):
        _register(accounts, "late@example.com", "203.0.113.77")  # same /24
    _register(accounts, "elsewhere@example.com", "192.0.2.1")


# ------------------------------------------------------------------ TC-AUTH-05


def test_sign_in_uses_email_and_one_answer_for_every_failure(
    accounts: AccountService, sessions: sessionmaker[Session]
) -> None:  # TC-AUTH-05
    _register(accounts)
    result = accounts.sign_in("asha@example.com", PHRASE, client=IP, user_agent="UA")
    assert result.session.user_id == str(_user(sessions).id)  # unverified may sign in
    messages = set()
    for email, password in (("asha@example.com", OTHER), ("nobody@example.com", PHRASE)):
        with pytest.raises(NotAuthenticatedError) as exc:
            accounts.sign_in(email, password, client=IP)
        messages.add(str(exc.value))
    assert len(messages) == 1

    with sessions() as s:
        s.execute(update(AppUser).values(status="suspended"))
        s.commit()
    with pytest.raises(NotAuthenticatedError):
        accounts.sign_in("asha@example.com", PHRASE, client="192.0.2.1")


def test_sign_in_failures_are_rate_limited(accounts: AccountService) -> None:  # TC-SEC-08
    _register(accounts)
    for _ in range(5):
        with pytest.raises(NotAuthenticatedError):
            accounts.sign_in("asha@example.com", OTHER, client=IP)
    with pytest.raises(RateLimitedError):
        accounts.sign_in("asha@example.com", PHRASE, client=IP)


# ------------------------------------------------------------------ TC-AUTH-07


def test_reset_sets_a_new_password_ends_every_session_and_notifies(
    accounts: AccountService, outbox: OutboxMailer, sessions: sessionmaker[Session], clock: Clock
) -> None:  # TC-AUTH-07
    _register(accounts)
    for ip in (IP, "192.0.2.1"):
        accounts.sign_in("asha@example.com", PHRASE, client=ip)
    accounts.forgot_password("asha@example.com", client=IP)
    token = _link_token(outbox, "reset_password")
    with pytest.raises(ValidationFailedError):
        accounts.reset_password(token, "short")  # a bad password does not use the link up
    accounts.reset_password(token, OTHER)
    with sessions() as s:
        live = s.scalar(
            select(func.count()).select_from(WebSession).where(WebSession.revoked_at.is_(None))
        )
    assert live == 0
    assert outbox.messages()[-1].kind == "password_changed"
    assert _user(sessions).email_verified_at is not None  # the link proved the mailbox
    with pytest.raises(TokenGoneError):
        accounts.reset_password(token, PHRASE)  # single use
    with pytest.raises(NotAuthenticatedError):
        accounts.sign_in("asha@example.com", PHRASE, client="203.0.113.5")
    accounts.sign_in("asha@example.com", OTHER, client="203.0.113.5")

    accounts.forgot_password("asha@example.com", client=IP)
    late = _link_token(outbox, "reset_password")
    clock.now = T0 + timedelta(hours=1, seconds=1)
    with pytest.raises(TokenGoneError):
        accounts.reset_password(late, PHRASE)  # one hour only


# ------------------------------------------------------------------ TC-AUTH-08


def test_change_password_keeps_this_session_and_ends_the_others(
    accounts: AccountService, outbox: OutboxMailer, sessions: sessionmaker[Session]
) -> None:  # TC-AUTH-08
    _register(accounts)
    here = accounts.sign_in("asha@example.com", PHRASE, client=IP).session
    accounts.sign_in("asha@example.com", PHRASE, client="192.0.2.1")
    uid = str(_user(sessions).id)
    with pytest.raises(NotAuthenticatedError):
        accounts.change_password(uid, OTHER, PHRASE, keep_session=here.id, client=IP)
    accounts.change_password(uid, PHRASE, OTHER, keep_session=here.id, client=IP)
    listed = accounts.sessions(uid, here.id)
    assert [(s.id, s.current) for s in listed] == [(here.id, True)]
    assert outbox.messages()[-1].kind == "password_changed"


def test_sessions_are_listed_and_revoked_only_by_their_owner(
    accounts: AccountService, sessions: sessionmaker[Session]
) -> None:  # TC-AUTH-08, AUTH review F-9
    _register(accounts)
    _register(accounts, "ravi@example.com", "192.0.2.1")
    mine = accounts.sign_in("asha@example.com", PHRASE, client=IP, user_agent="Laptop").session
    phone = accounts.sign_in("asha@example.com", PHRASE, client="203.0.113.5").session
    theirs = accounts.sign_in("ravi@example.com", PHRASE, client="192.0.2.1").session
    asha = str(_user(sessions).id)
    listed = accounts.sessions(asha, mine.id)
    assert {s.id for s in listed} == {mine.id, phone.id}
    assert [s.user_agent for s in listed if s.current] == ["Laptop"]
    for target in (theirs.id, "not-a-uuid", "00000000-0000-0000-0000-000000000000"):
        with pytest.raises(NotFoundError):
            accounts.revoke_session(asha, target)
    accounts.revoke_session(asha, phone.id)
    assert {s.id for s in accounts.sessions(asha, mine.id)} == {mine.id}
    with pytest.raises(NotFoundError):
        accounts.revoke_session(asha, phone.id)  # already ended


# ------------------------------------------------------------------ TC-AUTH-09


@pytest.mark.parametrize(
    "profile",
    [
        Profile(timezone="Mars/Olympus"),
        Profile(country_code="IND"),
        Profile(locale="english"),
        Profile(display_name="bad\x00name"),
    ],
)
def test_profile_values_are_validated(
    accounts: AccountService, sessions: sessionmaker[Session], profile: Profile
) -> None:  # TC-AUTH-09
    _register(accounts)
    with pytest.raises(ValidationFailedError):
        accounts.update_profile(str(_user(sessions).id), profile)


def test_profile_updates_only_the_given_fields(
    accounts: AccountService, sessions: sessionmaker[Session]
) -> None:  # TC-AUTH-09
    _register(accounts)
    uid = str(_user(sessions).id)
    accounts.update_profile(uid, Profile(display_name="  Asha K  ", timezone="Europe/Berlin"))
    user = accounts.update_profile(uid, Profile(country_code="de", locale="en-IN"))
    assert (user.display_name, user.timezone, user.country_code, user.locale) == (
        "Asha K",
        "Europe/Berlin",
        "DE",
        "en-IN",
    )


# ----------------------------------------------------------------------- the API


@pytest.fixture
def saas_svc(api_svc: Services, tmp_path: Path) -> Services:  # noqa: F811
    """The shared services, switched to SaaS with multi-user identity and an outbox."""
    settings = api_svc.settings.model_copy(
        update={"mode": Mode.SAAS, "api_public_origin": SAAS_ORIGIN}
    )
    accounts = AccountService(
        api_svc.auth._sessions,
        OutboxMailer(tmp_path / "api-outbox"),
        api_svc.auth.limiter,
        public_origin=SAAS_ORIGIN,
    )
    return dataclasses.replace(
        api_svc,
        settings=settings,
        accounts=accounts,
        identity=MultiUserIdentity(api_svc.auth, accounts),
    )


@pytest.fixture
def web(saas_svc: Services) -> Iterator[TestClient]:
    with TestClient(create_app(saas_svc), base_url=SAAS_ORIGIN) as c:
        yield c


def _h(client: TestClient) -> dict[str, str]:
    token = (
        client.cookies.get("__Host-jr_csrf") or client.get("/api/v1/auth/csrf").json()["csrf_token"]
    )
    return {"Origin": SAAS_ORIGIN, "X-CSRF-Token": token}


def _body(email: str = "asha@example.com", password: str = PHRASE) -> dict[str, object]:
    return {
        "email": email,
        "password": password,
        "display_name": "Asha",
        "timezone": "Asia/Kolkata",
        "country_code": "IN",
        "consents": {"terms": TERMS_VERSION, "privacy": PRIVACY_VERSION},
    }


def test_api_sign_up_verify_sign_in_and_manage_the_account(
    web: TestClient, saas_svc: Services
) -> None:  # AT-01, API-AUTH-02..05, 11..14
    outbox = saas_svc.accounts._mail
    assert isinstance(outbox, OutboxMailer)
    first = web.post("/api/v1/auth/register", json=_body(), headers=_h(web))
    again = web.post("/api/v1/auth/register", json=_body(), headers=_h(web))
    assert first.status_code == again.status_code == 202
    assert first.json() == again.json()  # no enumeration

    token = _link_token(outbox, "verify_email")
    assert web.post("/api/v1/auth/verify-email", json={"token": token}, headers=_h(web)).json() == {
        "verified": True
    }
    gone = web.post("/api/v1/auth/verify-email", json={"token": token}, headers=_h(web))
    assert gone.status_code == 410 and gone.json()["error"]["code"] == "token_expired"

    r = web.post(
        "/api/v1/auth/session",
        json={"email": "asha@example.com", "password": PHRASE},
        headers=_h(web),
    )
    assert r.status_code == 200, r.text
    me = web.get("/api/v1/me").json()["user"]
    assert me["email"] == "asha@example.com" and me["email_verified"] is True
    assert "password_hash" not in me and "role" not in me

    patched = web.patch("/api/v1/me", json={"display_name": "Asha K"}, headers=_h(web))
    assert patched.status_code == 200 and patched.json()["user"]["display_name"] == "Asha K"
    bad = web.patch("/api/v1/me", json={"timezone": "Nowhere/Land"}, headers=_h(web))
    assert bad.status_code == 422
    assert web.patch("/api/v1/me", json={"role": "admin"}, headers=_h(web)).status_code == 422

    [current] = web.get("/api/v1/me/sessions").json()["sessions"]
    assert current["current"] is True
    missing = web.delete(
        f"/api/v1/me/sessions/{'0' * 8}-0000-0000-0000-{'0' * 12}", headers=_h(web)
    )
    assert missing.status_code == 404


def test_api_reset_ends_the_session_in_use(web: TestClient, saas_svc: Services) -> None:
    outbox = saas_svc.accounts._mail
    assert isinstance(outbox, OutboxMailer)
    web.post("/api/v1/auth/register", json=_body(), headers=_h(web))
    signed = web.post(
        "/api/v1/auth/session",
        json={"email": "asha@example.com", "password": PHRASE},
        headers=_h(web),
    )
    assert signed.status_code == 200
    cookie = web.cookies.get("__Host-jr_session") or ""
    forgot = web.post(
        "/api/v1/auth/password/forgot", json={"email": "asha@example.com"}, headers=_h(web)
    )
    unknown = web.post(
        "/api/v1/auth/password/forgot", json={"email": "nobody@example.com"}, headers=_h(web)
    )
    assert forgot.status_code == unknown.status_code == 202 and forgot.json() == unknown.json()
    token = _link_token(outbox, "reset_password")
    r = web.post(
        "/api/v1/auth/password/reset", json={"token": token, "password": OTHER}, headers=_h(web)
    )
    assert r.status_code == 200
    web.cookies.set("__Host-jr_session", cookie)
    assert web.get("/api/v1/me").status_code == 401


def test_api_change_password_and_suspension(web: TestClient, saas_svc: Services) -> None:
    web.post("/api/v1/auth/register", json=_body(), headers=_h(web))
    web.post(
        "/api/v1/auth/session",
        json={"email": "asha@example.com", "password": PHRASE},
        headers=_h(web),
    )
    wrong = web.post(
        "/api/v1/auth/password/change",
        json={"current_password": OTHER, "new_password": PHRASE},
        headers=_h(web),
    )
    assert wrong.status_code == 401
    ok = web.post(
        "/api/v1/auth/password/change",
        json={"current_password": PHRASE, "new_password": OTHER},
        headers=_h(web),
    )
    assert ok.status_code == 200 and web.get("/api/v1/me").status_code == 200
    with saas_svc.auth._sessions() as s:
        s.execute(update(AppUser).values(status="suspended"))
        s.commit()
    assert web.get("/api/v1/me").status_code == 401  # a suspended account's session ends


def test_personal_edition_has_no_sign_up(api_svc: Services) -> None:  # noqa: F811
    with TestClient(create_app(api_svc), base_url=ORIGIN) as client:
        if api_svc.settings.mode is Mode.SAAS:
            pytest.skip("this leg runs the SaaS edition")
        token = client.get("/api/v1/auth/csrf").json()["csrf_token"]
        r = client.post(
            "/api/v1/auth/register",
            json=_body(),
            headers={"Origin": ORIGIN, "X-CSRF-Token": token},
        )
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_available_in_mode"


def test_public_csrf_answer_names_the_edition(web: TestClient, api_svc: Services) -> None:  # noqa: F811
    saas = web.get("/api/v1/auth/csrf").json()
    assert saas["mode"] == "saas" and "owner_configured" not in saas  # F-8
    assert (saas["terms_version"], saas["privacy_version"]) == (TERMS_VERSION, PRIVACY_VERSION)
    if api_svc.settings.mode is Mode.SELF_HOSTED:
        with TestClient(create_app(api_svc), base_url=ORIGIN) as client:
            own = client.get("/api/v1/auth/csrf").json()
        assert own["mode"] == "self_hosted" and "owner_configured" in own
        assert "terms_version" not in own


# ------------------------------------------------------- consents (EB-034, M3.5b)


def test_consents_are_logged_and_the_latest_counts(
    accounts: AccountService, sessions: sessionmaker[Session], clock: Clock
) -> None:  # TC-PRIV-01
    _register(accounts)
    uid = str(_user(sessions).id)
    state = {c.kind: c for c in accounts.consents(uid)}
    assert state["terms"].granted and state["privacy"].granted
    assert state["ai_processing"].granted is True  # CONSENTS opted in at sign-up
    assert state["marketing"].granted is False

    clock.now += timedelta(minutes=1)
    accounts.set_consent(uid, "ai_processing", False, client=IP, user_agent="UA")
    assert accounts.has_consent(uid, "ai_processing") is False
    clock.now += timedelta(minutes=1)
    accounts.set_consent(uid, "ai_processing", True)
    assert accounts.has_consent(uid, "ai_processing") is True
    with sessions() as s:
        rows = s.scalars(
            select(UserConsent).where(UserConsent.kind == "ai_processing").order_by(UserConsent.at)
        ).all()
        assert [r.granted for r in rows] == [True, False, True]  # never edited, only appended
        assert rows[1].ip_prefix is not None and rows[1].user_agent == "UA"

    for kind in ("terms", "privacy", "telegram_alerts", "nonsense"):
        with pytest.raises(ValidationFailedError):
            accounts.set_consent(uid, kind, False)


def test_api_consents_name_the_ai_service(web: TestClient) -> None:
    web.post("/api/v1/auth/register", json=_body(), headers=_h(web))
    web.post(
        "/api/v1/auth/session",
        json={"email": "asha@example.com", "password": PHRASE},
        headers=_h(web),
    )
    got = web.get("/api/v1/me/consents").json()
    kinds = {c["kind"]: c["granted"] for c in got["consents"]}
    assert kinds == {"terms": True, "privacy": True, "ai_processing": False, "marketing": False}
    assert got["ai"]["available"] is False and got["ai"]["provider"] is None  # none until EB-033

    put = web.post(
        "/api/v1/me/consents", json={"kind": "ai_processing", "granted": True}, headers=_h(web)
    )
    assert put.status_code == 200 and put.json()["consent"]["granted"] is True
    kinds = {c["kind"]: c["granted"] for c in web.get("/api/v1/me/consents").json()["consents"]}
    assert kinds["ai_processing"] is True

    assert (
        web.post(
            "/api/v1/me/consents", json={"kind": "terms", "granted": False}, headers=_h(web)
        ).status_code
        == 422
    )
    assert (
        web.post("/api/v1/me/consents", json={"kind": "ai_processing", "granted": "yes please"},
                headers=_h(web)).status_code == 422
    )  # fmt: skip
    no_csrf = web.post("/api/v1/me/consents", json={"kind": "marketing", "granted": True})
    assert no_csrf.status_code == 403
