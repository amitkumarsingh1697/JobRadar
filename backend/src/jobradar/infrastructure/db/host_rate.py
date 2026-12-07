"""Per-host request spacing shared by every process (TDD §18; migration 0016c).

``reserve`` books the next request slot for a host in one atomic statement and returns
how long the caller must wait before sending. Two workers asking at once get
consecutive slots, never the same one.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from jobradar.infrastructure.db.session import transaction

_RESERVE = text(
    """
INSERT INTO host_rate (host, last_request_at) VALUES (:host, clock_timestamp())
ON CONFLICT (host) DO UPDATE SET last_request_at =
    greatest(host_rate.last_request_at + make_interval(secs => :interval), clock_timestamp())
RETURNING extract(epoch FROM (last_request_at - clock_timestamp()))
"""
)


def reserve(sessions: sessionmaker[Session], host: str, interval_s: float) -> float:
    """Book the next slot for ``host``; returns seconds to wait (0 when free now)."""
    with transaction(sessions) as session:
        wait = session.execute(
            _RESERVE, {"host": host.lower()[:255], "interval": float(interval_s)}
        ).scalar_one()
    return max(float(wait), 0.0)
