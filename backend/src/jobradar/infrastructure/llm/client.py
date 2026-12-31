"""Local LLM client (Ollama). Costs nothing and keeps the owner's data on the machine.

Only local hosts are accepted (localhost, 127.0.0.1, ::1, host.docker.internal, plus any
host the owner lists in JR_LLM_ALLOWED_HOSTS). Outside providers live in ``outside.py`` and
are used only after the owner adds a key, agrees to what is sent and switches one on
(``application/ai_providers.py``).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "host.docker.internal"})
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class LlmError(Exception):
    """The model could not answer. ``kind`` is timeout, error, invalid or budget_blocked.

    An unusable answer from a paid provider still costs tokens, so they travel with it.
    """

    def __init__(
        self,
        kind: str,
        message: str,
        *,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens


@dataclass(frozen=True, slots=True)
class LlmResult:
    content: dict[str, Any]
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int


class OllamaClient:
    provider = "ollama"

    def __init__(
        self,
        base_url: str,
        model: str,
        *,
        timeout_s: float = 240.0,
        allowed_hosts: frozenset[str] = frozenset(),
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        parts = urlsplit(base_url)
        host = (parts.hostname or "").lower()
        if parts.scheme not in ("http", "https") or host not in LOCAL_HOSTS | allowed_hosts:
            raise ValueError(
                "JR_LLM_BASE_URL must point to a local model server "
                "(localhost or host.docker.internal)"
            )
        if parts.username or parts.password:
            raise ValueError("JR_LLM_BASE_URL must not contain credentials")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._timeout = timeout_s
        self._transport = transport

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=httpx.Timeout(self._timeout, connect=10.0),
            transport=self._transport,
            follow_redirects=False,
            trust_env=False,  # never route the owner's data through a proxy
        )

    def models(self) -> list[str]:
        try:
            with self._client() as client:
                response = client.get(f"{self.base_url}/api/tags")
                response.raise_for_status()
                data = response.json()
        except httpx.TimeoutException as exc:
            raise LlmError("timeout", "the model server did not answer in time") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise LlmError("error", f"model server unreachable: {type(exc).__name__}") from exc
        return sorted(str(m.get("name")) for m in data.get("models", []) if isinstance(m, dict))

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> LlmResult:
        body = {
            "model": self.model,
            "stream": False,
            "format": schema,
            "options": {"temperature": 0.2, "num_ctx": 8192},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        started = time.monotonic()
        try:
            with self._client() as client:
                response = client.post(f"{self.base_url}/api/chat", json=body)
        except httpx.TimeoutException as exc:
            raise LlmError("timeout", "the model did not answer in time") from exc
        except httpx.HTTPError as exc:
            raise LlmError("error", f"model server unreachable: {type(exc).__name__}") from exc
        latency = int((time.monotonic() - started) * 1000)
        if response.status_code != 200:
            raise LlmError("error", f"model server answered HTTP {response.status_code}")
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise LlmError("invalid", "the model answer is too large")
        try:
            data = response.json()
            content = json.loads(data["message"]["content"])
        except (ValueError, KeyError, TypeError) as exc:
            raise LlmError("invalid", "the model did not return valid JSON") from exc
        if not isinstance(content, dict):
            raise LlmError("invalid", "the model answer is not a JSON object")
        return LlmResult(
            content,
            _int(data.get("prompt_eval_count")),
            _int(data.get("eval_count")),
            latency,
        )


def _int(value: object) -> int | None:
    return value if isinstance(value, int) else None
