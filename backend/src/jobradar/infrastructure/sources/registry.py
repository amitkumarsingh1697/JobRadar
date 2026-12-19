"""Registry of implemented adapters. Feasibility status mirrors SOURCE_FEASIBILITY.md."""

from __future__ import annotations

from jobradar.infrastructure.sources.amazon_jobs import AmazonJobsAdapter
from jobradar.infrastructure.sources.ashby import AshbyAdapter
from jobradar.infrastructure.sources.base import SourceAdapter
from jobradar.infrastructure.sources.greenhouse import GreenhouseAdapter
from jobradar.infrastructure.sources.hackernews import HackerNewsAdapter
from jobradar.infrastructure.sources.himalayas import HimalayasAdapter
from jobradar.infrastructure.sources.lever import LeverAdapter
from jobradar.infrastructure.sources.remoteok import RemoteOKAdapter
from jobradar.infrastructure.sources.remotive import RemotiveAdapter
from jobradar.infrastructure.sources.workable import WorkableAdapter
from jobradar.infrastructure.sources.wwr import WeWorkRemotelyAdapter

_ADAPTERS: dict[str, SourceAdapter] = {
    a.key: a
    for a in (
        GreenhouseAdapter(),
        AshbyAdapter(),
        LeverAdapter(),
        HimalayasAdapter(),
        RemoteOKAdapter(),
        RemotiveAdapter(),
        WeWorkRemotelyAdapter(),
        WorkableAdapter(),
        HackerNewsAdapter(),
        AmazonJobsAdapter(),
    )
}


def all_adapters() -> dict[str, SourceAdapter]:
    return dict(_ADAPTERS)


def get_adapter(key: str) -> SourceAdapter:
    try:
        return _ADAPTERS[key]
    except KeyError:
        raise KeyError(f"unknown source {key!r}") from None
