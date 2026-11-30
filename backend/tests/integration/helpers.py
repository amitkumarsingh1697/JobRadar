from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.actor import Actor
from jobradar.application.catalog import CatalogService
from jobradar.application.evaluation import EvaluationService
from jobradar.application.probe import ProbeService
from jobradar.application.runs import RunService
from jobradar.application.sources import SourceService
from jobradar.infrastructure.net.safe_fetch import HostRateLimiter, SafeFetcher
from jobradar.infrastructure.sources.base import RawPayload
from jobradar.infrastructure.sources.fixtures import load_fixture_payloads
from jobradar.infrastructure.sources.registry import all_adapters

ACTOR = Actor.cli()
PUBLIC_IP = "93.184.215.14"
Handler = Callable[[httpx.Request], httpx.Response]


def fake_fetcher_factory(handler: Handler) -> Callable[[], SafeFetcher]:
    async def resolve(host: str, _port: int) -> list[str]:
        return [PUBLIC_IP]

    async def no_sleep(_s: float) -> None:
        return None

    def factory() -> SafeFetcher:
        return SafeFetcher(
            user_agent="test",
            resolver=resolve,
            transport=httpx.MockTransport(handler),
            rate_limiter=HostRateLimiter(min_interval_s=0),
            max_attempts=2,
            sleep=no_sleep,
        )

    return factory


def source_kinds() -> dict[str, str]:
    return {k: a.kind.value for k, a in all_adapters().items()} | {"manual": "manual"}


def services(sessions: sessionmaker[Session], handler: Handler | None = None):  # type: ignore[no-untyped-def]
    adapters = all_adapters()
    factory = fake_fetcher_factory(handler or (lambda r: httpx.Response(500)))
    src = SourceService(sessions, adapters)
    src.sync_registry()
    return (
        src,
        CatalogService(sessions),
        RunService(
            sessions, adapters, factory, evaluation=EvaluationService(sessions, source_kinds())
        ),
        ProbeService(sessions, adapters, factory),
    )


def fixture_loader(directory: Path) -> Callable[[str], list[RawPayload]]:
    adapters = all_adapters()
    return lambda key: load_fixture_payloads(directory, adapters[key])
