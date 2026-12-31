"""The outside AI adapters: what they send, what they accept, and what they refuse."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx
import httpx2
import pytest

from jobradar.application.materials import RESUME_SCHEMA
from jobradar.infrastructure.llm import outside
from jobradar.infrastructure.llm.client import LlmError

KEY = "sk-secret-123"
SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}
PUBLIC = ["93.184.216.34"]


def openai(
    handler: Callable[[httpx.Request], httpx.Response], **kw: Any
) -> outside.OpenAiCompatClient:
    kw = {"resolve": lambda _h: PUBLIC} | kw
    return outside.OpenAiCompatClient("openai", "https://api.example.com/v1", KEY, "m-1",
                                      transport=httpx.MockTransport(handler), **kw)  # fmt: skip


def claude(handler: Callable[[httpx2.Request], httpx2.Response]) -> outside.ClaudeClient:
    return outside.ClaudeClient(KEY, "claude-x", transport=httpx2.MockTransport(handler))


def chat(content: str | None, reason: str = "stop", **message: Any) -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"finish_reason": reason, "message": {"content": content, **message}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 3}})  # fmt: skip


def reply(text: str, stop: str = "end_turn") -> httpx2.Response:
    return httpx2.Response(200, json={
        "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-x",
        "content": [{"type": "thinking", "thinking": "", "signature": "s"},
                    {"type": "text", "text": text}],
        "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 4, "cache_read_input_tokens": 5}})  # fmt: skip


# ------------------------------------------------------------------ the request


def test_openai_style_request_is_strict_and_uses_the_given_key() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return chat('{"ok": true}')

    result = openai(handler).chat_json("sys", "usr", RESUME_SCHEMA)
    assert (result.content, result.input_tokens, result.output_tokens) == ({"ok": True}, 11, 3)
    assert str(seen[0].url) == "https://api.example.com/v1/chat/completions"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(seen[0].content)
    assert body["model"] == "m-1" and body["max_completion_tokens"] == outside.MAX_OUTPUT_TOKENS
    wanted = body["response_format"]["json_schema"]
    assert wanted["strict"] is True
    schema = wanted["schema"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["summary"]["items"]["additionalProperties"] is False


def test_claude_request_ignores_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "other")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "other-token")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return reply('{"ok": true}')

    result = claude(handler).chat_json("sys", "usr", SCHEMA)
    assert result.content == {"ok": True}
    assert (result.input_tokens, result.output_tokens) == (15, 4)  # cached input counts
    assert seen[0].url.host == "api.anthropic.com"
    assert seen[0].headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(seen[0].content)
    assert body["system"] == "sys" and "fallbacks" not in body
    assert body["output_config"]["format"]["schema"]["additionalProperties"] is False


def test_size_limits_are_left_out_but_a_field_may_share_their_name() -> None:
    out = outside.strict_schema({
        "type": "object",
        "properties": {"minimum": {"type": "string", "maxLength": 3},
                       "list": {"type": "array", "maxItems": 4, "items": {"type": "string"}}},
        "required": ["minimum", "list"]})  # fmt: skip
    assert out["properties"] == {
        "minimum": {"type": "string"},
        "list": {"type": "array", "items": {"type": "string"}},
    }


# ------------------------------------------------------------------ bad answers


@pytest.mark.parametrize(
    ("answer", "says"),
    [
        (chat("not json"), "did not return the JSON"),
        (chat("[1]"), "did not return the JSON"),
        (chat(None, refusal="no"), "declined"),
        (chat(None, "content_filter"), "declined"),
        (chat('{"ok":', "length"), "cut off"),
        (httpx.Response(200, json={"usage": None, "choices": []}), "did not return the JSON"),
    ],
)
def test_unusable_answers_still_report_their_tokens(answer: httpx.Response, says: str) -> None:
    with pytest.raises(LlmError, match=says) as err:
        openai(lambda _r: answer).chat_json("s", "u", SCHEMA)
    assert err.value.kind == "invalid"
    if "usage" in answer.json() and answer.json()["usage"]:
        assert (err.value.input_tokens, err.value.output_tokens) == (11, 3)


@pytest.mark.parametrize(
    ("stop", "says"),
    [("refusal", "declined"), ("max_tokens", "cut off"), ("schema_enforcement_failed", "finish")],
)
def test_claude_stops_that_are_not_an_answer(stop: str, says: str) -> None:
    with pytest.raises(LlmError, match=says) as err:
        claude(lambda _r: reply('{"ok": true}', stop)).chat_json("s", "u", SCHEMA)
    assert err.value.kind == "invalid" and err.value.output_tokens == 4


@pytest.mark.parametrize(
    ("status", "says"),
    [(401, "key was not accepted"), (404, "model or address"), (429, "rate limit or credit"),
     (503, "has a problem"), (400, "refused")],
)  # fmt: skip
def test_http_failures_are_plain_and_never_repeat_the_key(status: int, says: str) -> None:
    calls: list[int] = []
    body = {"error": {"type": "x", "message": f"bad key {KEY} given"}}

    def one(_r: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(status, json=body)

    def two(_r: httpx2.Request) -> httpx2.Response:
        calls.append(1)
        return httpx2.Response(status, json=body)

    for client in (openai(one), claude(two)):
        with pytest.raises(LlmError, match=says) as err:
            client.chat_json("s", "u", SCHEMA)
        assert KEY not in str(err.value)
    assert len(calls) == 2  # never retried: a retry can be billed twice


def test_gemini_wraps_errors_in_a_list() -> None:
    answer = httpx.Response(400, json=[{"error": {"message": "API key not valid"}}])
    with pytest.raises(LlmError, match="API key not valid"):
        openai(lambda _r: answer).chat_json("s", "u", SCHEMA)


def test_timeouts_and_lost_connections() -> None:
    def slow(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    def lost(_r: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("lost")

    with pytest.raises(LlmError) as err:
        openai(slow).chat_json("s", "u", SCHEMA)
    assert err.value.kind == "timeout"
    with pytest.raises(LlmError, match="could not reach") as err:
        claude(lost).chat_json("s", "u", SCHEMA)
    assert err.value.kind == "error"


def test_a_redirect_is_not_followed() -> None:
    hosts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(307, headers={"location": "https://evil.example/v1"})

    with pytest.raises(LlmError, match="refused"):
        openai(handler).chat_json("s", "u", SCHEMA)
    assert hosts == ["api.example.com"]


# ------------------------------------------------------------------ models


def test_model_lists_keep_only_models_that_write() -> None:
    rows = {"data": [{"id": "models/gemini-9"}, {"id": "text-embedding-3"}, {"id": "a-1"}, {}, 3]}
    assert openai(lambda _r: httpx.Response(200, json=rows)).models() == ["a-1", "gemini-9"]
    page = {"data": [{"type": "model", "id": "claude-b", "display_name": "B",
                      "created_at": "2026-01-01T00:00:00Z"}],
            "has_more": False, "first_id": "claude-b", "last_id": "claude-b"}  # fmt: skip
    assert claude(lambda _r: httpx2.Response(200, json=page)).models() == ["claude-b"]


# ------------------------------------------------------------------ addresses


@pytest.mark.parametrize(
    ("url", "says"),
    [
        ("ftp://x.example", "must start with https"),
        ("http://api.example.com/v1", "nobody can read"),
        ("https://user:pw@api.example.com", "must not contain"),
        ("https://api.example.com/v1?key=1", "must not contain"),
        ("https://192.168.1.4/v1", "private network"),
        ("https://169.254.169.254/latest", "private network"),
        ("https://intranet/v1", "private network"),
        ("https://x.example:notaport/", "not a valid address"),
        ("nonsense", "must start with https"),
    ],
)
def test_unsafe_addresses_are_refused(url: str, says: str) -> None:
    with pytest.raises(ValueError, match=says):
        outside.clean_address(url)


def test_good_addresses() -> None:
    assert (outside.clean_address(" https://api.example.com/v1/chat/completions ")
            == "https://api.example.com/v1")  # fmt: skip
    assert outside.clean_address("http://localhost:1234/v1") == "http://localhost:1234/v1"
    assert outside.clean_address("http://gpu.lan:8000/v1", frozenset({"gpu.lan"}))


def test_a_name_that_points_inside_is_refused_before_anything_is_sent() -> None:
    def never(_r: httpx.Request) -> httpx.Response:
        raise AssertionError("sent")

    for addresses in (["10.0.0.5"], [*PUBLIC, "127.0.0.1"], []):
        client = openai(never, resolve=lambda _h, a=addresses: a)
        with pytest.raises(LlmError, match="private network"):
            client.chat_json("s", "u", SCHEMA)

    def gone(_h: str) -> list[str]:
        raise OSError

    with pytest.raises(LlmError, match="could not be found"):
        openai(never, resolve=gone).models()
