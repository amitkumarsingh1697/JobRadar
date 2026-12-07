"""The client's address behind trusted proxies, and its rate-limit prefix (F-5).

``X-Forwarded-For`` is honoured only when the socket peer is a configured trusted proxy;
the client is then the right-most address that is not itself a trusted proxy. Anything a
client writes further left is ignored, so it cannot choose its own address.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Sequence

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def parse_networks(value: str) -> tuple[Network, ...]:
    """Comma-separated addresses or CIDR ranges; raises ValueError on a bad entry."""
    return tuple(
        ipaddress.ip_network(part.strip(), strict=False)
        for part in value.split(",")
        if part.strip()
    )


def _ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value.strip().strip("[]"))
    except ValueError:
        return None


def _trusted(addr: ipaddress.IPv4Address | ipaddress.IPv6Address, nets: Sequence[Network]) -> bool:
    return any(addr in net for net in nets)


def client_ip(peer: str | None, forwarded_for: str | None, trusted: Sequence[Network]) -> str:
    """The client's IP address as text (``"unknown"`` when there is none)."""
    addr = _ip(peer or "")
    if addr is None:
        return peer or "unknown"
    if not trusted or not _trusted(addr, trusted) or not forwarded_for:
        return str(addr)
    for hop in reversed(forwarded_for.split(",")):
        candidate = _ip(hop)
        if candidate is None:
            break  # a malformed hop: stop trusting the header here
        if not _trusted(candidate, trusted):
            return str(candidate)
        addr = candidate
    return str(addr)


def ip_prefix(ip: str) -> str:
    """The /24 (IPv4) or /56 (IPv6) network of an address, the rate-limit key (RL-AUTH)."""
    addr = _ip(ip)
    if addr is None:
        return ip[:64]
    bits = 24 if addr.version == 4 else 56
    return str(ipaddress.ip_network(f"{addr}/{bits}", strict=False))
