"""Telegram: token storage, pairing, owner-only commands, outbox delivery, the poll loop.

Nothing here talks to Telegram. A fake Bot API records every call.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.auth import RateLimitedError
from jobradar.application.errors import NotFoundError, ValidationFailedError
from jobradar.application.notifications import NotificationService
from jobradar.application.telegram import TelegramService, TelegramSetupError
from jobradar.application.worker import Worker, wait_for
from jobradar.bootstrap import Services, build_services
from jobradar.config.settings import Settings
from jobradar.infrastructure.crypto import DataKey, init_data_key
from jobradar.infrastructure.db.models import (
    AuditEvent,
    Notification,
    TelegramBot,
    TelegramPairing,
)
from jobradar.infrastructure.llm.client import LlmResult
from jobradar.infrastructure.telegram.client import BotIdentity, TelegramError
from jobradar.interfaces.telegram.bot import TelegramBotRunner
from jobradar.interfaces.telegram.handlers import COMMANDS, STRANGER_REPLY, Dispatcher
from tests.integration.helpers import fake_fetcher_factory
from tests.integration.people import wants_jobs_in
from tests.integration.test_scheduler import FakeDiscovery, FakeMaterials, FakeRuns
from tests.unit.test_feeds import item, rss

# A personal-edition feature (EDITIONS.md): runs as self_hosted in every CI leg.
pytestmark = [pytest.mark.integration, pytest.mark.personal]
TOKEN = "123456789:AAEhBP0av18bXQf3k-ExampleExampleExample00"
TOKEN2 = "123456789:BBEhBP0av18bXQf3k-ExampleExampleExample11"
OTHER_BOT = "987654321:CCEhBP0av18bXQf3k-ExampleExampleExample22"
CLI = Actor.cli()
WEB = Actor(ActorKind.WEB, "s1")
OWNER_ID, OWNER_CHAT, STRANGER = 5550001, 5550001, 6660002
KEY = DataKey(b"k" * 32)


class FakeBot:
    """Stands in for BotApi. ``fail`` maps a method name to a TelegramError to raise."""

    registry: ClassVar[dict[str, BotIdentity]] = {
        TOKEN: BotIdentity(123456789, "amit_jobradar_bot", "JobRadar"),
        TOKEN2: BotIdentity(123456789, "amit_jobradar_bot", "JobRadar"),
        OTHER_BOT: BotIdentity(987654321, "other_bot", "Other"),
    }

    def __init__(self, token: str) -> None:
        self.token = token
        self.calls: list[tuple[str, Any]] = []
        self.fail: dict[str, TelegramError] = {}
        self.updates: list[list[dict[str, Any]]] = []
        self.closed = False

    def _check(self, name: str) -> None:
        if name in self.fail:
            raise self.fail[name]

    def get_me(self) -> BotIdentity:
        self.calls.append(("getMe", None))
        self._check("getMe")
        if self.token not in self.registry:
            raise TelegramError(401, "Unauthorized")
        return self.registry[self.token]

    def delete_webhook(self) -> None:
        self.calls.append(("deleteWebhook", None))

    def set_my_commands(self, commands: list[tuple[str, str]]) -> None:
        self.calls.append(("setMyCommands", len(commands)))

    def get_updates(self, offset: int | None, timeout_s: int = 25) -> list[dict[str, Any]]:
        self.calls.append(("getUpdates", offset))
        self._check("getUpdates")
        return self.updates.pop(0) if self.updates else []

    def send_message(
        self, chat_id: int, text: str, *, buttons: Any = None, entities: Any = None
    ) -> int:
        self.calls.append(("sendMessage", (chat_id, text, buttons)))
        self.entities = entities or getattr(self, "entities", None)
        self._check("sendMessage")
        return len(self.calls)

    def edit_message(self, *a: Any, **k: Any) -> None:
        self.calls.append(("editMessageText", a))

    def answer_callback(self, callback_id: str, text: str | None = None) -> None:
        self.calls.append(("answerCallbackQuery", (callback_id, text)))

    def send_document(
        self, chat_id: int, filename: str, data: bytes, mime: str, caption: str | None = None
    ) -> int:
        self.calls.append(("sendDocument", (chat_id, filename, data, caption)))
        self._check("sendDocument")
        return 1

    def leave_chat(self, chat_id: int) -> None:
        self.calls.append(("leaveChat", chat_id))

    def close(self) -> None:
        self.closed = True

    def sent(self) -> list[str]:
        return [c[1][1] for c in self.calls if c[0] == "sendMessage"]


class Bots:
    def __init__(self) -> None:
        self.made: list[FakeBot] = []
        self.fail_next: dict[str, TelegramError] = {}

    def __call__(self, token: str) -> FakeBot:
        bot = FakeBot(token)
        bot.fail.update(self.fail_next)
        self.made.append(bot)
        return bot


@pytest.fixture
def bots() -> Bots:
    return Bots()


@pytest.fixture
def svc(
    sessions: sessionmaker[Session], migrated: str, tmp_path: Path, bots: Bots
) -> Iterator[Services]:
    settings = Settings(database_url=migrated, data_dir=tmp_path / "data", llm_enabled=False)  # type: ignore[arg-type]
    base = build_services(settings)
    telegram = TelegramService(sessions, lambda: KEY, bots)  # type: ignore[arg-type]
    worker = Worker(sessions, FakeRuns(), FakeDiscovery(), FakeMaterials(), base.schedules)  # type: ignore[arg-type]
    services = dataclasses.replace(base, telegram=telegram, worker=worker)
    yield services
    worker.stop(wait=True)


def _link(svc: Services, user_id: int = OWNER_ID) -> None:
    svc.telegram.set_token(CLI, TOKEN)
    code = svc.telegram.issue_pairing(CLI)
    assert svc.telegram.claim(code.code, user_id, user_id, "Amit K")
    svc.telegram.confirm(CLI, svc.telegram.pending_claims()[0].id)


def _msg(text: str, user: int = OWNER_ID, chat_type: str = "private", **extra: Any) -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "chat": {"id": user, "type": chat_type},
            "from": {"id": user, "is_bot": False, "first_name": "Amit", **extra},
            "text": text,
        },
    }


def _cb(data: str, user: int = OWNER_ID, cid: str = "cb-1") -> dict:
    return {
        "update_id": 2,
        "callback_query": {
            "id": cid,
            "from": {"id": user},
            "message": {"message_id": 9, "chat": {"id": user, "type": "private"}},
            "data": data,
        },
    }


def _texts(actions: list[Any]) -> str:
    return "\n".join(a.text for a in actions if a.kind == "send")


def _job(svc: Services, title: str = "Senior Java Engineer") -> str:
    result = svc.intake.from_text(
        CLI,
        title=title,
        company="Acme",
        text="Hybrid role in Noida. 7+ years of experience with Java and Spring Boot.",
        location="Noida",
    )
    return str(result.job_id)


# ------------------------------------------------------------------ token


def test_token_is_validated_and_stored_only_encrypted(
    svc: Services, sessions: sessionmaker[Session]
) -> None:
    st = svc.telegram.set_token(CLI, f"  {TOKEN}  ")
    assert st.status == "connecting" and st.bot_username == "amit_jobradar_bot"
    assert st.fingerprint == KEY.fingerprint(TOKEN)
    assert TOKEN not in repr(st)
    with sessions() as db:
        row = db.get(TelegramBot, 1)
        assert row is not None and row.token_ciphertext is not None
        assert TOKEN.encode() not in row.token_ciphertext
        dump = " ".join(str(v) for v in db.execute(text("SELECT * FROM telegram_bot")).one())
        audits = [str(a.details) for a in db.scalars(select(AuditEvent))]
    assert TOKEN not in dump and "AAEhBP0av" not in dump
    assert all(TOKEN not in a for a in audits)
    runtime = svc.telegram.runtime_token()
    assert runtime is not None and runtime.token == TOKEN and runtime.bot_id == 123456789


@pytest.mark.parametrize("bad", ["", "hello", "123:abc", f"{TOKEN} extra", "123456789:" + "!" * 35])
def test_bad_token_format_stores_nothing(svc: Services, bots: Bots, bad: str) -> None:
    with pytest.raises(ValidationFailedError, match="BotFather"):
        svc.telegram.set_token(CLI, bad)
    assert bots.made == []  # Telegram was not even asked
    assert svc.telegram.status().status == "not_configured"


def test_rejected_and_unreachable_tokens_store_nothing(svc: Services, bots: Bots) -> None:
    unknown = "111111111:" + "Z" * 35
    with pytest.raises(TelegramSetupError, match="rejected"):
        svc.telegram.set_token(CLI, unknown)
    bots.fail_next = {"getMe": TelegramError(0, "could not reach Telegram")}
    with pytest.raises(TelegramSetupError, match="reach"):
        svc.telegram.set_token(CLI, TOKEN)
    assert svc.telegram.status().status == "not_configured"
    assert all(b.closed for b in bots.made)


def test_token_attempts_are_rate_limited(svc: Services) -> None:
    for _ in range(5):
        with pytest.raises(ValidationFailedError):
            svc.telegram.set_token(CLI, "nope")
    with pytest.raises(RateLimitedError):
        svc.telegram.set_token(CLI, TOKEN)


@pytest.mark.parametrize(
    "actor", [Actor(ActorKind.TELEGRAM, "1"), Actor(ActorKind.SCHEDULER), Actor(ActorKind.SYSTEM)]
)
def test_only_cli_or_web_manage_the_bot(svc: Services, actor: Actor) -> None:
    for call in (
        lambda: svc.telegram.set_token(actor, TOKEN),
        lambda: svc.telegram.disconnect(actor),
        lambda: svc.telegram.issue_pairing(actor),
        lambda: svc.telegram.confirm(actor, str(uuid.uuid4())),
    ):
        with pytest.raises(ValidationFailedError, match="web page or the host shell"):
            call()


def test_rotation_keeps_the_link_but_refuses_another_bot(svc: Services) -> None:
    _link(svc)
    v1 = svc.telegram.status().config_version
    st = svc.telegram.set_token(WEB, TOKEN2, rotate=True)
    assert st.config_version == v1 + 1 and st.linked_user_id == OWNER_ID
    assert st.fingerprint == KEY.fingerprint(TOKEN2)
    with pytest.raises(ValidationFailedError, match="different bot"):
        svc.telegram.set_token(WEB, OTHER_BOT, rotate=True)
    # Connecting a different bot (not a rotation) resets the link.
    st = svc.telegram.set_token(WEB, OTHER_BOT)
    assert st.bot_username == "other_bot" and st.linked_user_id is None


def test_rotate_needs_a_connected_bot(svc: Services) -> None:
    with pytest.raises(ValidationFailedError, match="Connect one first"):
        svc.telegram.set_token(CLI, TOKEN, rotate=True)


def test_disconnect_deletes_the_ciphertext(svc: Services, sessions: sessionmaker[Session]) -> None:
    svc.telegram.set_token(CLI, TOKEN)
    st = svc.telegram.disconnect(CLI)
    assert st.status == "disconnected" and st.fingerprint is None
    with sessions() as db:
        row = db.get(TelegramBot, 1)
        assert row is not None and row.token_ciphertext is None and row.token_nonce is None
    assert svc.telegram.runtime_token() is None


def test_a_lost_data_key_is_reported_not_crashed(
    svc: Services, sessions: sessionmaker[Session], bots: Bots
) -> None:
    svc.telegram.set_token(CLI, TOKEN)
    other = TelegramService(sessions, lambda: DataKey(b"z" * 32), bots)  # type: ignore[arg-type]
    assert other.runtime_token() is None
    assert other.status().status == "invalid_token"


# ---------------------------------------------------------------- pairing


def test_pairing_needs_a_claim_and_a_confirmation(
    svc: Services, sessions: sessionmaker[Session]
) -> None:
    svc.telegram.set_token(CLI, TOKEN)
    code = svc.telegram.issue_pairing(CLI)
    assert len(code.code) == 22 and code.link == f"https://t.me/amit_jobradar_bot?start={code.code}"
    with sessions() as db:
        stored = db.scalar(select(TelegramPairing.code_sha256))
    assert stored and code.code not in stored
    phrase = svc.telegram.claim(code.code, OWNER_ID, OWNER_CHAT, "Amit K")
    assert phrase and phrase.count("-") == 2
    assert svc.telegram.linked() is None  # a claim authorizes nothing
    (claim,) = svc.telegram.pending_claims()
    assert (claim.user_id, claim.name, claim.check_phrase) == (OWNER_ID, "Amit K", phrase)
    link = svc.telegram.confirm(CLI, claim.id)
    assert link.user_id == OWNER_ID
    assert svc.telegram.status().linked_name == "Amit K"
    assert svc.telegram.claim(code.code, STRANGER, STRANGER, "x") is None  # single use


def test_expired_revoked_and_wrong_codes(svc: Services) -> None:
    clock = {"now": datetime(2026, 12, 1, tzinfo=UTC)}
    tg = TelegramService(svc.telegram._sessions, lambda: KEY, FakeBot, clock=lambda: clock["now"])  # type: ignore[arg-type]
    first = tg.issue_pairing(CLI)
    second = tg.issue_pairing(CLI)  # revokes the first
    assert tg.claim(first.code, OWNER_ID, OWNER_ID, "a") is None
    clock["now"] += timedelta(minutes=11)
    assert tg.claim(second.code, OWNER_ID, OWNER_ID, "a") is None  # expired
    assert tg.claim("x" * 22, OWNER_ID, OWNER_ID, "a") is None


def test_claim_brute_force_is_limited(svc: Services) -> None:
    for _ in range(5):
        assert svc.telegram.claim("guess" * 4, STRANGER, STRANGER, "x") is None
    with pytest.raises(RateLimitedError):
        svc.telegram.claim("guess" * 4, STRANGER, STRANGER, "x")


def test_code_issuance_is_limited(svc: Services) -> None:
    for _ in range(5):
        svc.telegram.issue_pairing(CLI)
    with pytest.raises(RateLimitedError):
        svc.telegram.issue_pairing(CLI)


def test_reject_and_relink(svc: Services) -> None:
    svc.telegram.set_token(CLI, TOKEN)
    code = svc.telegram.issue_pairing(CLI)
    svc.telegram.claim(code.code, STRANGER, STRANGER, "Mallory")
    svc.telegram.reject(CLI, svc.telegram.pending_claims()[0].id)
    assert svc.telegram.linked() is None
    with pytest.raises(NotFoundError):
        svc.telegram.confirm(CLI, str(uuid.uuid4()))
    _link(svc, OWNER_ID)
    _link(svc, 7770003)  # a new confirmed link replaces the old one
    linked = svc.telegram.linked()
    assert linked is not None and linked.user_id == 7770003
    assert svc.telegram.unlink(CLI) and svc.telegram.linked() is None
    assert svc.telegram.unlink(CLI) is False


# -------------------------------------------------------------- dispatcher


ALL_COMMANDS = [f"/{c} x" for c, _ in COMMANDS] + [
    "/shortlisted abc123", "/approve abc123", "/schedule add hourly", "/prefs set a.b 1",
    "run my search now", "https://example.com/jobs/1", "/start", "/cancel abc123",
]  # fmt: skip


@pytest.mark.parametrize("text_in", ALL_COMMANDS)
def test_strangers_get_nothing(svc: Services, text_in: str) -> None:
    _link(svc)
    d = Dispatcher(svc)
    first = d.handle(_msg(text_in, user=STRANGER))
    assert [(a.kind, a.text) for a in first] == [("send", STRANGER_REPLY)]
    assert d.handle(_msg(text_in, user=STRANGER)) == []  # then silence for 10 minutes


@pytest.mark.parametrize(
    "data", ["st:" + "a" * 32 + ":applied", "why:" + "a" * 32, "co:" + "a" * 32 + ":blocked",
             "sc:" + "a" * 32 + ":p", "mat:" + "a" * 32, "in:abcd"],
)  # fmt: skip
def test_stranger_buttons_are_refused(svc: Services, data: str) -> None:
    _link(svc)
    actions = Dispatcher(svc).handle(_cb(data, user=STRANGER))
    assert [(a.kind, a.text) for a in actions] == [("answer", STRANGER_REPLY)]


def test_nobody_linked_means_everybody_is_a_stranger(svc: Services) -> None:
    actions = Dispatcher(svc).handle(_msg("/status"))
    assert _texts(actions) == STRANGER_REPLY


@pytest.mark.parametrize("chat_type", ["group", "supergroup", "channel"])
def test_the_bot_leaves_groups(svc: Services, chat_type: str) -> None:
    _link(svc)
    actions = Dispatcher(svc).handle(_msg("/status", chat_type=chat_type))
    assert [a.kind for a in actions] == ["leave"]
    added = {"my_chat_member": {"chat": {"id": -100, "type": chat_type}}}
    assert [a.kind for a in Dispatcher(svc).handle(added)] == ["leave"]


def test_pairing_through_the_bot(svc: Services) -> None:
    svc.telegram.set_token(CLI, TOKEN)
    code = svc.telegram.issue_pairing(CLI)
    d = Dispatcher(svc)
    reply = _texts(d.handle(_msg(f"/start {code.code}", user=OWNER_ID, last_name="K")))
    assert "Check phrase" in reply
    assert svc.telegram.pending_claims()[0].name == "Amit K"
    assert "not valid" in _texts(d.handle(_msg("/start wrongcode", user=STRANGER)))


def test_owner_commands(svc: Services) -> None:
    _link(svc)
    wants_jobs_in(svc, "IN")
    job = _job(svc)
    d = Dispatcher(svc)
    assert "/status" in _texts(d.handle(_msg("/help")))
    status = _texts(d.handle(_msg("/status")))
    assert "JobRadar" in status and "No runs yet" in status
    card = d.handle(_msg(f"/job {job[:8]}"))
    assert "Senior Java Engineer" in card[0].text and card[0].buttons
    why = _texts(d.handle(_msg(f"/why {job}")))
    assert "Match " in why and "of 100" in why and "Profile fit" in why
    assert "Saved" in _texts(d.handle(_msg(f"/shortlisted {job[:8]} looks great")))
    assert svc.tracker.get(job).status == "shortlisted"
    assert "shortlisted" in _texts(d.handle(_msg("/applications")))
    assert "Unknown" not in _texts(d.handle(_msg("/applications shortlisted")))
    assert "must be one of" in _texts(d.handle(_msg("/applications nonsense")))
    assert "Senior Java" in _texts(d.handle(_msg("/jobs java")))
    assert "No matching" in _texts(d.handle(_msg("/jobs cobol")))
    assert "Usage" in _texts(d.handle(_msg("/job")))
    assert "not found" in _texts(d.handle(_msg("/job deadbeef")))
    assert "6 hex" in _texts(d.handle(_msg("/job zz'; drop table job;--")))
    assert "don't know" in _texts(d.handle(_msg("/frobnicate")))


def test_button_status_change_is_idempotent(svc: Services) -> None:
    _link(svc)
    job = _job(svc)
    d = Dispatcher(svc)
    data = f"st:{job.replace('-', '')}:applied"
    first = d.handle(_cb(data, cid="cb-77"))
    assert first[0].kind == "answer" and first[0].text == "applied"
    d.handle(_cb(data, cid="cb-77"))  # the same tap delivered twice
    history = svc.tracker.get(job).history
    assert [h.to_status for h in history].count("applied") == 1
    bad = d.handle(_cb("st:nothex:applied"))
    assert bad[0].text == "This button is no longer valid."


def test_run_materials_and_documents(svc: Services, tmp_path: Path) -> None:
    _link(svc)
    job = _job(svc)
    d = Dispatcher(svc)
    assert "started" in _texts(d.handle(_msg("/run")))
    assert "started" in _texts(d.handle(_msg("please run my search now")))
    svc.worker._runs.busy = True  # type: ignore[attr-defined]
    assert "already active" in _texts(d.handle(_msg("/run")))
    reply = _texts(d.handle(_msg(f"/materials {job}")))
    assert "India resume" in reply


def test_schedules_from_telegram(svc: Services) -> None:
    _link(svc)
    d = Dispatcher(svc)
    assert "No schedules" in _texts(d.handle(_msg("/schedules")))
    assert "Added 'Morning'" in _texts(d.handle(_msg("/schedule add '0 9 * * *' Morning")))
    assert "30 minutes" in _texts(d.handle(_msg("/schedule add '*/5 * * * *' Spam")))
    (sc,) = svc.schedules.all()
    cards = d.handle(_msg("/schedules"))
    assert cards[0].buttons and cards[0].buttons[0][0]["text"] == "Pause"
    answer = d.handle(_cb(cards[0].buttons[0][0]["callback_data"]))
    assert answer[0].text == "Morning: paused"
    assert "is on" in _texts(d.handle(_msg(f"/schedule resume {sc.id[:8]}")))
    assert "deleted" in _texts(d.handle(_msg(f"/schedule delete {sc.id[:8]}")))
    assert "Presets" in _texts(d.handle(_msg("/schedule")))


def test_preferences_from_telegram_hide_salary(svc: Services) -> None:
    _link(svc)
    d = Dispatcher(svc)
    shown = _texts(d.handle(_msg("/prefs")))
    assert "alerts.min_priority 70" in shown
    assert "LPA" not in shown and "compensation" not in shown.lower().replace(
        "salary and profile values are not shown", ""
    )
    assert "Saved alerts.min_priority" in _texts(
        d.handle(_msg("/prefs set alerts.min_priority 80"))
    )
    assert svc.preferences.current().prefs.alerts.min_priority == 80
    assert "Unknown preference" in _texts(d.handle(_msg("/prefs set nope.x 1")))


def test_round_up_from_telegram(svc: Services) -> None:  # JR-P2-06
    _link(svc)
    d = Dispatcher(svc)
    assert "every 6 hours, matches of 70 or more, quiet 22:00 to 08:00" in _texts(
        d.handle(_msg("/roundup"))
    )
    assert "every 12 hours" in _texts(d.handle(_msg("/roundup every 12")))
    assert "80 or more" in _texts(d.handle(_msg("/roundup min 80")))
    assert "reminders off" in _texts(d.handle(_msg("/roundup reminders off")))
    assert "Usage" in _texts(d.handle(_msg("/roundup every never")))
    assert "Nothing new" in _texts(d.handle(_msg("/roundup now")))
    assert "off" in _texts(d.handle(_msg("/roundup off")))
    assert not svc.round_up.settings().enabled


def test_switching_the_ai_from_telegram(svc: Services) -> None:  # JR-P2-05
    _link(svc)
    d = Dispatcher(svc)
    owner = Actor(ActorKind.WEB, "owner")
    assert "Add a key in Settings" in _texts(d.handle(_msg("/ai")))
    assert "Add a key" in _texts(d.handle(_msg("/ai use claude")))
    assert "Usage" in _texts(d.handle(_msg("/ai key sk-123")))  # keys are never taken in chat
    init_data_key(svc.settings.data_dir)
    svc.ai.save(owner, "claude", api_key="sk-x", model="m-1")
    svc.ai._build = lambda p, _a, _k, m: _Ai(p.key, m)
    assert svc.ai.test(owner, "claude").ok
    assert "Agree to what is sent" in _texts(d.handle(_msg("/ai use claude")))  # web page first
    svc.ai.use(owner, "claude", agreed=True)
    assert "In use: Claude (m-1)" in _texts(d.handle(_msg("/ai")))
    assert "Claude: off, 7 of 200,000" in _texts(d.handle(_msg("/ai use local")))
    assert "In use: Claude (m-1)" in _texts(d.handle(_msg("/ai use claude")))


def test_own_sources_from_telegram(svc: Services) -> None:  # JR-P2-08
    _link(svc)
    d = Dispatcher(svc)
    pages = {
        "feeds.example/f": rss(item("Java Engineer at Acme")),
        "acme.example/f": rss(item("QA Lead")),
    }

    def web(request: httpx.Request) -> httpx.Response:
        body = pages.get(request.headers["host"] + request.url.path)
        return httpx.Response(200 if body else 404, content=body or b"")

    svc.own_sources._fetcher_factory = fake_fetcher_factory(web)
    assert "Usage" in _texts(d.handle(_msg("/addsource")))
    assert "By hand only" in _texts(d.handle(_msg("/addsource https://www.naukri.com/x")))
    checked = _texts(d.handle(_msg("/addsource https://feeds.example/f")))
    assert "Works partly" in checked and "Java Engineer, Acme" in checked
    assert "haven't added" in _texts(d.handle(_msg("/feeds")))  # a check adds nothing
    assert "Added Example jobs" in _texts(d.handle(_msg("/addsource https://feeds.example/f add")))
    assert "add <company name>" in _texts(d.handle(_msg("/addsource https://acme.example/f")))
    d.handle(_msg("/addsource https://acme.example/f add Acme Corp"))
    first, second = svc.own_sources.list_feeds()
    assert second.company == "Acme Corp"
    assert "is paused" in _texts(d.handle(_msg(f"/feeds pause {first.id[:8]}")))
    assert "paused" in _texts(d.handle(_msg("/feeds")))
    assert "Removed" in _texts(d.handle(_msg(f"/feeds remove {second.id[:8]}")))
    assert "No single feed" in _texts(d.handle(_msg("/feeds remove zzz")))


class _Ai:
    def __init__(self, provider: str, model: str) -> None:
        self.provider, self.model = provider, model

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> LlmResult:
        return LlmResult({"ok": True}, 5, 2, 1)

    def models(self) -> list[str]:
        return [self.model]


def test_companies_from_telegram(svc: Services) -> None:
    from jobradar.application.company_registry import company_for
    from jobradar.infrastructure.db.session import transaction

    _link(svc)
    with transaction(svc.telegram._sessions) as db:
        cid = str(company_for(db, "Acme Robotics", "manual").id)
    d = Dispatcher(svc)
    card = d.handle(_msg(f"/company {cid[:8]}"))
    assert "Acme Robotics" in card[0].text
    answer = d.handle(_cb(f"co:{cid.replace('-', '')}:approved", cid="c1"))
    assert answer[0].text == "Acme Robotics: approved"
    assert "now blocked" in _texts(d.handle(_msg(f"/block {cid[:8]}")))
    assert "now rejected" in _texts(d.handle(_msg(f"/reject {cid[:8]} not_relevant")))
    refused = _texts(d.handle(_msg("/addcompany http://127.0.0.1/careers")))
    assert "Added" not in refused and refused


def test_several_companies_at_once_from_telegram(svc: Services) -> None:
    from jobradar.application.company_registry import company_for
    from jobradar.infrastructure.db.session import transaction

    _link(svc)
    with transaction(svc.telegram._sessions) as db:
        ids = [str(company_for(db, f"Multi {i}", "manual").id) for i in range(3)]
    d = Dispatcher(svc)
    text = _texts(
        d.handle(_msg(f"/reject {ids[0][:8]} {ids[1][:8]} #{ids[2][:8]} ffffffff services"))
    )
    assert "3 now rejected" in text and "1 failed" in text
    assert len(svc.discovery.list_companies("rejected")) == 3
    assert "2 now approved" in _texts(d.handle(_msg(f"/approve {ids[0][:8]} {ids[1][:8]}")))


def test_unlink_from_telegram(svc: Services) -> None:
    _link(svc)
    d = Dispatcher(svc)
    assert "Unlinked" in _texts(d.handle(_msg("/unlink")))
    assert _texts(d.handle(_msg("/status"))) == STRANGER_REPLY


def test_pasted_link_asks_first(svc: Services) -> None:
    _link(svc)
    d = Dispatcher(svc)
    ask = d.handle(_msg("https://boards.greenhouse.io/acme/jobs/1"))
    assert ask[0].text == "Add this job to JobRadar?"
    assert d.handle(_cb("in:ffff"))[0].text == "That link expired. Paste it again."


# ----------------------------------------------------------- notifications


class StubExports:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self.filters: Any = None

    def rows(self, filters: Any) -> list[dict[str, Any]]:
        self.filters = filters
        return self._rows


class StubRuns:
    def __init__(self, view: Any) -> None:
        self.view = view

    def get_run(self, run_id: str) -> Any:
        return self.view


def _run_view(**kw: Any) -> Any:
    from jobradar.application.dto import RunView

    base = {
        "id": str(uuid.uuid4()), "status": "succeeded", "trigger": "schedule",
        "is_fixture": False, "created_at": datetime.now(UTC), "started_at": None,
        "finished_at": None, "totals": {"normalized": 40, "retained": 12},
        "error_summary": None,
    }  # fmt: skip
    base.update(kw)
    return RunView(**base)


def test_run_summary_and_alerts_are_queued_once(
    svc: Services, sessions: sessionmaker[Session]
) -> None:
    rows = [
        {"job_id": str(uuid.uuid4()), "status": "new"},
        {"job_id": str(uuid.uuid4()), "status": "applied"},
        {"job_id": str(uuid.uuid4()), "status": "new"},
    ]
    exports = StubExports(rows)
    view = _run_view()
    notes = NotificationService(sessions, StubRuns(view), exports, svc.preferences)  # type: ignore[arg-type]
    assert notes.run_finished(view.id) == 3  # summary + two new jobs
    assert exports.filters.min_priority == 70 and exports.filters.run_id == view.id
    assert notes.run_finished(view.id) == 0  # nothing twice
    pending = notes.pending()
    assert [p.kind for p in pending] == ["text", "job_alert", "job_alert"]
    assert "New matches scoring 70 or more: 2" in pending[0].payload["text"]
    notes.use_round_up(lambda: True)  # they wait for the round-up instead
    assert notes.run_finished(_run_view().id) == 1


def test_alerts_respect_preferences(svc: Services, sessions: sessionmaker[Session]) -> None:
    rows = [{"job_id": str(uuid.uuid4()), "status": "new"} for _ in range(5)]
    view = _run_view()
    notes = NotificationService(sessions, StubRuns(view), StubExports(rows), svc.preferences)  # type: ignore[arg-type]
    svc.preferences.set_value(CLI, "alerts.max_per_run", "2")
    svc.preferences.set_value(CLI, "alerts.run_summaries", "false")
    assert notes.run_finished(view.id) == 2
    svc.preferences.set_value(CLI, "alerts.enabled", "false")
    assert notes.run_finished(_run_view().id) == 0
    fixture = _run_view(is_fixture=True)
    svc.preferences.set_value(CLI, "alerts.enabled", "true")
    assert (
        NotificationService(
            sessions, StubRuns(fixture), StubExports(rows), svc.preferences
        ).run_finished(fixture.id)
        == 0
    )  # type: ignore[arg-type]


def test_outbox_retries_expires_and_defers(sessions: sessionmaker[Session], svc: Services) -> None:
    clock = {"now": datetime(2026, 12, 1, tzinfo=UTC)}
    notes = NotificationService(
        sessions, svc.runs, svc.exports, svc.preferences, lambda: clock["now"]
    )
    notes.text("a", "hello")
    (n,) = notes.pending()
    notes.defer(n.id, 30)
    assert notes.pending() == []
    clock["now"] += timedelta(seconds=31)
    for _ in range(3):
        (n,) = notes.pending()
        notes.mark_failed(n.id, "boom", 0)
        clock["now"] += timedelta(seconds=2)
    assert notes.pending() == []  # failed after 3 attempts
    notes.text("b", "old")
    clock["now"] += timedelta(hours=25)
    assert notes.pending() == []
    with sessions() as db:
        statuses = dict(db.execute(select(Notification.dedupe_key, Notification.status)).all())
    assert statuses == {"a": "failed", "b": "expired"}


# ------------------------------------------------------------- poll loop


def _runner(svc: Services, bots: Bots) -> TelegramBotRunner:
    runner = TelegramBotRunner(svc, api_factory=bots, poll_timeout_s=0, idle_s=0)  # type: ignore[arg-type]
    runner._pace = lambda: None  # type: ignore[method-assign]
    return runner


def test_loop_connects_answers_and_sends_the_outbox(svc: Services, bots: Bots) -> None:
    _link(svc)
    runner = _runner(svc, bots)
    assert runner.step() is True
    bot = bots.made[-1]
    names = [c[0] for c in bot.calls]
    assert names[:3] == ["getMe", "deleteWebhook", "setMyCommands"]
    assert svc.telegram.status().status == "connected"
    bot.updates.append([_msg("/help"), {**_msg("/status", user=STRANGER), "update_id": 7}])
    svc.notifications.text("hello", "Queued hello")
    runner.step()
    sent = bot.sent()
    assert any("JobRadar commands" in t for t in sent)
    assert STRANGER_REPLY in sent and "Queued hello" in sent
    runner.step()
    assert ("getUpdates", 8) in bot.calls  # offset moved past the last update
    assert bot.sent().count("Queued hello") == 1  # delivered exactly once


def test_loop_sends_links_in_the_round_up(svc: Services, bots: Bots) -> None:
    _link(svc)
    links = [{"type": "text_link", "offset": 0, "length": 4, "url": "https://jobs.example.test"}]
    svc.notifications.enqueue("text", "roundup:1", {"text": "Java", "entities": links})
    runner = _runner(svc, bots)
    assert runner.step() is True
    assert bots.made[-1].entities == links


def test_loop_sends_documents_and_job_alerts(svc: Services, bots: Bots) -> None:
    _link(svc)
    job = _job(svc)
    folder = svc.settings.data_dir / "materials"
    folder.mkdir(parents=True)
    (folder / "x.docx").write_bytes(b"PK-docx")
    svc.notifications.document("d1", "materials/x.docx", "x.docx", "application/x", "Resume")
    svc.notifications.document("d2", "../../etc/passwd", "p", "text/plain", "nope")
    svc.notifications.enqueue("job_alert", f"alert:{job}", {"job_id": job})
    runner = _runner(svc, bots)
    runner.step()
    bot = bots.made[-1]
    docs = [c[1] for c in bot.calls if c[0] == "sendDocument"]
    assert docs == [(OWNER_CHAT, "x.docx", b"PK-docx", "Resume")]
    assert any(t.startswith("New match\nSenior Java Engineer") for t in bot.sent())
    assert svc.notifications.pending() == []  # the escaping path failed for good


def test_loop_handles_bad_tokens_conflicts_and_hot_reload(
    svc: Services, bots: Bots, monkeypatch: pytest.MonkeyPatch
) -> None:
    runner = _runner(svc, bots)
    monkeypatch.setattr(runner._stop, "wait", lambda *_: None)
    assert runner.step() is False and bots.made == []  # nothing configured
    _link(svc)
    bots.fail_next = {"getUpdates": TelegramError(401, "Unauthorized")}
    runner.step()
    assert svc.telegram.status().status == "invalid_token"
    assert runner.step() is False  # idle until the owner saves a new token
    bots.fail_next = {"getUpdates": TelegramError(409, "Conflict")}
    svc.telegram.set_token(CLI, TOKEN2, rotate=True)  # new version: hot reload
    runner.step()
    assert bots.made[-1].token == TOKEN2
    assert svc.telegram.status().status == "conflict"
    bots.fail_next = {}
    assert runner.step() is True  # reconnects after a conflict
    assert svc.telegram.status().status == "connected"


def test_loop_marks_a_blocked_owner_and_honours_429(svc: Services, bots: Bots) -> None:
    _link(svc)
    runner = _runner(svc, bots)
    runner.step()
    bot = bots.made[-1]
    runner._stop.wait = lambda *_: None  # type: ignore[method-assign]
    bot.fail["sendMessage"] = TelegramError(429, "Too Many Requests", retry_after=3)
    svc.notifications.text("x", "later")
    runner.flush_outbox()
    assert svc.notifications.pending() == []  # deferred, not lost
    bot.fail["sendMessage"] = TelegramError(403, "Forbidden: bot was blocked by the user")
    svc.notifications.text("y", "blocked")
    runner.flush_outbox()
    assert svc.telegram.status().delivery == "unreachable"


def test_generation_result_is_delivered_or_explained(svc: Services) -> None:
    _link(svc)
    d = Dispatcher(svc)
    task = svc.worker.generate(WEB, "j", "resume_in", on_done=d._deliver)
    wait_for(svc.worker, task.id, 5)
    svc.worker.stop(wait=True)
    pending = svc.notifications.pending()
    # FakeMaterials returns material "m1", which does not exist: the owner is told.
    assert pending and pending[0].kind == "text"


def test_apply_assist_from_telegram(svc: Services) -> None:
    _link(svc)
    job = _job(svc)
    d = Dispatcher(svc)
    assert "/assist" in _texts(d.handle(_msg("/help")))
    assert "No documents" in _texts(d.handle(_msg(f"/reviewed {job[:8]}")))
    with svc.tracker._sessions.begin() as s:  # test-only shortcut
        s.execute(text("UPDATE job SET apply_url = 'https://jobs.lever.co/acme/1' WHERE id = :j"),
                  {"j": job})  # fmt: skip
    assert "pply assist is off" in _texts(d.handle(_msg(f"/assist {job[:8]}")))
    with svc.tracker._sessions.begin() as s:
        s.execute(text("UPDATE job SET apply_url = NULL WHERE id = :j"), {"j": job})
    svc.preferences.set_value(CLI, "apply_assist.enabled", "true")
    # A job pasted as text has no application link, so there is nothing to open.
    assert "o application link" in _texts(d.handle(_msg(f"/assist {job[:8]}")))
    assert "No apply assist" in _texts(d.handle(_msg(f"/assist {job[:8]} stop")))
    assert "Usage" in _texts(d.handle(_msg("/assist")))
    assert "no saved answers" in _texts(d.handle(_msg("/answers")))
    svc.answers.save(CLI, topic="notice_period", answer="60 days")
    assert "Notice period: 60 days" in _texts(d.handle(_msg("/answers")))

    # After a window closed: "Not yet" changes nothing, "Yes" records it.
    ref = uuid.UUID(job).hex
    assert d.handle(_cb(f"sb:{ref}:n", cid="n1"))[0].text == "Okay, it stays as it is."
    assert svc.tracker.get(job).applied_at is None
    assert d.handle(_cb(f"sb:{ref}:y", cid="y1"))[0].text == "Marked as applied"
    assert "reference GH-42" in _texts(d.handle(_msg(f"/submitted {job[:8]} GH-42")))
    app = svc.tracker.get(job)
    assert (app.status, app.applied_via, app.applied_reference) == ("applied", "form", "GH-42")
    assert "no application link" in d.handle(_cb(f"ap:{ref}:{'0' * 16}", cid="a1"))[0].text


class _EmailPrep:
    """An application by email, as the review service would return it."""

    def __init__(self, job: str, accounts: list[str]) -> None:
        self.job, self.accounts, self.calls = job, accounts, []  # type: ignore[var-annotated]

    def review(self, job_id: str) -> Any:
        return SimpleNamespace(
            job_id=self.job, title="Java Engineer", company="Acme", route="email", blockers=[],
            fingerprint="a" * 16,
            email=SimpleNamespace(
                to="hr@acme.example", subject="Application for Java Engineer", body="Dear Team,",
                attachment="Me-Resume.docx", accounts=self.accounts, draft_in="me@example.com",
                addresses=[SimpleNamespace(email="hr@acme.example", why="The posting asks.",
                                           warning="Check it's genuine.")],
            ),
        )  # fmt: skip

    def approve(self, _actor: Any, job_id: str, fingerprint: str) -> Any:
        self.calls.append(("approve", fingerprint))
        return self.review(job_id)

    def save_draft(self, _actor: Any, job_id: str) -> Any:
        self.calls.append(("draft", job_id))
        return self.review(job_id)


def test_email_application_from_telegram(svc: Services) -> None:
    _link(svc)
    job = _job(svc)
    prep = _EmailPrep(job, ["me@example.com"])
    d = Dispatcher(dataclasses.replace(svc, apply_prep=prep))  # type: ignore[arg-type]
    shown = d.handle(_msg(f"/assist {job[:8]}"))  # works with apply assist off: no window opens
    said = _texts(shown)
    assert "To: hr@acme.example" in said and "Dear Team," in said and "genuine" in said
    data = f"ap:{uuid.UUID(job).hex}:{'a' * 16}"
    assert data in str(shown)
    done = d.handle(_cb(data, cid="e1"))
    assert "Drafts folder of me@example.com" in _texts(done) and "never sends it" in _texts(done)
    assert prep.calls == [("approve", "a" * 16), ("draft", job)]
    assert svc.tracker.get(job).applied_at is None
    prep.accounts = []  # nowhere to save it: text to copy, no button
    shown = d.handle(_msg(f"/assist {job[:8]}"))
    assert "copy this" in _texts(shown) and "ap:" not in str(shown)


# ----------------------------------------------- interim other postings (DEC-10.10)


def _posting(svc: Services, city: str, title: str = "Staff Engineer", n: int = 0) -> str:
    result = svc.intake.from_text(
        CLI,
        title=title,
        company="Wrike",
        text=f"Hybrid role in {city}. 7+ years of experience with Java and Spring Boot.",
        location=city,
        url=f"https://example.com/wrike/{city}/{n}".replace(" ", "-"),
    )
    return str(result.job_id)


def test_each_posting_is_its_own_job_in_telegram(
    svc: Services, sessions: sessionmaker[Session]
) -> None:  # TC-DEDUP-08: the v1 grouping is retired
    import uuid

    from sqlalchemy import select

    from jobradar.infrastructure.db.models import Source, SourceJobIdentity

    _link(svc)
    wants_jobs_in(svc, "DE", "GB")
    ids = [_posting(svc, c, n=i) for i, c in enumerate(("Berlin", "London"))]
    d = Dispatcher(svc)
    listing = _texts(d.handle(_msg("/jobs staff")))
    assert listing.count("Staff Engineer") == 2
    assert "also listed in" not in listing and "similar" not in listing
    for pid in ids:
        own = _texts(d.handle(_msg(f"/job {pid[:8]}")))
        assert f"#{pid[:8]}" in own.split("\n")[3] and "Also posted" not in own
    with sessions.begin() as s:
        key = s.scalar(select(Source.key).order_by(Source.key).limit(1))
        s.add(SourceJobIdentity(source_key=key, source_job_id="extra-9", job_id=uuid.UUID(ids[0])))
    card = _texts(d.handle(_msg(f"/job {ids[0][:8]}")))
    assert "Also posted" in card and f"/listings {ids[0][:8]}" in card
    assert "also posted" in _texts(d.handle(_msg("/jobs staff")))
    # /others is kept as an alias of /listings
    assert "Posted" in _texts(d.handle(_msg(f"/others {ids[0][:8]}")))
    assert "others" not in [c for c, _ in COMMANDS]


def test_listings_shows_where_a_job_is_posted(
    svc: Services, sessions: sessionmaker[Session]
) -> None:  # EB-074
    import uuid

    from sqlalchemy import select

    from jobradar.infrastructure.db.models import DedupeCandidate, Source, SourceJobIdentity

    _link(svc)
    one, two = _posting(svc, "Berlin"), _posting(svc, "Berlin", title="Staff Engineer II", n=1)
    with sessions.begin() as s:
        key = s.scalar(select(Source.key).order_by(Source.key).limit(1))
        s.add(SourceJobIdentity(source_key=key, source_job_id="extra-1", job_id=uuid.UUID(one)))
        # intake already proposed the pair as a possible duplicate (same title, same city)
        assert s.scalar(select(DedupeCandidate.status)) == "pending"
    d = Dispatcher(svc)
    out = _texts(d.handle(_msg(f"/listings {one[:8]}")))
    assert "Posted" in out and "times" in out
    assert "Possible duplicates (not merged" in out and two[:8] in out
    assert "Same company and title, same place" in out
    assert "Usage" in _texts(d.handle(_msg("/listings")))
    assert "listings" in [c for c, _ in COMMANDS]


def test_review_and_your_verdict_through_the_bot(svc: Services) -> None:  # JR-P1-01
    _link(svc)
    job = _job(svc)
    d = Dispatcher(svc)
    assert "review" in _texts(d.handle(_msg("/review"))).lower()
    assert "not for you" in _texts(d.handle(_msg(f"/notforme {job[:8]} US only")))
    assert svc.eligibility_review.explain(job)["your_verdict"]["note"] == "US only"
    assert "you can apply" in _texts(d.handle(_msg(f"/canapply {job[:8]}")))
    assert "again" in _texts(d.handle(_msg(f"/undecide {job[:8]}")))
    assert svc.eligibility_review.explain(job)["your_verdict"] is None
    assert "/canapply" in _texts(d.handle(_msg("/help")))
