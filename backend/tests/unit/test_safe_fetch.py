"""SSRF guard and fetch behaviour. No real network: DNS and HTTP are faked."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

import httpx
import pytest

from jobradar.infrastructure.net.safe_fetch import (
    BlockedURLError,
    FetchTimeoutError,
    HostLookupError,
    HostRateLimiter,
    HTTPStatusError,
    ResponseTooLargeError,
    SafeFetcher,
    TooManyRedirectsError,
    UnexpectedContentTypeError,
    is_public_ip,
    validate_url,
)

PUBLIC = "93.184.215.14"


@pytest.mark.parametrize(
    ("ip", "public"),
    [
        ("8.8.8.8", True),
        (PUBLIC, True),
        ("2606:4700::1111", True),
        ("127.0.0.1", False),
        ("10.0.0.5", False),
        ("172.16.3.4", False),
        ("192.168.1.10", False),
        ("169.254.169.254", False),  # cloud metadata
        ("100.100.100.100", False),  # CGNAT / Tailscale
        ("0.0.0.0", False),  # noqa: S104
        ("::1", False),
        ("fe80::1", False),
        ("fc00::1", False),
        ("::ffff:127.0.0.1", False),  # IPv4-mapped loopback
        ("::ffff:10.0.0.1", False),
        ("224.0.0.1", False),
        ("240.0.0.1", False),
    ],
)
def test_is_public_ip(ip: str, public: bool) -> None:
    assert is_public_ip(ip) is public


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/x",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://user:pw@example.com/",
        "https://example.com:8080/",
        "https://localhost/",
        "https://foo.localhost/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "https:///nohost",
        "https://example.com:99999/",
    ],
)
def test_validate_url_rejects(url: str) -> None:
    with pytest.raises(BlockedURLError):
        validate_url(url)


def test_validate_url_accepts_standard_https() -> None:
    assert validate_url("https://Boards-API.greenhouse.io/v1/boards/x/jobs") == (
        "https",
        "boards-api.greenhouse.io",
        443,
    )


def _resolver(mapping: dict[str, list[str]]) -> Callable[[str, int], object]:
    async def resolve(host: str, _port: int) -> list[str]:
        return mapping.get(host, [])

    return resolve


def _fetcher(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    dns: dict[str, list[str]] | None = None,
    max_bytes: int = 1_000_000,
    sleeps: list[float] | None = None,
    attempts: int = 3,
) -> SafeFetcher:
    recorded = sleeps if sleeps is not None else []

    async def fake_sleep(seconds: float) -> None:
        recorded.append(seconds)

    return SafeFetcher(
        user_agent="test",
        resolver=_resolver(
            dns if dns is not None else {"api.example.com": [PUBLIC], "other.example.com": [PUBLIC]}
        ),  # type: ignore[arg-type]
        transport=httpx.MockTransport(handler),
        rate_limiter=HostRateLimiter(min_interval_s=0),
        max_bytes=max_bytes,
        max_attempts=attempts,
        sleep=fake_sleep,
    )


def run(coro: object) -> object:
    return asyncio.run(coro)  # type: ignore[arg-type]


def test_connection_is_pinned_to_validated_ip() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True})

    async def go() -> None:
        async with _fetcher(handler) as f:
            resp = await f.get(
                "https://api.example.com/jobs?x=1", allowed_content_types=["application/json"]
            )
            assert resp.status == 200 and resp.final_url == "https://api.example.com/jobs?x=1"

    run(go())
    request = seen[0]
    assert request.url.host == PUBLIC
    assert request.headers["host"] == "api.example.com"
    assert request.extensions["sni_hostname"] == "api.example.com"
    assert request.headers["user-agent"] == "test"


def test_host_resolving_to_private_ip_is_blocked() -> None:
    async def go() -> None:
        async with _fetcher(
            lambda r: httpx.Response(200), dns={"api.example.com": [PUBLIC, "10.0.0.1"]}
        ) as f:
            await f.get("https://api.example.com/")

    with pytest.raises(BlockedURLError):
        run(go())


def test_unresolvable_host_is_blocked() -> None:
    async def go() -> None:
        async with _fetcher(lambda r: httpx.Response(200), dns={}) as f:
            await f.get("https://api.example.com/")

    with pytest.raises(BlockedURLError):
        run(go())


def test_redirect_to_internal_address_is_blocked() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"})

    async def go() -> None:
        async with _fetcher(handler) as f:
            await f.get("https://api.example.com/start")

    with pytest.raises(BlockedURLError):
        run(go())


def test_redirect_is_followed_and_revalidated() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers["host"] == "api.example.com":
            return httpx.Response(301, headers={"location": "https://other.example.com/final"})
        return httpx.Response(200, text="done", headers={"content-type": "text/plain"})

    async def go() -> None:
        async with _fetcher(handler) as f:
            resp = await f.get("https://api.example.com/start")
            assert resp.final_url == "https://other.example.com/final"
            assert resp.text() == "done"

    run(go())


def test_redirect_loop_stops() -> None:
    async def go() -> None:
        async with _fetcher(lambda r: httpx.Response(302, headers={"location": "/again"})) as f:
            await f.get("https://api.example.com/")

    with pytest.raises(TooManyRedirectsError):
        run(go())


def test_declared_oversize_response_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 10, headers={"content-length": "5000000"})

    async def go() -> None:
        async with _fetcher(handler, max_bytes=1000) as f:
            await f.get("https://api.example.com/")

    with pytest.raises(ResponseTooLargeError):
        run(go())


def test_streamed_oversize_response_is_refused() -> None:
    async def go() -> None:
        async with _fetcher(
            lambda r: httpx.Response(200, content=b"x" * 5000), max_bytes=1000
        ) as f:
            await f.get("https://api.example.com/")

    with pytest.raises(ResponseTooLargeError):
        run(go())


def test_unexpected_content_type_is_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>", headers={"content-type": "text/html"})

    async def go() -> None:
        async with _fetcher(handler) as f:
            await f.get("https://api.example.com/", allowed_content_types=["application/json"])

    with pytest.raises(UnexpectedContentTypeError):
        run(go())


def test_rss_content_type_suffix_is_accepted() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, text="<rss/>", headers={"content-type": "application/rss+xml; charset=utf-8"}
        )

    async def go() -> None:
        async with _fetcher(handler) as f:
            resp = await f.get(
                "https://api.example.com/", allowed_content_types=["application/xml"]
            )
            assert resp.content_type == "application/rss+xml"

    run(go())


def test_retries_5xx_then_succeeds() -> None:
    calls = {"n": 0}
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, json=[])

    async def go() -> None:
        async with _fetcher(handler, sleeps=sleeps) as f:
            resp = await f.get("https://api.example.com/")
            assert resp.attempts == 3

    run(go())
    assert calls["n"] == 3 and len(sleeps) == 2
    assert all(0 <= s <= 30 for s in sleeps)


def test_429_honours_retry_after_with_cap() -> None:
    sleeps: list[float] = []
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, headers={"retry-after": "7"})
        if calls["n"] == 2:
            return httpx.Response(429, headers={"retry-after": "9999"})
        return httpx.Response(200, json={})

    async def go() -> None:
        async with _fetcher(handler, sleeps=sleeps) as f:
            await f.get("https://api.example.com/")

    run(go())
    assert sleeps == [7.0, 120.0]


def test_persistent_429_raises_status_error() -> None:
    async def go() -> None:
        async with _fetcher(lambda r: httpx.Response(429), attempts=2) as f:
            await f.get("https://api.example.com/")

    with pytest.raises(HTTPStatusError) as info:
        run(go())
    assert info.value.status == 429


def test_404_is_not_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(404)

    async def go() -> None:
        async with _fetcher(handler) as f:
            await f.get("https://api.example.com/")

    with pytest.raises(HTTPStatusError):
        run(go())
    assert calls["n"] == 1


def test_timeouts_are_retried_then_reported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    async def go() -> None:
        async with _fetcher(handler) as f:
            await f.get("https://api.example.com/")

    with pytest.raises(FetchTimeoutError):
        run(go())


def test_error_messages_do_not_leak_query_secrets() -> None:
    async def go() -> None:
        async with _fetcher(lambda r: httpx.Response(403)) as f:
            await f.get("https://api.example.com/x", params={"app_key": "s3cr3t"})

    with pytest.raises(HTTPStatusError) as info:
        run(go())
    assert "s3cr3t" not in str(info.value)


def test_rate_limiter_spaces_requests_per_host() -> None:
    limiter = HostRateLimiter(min_interval_s=0.05)

    async def go() -> float:
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        for _ in range(3):
            await limiter.wait("a.example")
        await limiter.wait("b.example")  # a different host is not delayed by a.example
        return loop.time() - t0

    elapsed = asyncio.run(go())
    assert 0.09 <= elapsed < 0.5


def test_unresolvable_host_is_a_fetch_error_after_retries() -> None:
    import socket

    calls: list[str] = []

    async def failing(host: str, _port: int) -> list[str]:
        calls.append(host)
        raise socket.gaierror(8, "nodename nor servname provided, or not known")

    async def go() -> None:
        f = _fetcher(lambda r: httpx.Response(200), attempts=2)
        f._resolver = failing  # type: ignore[method-assign]
        async with f:
            with pytest.raises(HostLookupError) as info:
                await f.get("https://no-such-domain.example/")
            assert info.value.kind == "dns"

    run(go())
    assert calls == ["no-such-domain.example", "no-such-domain.example"]
