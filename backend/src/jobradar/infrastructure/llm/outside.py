"""Outside AI providers, used only when the owner switched one on (JR-P2-05).

Two adapters behind the same ``chat_json`` as the local model:

* :class:`OpenAiCompatClient`: OpenAI, Google Gemini, Kimi, or any other service that
  offers the OpenAI chat API.
* :class:`ClaudeClient`: Anthropic's Claude, through its own SDK.

Neither retries (a retry can be billed twice), follows redirects, reads proxies or keys
from the environment, or moves to another model or provider when one declines: the caller
then uses JobRadar's own rules. Error messages never contain the key.
"""

from __future__ import annotations

import json
import socket
import time
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

import anthropic
import httpx
import httpx2

from jobradar.infrastructure.llm.client import (
    LOCAL_HOSTS,
    MAX_RESPONSE_BYTES,
    LlmError,
    LlmResult,
)
from jobradar.infrastructure.net.safe_fetch import is_public_ip

CLAUDE_BASE_URL = "https://api.anthropic.com"
MAX_OUTPUT_TOKENS = 16_000  # room for models that think before they answer
# Ids in an OpenAI-style model list that cannot write text.
_NOT_CHAT = ("embed", "whisper", "tts", "image", "dall-e", "moderation", "audio", "realtime",
             "transcribe", "sora", "veo", "imagen", "aqa", "live")  # fmt: skip

Resolve = Callable[[str], list[str]]


def resolve_host(host: str) -> list[str]:
    return sorted({str(i[4][0]) for i in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)})


def clean_address(url: str, local_hosts: frozenset[str] = frozenset()) -> str:
    """The base address of a custom service, or ValueError saying what is wrong with it.

    https only, except for servers on this computer. Private addresses are refused unless
    the host is listed in JR_LLM_ALLOWED_HOSTS.
    """
    text = url.strip().rstrip("/").removesuffix("/chat/completions")
    try:
        parts = urlsplit(text)
        _ = parts.port
    except ValueError as exc:
        raise ValueError("That is not a valid address.") from exc
    host = (parts.hostname or "").lower()
    if not host or parts.scheme not in ("http", "https"):
        raise ValueError("The address must start with https:// and name a server.")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError("The address must not contain a password, a key, ? or #.")
    if is_local(host, local_hosts):
        return text
    if parts.scheme != "https":
        raise ValueError("The address must start with https://, so nobody can read what is sent.")
    try:
        public = is_public_ip(host)
    except ValueError:
        public = "." in host  # a name: its addresses are checked before every call
    if not public:
        raise ValueError(
            "That address is on a private network. List its name in JR_LLM_ALLOWED_HOSTS to use it."
        )
    return text


def is_local(host: str, local_hosts: frozenset[str] = frozenset()) -> bool:
    return host.lower() in LOCAL_HOSTS | local_hosts


def on_this_computer(url: str, local_hosts: frozenset[str] = frozenset()) -> bool:
    return is_local(urlsplit(url).hostname or "", local_hosts)


def strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """The schema as strict structured output wants it: no extra keys on any object, and
    without size limits, which not every provider accepts (callers enforce their own)."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key in ("maxItems", "minItems", "maxLength", "minLength", "minimum", "maximum"):
            continue
        if key == "properties":
            out[key] = {name: strict_schema(sub) for name, sub in value.items()}
        elif isinstance(value, dict):
            out[key] = strict_schema(value)
        else:
            out[key] = value
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return out


def _says(status: int, detail: str = "") -> LlmError:
    """One plain sentence per HTTP failure."""
    known = {
        401: "the key was not accepted",
        403: "this key is not allowed to do that",
        404: "the model or address was not found",
        408: "the provider did not answer in time",
        413: "the request was too large for this model",
        429: "the provider's rate limit or credit is used up",
    }
    text = known.get(status)
    if text is None:
        text = "the request was refused"
        if status >= 500:
            text = "the provider has a problem right now"
    note = f": {detail}" if detail and status in (400, 403, 404, 422, 429) else ""
    return LlmError("timeout" if status == 408 else "error", f"{text} (HTTP {status}){note}")


def _short(message: object, key: str) -> str:
    text = " ".join(str(message or "").split())
    if key:
        text = text.replace(key, "[key]")
    return text[:200]


def _object(text: object, used: tuple[int | None, int | None]) -> dict[str, Any]:
    try:
        content = json.loads(text) if isinstance(text, str) else None
    except ValueError:
        content = None
    if not isinstance(content, dict):
        raise LlmError("invalid", "the model did not return the JSON it was asked for",
                       input_tokens=used[0], output_tokens=used[1])  # fmt: skip
    return content


def _int(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class OpenAiCompatClient:
    def __init__(
        self,
        provider: str,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout_s: float = 300.0,
        local_hosts: frozenset[str] = frozenset(),
        max_tokens_field: str = "max_completion_tokens",
        transport: httpx.BaseTransport | None = None,
        resolve: Resolve = resolve_host,
    ) -> None:
        self.provider = provider
        self.model = model
        self.base_url = clean_address(base_url, local_hosts)
        self._key = api_key
        self._timeout = timeout_s
        self._local = on_this_computer(self.base_url, local_hosts)
        self._max_field = max_tokens_field
        self._transport = transport
        self._resolve = resolve

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        host = urlsplit(self.base_url).hostname or ""
        if not self._local:
            # https checks the server's certificate for this name, so a DNS answer that
            # changes after this check still cannot reach a private machine unnoticed.
            try:
                addresses = self._resolve(host)
            except OSError as exc:
                raise LlmError("error", f"{host} could not be found") from exc
            if not addresses or not all(is_public_ip(a) for a in addresses):
                raise LlmError("error", f"{host} points to a private network")
        headers = {"Authorization": f"Bearer {self._key}"} if self._key else {}
        try:
            with httpx.Client(
                timeout=httpx.Timeout(self._timeout, connect=10.0),
                transport=self._transport,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                response = client.request(
                    method, f"{self.base_url}{path}", json=body, headers=headers
                )
        except httpx.TimeoutException as exc:
            raise LlmError("timeout", "the provider did not answer in time") from exc
        except httpx.HTTPError as exc:
            raise LlmError("error", f"could not reach the provider: {type(exc).__name__}") from exc
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise LlmError("invalid", "the answer is too large")
        try:
            data = response.json()
        except ValueError:
            data = None
        if response.status_code != 200:
            raise _says(response.status_code, _short(_error_message(data), self._key))
        if not isinstance(data, dict):
            raise LlmError("invalid", "the provider did not answer with JSON")
        return data

    def models(self) -> list[str]:
        rows = self._request("GET", "/models").get("data")
        ids = {
            str(row["id"]).removeprefix("models/")
            for row in (rows if isinstance(rows, list) else [])
            if isinstance(row, dict) and row.get("id")
        }
        return sorted(i for i in ids if not any(word in i.lower() for word in _NOT_CHAT))

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> LlmResult:
        started = time.monotonic()
        data = self._request("POST", "/chat/completions", {
            "model": self.model,
            self._max_field: MAX_OUTPUT_TOKENS,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": strict_schema(schema)},
            },
        })  # fmt: skip
        latency = int((time.monotonic() - started) * 1000)
        usage = data.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        used = (_int(usage.get("prompt_tokens")), _int(usage.get("completion_tokens")))
        choices = data.get("choices")
        choice = choices[0] if isinstance(choices, list) and choices else {}
        choice = choice if isinstance(choice, dict) else {}
        message = choice.get("message")
        message = message if isinstance(message, dict) else {}
        reason = choice.get("finish_reason")
        if message.get("refusal") or reason == "content_filter":
            raise LlmError("invalid", "the model declined to answer",
                           input_tokens=used[0], output_tokens=used[1])  # fmt: skip
        if reason == "length":
            raise LlmError("invalid", "the answer was cut off",
                           input_tokens=used[0], output_tokens=used[1])  # fmt: skip
        return LlmResult(_object(message.get("content"), used), used[0], used[1], latency)


def _error_message(data: object) -> object:
    if isinstance(data, list) and data:  # Gemini wraps its error in a list
        data = data[0]
    error = data.get("error") if isinstance(data, dict) else None
    return error.get("message") if isinstance(error, dict) else error


class ClaudeClient:
    provider = "claude"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        timeout_s: float = 300.0,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        self.model = model
        self._key = api_key
        self._timeout = timeout_s
        self._transport = transport

    def _client(self) -> anthropic.Anthropic:
        # The key and address are given, so ANTHROPIC_* variables cannot replace them.
        return anthropic.Anthropic(
            api_key=self._key,
            base_url=CLAUDE_BASE_URL,
            timeout=anthropic.Timeout(self._timeout, connect=10.0),
            max_retries=0,
            open_telemetry=False,
            http_client=anthropic.DefaultHttpxClient(
                transport=self._transport, trust_env=False, follow_redirects=False
            ),
        )

    def models(self) -> list[str]:
        try:
            with self._client() as client:
                return sorted(m.id for m in client.models.list(limit=100))
        except anthropic.APIError as exc:
            raise self._failure(exc) from exc

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> LlmResult:
        started = time.monotonic()
        try:
            with self._client() as client:
                # No ``fallbacks``: the owner chose this model, and a declined request goes
                # to JobRadar's own rules, not to a model they did not pick.
                answer = client.messages.create(
                    model=self.model,
                    max_tokens=MAX_OUTPUT_TOKENS,
                    system=system,
                    messages=[{"role": "user", "content": user}],
                    output_config={
                        "format": {"type": "json_schema", "schema": strict_schema(schema)}
                    },
                )
        except anthropic.APIError as exc:
            raise self._failure(exc) from exc
        latency = int((time.monotonic() - started) * 1000)
        u = answer.usage
        cached = (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)
        used = (u.input_tokens + cached, u.output_tokens)
        if answer.stop_reason != "end_turn":
            why = {"refusal": "the model declined to answer",
                   "max_tokens": "the answer was cut off"}  # fmt: skip
            raise LlmError(
                "invalid",
                why.get(str(answer.stop_reason), "the model did not finish its answer"),
                input_tokens=used[0],
                output_tokens=used[1],
            )
        text = next((b.text for b in reversed(answer.content) if b.type == "text"), None)
        return LlmResult(_object(text, used), used[0], used[1], latency)

    def _failure(self, exc: anthropic.APIError) -> LlmError:
        if isinstance(exc, anthropic.APITimeoutError):
            return LlmError("timeout", "the provider did not answer in time")
        if isinstance(exc, anthropic.APIStatusError):
            return _says(exc.status_code, _short(_error_message(exc.body), self._key))
        if isinstance(exc, anthropic.APIConnectionError):
            return LlmError("error", "could not reach the provider")
        return LlmError("invalid", "the provider's answer could not be read")
