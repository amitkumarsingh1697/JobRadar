"""Wikidata lookups (COMPANY_DISCOVERY.md D5). Data is CC0.

Only the public MediaWiki API is used, through SafeFetcher (≤1 request/s per host, with
a descriptive User-Agent). An entity is accepted for a company only when its official
website (P856) has the same registrable domain as a domain JobRadar already holds for
that company: a name match alone is never enough.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from jobradar.infrastructure.net.safe_fetch import SafeFetcher

API = "https://www.wikidata.org/w/api.php"
HOST = "www.wikidata.org"


@dataclass(frozen=True, slots=True)
class WikidataEntity:
    qid: str
    label: str | None
    websites: tuple[str, ...] = ()
    country_ids: tuple[str, ...] = ()
    hq_ids: tuple[str, ...] = ()
    industry_ids: tuple[str, ...] = ()
    parent_ids: tuple[str, ...] = ()
    labels: dict[str, str] = field(default_factory=dict)


class WikidataClient:
    def __init__(self, fetcher: SafeFetcher) -> None:
        self._fetcher = fetcher
        self.requests = 0

    async def _get(self, params: dict[str, str]) -> Any:
        self.requests += 1
        response = await self._fetcher.get(
            API,
            params={**params, "format": "json", "formatversion": "2"},
            allowed_content_types=["application/json"],
        )
        return json.loads(response.body.decode("utf-8"))

    async def search(self, name: str, limit: int = 5) -> list[str]:
        data = await self._get(
            {
                "action": "wbsearchentities",
                "search": name[:200],
                "language": "en",
                "type": "item",
                "limit": str(limit),
            }
        )
        return search_ids(data)

    async def entities(self, ids: Sequence[str]) -> list[WikidataEntity]:
        if not ids:
            return []
        data = await self._get(
            {
                "action": "wbgetentities",
                "ids": "|".join(ids[:50]),
                "props": "labels|claims",
                "languages": "en",
            }
        )
        entities = parse_entities(data)
        referenced = sorted(
            {i for e in entities for i in (*e.country_ids, *e.hq_ids, *e.industry_ids)}
        )
        labels = await self.labels(referenced) if referenced else {}
        return [
            WikidataEntity(
                e.qid,
                e.label,
                e.websites,
                e.country_ids,
                e.hq_ids,
                e.industry_ids,
                e.parent_ids,
                labels,
            )
            for e in entities
        ]

    async def labels(self, ids: Sequence[str]) -> dict[str, str]:
        data = await self._get(
            {
                "action": "wbgetentities",
                "ids": "|".join(ids[:50]),
                "props": "labels",
                "languages": "en",
            }
        )
        return {e.qid: e.label for e in parse_entities(data) if e.label}


def search_ids(data: Any) -> list[str]:
    results = data.get("search") if isinstance(data, dict) else None
    return [
        str(r["id"])
        for r in results or []
        if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"].startswith("Q")
    ]


def parse_entities(data: Any) -> list[WikidataEntity]:
    raw = data.get("entities") if isinstance(data, dict) else None
    items = raw.values() if isinstance(raw, dict) else raw if isinstance(raw, list) else []
    out = []
    for item in items:
        if (
            not isinstance(item, dict)
            or "missing" in item
            or not str(item.get("id", "")).startswith("Q")
        ):
            continue
        labels = item.get("labels") or {}
        en = labels.get("en") if isinstance(labels, dict) else None
        label = en.get("value") if isinstance(en, dict) else en if isinstance(en, str) else None
        claims = item.get("claims") or {}
        out.append(
            WikidataEntity(
                qid=str(item["id"]),
                label=label,
                websites=tuple(_values(claims, "P856", str)),
                country_ids=tuple(_values(claims, "P17", "item")),
                hq_ids=tuple(_values(claims, "P159", "item")),
                industry_ids=tuple(_values(claims, "P452", "item")),
                parent_ids=tuple(_values(claims, "P749", "item")),
            )
        )
    return out


def _values(claims: Any, prop: str, kind: object) -> list[str]:
    found = []
    for claim in claims.get(prop, []) if isinstance(claims, dict) else []:
        if not isinstance(claim, dict) or claim.get("rank") == "deprecated":
            continue
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if kind is str and isinstance(value, str):
            found.append(value)
        elif kind == "item" and isinstance(value, dict) and isinstance(value.get("id"), str):
            found.append(value["id"])
    return found
