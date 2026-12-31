"""Google OAuth for an installed (Desktop) app: loopback redirect + PKCE.

The owner creates their own OAuth client in their own Google Cloud project and gives
JobRadar its JSON file. The read-only Gmail scope is requested, plus the drafts scope when
the owner asks for it. Tokens and the
client secret never appear in exceptions or logs from here.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

SCOPE = "https://www.googleapis.com/auth/gmail.readonly"
# Google words this one "Manage drafts and send emails": there is no narrower scope for
# drafts. JobRadar has no code that sends, and asks for it only on request.
DRAFT_SCOPE = "https://www.googleapis.com/auth/gmail.compose"
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105 (an endpoint URL)
REVOKE_URI = "https://oauth2.googleapis.com/revoke"
_ALLOWED_HOSTS = {"accounts.google.com", "oauth2.googleapis.com", "www.googleapis.com"}
_CLIENT_ID = re.compile(r"^[0-9]{6,20}-[a-z0-9]{10,64}\.apps\.googleusercontent\.com$")
MAX_CLIENT_FILE = 16 * 1024


class OAuthError(Exception):
    """An OAuth failure with a message that is safe to show (no secrets, no codes)."""

    def __init__(self, message: str, *, code: str = "oauth_failed") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class OAuthClient:
    client_id: str
    client_secret: str
    token_uri: str = TOKEN_URI

    def to_json(self) -> str:
        return json.dumps({"client_id": self.client_id, "client_secret": self.client_secret})

    @classmethod
    def from_json(cls, raw: str) -> OAuthClient:
        data = json.loads(raw)
        return cls(str(data["client_id"]), str(data["client_secret"]))


@dataclass(frozen=True, slots=True)
class Tokens:
    access_token: str
    expires_in: int
    refresh_token: str | None
    scopes: tuple[str, ...]


def parse_client_file(raw: bytes) -> OAuthClient:
    """Validate a downloaded OAuth client JSON. Only "Desktop app" clients are accepted."""
    if len(raw) > MAX_CLIENT_FILE:
        raise OAuthError("That file is too large to be an OAuth client file.")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise OAuthError("That file is not valid JSON. Download the client JSON again.") from None
    if not isinstance(data, dict):
        raise OAuthError("That file is not an OAuth client file.")
    if "web" in data and "installed" not in data:
        raise OAuthError(
            'This is a "Web application" client. Create an OAuth client of type "Desktop app".'
        )
    body = data.get("installed")
    if not isinstance(body, dict):
        raise OAuthError("That file is not an OAuth client file for a Desktop app.")
    client_id = str(body.get("client_id") or "")
    client_secret = str(body.get("client_secret") or "")
    if not _CLIENT_ID.match(client_id) or not 10 <= len(client_secret) <= 200:
        raise OAuthError("The client id or secret in that file is missing or malformed.")
    for key in ("auth_uri", "token_uri"):
        host = urlsplit(str(body.get(key) or "https://accounts.google.com/")).hostname
        if host not in _ALLOWED_HOSTS:
            raise OAuthError("That file points at a server that is not Google's.")
    return OAuthClient(client_id, client_secret)


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    return verifier, challenge.rstrip(b"=").decode()


def authorization_url(
    client: OAuthClient, redirect_uri: str, state: str, challenge: str, login_hint: str = "",
    *, drafts: bool = False,
) -> str:  # fmt: skip
    params = {
        "client_id": client.client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": f"{SCOPE} {DRAFT_SCOPE}" if drafts else SCOPE,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        # consent always returns a refresh token; the account is chosen every time
        "prompt": "consent select_account",
        "include_granted_scopes": "false",
    }
    if login_hint:
        params["login_hint"] = login_hint
    return f"{AUTH_URI}?{urlencode(params)}"


class TokenEndpoint:
    """Calls Google's token and revoke endpoints."""

    def __init__(
        self, *, transport: httpx.BaseTransport | None = None, timeout_s: float = 30.0
    ) -> None:
        self._client = httpx.Client(
            timeout=timeout_s, transport=transport, follow_redirects=False,
            headers={"User-Agent": "JobRadar"},
        )  # fmt: skip

    def close(self) -> None:
        self._client.close()

    def exchange(self, client: OAuthClient, code: str, redirect_uri: str, verifier: str) -> Tokens:
        return self._token(
            client,
            {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri,
             "code_verifier": verifier},
        )  # fmt: skip

    def refresh(self, client: OAuthClient, refresh_token: str) -> Tokens:
        return self._token(client, {"grant_type": "refresh_token", "refresh_token": refresh_token})

    def revoke(self, token: str) -> bool:
        try:
            response = self._client.post(REVOKE_URI, data={"token": token})
        except httpx.HTTPError:
            return False
        return response.status_code == 200

    def _token(self, client: OAuthClient, form: dict[str, str]) -> Tokens:
        form = {**form, "client_id": client.client_id, "client_secret": client.client_secret}
        try:
            response = self._client.post(client.token_uri, data=form)
        except httpx.HTTPError:
            raise OAuthError("Could not reach Google.", code="unreachable") from None
        try:
            data: dict[str, Any] = response.json()
        except ValueError:
            raise OAuthError("Google returned an unexpected response.") from None
        if response.status_code != 200 or "access_token" not in data:
            error = str(data.get("error") or response.status_code)
            if error == "invalid_grant":
                raise OAuthError(
                    "Google no longer accepts this sign-in. Connect Gmail again.",
                    code="invalid_grant",
                )
            if error == "invalid_client":
                raise OAuthError("Google rejected the OAuth client.", code="invalid_client")
            raise OAuthError(f"Google refused the request ({error[:40]}).")
        scopes = tuple(str(data.get("scope") or "").split())
        return Tokens(
            access_token=str(data["access_token"]),
            expires_in=int(data.get("expires_in") or 3600),
            refresh_token=str(data["refresh_token"]) if data.get("refresh_token") else None,
            scopes=scopes,
        )


# ------------------------------------------------------------- loopback receiver


@dataclass
class _Result:
    code: str | None = None
    error: str | None = None


class LoopbackReceiver:
    """A one-shot HTTP listener on 127.0.0.1 for the OAuth redirect.

    It accepts exactly one request whose ``state`` matches, answers with a short page and
    stops. Requests with a wrong state are refused and do not end the wait.
    """

    def __init__(self, state: str, *, host: str = "127.0.0.1", port: int = 0) -> None:
        self._state = state
        self._result = _Result()
        self._done = threading.Event()
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                query = parse_qs(urlsplit(self.path).query)
                state = (query.get("state") or [""])[0]
                if not secrets.compare_digest(state, receiver._state):
                    self._reply(400, "This sign-in link is not the one JobRadar started.")
                    return
                if "error" in query:
                    receiver._result.error = (query.get("error") or ["denied"])[0][:60]
                    self._reply(200, "Gmail was not connected. You can close this tab.")
                else:
                    receiver._result.code = (query.get("code") or [""])[0][:2000] or None
                    self._reply(200, "Gmail is connected to JobRadar. You can close this tab.")
                receiver._done.set()

            def _reply(self, status: int, message: str) -> None:
                body = (
                    "<!doctype html><meta charset=utf-8><title>JobRadar</title>"
                    f"<p style='font:16px system-ui;margin:3em'>{message}</p>"
                ).encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                return  # the query string holds the code: never log it

        self._server = HTTPServer((host, port), Handler)
        self._thread = threading.Thread(target=self._serve, name="jr-oauth", daemon=True)

    @property
    def redirect_uri(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host!s}:{port}/"

    def _serve(self) -> None:
        self._server.timeout = 0.5
        while not self._done.is_set():
            self._server.handle_request()

    def wait(self, timeout_s: float = 300.0) -> str:
        self._thread.start()
        try:
            if not self._done.wait(timeout_s):
                raise OAuthError("Timed out waiting for Google sign-in.", code="timeout")
        finally:
            self._done.set()
            self._thread.join(timeout=2)
            self._server.server_close()
        if self._result.error:
            raise OAuthError(
                f"Google sign-in was not completed ({self._result.error}).", code="denied"
            )
        if not self._result.code:
            raise OAuthError("Google did not return a sign-in code.")
        return self._result.code

    def close(self) -> None:
        self._done.set()
        self._server.server_close()


def read_client_file(path: Path) -> OAuthClient:
    try:
        if path.stat().st_size > MAX_CLIENT_FILE:
            raise OAuthError("That file is too large to be an OAuth client file.")
        return parse_client_file(path.read_bytes())
    except FileNotFoundError:
        raise OAuthError(f"No file at {path}.", code="missing_file") from None
