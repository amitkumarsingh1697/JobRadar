"""Secrets at rest (AES-256-GCM) and the Bot API client (no real network)."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import httpx
import pytest

from jobradar.infrastructure.crypto import (
    DataKey,
    DataKeyError,
    init_data_key,
    key_file,
    load_data_key,
)
from jobradar.infrastructure.telegram.client import BotApi, TelegramError

TOKEN = "123456789:AAEhBP0av18bXQf3k-ExampleExampleExample00"
KEY = DataKey(b"k" * 32)


# ------------------------------------------------------------------ crypto


def test_seal_and_open_round_trip() -> None:
    sealed = KEY.seal(TOKEN, "telegram")
    assert TOKEN.encode() not in sealed.ciphertext
    assert len(sealed.nonce) == 12
    assert KEY.open(sealed, "telegram") == TOKEN
    assert KEY.seal(TOKEN, "telegram").nonce != sealed.nonce  # fresh nonce every write


def test_wrong_context_or_key_fails_cleanly() -> None:
    sealed = KEY.seal(TOKEN, "telegram")
    with pytest.raises(DataKeyError):
        KEY.open(sealed, "gmail")
    with pytest.raises(DataKeyError, match="different data key"):
        DataKey(b"x" * 32).open(sealed, "telegram")
    tampered = type(sealed)(sealed.ciphertext[:-1] + b"\0", sealed.nonce, sealed.key_id)
    with pytest.raises(DataKeyError):
        KEY.open(tampered, "telegram")


def test_fingerprint_is_short_and_stable() -> None:
    fp = KEY.fingerprint(TOKEN)
    assert len(fp) == 8 and fp == KEY.fingerprint(TOKEN)
    assert fp != DataKey(b"x" * 32).fingerprint(TOKEN)
    assert fp not in TOKEN


@pytest.mark.parametrize("bad", [b"", b"short", b"x" * 31, b"x" * 33])
def test_key_must_be_32_bytes(bad: bytes) -> None:
    with pytest.raises(DataKeyError):
        DataKey(bad)


def test_init_creates_a_private_key_file_once(tmp_path: Path) -> None:
    path, created = init_data_key(tmp_path)
    assert created and path == key_file(tmp_path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    first = path.read_text()
    assert init_data_key(tmp_path) == (path, False)
    assert path.read_text() == first
    assert load_data_key(tmp_path, None).key_id == load_data_key(tmp_path, None).key_id


def test_missing_or_bad_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JR_DATA_KEY", raising=False)
    with pytest.raises(DataKeyError, match="secrets init"):
        load_data_key(tmp_path)
    with pytest.raises(DataKeyError):
        load_data_key(tmp_path, "not base64 !!")
    with pytest.raises(DataKeyError):
        load_data_key(tmp_path, "c2hvcnQ")  # valid base64, wrong length
    monkeypatch.setenv("JR_DATA_KEY", "a" * 43)
    assert isinstance(load_data_key(tmp_path), DataKey)
    os.environ.pop("JR_DATA_KEY")


# ------------------------------------------------------------------ client


def _api(handler: Any) -> BotApi:
    return BotApi(TOKEN, base_url="https://tg.test", transport=httpx.MockTransport(handler))


def test_get_me_and_request_shape() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200, json={"ok": True, "result": {"id": 42, "username": "jr_bot", "first_name": "JR"}}
        )

    me = _api(handler).get_me()
    assert (me.id, me.username) == (42, "jr_bot")
    assert seen[0].url.path == f"/bot{TOKEN}/getMe"
    assert seen[0].method == "POST"


def test_errors_never_contain_the_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            401,
            json={"ok": False, "error_code": 401, "description": f"Unauthorized {TOKEN}"},
        )

    with pytest.raises(TelegramError) as info:
        _api(handler).get_me()
    assert info.value.code == 401
    assert TOKEN not in str(info.value) and TOKEN not in info.value.description
    assert "REDACTED" in info.value.description


def test_network_errors_are_code_zero_without_the_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    with pytest.raises(TelegramError) as info:
        _api(handler).get_me()
    assert info.value.code == 0
    assert TOKEN not in str(info.value) and "tg.test" not in str(info.value)
    assert info.value.__cause__ is None and info.value.__suppress_context__


def test_rate_limit_carries_retry_after() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            429,
            json={
                "ok": False,
                "error_code": 429,
                "description": "Too Many Requests",
                "parameters": {"retry_after": 7},
            },
        )

    with pytest.raises(TelegramError) as info:
        _api(handler).send_message(1, "hi")
    assert (info.value.code, info.value.retry_after) == (429, 7)


def test_non_json_response() -> None:
    with pytest.raises(TelegramError, match="unexpected"):
        _api(lambda r: httpx.Response(502, text="<html>")).get_me()


@pytest.mark.parametrize(
    "token", ["", "abc", "123:short", "12345:" + "a" * 40, "123456789:" + "a" * 40 + " x"]
)
def test_bad_token_format_is_refused_before_any_request(token: str) -> None:
    with pytest.raises(TelegramError, match="format"):
        BotApi(token)


def test_send_message_body_and_limits() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 9}})

    api = _api(handler)
    buttons = [[{"text": "Open", "url": "https://example.com"}]]
    assert api.send_message(5, "x" * 5000, buttons=buttons) == 9
    body = bodies[0]
    assert len(body["text"]) == 4096
    assert body["reply_markup"] == {"inline_keyboard": buttons}
    assert body["link_preview_options"] == {"is_disabled": True}
    api.answer_callback("cb1")
    assert bodies[1] == {"callback_query_id": "cb1"}  # None values are not sent


def test_get_updates_asks_only_for_needed_updates() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": [{"update_id": 1}]})

    assert _api(handler).get_updates(10, 5) == [{"update_id": 1}]
    assert bodies[0]["allowed_updates"] == ["message", "callback_query", "my_chat_member"]
    assert bodies[0]["offset"] == 10 and bodies[0]["timeout"] == 5


def test_send_document_is_multipart_and_size_checked() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 3}})

    api = _api(handler)
    assert api.send_document(5, "a.docx", b"PK\x03\x04", "application/x", "cap") == 3
    assert seen[0].headers["content-type"].startswith("multipart/form-data")
    assert b'filename="a.docx"' in seen[0].content
    with pytest.raises(TelegramError, match="50 MB"):
        api.send_document(5, "big.bin", b"0" * (50 * 1024 * 1024 + 1), "application/x")
