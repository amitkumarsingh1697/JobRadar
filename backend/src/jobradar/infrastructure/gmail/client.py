"""A small Gmail REST client over httpx (getProfile, messages.list/get, labels.list, drafts).

It never sends, labels or deletes mail. Everything is a GET except ``save_draft``, which
writes one message to the Drafts folder and needs the extra scope the owner may allow.
The access token is sent in a header and never appears in errors.
"""

from __future__ import annotations

import base64
import binascii
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx

API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
MAX_DRAFT_BYTES = 5 * 1024 * 1024
_DRAFT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


class GmailError(Exception):
    """``status`` is the HTTP status (0 = network)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"Gmail error {status}: {message}")
        self.status = status
        self.message = message


@dataclass(frozen=True, slots=True)
class RawMessage:
    id: str
    thread_id: str
    internal_date_ms: int
    label_ids: tuple[str, ...]
    raw: bytes
    size: int


@dataclass(frozen=True, slots=True)
class MessageRef:
    id: str
    thread_id: str


class GmailApi:
    def __init__(
        self,
        access_token: Callable[[], str],
        *,
        base_url: str = API_BASE,
        transport: httpx.BaseTransport | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        self._token = access_token
        self._base = base_url.rstrip("/")
        self._client = httpx.Client(
            timeout=timeout_s, transport=transport, follow_redirects=False,
            headers={"User-Agent": "JobRadar"},
        )  # fmt: skip

    def close(self) -> None:
        self._client.close()

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._call("GET", path, params=params)

    def _call(
        self, method: str, path: str, *, params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            response = self._client.request(
                method, f"{self._base}{path}", params=params, json=body,
                headers={"Authorization": f"Bearer {self._token()}"},
            )  # fmt: skip
        except httpx.HTTPError:
            raise GmailError(0, "could not reach Gmail") from None
        if response.status_code != 200:
            message = "request failed"
            try:
                error = response.json().get("error") or {}
                message = str(error.get("status") or error.get("message") or message)[:80]
            except (ValueError, AttributeError):
                pass
            raise GmailError(response.status_code, message)
        try:
            data = response.json()
        except ValueError:
            raise GmailError(502, "unexpected response") from None
        if not isinstance(data, dict):
            raise GmailError(502, "unexpected response")
        return data

    def profile(self) -> dict[str, Any]:
        return self._get("/profile")

    def labels(self) -> list[dict[str, Any]]:
        return list(self._get("/labels").get("labels") or [])

    def list_messages(
        self, query: str, *, label_ids: list[str] | None = None, max_results: int = 100,
        page_token: str | None = None,
    ) -> tuple[list[MessageRef], str | None]:  # fmt: skip
        params: dict[str, Any] = {"q": query, "maxResults": max(1, min(max_results, 500))}
        if label_ids:
            params["labelIds"] = label_ids
        if page_token:
            params["pageToken"] = page_token
        data = self._get("/messages", params)
        refs = [
            MessageRef(str(m["id"]), str(m.get("threadId") or m["id"]))
            for m in data.get("messages") or []
            if isinstance(m, dict) and m.get("id")
        ]
        return refs, data.get("nextPageToken")

    def get_raw(self, message_id: str) -> RawMessage:
        if not message_id.isalnum() or len(message_id) > 64:
            raise GmailError(400, "bad message id")
        data = self._get(f"/messages/{message_id}", {"format": "raw"})
        try:
            raw = base64.urlsafe_b64decode(str(data.get("raw") or "") + "==")
        except (binascii.Error, ValueError):
            raise GmailError(502, "unreadable message body") from None
        return RawMessage(
            id=str(data.get("id") or message_id),
            thread_id=str(data.get("threadId") or message_id),
            internal_date_ms=int(data.get("internalDate") or 0),
            label_ids=tuple(str(x) for x in data.get("labelIds") or []),
            raw=raw,
            size=int(data.get("sizeEstimate") or len(raw)),
        )

    def save_draft(self, raw: bytes, draft_id: str | None = None) -> str:
        """Create a draft, or replace ``draft_id``. Returns the draft's id."""
        if len(raw) > MAX_DRAFT_BYTES:
            raise GmailError(413, "the draft is too large")
        if draft_id is not None and not _DRAFT_ID.fullmatch(draft_id):
            raise GmailError(400, "bad draft id")
        body = {"message": {"raw": base64.urlsafe_b64encode(raw).decode()}}
        if draft_id is None:
            data = self._call("POST", "/drafts", body=body)
        else:
            data = self._call("PUT", f"/drafts/{draft_id}", body={"id": draft_id, **body})
        saved = str(data.get("id") or "")
        if not _DRAFT_ID.fullmatch(saved):
            raise GmailError(502, "unexpected response")
        return saved
