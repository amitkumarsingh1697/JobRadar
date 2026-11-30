"""Composition root: builds services with their concrete infrastructure.

Interfaces (CLI now; API, worker, scheduler and Telegram later) get services from here,
so every interface uses exactly the same business logic (ADR-031, one backend).
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from jobradar.application.catalog import CatalogService
from jobradar.application.probe import ProbeService
from jobradar.application.runs import RunService
from jobradar.application.sources import SourceService
from jobradar.config.settings import Settings, get_settings
from jobradar.infrastructure.db.session import session_factory
from jobradar.infrastructure.net.safe_fetch import HostRateLimiter, SafeFetcher
from jobradar.infrastructure.sources.registry import all_adapters


@dataclass(frozen=True, slots=True)
class Services:
    settings: Settings
    sources: SourceService
    catalog: CatalogService
    runs: RunService
    probe: ProbeService


def build_services(settings: Settings | None = None) -> Services:
    settings = settings or get_settings()
    sessions = session_factory(settings.database_url.get_secret_value())
    adapters = all_adapters()
    adapters_per_host = {
        host: a.rate_policy.min_interval_s for a in adapters.values() for host in a.hosts
    }

    def fetcher() -> SafeFetcher:
        return SafeFetcher(
            user_agent=settings.user_agent,
            timeout_s=settings.fetch_timeout_s,
            max_bytes=settings.fetch_max_bytes,
            rate_limiter=HostRateLimiter(min_interval_s=1.0, per_host=adapters_per_host),
        )

    return Services(
        settings=settings,
        sources=SourceService(sessions, adapters),
        catalog=CatalogService(sessions),
        runs=RunService(
            sessions,
            adapters,
            fetcher,
            concurrency=settings.source_concurrency,
            raw_ttl_days=settings.raw_payload_ttl_days,
        ),
        probe=ProbeService(sessions, adapters, fetcher),
    )


@lru_cache(maxsize=1)
def services() -> Services:
    return build_services()
