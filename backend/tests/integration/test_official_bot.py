"""The official bot (M5.5a, EB-050): webhook transport and single-use deep-link linking.

AT-22 (linking works securely), AT-23 (expired, reused and malformed tokens refused),
TELEGRAM_BOT_SPECIFICATION §2-§3. Telegram itself is a fake: the tests post updates to
the webhook the way Telegram would and read what the bot would have sent.
"""

from __future__ import annotations

import dataclasses
import hashlib
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.telegram_links import TelegramLinkService, mask_email
from jobradar.bootstrap import Services
from jobradar.config.settings import Mode, Settings
from jobradar.config.validation import check_settings
from jobradar.infrastructure.db.models import (
    AppUser,
    AuditEvent,
    TelegramLink,
    TelegramPairing,
    TelegramUpdate,
)
from jobradar.interfaces.api.app import create_app
from tests.integration.test_accounts import PHRASE, _body, _h
from tests.integration.test_accounts import saas_svc as saas_base  # noqa: F401 (fixture)
from tests.integration.test_api import svc as api_svc  # noqa: F401 (fixture)
from tests.integration.test_editions import SAAS_ORIGIN

pytestmark = pytest.mark.integration
PATH = "p" * 40
SECRET = "s" * 40
HOOK = f"/api/v2/telegram/webhook/{PATH}"
TG = {"X-Telegram-Bot-Api-Secret-Token": SECRET}
T0 = datetime(2026, 12, 13, 9, 0, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now


class FakeBot:
    """What the webhook asked Telegram to do."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def send_message(
        self, chat_id: int, text: str, *, buttons: Any = None, entities: Any = None
    ) -> int:
        self.calls.append(("send", {"chat_id": chat_id, "text": text, "buttons": buttons}))
        return len(self.calls)

    def edit_message(
        self, chat_id: int, message_id: int, text: str, *, buttons: Any = None
    ) -> None:
        self.calls.append(("edit", {"chat_id": chat_id, "text": text}))

    def answer_callback(self, callback_id: str, text: str | None = None) -> None:
        self.calls.append(("answer", {"id": callback_id}))

    def leave_chat(self, chat_id: int) -> None:
        self.calls.append(("leave", {"chat_id": chat_id}))

    def close(self) -> None:
        pass

    def texts(self) -> list[str]:
        return [c[1]["text"] for c in self.calls if c[0] in ("send", "edit")]


@pytest.fixture
def bot() -> FakeBot:
    return FakeBot()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def official(saas_base: Services, bot: FakeBot, clock: Clock) -> Services:  # noqa: F811
    settings = saas_base.settings.model_copy(
        update={
            "telegram_webhook_path": SecretStr(PATH),
            "telegram_webhook_secret": SecretStr(SECRET),
            "brand_bot_username": "JobRadarTestBot",
        }
    )
    links = TelegramLinkService(
        saas_base.auth._sessions,
        bot_username="JobRadarTestBot",
        available=True,
        notifications=saas_base.notifications,
        clock=clock,
    )
    return dataclasses.replace(
        saas_base, settings=settings, telegram_links=links, official_bot=lambda: bot
    )


@pytest.fixture
def web(official: Services) -> Iterator[TestClient]:
    with TestClient(create_app(official), base_url=SAAS_ORIGIN) as c:
        yield c


def _sign_in(client: TestClient, email: str = "asha@example.com") -> None:
    client.post("/api/v1/auth/register", json=_body(email), headers=_h(client))
    r = client.post("/api/v1/auth/session", json={"email": email, "password": PHRASE},
                    headers=_h(client))  # fmt: skip
    assert r.status_code == 200, r.text


_next_update = iter(range(900_000_000, 999_999_999))


def _start(client: TestClient, tg_user: int, text: str, update_id: int | None = None) -> int:
    uid = update_id if update_id is not None else next(_next_update)
    r = client.post(HOOK, headers=TG, json={
        "update_id": uid,
        "message": {"message_id": 5, "date": 1, "text": text,
                    "from": {"id": tg_user, "is_bot": False, "first_name": "Dev"},
                    "chat": {"id": tg_user, "type": "private"}},
    })  # fmt: skip
    assert r.status_code == 200 and r.json() == {}, r.text
    return uid


def _press(client: TestClient, tg_user: int, data: str) -> None:
    r = client.post(HOOK, headers=TG, json={
        "update_id": next(_next_update),
        "callback_query": {"id": f"cb{tg_user}{data}", "data": data,
                           "from": {"id": tg_user, "is_bot": False, "first_name": "Dev"},
                           "message": {"message_id": 7,
                                       "chat": {"id": tg_user, "type": "private"}}},
    })  # fmt: skip
    assert r.status_code == 200, r.text


def _code(client: TestClient) -> str:
    r = client.post("/api/v2/me/telegram/link-token", headers=_h(client))
    assert r.status_code == 201, r.text
    link = r.json()["link"]["deep_link"]
    assert link.startswith("https://t.me/JobRadarTestBot?start=lnk_")
    return str(link.split("start=", 1)[1])


def _confirm_button(bot: FakeBot) -> str:
    buttons = [c[1]["buttons"] for c in bot.calls if c[0] == "send" and c[1]["buttons"]][-1]
    return str(buttons[0][0]["callback_data"])


def test_a_deep_link_connects_telegram_after_confirm(
    web: TestClient, bot: FakeBot, sessions: sessionmaker[Session]
) -> None:  # AT-22
    _sign_in(web)
    status = web.get("/api/v2/me/telegram").json()["telegram"]
    assert status["available"] is True and status["connected"] is False
    code = _code(web)
    with sessions() as s:  # only the hash is stored
        row = s.scalar(select(TelegramPairing).where(TelegramPairing.status == "issued"))
        assert row is not None and row.code_sha256 == hashlib.sha256(code.encode()).hexdigest()
        assert code not in str(row.__dict__)

    # Telegram must prove itself: secret header and secret path.
    assert web.post(HOOK, json={"update_id": 1}).status_code == 401
    assert web.post(HOOK, json={"update_id": 1},
                    headers={"X-Telegram-Bot-Api-Secret-Token": "x" * 40}).status_code == 401  # fmt: skip
    wrong_path = "/api/v2/telegram/webhook/" + "q" * 40
    assert web.post(wrong_path, json={"update_id": 1}, headers=TG).status_code == 401
    assert web.post(HOOK, content=b"not json", headers=TG).status_code == 400
    big = b"{" + b" " * (1024 * 1024 + 1) + b"}"
    assert web.post(HOOK, content=big, headers=TG).status_code == 413

    uid = _start(web, 111, f"/start {code}")
    assert "a***@example.com" in bot.texts()[-1]
    sent = len(bot.calls)
    _start(web, 111, f"/start {code}", update_id=uid)  # Telegram redelivers
    assert len(bot.calls) == sent
    data = _confirm_button(bot)

    _press(web, 222, data)  # someone else presses Confirm: nothing is linked
    assert "isn't valid" in bot.texts()[-1]
    _press(web, 111, data)
    assert bot.texts()[-1].startswith("Connected.")
    _press(web, 111, data)  # a double tap changes nothing
    with sessions() as s:
        links = s.scalars(select(TelegramLink).where(TelegramLink.telegram_user_id == 111)).all()
        assert len(links) == 1 and links[0].unlinked_at is None and links[0].chat_id == 111
        token = s.scalar(select(TelegramPairing).where(TelegramPairing.status == "confirmed"))
        assert token is not None
        actions = set(s.scalars(select(AuditEvent.action)))
        assert {"telegram.link_token_issued", "telegram.link_claimed",
                "telegram.linked"} <= actions  # fmt: skip
        update = s.get(TelegramUpdate, uid)
        assert update is not None and update.outcome == "link_claimed"

    status = web.get("/api/v2/me/telegram").json()["telegram"]
    assert status["connected"] is True and status["name"] == "Dev"
    assert "telegram_user_id" not in status and "chat_id" not in status
    titles = [i["title"] for i in web.get("/api/v1/notifications").json()["items"]]
    assert any("Telegram is connected" in t for t in titles)

    # A linked chat gets help; /disconnect asks first, then unlinks.
    _start(web, 111, "/help")
    assert "/disconnect" in bot.texts()[-1]
    _start(web, 111, "/disconnect")
    _press(web, 111, "lk:off")
    assert bot.texts()[-1].startswith("Disconnected.")
    assert web.get("/api/v2/me/telegram").json()["telegram"]["connected"] is False
    _start(web, 111, "/help")
    assert "Settings → Telegram" in bot.texts()[-1]


def test_expired_reused_and_malformed_links_are_refused(
    web: TestClient, bot: FakeBot, clock: Clock, sessions: sessionmaker[Session]
) -> None:  # AT-23
    _sign_in(web)
    old = _code(web)
    clock.now += timedelta(minutes=11)
    _start(web, 111, f"/start {old}")
    assert "expired" in bot.texts()[-1]

    code = _code(web)  # a new link; the old ones stop working
    _start(web, 111, f"/start {code}")
    _press(web, 111, _confirm_button(bot))
    assert bot.texts()[-1].startswith("Connected.")
    _start(web, 333, f"/start {code}")  # reused by another Telegram user
    assert "already used" in bot.texts()[-1]
    with sessions() as s:
        assert "telegram.link_reuse_attempt" in set(s.scalars(select(AuditEvent.action)))
        assert s.scalar(select(TelegramLink).where(TelegramLink.telegram_user_id == 333)) is None

    for _ in range(4):  # 1 reuse + 4 malformed = 5 failures in an hour
        _start(web, 333, "/start lnk_nottherightcode12345")
    replies = len(bot.calls)
    _start(web, 333, "/start lnk_nottherightcode12345")  # the sixth gets no answer
    assert len(bot.calls) == replies


def test_relinking_moves_the_account_and_one_chat_serves_one_account(
    web: TestClient, official: Services, bot: FakeBot, sessions: sessionmaker[Session]
) -> None:
    _sign_in(web)
    _start(web, 111, f"/start {_code(web)}")
    _press(web, 111, _confirm_button(bot))

    # The same account connects another Telegram user: the old chat is told.
    _start(web, 444, f"/start {_code(web)}")
    _press(web, 444, _confirm_button(bot))
    told = [c[1] for c in bot.calls if c[0] == "send" and c[1]["chat_id"] == 111]
    assert "another Telegram account" in told[-1]["text"]
    with sessions() as s:
        active = s.scalars(select(TelegramLink).where(TelegramLink.unlinked_at.is_(None))).all()
        assert [a.telegram_user_id for a in active] == [444]

    # A second account cannot take a Telegram user that is linked elsewhere.
    with TestClient(create_app(official), base_url=SAAS_ORIGIN) as other:
        _sign_in(other, "ravi@example.com")
        _start(other, 444, f"/start {_code(other)}")
        assert "another JobRadar account" in bot.texts()[-1]
        # Disconnecting from the web tells the chat.
        assert web.delete("/api/v2/me/telegram", headers=_h(web)).status_code == 200
        assert "Disconnected from" in bot.texts()[-1]
        _start(other, 444, f"/start {_code(other)}")
        _press(other, 444, _confirm_button(bot))
        assert bot.texts()[-1].startswith("Connected.")
    with sessions() as s:
        link = s.scalar(select(TelegramLink).where(TelegramLink.unlinked_at.is_(None)))
        ravi = s.scalar(select(AppUser).where(AppUser.email == "ravi@example.com"))
        assert link is not None and ravi is not None and link.user_id == ravi.id


def test_groups_are_left_and_strangers_learn_how_to_connect(web: TestClient, bot: FakeBot) -> None:
    r = web.post(HOOK, headers=TG, json={
        "update_id": next(_next_update),
        "message": {"message_id": 1, "text": "/start", "from": {"id": 5, "is_bot": False},
                    "chat": {"id": -100, "type": "group"}},
    })  # fmt: skip
    assert r.status_code == 200
    assert ("leave", {"chat_id": -100}) in bot.calls
    _start(web, 555, "/start")
    assert "Settings → Telegram" in bot.texts()[-1]


def test_the_webhook_and_links_exist_only_in_saas(api_svc: Services) -> None:  # noqa: F811
    if api_svc.settings.mode is not Mode.SELF_HOSTED:
        pytest.skip("personal edition check")
    with TestClient(create_app(api_svc)) as client:
        r = client.post(HOOK, json={"update_id": 1}, headers=TG)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_available_in_mode"
        assert client.get("/api/v2/me/telegram").status_code == 404


def test_without_the_official_bot_the_webhook_is_not_there(
    saas_base: Services,  # noqa: F811
) -> None:
    with TestClient(create_app(saas_base), base_url=SAAS_ORIGIN) as client:
        assert client.post(HOOK, json={"update_id": 1}, headers=TG).status_code == 404


def test_official_bot_settings_come_together() -> None:
    base = Settings(mode=Mode.SAAS, llm_enabled=False)
    assert not [i for i in check_settings(base) if "webhook" in i.setting]
    partial = Settings(mode=Mode.SAAS, llm_enabled=False, official_bot_token=SecretStr("1:x"))
    names = {i.setting for i in check_settings(partial) if i.level == "error"}
    assert {"telegram_webhook_path", "telegram_webhook_secret", "brand_bot_username"} <= names
    short = Settings(mode=Mode.SAAS, llm_enabled=False, official_bot_token=SecretStr("1:x"),
                     telegram_webhook_path=SecretStr("short"),
                     telegram_webhook_secret=SecretStr(SECRET),
                     brand_bot_username="JobRadarTestBot")  # fmt: skip
    problems = [i for i in check_settings(short) if i.setting.startswith("telegram_webhook")]
    assert [p.setting for p in problems] == ["telegram_webhook_path"]
    assert mask_email("dana@example.com") == "d***@example.com"
    assert mask_email("") == "your account"


def _asha_id(sessions: sessionmaker[Session], email: str = "asha@example.com") -> Any:
    with sessions() as s:
        return s.scalar(select(AppUser.id).where(AppUser.email == email))


def test_alerts_and_commands_reach_only_the_linked_chat(
    web: TestClient, official: Services, bot: FakeBot, sessions: sessionmaker[Session]
) -> None:  # M5.5b
    from jobradar.infrastructure.db.scope import user_scope
    from jobradar.infrastructure.telegram.client import TelegramError
    from jobradar.interfaces.telegram.official import OfficialDelivery
    from tests.integration.test_api import CLI

    _sign_in(web)
    _start(web, 111, f"/start {_code(web)}")
    _press(web, 111, _confirm_button(bot))
    asha = _asha_id(sessions)
    with user_scope(asha):
        job = official.intake.from_text(
            CLI, title="Senior Java Engineer", company="Acme", location="Remote",
            text="Senior Java Engineer: Java and Spring Boot services.",
        ).job_id  # fmt: skip
        assert official.notifications.enqueue("text", "t1", {"text": "Hello Asha"})
        assert official.notifications.enqueue("job_alert", "a1", {"job_id": str(job)})
    with TestClient(create_app(official), base_url=SAAS_ORIGIN) as other:
        _sign_in(other, "ravi@example.com")  # Ravi has a message but no chat
    with user_scope(_asha_id(sessions, "ravi@example.com")):
        official.notifications.enqueue("text", "r1", {"text": "For Ravi"})

    delivery = OfficialDelivery(official.telegram_links, official.notifications,
                                official.search, lambda: bot, sleep=lambda s: None)  # fmt: skip
    bot.calls.clear()
    assert delivery.run_once() == 2
    sent = [c[1] for c in bot.calls if c[0] == "send"]
    assert [m["chat_id"] for m in sent] == [111, 111]
    assert sent[0]["text"] == "Hello Asha"
    assert sent[1]["text"].startswith("New match\nSenior Java Engineer — Acme")
    assert all("Ravi" not in m["text"] for m in sent)
    assert delivery.run_once() == 0  # sent once

    _start(web, 111, "/top")
    assert "Senior Java Engineer — Acme" in bot.texts()[-1]
    _start(web, 111, "/saved")
    assert "haven't saved" in bot.texts()[-1]

    # Telegram says the user blocked the bot: stop sending, show it on the web page.
    with user_scope(asha):
        official.notifications.enqueue("text", "t2", {"text": "Again"})

    def blocked(chat_id: int, text: str, **_: Any) -> int:
        raise TelegramError(403, "Forbidden: bot was blocked by the user")

    bot.send_message = blocked  # type: ignore[method-assign]
    assert delivery.run_once() == 0
    assert web.get("/api/v2/me/telegram").json()["telegram"]["delivery"] == "blocked"
    assert official.telegram_links.outbox() == []
