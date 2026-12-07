"""SaaS sign-in hardening without a database: AUTH review F-5 (client address) and F-6
(breached passwords, password policy)."""

from __future__ import annotations

import pytest

from jobradar.application.auth import new_password_problem
from jobradar.infrastructure.security.client import client_ip, ip_prefix, parse_networks
from jobradar.infrastructure.security.passwords import is_breached

PROXY = parse_networks("10.0.0.0/8, 192.0.2.7")


def test_forwarded_for_is_ignored_without_trusted_proxies() -> None:  # F-5
    assert client_ip("203.0.113.9", "198.51.100.1", ()) == "203.0.113.9"


def test_forwarded_for_is_ignored_from_an_untrusted_peer() -> None:
    assert client_ip("203.0.113.9", "198.51.100.1", PROXY) == "203.0.113.9"


def test_client_is_the_right_most_untrusted_hop() -> None:
    # The client wrote a fake first hop; only what our proxies appended counts.
    header = "1.1.1.1, 198.51.100.1, 10.1.2.3"
    assert client_ip("192.0.2.7", header, PROXY) == "198.51.100.1"


def test_malformed_hop_stops_trust() -> None:
    assert client_ip("10.0.0.1", "198.51.100.1, garbage", PROXY) == "10.0.0.1"


def test_all_hops_trusted_gives_the_left_most() -> None:
    assert client_ip("10.0.0.1", "10.0.0.2", PROXY) == "10.0.0.2"


def test_ipv6_and_bracketed_peers() -> None:
    assert client_ip("[2001:db8::1]", None, ()) == "2001:db8::1"
    assert client_ip(None, None, ()) == "unknown"
    assert client_ip("testclient", "1.2.3.4", PROXY) == "testclient"


def test_rate_limit_prefixes() -> None:
    assert ip_prefix("198.51.100.77") == "198.51.100.0/24"
    assert ip_prefix("2001:db8:1:2:3::9") == "2001:db8:1::/56"
    assert ip_prefix("unknown") == "unknown"


def test_bad_trusted_proxy_setting_is_refused() -> None:
    with pytest.raises(ValueError):
        parse_networks("10.0.0.0/8, not-an-ip")


def test_breached_passwords_are_found_without_storing_them() -> None:  # F-6
    assert is_breached("123456789012")
    assert is_breached("QWERTYUIOPASDF")  # its lower-case form is on the list
    assert not is_breached("violet-harbor-71-quietly-folds")


@pytest.mark.parametrize(
    ("password", "saas", "problem"),
    [
        ("short", False, "12-256"),
        ("x" * 200, False, None),  # self-hosted keeps today's rule
        ("x" * 200, True, "12-128"),
        ("123456789012", True, "breaches"),
        ("123456789012", False, None),  # the owner's own choice is not second-guessed
        ("violet-harbor-71-quietly-folds", True, None),
    ],
)
def test_new_password_policy(password: str, saas: bool, problem: str | None) -> None:
    result = new_password_problem(password, saas=saas)
    assert (result is None) if problem is None else (problem in (result or ""))
