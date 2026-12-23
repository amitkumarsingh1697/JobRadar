"""The only way JobRadar code reaches the internet (SECURITY.md §4, spec §4E).

Guarantees:
- http/https only, ports 80/443 only, no credentials in URLs.
- The hostname is resolved once and **every** resolved address must be public
  (no loopback, private, link-local, CGNAT, multicast, reserved or metadata addresses).
- The connection is pinned to a validated IP (Host header and TLS SNI keep the real name),
  so a DNS answer cannot change between the check and the connection.
- Redirects are followed manually (≤ 5) and each target is re-validated the same way.
- Responses are streamed with a byte cap and an optional content-type allowlist.
- Bounded retries with full-jitter backoff on timeouts, 429 and 5xx; Retry-After honoured
  up to a cap. Per-host minimum spacing between requests.
- No JavaScript is executed and nothing downloaded is run.
"""

from __future__ import annotations

import asyncio
import ipaddress
import random
import socket
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

Resolver = Callable[[str, int], Awaitable[list[str]]]

ALLOWED_PORTS = frozenset({80, 443})
MAX_REDIRECTS = 5
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
RETRY_AFTER_CAP_S = 120.0
_METADATA_HOSTS = frozenset({"metadata.google.internal", "metadata", "instance-data"})


class FetchError(Exception):
    """Base error. ``kind`` is stored in run_source.error_kind (no secrets in messages)."""

    kind = "fetch_error"


class BlockedURLError(FetchError):
    kind = "blocked_url"


class ResponseTooLargeError(FetchError):
    kind = "too_large"


class UnexpectedContentTypeError(FetchError):
    kind = "content_type"


class TooManyRedirectsError(FetchError):
    kind = "redirects"


class FetchTimeoutError(FetchError):
    kind = "timeout"


class HostLookupError(FetchError):
    """The host name did not resolve (no such domain, or DNS unreachable)."""

    kind = "dns"


class HTTPStatusError(FetchError):
    kind = "http_status"

    def __init__(self, status: int, url: str) -> None:
        super().__init__(f"HTTP {status} from {urlsplit(url).hostname}")
        self.status = status


@dataclass(frozen=True, slots=True)
class FetchResponse:
    url: str
    final_url: str
    status: int
    headers: Mapping[str, str]
    body: bytes
    content_type: str
    elapsed_ms: int
    attempts: int

    def text(self) -> str:
        charset = "utf-8"
        for part in self.headers.get("content-type", "").split(";")[1:]:
            key, _, value = part.strip().partition("=")
            if key.lower() == "charset" and value:
                charset = value.strip('"')
        return self.body.decode(charset, errors="replace")


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    if isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"):
        return False  # CGNAT, also used by Tailscale
    return ip.is_global


async def system_resolver(host: str, port: int) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return sorted({str(info[4][0]) for info in infos})


def validate_url(url: str) -> tuple[str, str, int]:
    """Static checks before DNS. Returns (scheme, host, port)."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in {"http", "https"}:
        raise BlockedURLError("only http and https URLs are allowed")
    if parts.username or parts.password:
        raise BlockedURLError("credentials in URLs are not allowed")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise BlockedURLError("URL has no host")
    if host in _METADATA_HOSTS or host == "localhost" or host.endswith(".localhost"):
        raise BlockedURLError("host is not allowed")
    try:
        port = parts.port or (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise BlockedURLError("invalid port") from exc
    if port not in ALLOWED_PORTS:
        raise BlockedURLError("port is not allowed")
    return scheme, host, port


@dataclass
class HostRateLimiter:
    """Minimum spacing between requests to the same host.

    With ``shared`` (``host_rate.reserve``), the slot is booked in the database, so
    every process and worker spaces its requests to a host together; if the database
    cannot be reached, spacing falls back to this process alone.
    """

    min_interval_s: float = 1.0
    per_host: dict[str, float] = field(default_factory=dict)
    shared: Callable[[str, float], float] | None = None
    _last: dict[str, float] = field(default_factory=dict)
    _locks: dict[str, asyncio.Lock] = field(default_factory=dict)

    async def wait(self, host: str) -> None:
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            interval = self.per_host.get(host, self.min_interval_s)
            if self.shared is not None:
                try:
                    delay = await asyncio.to_thread(self.shared, host, interval)
                except Exception:  # spacing must never stop a fetch
                    delay = None
                if delay is not None:
                    if delay > 0:
                        await asyncio.sleep(delay)
                    self._last[host] = time.monotonic()
                    return
            now = time.monotonic()
            delay = self._last.get(host, 0.0) + interval - now
            if delay > 0:
                await asyncio.sleep(delay)
            self._last[host] = time.monotonic()


class SafeFetcher:
    def __init__(
        self,
        *,
        user_agent: str,
        timeout_s: float = 60.0,
        max_bytes: int = 20 * 1024 * 1024,
        resolver: Resolver = system_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
        rate_limiter: HostRateLimiter | None = None,
        max_attempts: int = 3,
        backoff_base_s: float = 2.0,
        backoff_cap_s: float = 30.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._user_agent = user_agent
        self._timeout = httpx.Timeout(timeout_s, connect=min(timeout_s, 15.0))
        self._max_bytes = max_bytes
        self._resolver = resolver
        self._rate = rate_limiter or HostRateLimiter()
        self._max_attempts = max_attempts
        self._backoff_base = backoff_base_s
        self._backoff_cap = backoff_cap_s
        self._sleep = sleep
        self._client = httpx.AsyncClient(
            transport=transport,
            timeout=self._timeout,
            follow_redirects=False,
            trust_env=True,  # honour an outbound proxy if the host requires one
            headers={"User-Agent": user_agent},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> SafeFetcher:
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    async def get(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        allowed_content_types: Sequence[str] | None = None,
    ) -> FetchResponse:
        if params:
            url = str(httpx.URL(url, params=dict(params)))
        attempt = 0
        started = time.monotonic()
        while True:
            attempt += 1
            try:
                response = await self._get_following_redirects(url, headers or {})
            except (httpx.TimeoutException, httpx.TransportError, OSError) as exc:
                # OSError: the resolver's socket.gaierror (unknown domain or DNS down).
                # Every failure leaves as a FetchError, so one bad site never aborts a run.
                if attempt >= self._max_attempts:
                    if isinstance(exc, httpx.TimeoutException):
                        raise FetchTimeoutError("request timed out") from exc
                    if isinstance(exc, OSError):
                        raise HostLookupError("host name did not resolve") from exc
                    raise FetchError(f"transport error: {type(exc).__name__}") from exc
                await self._sleep(self._backoff(attempt, None))
                continue
            status, final_url, resp_headers, body = response
            if status in RETRY_STATUSES and attempt < self._max_attempts:
                await self._sleep(self._backoff(attempt, resp_headers.get("retry-after")))
                continue
            if status >= 400:
                raise HTTPStatusError(status, final_url)
            content_type = resp_headers.get("content-type", "").split(";")[0].strip().lower()
            if allowed_content_types and not any(
                content_type == allowed or content_type.endswith("+" + allowed.split("/")[-1])
                for allowed in allowed_content_types
            ):
                raise UnexpectedContentTypeError(f"unexpected content type {content_type!r}")
            return FetchResponse(
                url=url,
                final_url=final_url,
                status=status,
                headers=resp_headers,
                body=body,
                content_type=content_type,
                elapsed_ms=int((time.monotonic() - started) * 1000),
                attempts=attempt,
            )

    def _backoff(self, attempt: int, retry_after: str | None) -> float:
        if retry_after:
            seconds = _parse_retry_after(retry_after)
            if seconds is not None:
                return min(seconds, RETRY_AFTER_CAP_S)
        ceiling = min(self._backoff_cap, self._backoff_base * (2 ** (attempt - 1)))
        return random.uniform(0, ceiling)  # noqa: S311 - jitter, not crypto

    async def _get_following_redirects(
        self, url: str, headers: Mapping[str, str]
    ) -> tuple[int, str, dict[str, str], bytes]:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            status, resp_headers, body = await self._get_once(current, headers)
            if status in {301, 302, 303, 307, 308} and "location" in resp_headers:
                current = urljoin(current, resp_headers["location"])
                continue
            return status, current, resp_headers, body
        raise TooManyRedirectsError("too many redirects")

    async def _get_once(
        self, url: str, headers: Mapping[str, str]
    ) -> tuple[int, dict[str, str], bytes]:
        scheme, host, port = validate_url(url)
        addresses = await self._resolver(host, port)
        if not addresses:
            raise BlockedURLError("host did not resolve")
        blocked = [a for a in addresses if not is_public_ip(a)]
        if blocked:
            raise BlockedURLError("host resolves to a non-public address")
        pinned = addresses[0]
        parts = urlsplit(url)
        ip_host = f"[{pinned}]" if ":" in pinned else pinned
        default_port = 443 if scheme == "https" else 80
        netloc = ip_host if port == default_port else f"{ip_host}:{port}"
        pinned_url = urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))
        host_header = host if port == default_port else f"{host}:{port}"
        request = self._client.build_request(
            "GET",
            pinned_url,
            headers={**headers, "Host": host_header},
            extensions={"sni_hostname": host},
        )
        await self._rate.wait(host)
        response = await self._client.send(request, stream=True)
        try:
            declared = response.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > self._max_bytes:
                raise ResponseTooLargeError("response exceeds the size limit")
            chunks: list[bytes] = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > self._max_bytes:
                    raise ResponseTooLargeError("response exceeds the size limit")
                chunks.append(chunk)
        finally:
            await response.aclose()
        lowered = {k.lower(): v for k, v in response.headers.items()}
        return response.status_code, lowered, b"".join(chunks)


def _parse_retry_after(value: str) -> float | None:
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return max(0.0, when.timestamp() - time.time())
