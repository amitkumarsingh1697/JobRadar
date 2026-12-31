"""A small Telegram Bot API client over httpx (only long-standing methods).

The token is part of every request URL (`/bot<token>/method`), so it never appears in
an exception or log line from here: errors carry Telegram's description with the
token scrubbed, and the httpx/httpcore loggers are kept at WARNING.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

import httpx

API_BASE = "https://api.telegram.org"
TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,60}$")
_TOKEN_ANYWHERE = re.compile(r"\d{6,12}:[A-Za-z0-9_-]{30,}")
MAX_TEXT = 4096
MAX_DOCUMENT = 50 * 1024 * 1024

for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)


class TelegramError(Exception):
    """A Bot API failure. ``code`` is the HTTP-like error code (0 = network)."""

    def __init__(self, code: int, description: str, retry_after: int | None = None) -> None:
        super().__init__(f"Telegram error {code}: {description}")
        self.code = code
        self.description = description
        self.retry_after = retry_after


@dataclass(frozen=True, slots=True)
class BotIdentity:
    id: int
    username: str
    first_name: str


class BotApi:
    def __init__(
        self,
        token: str,
        *,
        base_url: str = API_BASE,
        timeout_s: float = 40.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not TOKEN_RE.match(token):
            raise TelegramError(400, "token format is not valid")
        self._token = token
        self._base = base_url.rstrip("/")
        self._client = httpx.Client(
            timeout=httpx.Timeout(timeout_s, connect=10.0),
            transport=transport,
            follow_redirects=False,
            headers={"User-Agent": "JobRadar"},
        )

    def close(self) -> None:
        self._client.close()

    # ---------------------------------------------------------------- core

    def call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        timeout_s: float | None = None,
    ) -> Any:
        url = f"{self._base}/bot{self._token}/{method}"
        try:
            if files:
                data = {
                    k: json.dumps(v) if isinstance(v, dict | list) else str(v)
                    for k, v in (params or {}).items()
                    if v is not None
                }
                response = self._client.post(url, data=data, files=files, timeout=timeout_s)
            else:
                body = {k: v for k, v in (params or {}).items() if v is not None}
                response = self._client.post(url, json=body, timeout=timeout_s)
        except httpx.HTTPError as exc:
            raise TelegramError(0, f"could not reach Telegram ({type(exc).__name__})") from None
        try:
            payload = response.json()
        except ValueError:
            raise TelegramError(response.status_code, "unexpected response") from None
        if not isinstance(payload, dict) or not payload.get("ok"):
            info = payload if isinstance(payload, dict) else {}
            retry = (info.get("parameters") or {}).get("retry_after")
            raise TelegramError(
                int(info.get("error_code") or response.status_code),
                _scrub(str(info.get("description") or "request failed"))[:300],
                int(retry) if isinstance(retry, int) else None,
            )
        return payload.get("result")

    # ------------------------------------------------------------- methods

    def get_me(self) -> BotIdentity:
        me = self.call("getMe")
        return BotIdentity(int(me["id"]), str(me.get("username") or ""), str(me["first_name"]))

    def delete_webhook(self) -> None:
        self.call("deleteWebhook", {"drop_pending_updates": False})

    def set_webhook(self, url: str, secret_token: str) -> None:
        """Official bot (SaaS): Telegram posts updates to ``url`` with this secret header."""
        self.call(
            "setWebhook",
            {
                "url": url,
                "secret_token": secret_token,
                "allowed_updates": ["message", "callback_query", "my_chat_member"],
                "drop_pending_updates": False,
            },
        )

    def get_updates(self, offset: int | None, timeout_s: int = 25) -> list[dict[str, Any]]:
        result = self.call(
            "getUpdates",
            {
                "offset": offset,
                "timeout": timeout_s,
                "allowed_updates": ["message", "callback_query", "my_chat_member"],
            },
            timeout_s=timeout_s + 15,
        )
        return list(result or [])

    def set_my_commands(self, commands: list[tuple[str, str]]) -> None:
        self.call(
            "setMyCommands",
            {"commands": [{"command": c, "description": d[:256]} for c, d in commands]},
        )

    def send_message(
        self,
        chat_id: int,
        text: str,
        *,
        buttons: list[list[dict[str, str]]] | None = None,
        entities: list[dict[str, Any]] | None = None,
    ) -> int:
        result = self.call(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": text[:MAX_TEXT],
                "entities": entities or None,
                "reply_markup": {"inline_keyboard": buttons} if buttons else None,
                "link_preview_options": {"is_disabled": True},
            },
        )
        return int(result["message_id"])

    def edit_message(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        buttons: list[list[dict[str, str]]] | None = None,
    ) -> None:
        self.call(
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text[:MAX_TEXT],
                "reply_markup": {"inline_keyboard": buttons} if buttons else None,
                "link_preview_options": {"is_disabled": True},
            },
        )

    def answer_callback(self, callback_id: str, text: str | None = None) -> None:
        self.call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})

    def send_document(
        self, chat_id: int, filename: str, data: bytes, mime: str, caption: str | None = None
    ) -> int:
        if len(data) > MAX_DOCUMENT:
            raise TelegramError(413, "file is larger than 50 MB")
        result = self.call(
            "sendDocument",
            {"chat_id": chat_id, "caption": (caption or "")[:1024] or None},
            files={"document": (filename, data, mime)},
            timeout_s=120,
        )
        return int(result["message_id"])

    def leave_chat(self, chat_id: int) -> None:
        self.call("leaveChat", {"chat_id": chat_id})


def _scrub(text: str) -> str:
    return _TOKEN_ANYWHERE.sub("[REDACTED_BOT_TOKEN]", text)
