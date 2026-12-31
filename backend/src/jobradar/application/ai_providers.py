"""Choosing which AI writes with you (JR-P2-05).

The local model stays the default. A person can add a key for Claude, OpenAI, Gemini, Kimi
or any service with the OpenAI chat API, pick a model from that provider's own list, test
it, and switch it on after agreeing to what is sent. Rules this service keeps:

* The key is write-only: stored encrypted, never returned, never logged.
* Nothing about the person leaves before they agreed (``consented_at``); the test sends a
  fixed sentence. A new address for a custom service needs a new key, test and yes.
* Exactly one AI is in use. If it fails, declines or reaches its monthly limit, JobRadar
  uses its own rules for that document; it never moves to another provider by itself.
* The limit counts the tokens the provider reported this calendar month (UTC). JobRadar
  stops asking once the next request would pass it.

Personal edition only: whose key pays online is a separate product decision.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application import audit
from jobradar.application.actor import Actor
from jobradar.application.errors import ConflictError, NotFoundError, ValidationFailedError
from jobradar.infrastructure.crypto import DataKey, DataKeyError, Sealed
from jobradar.infrastructure.db.models import AiProvider, LlmCall
from jobradar.infrastructure.db.scope import mine, scoped_user_id
from jobradar.infrastructure.db.session import transaction
from jobradar.infrastructure.llm import outside
from jobradar.infrastructure.llm.client import LlmError, LlmResult

LOCAL = "local"
CUSTOM = "custom"
LIMIT_MIN, LIMIT_MAX = 1_000, 100_000_000
KEY_MAX = 500
TEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
}
SENT = (
    "When you ask for a tailored resume, JobRadar sends the job description and the lines of "
    "your approved profile that fit it: summary, skills, and what you did at which employer."
)
NOT_SENT = "Your name, contact details, pay, notice period, emails and resume files are never sent."


@dataclass(frozen=True, slots=True)
class Provider:
    key: str
    name: str
    company: str
    base_url: str | None
    keys_url: str | None  # where the person creates a key
    caution: str | None = None


PROVIDERS: tuple[Provider, ...] = (
    Provider("claude", "Claude", "Anthropic", outside.CLAUDE_BASE_URL,
             "https://platform.claude.com/settings/keys"),
    Provider("openai", "OpenAI", "OpenAI", "https://api.openai.com/v1",
             "https://platform.openai.com/api-keys"),
    Provider("gemini", "Gemini", "Google",
             "https://generativelanguage.googleapis.com/v1beta/openai",
             "https://aistudio.google.com/apikey",
             "Use a key from a paid project. On Google's free tier, what you send may be used "
             "to improve its products and read by reviewers."),
    Provider("kimi", "Kimi", "Moonshot AI", "https://api.moonshot.ai/v1",
             "https://platform.kimi.ai/console/api-keys"),
    Provider(CUSTOM, "Another service", "the service at this address", None, None,
             "Any service with an OpenAI-style chat API. Check its privacy terms yourself."),
)  # fmt: skip
BY_KEY = {p.key: p for p in PROVIDERS}


class Llm(Protocol):
    provider: str
    model: str

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> LlmResult: ...

    def models(self) -> list[str]: ...


Build = Callable[[Provider, str, str, str], Llm]  # provider, address, key, model


@dataclass(frozen=True, slots=True)
class Usage:
    calls: int = 0
    failed: int = 0
    tokens: int = 0


@dataclass(frozen=True, slots=True)
class ProviderView:
    provider: str
    name: str
    company: str
    caution: str | None
    keys_url: str | None
    base_url: str | None
    has_key: bool
    model: str | None
    monthly_token_limit: int
    active: bool
    consented: bool
    tested_at: datetime | None
    last_error: str | None
    used: Usage


@dataclass(frozen=True, slots=True)
class AiView:
    active: str | None  # "local", a provider key, or None when no AI is available
    label: str
    local_model: str | None
    sent: str
    not_sent: str
    providers: list[ProviderView]


@dataclass(frozen=True, slots=True)
class TestResult:
    ok: bool
    message: str
    provider: ProviderView


class AiProviderService:
    def __init__(
        self,
        sessions: sessionmaker[Session],
        data_key: Callable[[], DataKey],
        local: Callable[[], Llm] | None,
        *,
        local_model: str = "",
        local_hosts: frozenset[str] = frozenset(),
        timeout_s: float = 300.0,
        build: Build | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._sessions = sessions
        self._data_key = data_key
        self._local = local
        self._local_model = local_model if local else None
        self._local_hosts = local_hosts
        self._timeout = timeout_s
        self._build = build or self._adapter
        self._now = clock

    # ------------------------------------------------------------------ read

    def view(self) -> AiView:
        with self._sessions() as session:
            rows = {r.provider: r for r in session.scalars(
                select(AiProvider).where(mine(session, AiProvider.user_id))
            )}  # fmt: skip
            views = [self._view(session, p, rows.get(p.key)) for p in PROVIDERS]
        on = next((v for v in views if v.active), None)
        if on is not None:
            active, label = on.provider, f"{on.name} ({on.model})"
        elif self._local is not None:
            active, label = LOCAL, f"Your local model ({self._local_model})"
        else:
            active, label = None, "No AI. JobRadar uses your approved wording as it is"
        return AiView(active, label, self._local_model, SENT, NOT_SENT, views)

    def _view(self, session: Session, p: Provider, row: AiProvider | None) -> ProviderView:
        return ProviderView(
            p.key,
            p.name,
            p.company,
            p.caution,
            p.keys_url,
            (row.base_url if row else None) if p.key == CUSTOM else p.base_url,
            bool(row and row.key_ciphertext),
            row.model if row else None,
            row.monthly_token_limit if row else 200_000,
            bool(row and row.active),
            bool(row and row.consented_at),
            row.tested_at if row else None,
            row.last_error if row else None,
            self._used(session, p.key),
        )

    def _used(self, session: Session, provider: str) -> Usage:
        start = self._now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        calls, failed, tokens = session.execute(
            select(
                func.count(),
                func.count().filter(LlmCall.outcome != "ok"),
                func.coalesce(func.sum(
                    func.coalesce(LlmCall.input_tokens, 0) + func.coalesce(LlmCall.output_tokens, 0)
                ), 0),
            ).where(
                LlmCall.provider == provider,
                LlmCall.at >= start,
                LlmCall.cache_hit.is_(False),
                LlmCall.outcome != "budget_blocked",  # never sent
            )
        ).one()  # fmt: skip
        return Usage(int(calls), int(failed), int(tokens))

    # ------------------------------------------------------------------ change

    def save(
        self,
        actor: Actor,
        provider: str,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        monthly_token_limit: int | None = None,
    ) -> ProviderView:
        """Store what was given; the rest stays. A new key or model needs a new test."""
        p = _provider(provider)
        key = (api_key or "").strip()
        if key and (len(key) > KEY_MAX or not key.isascii() or any(c.isspace() for c in key)):
            raise ValidationFailedError("That does not look like an API key.")
        name = (model or "").strip()
        if len(name) > 100 or any(c.isspace() for c in name):
            raise ValidationFailedError("That does not look like a model name.")
        if monthly_token_limit is not None and not LIMIT_MIN <= monthly_token_limit <= LIMIT_MAX:
            raise ValidationFailedError(
                f"The monthly limit is a whole number from {LIMIT_MIN:,} to {LIMIT_MAX:,} tokens."
            )
        address = None
        if base_url is not None:
            if p.key != CUSTOM:
                raise ValidationFailedError(f"{p.name} has a fixed address.")
            try:
                address = outside.clean_address(base_url, self._local_hosts)
            except ValueError as exc:
                raise ValidationFailedError(str(exc)) from exc
        sealed = self._data_key().seal(key, _context(p.key)) if key else None
        with transaction(self._sessions) as session:
            row = self._row(session, p.key)
            if row is None:
                row = AiProvider(user_id=scoped_user_id(session), provider=p.key)
                session.add(row)
            changed = []
            if address is not None and address != row.base_url:
                # A saved key must not travel to a different server, nor an old yes cover it.
                row.base_url, row.active, row.consented_at = address, False, None
                row.key_ciphertext = row.key_nonce = row.key_id = None
                changed.append("address")
            if sealed is not None:
                row.key_ciphertext, row.key_nonce = sealed.ciphertext, sealed.nonce
                row.key_id = sealed.key_id
                changed.append("key")
            if name and name != row.model:
                row.model = name
                changed.append("model")
            if changed:
                row.tested_at = row.last_error = None
            if monthly_token_limit is not None and monthly_token_limit != row.monthly_token_limit:
                row.monthly_token_limit = monthly_token_limit
                changed.append("limit")
            row.updated_at = self._now()
            if changed:
                audit.record(session, actor, "ai.saved", "ai_provider", p.key,
                             changed=", ".join(changed))  # fmt: skip
            session.flush()
            session.refresh(row)
            return self._view(session, p, row)

    def models(self, provider: str) -> list[str]:
        """What the provider itself lists for this key. Costs nothing."""
        client = self._client(_provider(provider), need_model=False)
        try:
            return client.models()
        except LlmError as exc:
            raise ValidationFailedError(_sentence(exc)) from exc

    def test(self, actor: Actor, provider: str) -> TestResult:
        """One tiny request with a fixed sentence: is the key good, and does this model
        answer in the shape JobRadar needs?"""
        p = _provider(provider)
        client = self._client(p, need_model=True)
        error: LlmError | None = None
        result: LlmResult | None = None
        try:
            result = client.chat_json("Reply with JSON only.", "Set ok to true.", TEST_SCHEMA)
            if result.content.get("ok") is not True:
                error = LlmError("invalid", "the model did not return the JSON it was asked for",
                                 input_tokens=result.input_tokens,
                                 output_tokens=result.output_tokens)  # fmt: skip
        except LlmError as exc:
            error = exc
        message = _sentence(error) if error else f"{client.model} answered."
        used = error or result
        with transaction(self._sessions) as session:
            row = self._row(session, p.key)
            if row is None:
                raise NotFoundError(f"{p.name} is not set up.")
            row.tested_at = None if error else self._now()
            row.last_error = message[:300] if error else None
            if error is None or error.kind != "budget_blocked":
                session.add(LlmCall(
                    user_id=row.user_id, task="connection_test", provider=p.key,
                    model=client.model, prompt_version="1", input_hash="connection-test",
                    input_tokens=used.input_tokens if used else None,
                    output_tokens=used.output_tokens if used else None,
                    latency_ms=result.latency_ms if result else None,
                    outcome="ok" if error is None
                    else error.kind if error.kind in ("invalid", "timeout") else "error",
                    error=message[:500] if error else None,
                ))  # fmt: skip
            audit.record(session, actor, "ai.tested", "ai_provider", p.key,
                         model=client.model, ok=error is None)  # fmt: skip
            session.flush()
            return TestResult(error is None, message, self._view(session, p, row))

    def use(self, actor: Actor, provider: str, *, agreed: bool = False) -> AiView:
        """Switch to a provider, or back to the local model. ``agreed`` is the person's own
        yes to what is sent; without an earlier one it is required."""
        with transaction(self._sessions) as session:
            row = None
            if provider != LOCAL:
                p = _provider(provider)
                row = self._row(session, p.key)
                if row is None or row.model is None:
                    raise ConflictError(f"Add a key and choose a model for {p.name} first.")
                if row.tested_at is None:
                    raise ConflictError(f"Test {p.name} first, so you know it works.")
                if row.consented_at is None and not agreed:
                    raise ConflictError(
                        f"Agree to what is sent to {p.company} first (Settings, AI)."
                    )
            session.execute(
                update(AiProvider)
                .where(mine(session, AiProvider.user_id), AiProvider.active)
                .values(active=False, updated_at=self._now())
            )
            session.flush()
            if row is not None:
                row.consented_at = row.consented_at or self._now()
                row.active = True
                row.updated_at = self._now()
            audit.record(session, actor, "ai.switched", "ai_provider", provider,
                         model=row.model if row else self._local_model)  # fmt: skip
        return self.view()

    def remove(self, actor: Actor, provider: str) -> AiView:
        """Delete the key, the settings and the agreement. Falls back to the local model."""
        p = _provider(provider)
        with transaction(self._sessions) as session:
            row = self._row(session, p.key)
            if row is None:
                raise NotFoundError(f"{p.name} is not set up.")
            session.delete(row)
            audit.record(session, actor, "ai.removed", "ai_provider", p.key)
        return self.view()

    # ------------------------------------------------------------------ use

    def current(self) -> Llm | None:
        """The AI in use now, for writing. A provider that is on but unusable comes back as
        one that always fails, so nothing is quietly sent somewhere else."""
        with self._sessions() as session:
            row = session.scalar(
                select(AiProvider).where(mine(session, AiProvider.user_id), AiProvider.active)
            )
        if row is None:
            return self._local() if self._local else None
        try:
            return self._client(BY_KEY[row.provider], need_model=True)
        except (ValidationFailedError, ConflictError, DataKeyError, ValueError) as exc:
            return _Broken(row.provider, row.model or "", str(exc))

    def _client(self, p: Provider, *, need_model: bool) -> _Limited:
        with self._sessions() as session:
            row = self._row(session, p.key)
        address = row.base_url if row and p.key == CUSTOM else p.base_url
        if row is None or address is None:
            raise ConflictError(f"{p.name} is not set up.")
        if need_model and not row.model:
            raise ConflictError("Choose a model first.")
        key = ""
        if row.key_ciphertext and row.key_nonce and row.key_id:
            sealed = Sealed(row.key_ciphertext, row.key_nonce, row.key_id)
            key = self._data_key().open(sealed, _context(p.key))
        elif not outside.on_this_computer(address, self._local_hosts):
            raise ConflictError(f"Add a key for {p.name} first.")
        return _Limited(self._build(p, address, key, row.model or ""), self)

    def _adapter(self, p: Provider, address: str, key: str, model: str) -> Llm:
        if p.key == "claude":
            return outside.ClaudeClient(key, model, timeout_s=self._timeout)
        return outside.OpenAiCompatClient(
            p.key,
            address,
            key,
            model,
            timeout_s=self._timeout,
            local_hosts=self._local_hosts,
            # The newer name; other services mostly still take the old one.
            max_tokens_field="max_tokens" if p.key == CUSTOM else "max_completion_tokens",
        )

    def check_limit(self, provider: str, characters: int) -> None:
        with self._sessions() as session:
            row = self._row(session, provider)
            limit = row.monthly_token_limit if row else 0
            used = self._used(session, provider).tokens
        if used + characters // 4 > limit:  # about four characters to a token
            raise LlmError(
                "budget_blocked",
                f"your monthly limit of {limit:,} tokens is reached; "
                "raise it in Settings or wait for next month",
            )

    def _row(self, session: Session, provider: str) -> AiProvider | None:
        return session.scalar(
            select(AiProvider).where(
                mine(session, AiProvider.user_id), AiProvider.provider == provider
            )
        )


class _Limited:
    """A provider that refuses to be asked past the monthly limit."""

    def __init__(self, inner: Llm, service: AiProviderService) -> None:
        self._inner = inner
        self._service = service
        self.provider = inner.provider
        self.model = inner.model

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> LlmResult:
        self._service.check_limit(self.provider, len(system) + len(user))
        return self._inner.chat_json(system, user, schema)

    def models(self) -> list[str]:
        return self._inner.models()


@dataclass(slots=True)
class _Broken:
    provider: str
    model: str
    why: str

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> LlmResult:
        raise LlmError("error", self.why)

    def models(self) -> list[str]:
        raise LlmError("error", self.why)


def _provider(key: str) -> Provider:
    found = BY_KEY.get(key)
    if found is None:
        raise NotFoundError("There is no such AI provider.")
    return found


def _context(provider: str) -> str:
    return f"ai_provider:{provider}"


def _sentence(exc: LlmError) -> str:
    text = str(exc)
    return f"{text[:1].upper()}{text[1:]}."
