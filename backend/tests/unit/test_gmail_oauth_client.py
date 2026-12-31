"""Google OAuth (Desktop + PKCE + loopback) and the read-only Gmail client. No real network."""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest

from jobradar.infrastructure.gmail.client import GmailApi, GmailError
from jobradar.infrastructure.gmail.oauth import (
    SCOPE,
    LoopbackReceiver,
    OAuthClient,
    OAuthError,
    TokenEndpoint,
    authorization_url,
    parse_client_file,
    pkce_pair,
    read_client_file,
)

CLIENT_ID = "123456789012-abcdefghijklmnopqrstuvwxyz012345.apps.googleusercontent.com"
SECRET = "GOCSPX-synthetic-secret-000"  # synthetic test value
REFRESH = "1//synthetic-refresh-token"
ACCESS = "ya29.synthetic-access-token"


def client_json(kind: str = "installed", **overrides: Any) -> bytes:
    body = {
        "client_id": CLIENT_ID,
        "client_secret": SECRET,
        "auth_uri": "https://accounts.google.com/o/oauth2/auth",
        "token_uri": "https://oauth2.googleapis.com/token",
        "redirect_uris": ["http://localhost"],
        **overrides,
    }
    return json.dumps({kind: body}).encode()


# ------------------------------------------------------------- client file


def test_desktop_client_file_is_accepted() -> None:
    client = parse_client_file(client_json())
    assert (client.client_id, client.client_secret) == (CLIENT_ID, SECRET)
    assert OAuthClient.from_json(client.to_json()) == client


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"not json", "not valid JSON"),
        (b"[]", "not an OAuth client"),
        (b"{}", "Desktop app"),
        (client_json("web"), "Web application"),
        (client_json(client_id="abc"), "malformed"),
        (client_json(client_secret=""), "malformed"),
        (client_json(token_uri="https://evil.example/token"), "not Google"),
        (client_json(auth_uri="https://accounts.google.com.evil.example/x"), "not Google"),
        (b"{" + b" " * 20_000 + b"}", "too large"),
    ],
)
def test_bad_client_files_are_refused(raw: bytes, message: str) -> None:
    with pytest.raises(OAuthError, match=message):
        parse_client_file(raw)


def test_errors_never_echo_the_secret() -> None:
    with pytest.raises(OAuthError) as info:
        parse_client_file(client_json(token_uri="https://evil.example/token"))
    assert SECRET not in str(info.value)


def test_read_client_file_missing(tmp_path: Path) -> None:
    with pytest.raises(OAuthError, match="No file"):
        read_client_file(tmp_path / "nope.json")
    path = tmp_path / "c.json"
    path.write_bytes(client_json())
    assert read_client_file(path).client_id == CLIENT_ID


# -------------------------------------------------------- consent request


def test_pkce_pair_is_s256() -> None:
    verifier, challenge = pkce_pair()
    assert 43 <= len(verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    assert challenge == expected.rstrip(b"=").decode()
    assert pkce_pair()[0] != verifier


def test_authorization_url_asks_only_for_read_only_offline_access() -> None:
    client = parse_client_file(client_json())
    url = authorization_url(client, "http://127.0.0.1:5000/", "st8", "chal")
    parts = urlsplit(url)
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert parts.hostname == "accounts.google.com"
    assert q["scope"] == SCOPE == "https://www.googleapis.com/auth/gmail.readonly"
    assert q["access_type"] == "offline" and q["prompt"] == "consent select_account"
    assert q["code_challenge_method"] == "S256" and q["state"] == "st8"
    assert "client_secret" not in q


# ------------------------------------------------------------ token endpoint


def _endpoint(handler: Any) -> TokenEndpoint:
    return TokenEndpoint(transport=httpx.MockTransport(handler))


def test_exchange_sends_pkce_and_returns_tokens() -> None:
    seen: list[dict[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(parse_qs(request.content.decode()))
        return httpx.Response(200, json={
            "access_token": ACCESS, "expires_in": 3599, "refresh_token": REFRESH,
            "scope": SCOPE, "token_type": "Bearer",
        })  # fmt: skip

    client = parse_client_file(client_json())
    tokens = _endpoint(handler).exchange(client, "code1", "http://127.0.0.1:1/", "ver")
    assert (tokens.access_token, tokens.refresh_token, tokens.scopes) == (ACCESS, REFRESH, (SCOPE,))
    form = seen[0]
    assert form["grant_type"] == ["authorization_code"] and form["code_verifier"] == ["ver"]


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (400, {"error": "invalid_grant"}, "invalid_grant"),
        (401, {"error": "invalid_client"}, "invalid_client"),
        (400, {"error": "unsupported"}, "oauth_failed"),
        (200, {"no": "token"}, "oauth_failed"),
    ],
)
def test_token_errors_are_safe(status: int, body: dict[str, str], code: str) -> None:
    client = parse_client_file(client_json())
    with pytest.raises(OAuthError) as info:
        _endpoint(lambda r: httpx.Response(status, json=body)).refresh(client, REFRESH)
    assert info.value.code == code
    assert REFRESH not in str(info.value) and SECRET not in str(info.value)


def test_token_network_error_and_non_json() -> None:
    client = parse_client_file(client_json())

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    with pytest.raises(OAuthError) as info:
        _endpoint(boom).refresh(client, REFRESH)
    assert info.value.code == "unreachable" and info.value.__cause__ is None
    with pytest.raises(OAuthError, match="unexpected"):
        _endpoint(lambda r: httpx.Response(502, text="<html>")).refresh(client, REFRESH)


def test_revoke_reports_success_only_on_200() -> None:
    assert _endpoint(lambda r: httpx.Response(200)).revoke(REFRESH)
    assert not _endpoint(lambda r: httpx.Response(400)).revoke(REFRESH)


# ----------------------------------------------------------- loopback receiver


def _get(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 (local test server)
            return int(response.status)
    except urllib.error.HTTPError as exc:
        return exc.code


def test_receiver_ignores_a_wrong_state_then_takes_the_right_one() -> None:
    receiver = LoopbackReceiver("good-state")
    base = receiver.redirect_uri
    assert base.startswith("http://127.0.0.1:")
    results: list[str] = []
    thread = threading.Thread(target=lambda: results.append(receiver.wait(10)))
    thread.start()
    assert _get(f"{base}?state=evil&code=stolen") == 400
    assert _get(f"{base}?state=good-state&code=the-code") == 200
    thread.join(10)
    assert results == ["the-code"]


def test_receiver_reports_a_denied_consent() -> None:
    receiver = LoopbackReceiver("s")
    errors: list[OAuthError] = []

    def run() -> None:
        try:
            receiver.wait(10)
        except OAuthError as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    assert _get(f"{receiver.redirect_uri}?state=s&error=access_denied") == 200
    thread.join(10)
    assert errors and errors[0].code == "denied"


def test_receiver_times_out() -> None:
    with pytest.raises(OAuthError) as info:
        LoopbackReceiver("s").wait(0.3)
    assert info.value.code == "timeout"


# ------------------------------------------------------------- Gmail client


def _gmail(handler: Any) -> GmailApi:
    return GmailApi(
        lambda: ACCESS, base_url="https://gm.test/u", transport=httpx.MockTransport(handler)
    )


def test_only_get_requests_with_bearer_token() -> None:
    seen: list[httpx.Request] = []
    raw = base64.urlsafe_b64encode(b"Subject: Hi\r\n\r\nBody").decode().rstrip("=")

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/messages"):
            return httpx.Response(200, json={
                "messages": [{"id": "abc1", "threadId": "t1"}, {"bad": 1}],
                "nextPageToken": "p2",
            })  # fmt: skip
        if request.url.path.endswith("/messages/abc1"):
            return httpx.Response(200, json={
                "id": "abc1", "threadId": "t1", "internalDate": "1764560000000",
                "labelIds": ["INBOX"], "raw": raw, "sizeEstimate": 30,
            })  # fmt: skip
        return httpx.Response(200, json={"emailAddress": "owner@example.com"})

    api = _gmail(handler)
    assert api.profile()["emailAddress"] == "owner@example.com"
    refs, token = api.list_messages("after:1", label_ids=["L1"], max_results=9999)
    assert [r.id for r in refs] == ["abc1"] and token == "p2"
    msg = api.get_raw("abc1")
    assert msg.raw == b"Subject: Hi\r\n\r\nBody" and msg.thread_id == "t1"
    assert all(r.method == "GET" for r in seen)
    assert all(r.headers["authorization"] == f"Bearer {ACCESS}" for r in seen)
    assert seen[1].url.params["maxResults"] == "500"  # clamped


@pytest.mark.parametrize("bad", ["../labels", "a/b", "x" * 65, ""])
def test_bad_message_ids_are_refused_before_any_request(bad: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request expected")

    with pytest.raises(GmailError) as info:
        _gmail(handler).get_raw(bad)
    assert info.value.status == 400


def test_gmail_errors_never_contain_the_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"status": "PERMISSION_DENIED"}})

    with pytest.raises(GmailError) as info:
        _gmail(handler).profile()
    assert info.value.status == 403 and ACCESS not in str(info.value)

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("x", request=request)

    with pytest.raises(GmailError) as info:
        _gmail(down).profile()
    assert info.value.status == 0 and "gm.test" not in str(info.value)


def test_unreadable_body_and_non_object_json() -> None:
    with pytest.raises(GmailError, match="unexpected"):
        _gmail(lambda r: httpx.Response(200, json=[1, 2])).profile()
    with pytest.raises(GmailError, match="unexpected"):
        _gmail(lambda r: httpx.Response(200, text="nope")).profile()
