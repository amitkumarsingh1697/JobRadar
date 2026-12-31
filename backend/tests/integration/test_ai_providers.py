"""Choosing which AI writes (JR-P2-05): keys, consent, tests, limits and failures."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor, ActorKind
from jobradar.application.ai_providers import AiProviderService, Provider
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.infrastructure.crypto import DataKey
from jobradar.infrastructure.llm.client import LlmError, LlmResult

OWNER = Actor(ActorKind.WEB, "owner")
KEY = "sk-very-secret"


class FakeAi:
    def __init__(self, provider: str, model: str, answer: Any = None) -> None:
        self.provider, self.model = provider, model
        self.answer = answer if answer is not None else {"ok": True}
        self.sent: list[tuple[str, str]] = []

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> LlmResult:
        self.sent.append((system, user))
        if isinstance(self.answer, Exception):
            raise self.answer
        return LlmResult(self.answer, 700, 300, 5)

    def models(self) -> list[str]:
        if isinstance(self.answer, Exception):
            raise self.answer
        return ["m-1", "m-2"]


class World:
    """The service with a stand-in for every provider; ``built`` records how each was made."""

    def __init__(self, sessions: sessionmaker[Session], *, local: bool = True) -> None:
        self.answer: Any = None
        self.built: list[tuple[str, str, str, str]] = []
        self.key = DataKey(b"k" * 32)
        self.now = datetime.now(UTC)
        self.local = FakeAi("ollama", "llama")

        def build(p: Provider, address: str, key: str, model: str) -> FakeAi:
            self.built.append((p.key, address, key, model))
            return FakeAi(p.key, model, self.answer)

        self.svc = AiProviderService(
            sessions, lambda: self.key, (lambda: self.local) if local else None,
            local_model="llama", build=build, clock=lambda: self.now,
        )  # fmt: skip

    def ready(self, provider: str = "claude", **kw: Any) -> None:
        self.svc.save(OWNER, provider, api_key=KEY, model="m-1", **kw)
        assert self.svc.test(OWNER, provider).ok


@pytest.fixture
def w(sessions: sessionmaker[Session]) -> World:
    return World(sessions)


def test_the_local_model_is_the_default(w: World, sessions: sessionmaker[Session]) -> None:
    view = w.svc.view()
    assert view.active == "local" and "llama" in view.label
    assert [p.provider for p in view.providers] == ["claude", "openai", "gemini", "kimi", "custom"]
    assert not any(p.has_key or p.active for p in view.providers)
    assert w.svc.current() is w.local
    off = World(sessions, local=False).svc
    assert off.view().active is None and off.current() is None


def test_the_key_is_encrypted_and_never_comes_back(
    w: World, sessions: sessionmaker[Session]
) -> None:
    view = w.svc.save(OWNER, "openai", api_key=f" {KEY} ", model="m-1")
    assert view.has_key and KEY not in repr(view)
    with sessions() as s:
        assert KEY not in str(s.execute(text("SELECT * FROM ai_provider")).all())
        assert KEY not in str(s.execute(text("SELECT * FROM audit_event")).all())
    w.svc.models("openai")
    assert w.built[-1] == ("openai", "https://api.openai.com/v1", KEY, "m-1")


def test_switching_on_needs_a_model_a_test_and_a_yes(w: World) -> None:
    with pytest.raises(ConflictError, match="Add a key"):
        w.svc.use(OWNER, "claude", agreed=True)
    w.svc.save(OWNER, "claude", api_key=KEY)
    with pytest.raises(ConflictError, match="Choose a model"):
        w.svc.test(OWNER, "claude")
    w.svc.save(OWNER, "claude", model="m-1")
    with pytest.raises(ConflictError, match="Test Claude first"):
        w.svc.use(OWNER, "claude", agreed=True)
    result = w.svc.test(OWNER, "claude")
    assert result.ok and result.provider.used.tokens == 1000
    with pytest.raises(ConflictError, match="Agree to what is sent to Anthropic"):
        w.svc.use(OWNER, "claude")
    assert w.svc.current() is w.local  # nothing changed so far

    view = w.svc.use(OWNER, "claude", agreed=True)
    assert view.active == "claude" and view.label == "Claude (m-1)"
    llm = w.svc.current()
    assert llm is not None and (llm.provider, llm.model) == ("claude", "m-1")

    assert w.svc.use(OWNER, "local").active == "local"
    assert w.svc.use(OWNER, "claude").active == "claude"  # the earlier yes still counts


def test_only_one_is_on(w: World) -> None:
    w.ready("claude")
    w.ready("kimi")
    w.svc.use(OWNER, "claude", agreed=True)
    view = w.svc.use(OWNER, "kimi", agreed=True)
    assert [p.provider for p in view.providers if p.active] == ["kimi"]


def test_a_failed_test_says_why_and_blocks_switching(w: World) -> None:
    w.svc.save(OWNER, "gemini", api_key=KEY, model="m-1")
    w.answer = LlmError("error", "the key was not accepted (HTTP 401)")
    result = w.svc.test(OWNER, "gemini")
    assert not result.ok and result.message == "The key was not accepted (HTTP 401)."
    assert result.provider.last_error == result.message
    with pytest.raises(ConflictError, match="Test Gemini first"):
        w.svc.use(OWNER, "gemini", agreed=True)
    with pytest.raises(ValidationFailedError, match="key was not accepted"):
        w.svc.models("gemini")
    w.answer = {"something": "else"}  # answers, but ignores the shape it was given
    assert "JSON" in w.svc.test(OWNER, "gemini").message


def test_a_new_key_or_model_needs_a_new_test(w: World) -> None:
    w.ready()
    assert w.svc.save(OWNER, "claude", monthly_token_limit=5000).tested_at is not None
    assert w.svc.save(OWNER, "claude", model="m-1").tested_at is not None  # unchanged
    assert w.svc.save(OWNER, "claude", model="m-2").tested_at is None


def test_a_new_address_drops_the_key_and_the_agreement(w: World) -> None:
    w.ready("custom", base_url="https://one.example.com/v1")
    w.svc.use(OWNER, "custom", agreed=True)
    view = w.svc.save(OWNER, "custom", base_url="https://two.example.com/v1")
    assert not (view.has_key or view.active or view.consented or view.tested_at)
    with pytest.raises(ConflictError, match="Add a key"):
        w.svc.test(OWNER, "custom")
    assert w.svc.current() is w.local


def test_a_server_on_this_computer_needs_no_key(w: World) -> None:
    w.svc.save(OWNER, "custom", base_url="http://localhost:1234/v1", model="qwen")
    assert w.svc.test(OWNER, "custom").ok
    assert w.built[-1] == ("custom", "http://localhost:1234/v1", "", "qwen")


@pytest.mark.parametrize(
    "bad",
    [
        {"provider": "nope"},
        {"provider": "claude", "base_url": "https://x.example.com"},
        {"provider": "custom", "base_url": "https://10.0.0.1/v1"},
        {"provider": "claude", "api_key": "two words"},
        {"provider": "claude", "model": "two words"},
        {"provider": "claude", "monthly_token_limit": 10},
    ],
)
def test_bad_settings_are_refused(w: World, bad: dict[str, Any]) -> None:
    with pytest.raises((ValidationFailedError, NotFoundError)):
        w.svc.save(OWNER, **bad)
    assert not any(p.has_key or p.model for p in w.svc.view().providers)


def test_the_monthly_limit_stops_the_asking(w: World) -> None:
    w.ready(monthly_token_limit=1500)  # the test used 1,000
    w.svc.use(OWNER, "claude", agreed=True)
    llm = w.svc.current()
    assert llm is not None
    assert llm.chat_json("s", "u", {}).content == {"ok": True}
    with pytest.raises(LlmError, match="monthly limit of 1,500 tokens") as err:
        llm.chat_json("s", "u" * 4000, {})
    assert err.value.kind == "budget_blocked"
    w.now = w.now.replace(year=w.now.year + 1)  # a new month starts from zero
    assert w.svc.view().providers[0].used.tokens == 0
    llm.chat_json("s", "u" * 4000, {})


def test_an_unreadable_key_fails_openly_instead_of_using_another_ai(w: World) -> None:
    w.ready()
    w.svc.use(OWNER, "claude", agreed=True)
    w.key = DataKey(b"z" * 32)
    llm = w.svc.current()
    assert llm is not None and llm.provider == "claude"
    with pytest.raises(LlmError, match="different data key"):
        llm.chat_json("s", "u", {})
    assert not w.local.sent


def test_removing_forgets_everything(w: World, sessions: sessionmaker[Session]) -> None:
    w.ready()
    w.svc.use(OWNER, "claude", agreed=True)
    view = w.svc.remove(OWNER, "claude")
    assert view.active == "local" and not view.providers[0].has_key
    assert view.providers[0].used.tokens == 1000  # what was used stays counted
    with sessions() as s:
        assert s.scalar(text("SELECT count(*) FROM ai_provider")) == 0
    with pytest.raises(NotFoundError):
        w.svc.remove(OWNER, "claude")
