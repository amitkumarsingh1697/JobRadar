"""Bulk company list from the Wikidata Query Service (JR-P1-03). Data is CC0, free.

Each query asks for organisations that state an official website (P856), so every row
already carries a website published by the registry itself: JobRadar never guesses one.
Queries are split into size bands instead of paged, so each stays well inside the
service's 60-second limit, and they run one at a time through SafeFetcher (≤1 request/s
per host, descriptive User-Agent, bounded retries).

The service is not reachable from every network. ``parse_results`` also reads a saved
response (``jobradar companies registry import <file>``), so the list can be fetched once
elsewhere and imported.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from jobradar.infrastructure.net.safe_fetch import SafeFetcher

ENDPOINT = "https://query.wikidata.org/sparql"
HOST = "query.wikidata.org"

# Kinds of organisation counted as a company. Direct instance-of only: a subclass walk
# (wdt:P31/wdt:P279*) times out on the public service.
COMPANY_TYPES = (
    "Q4830453",  # business
    "Q783794",  # company
    "Q891723",  # public company
    "Q6881511",  # enterprise
    "Q1589009",  # privately held company
    "Q1058914",  # software company
    "Q18388277",  # technology company
    "Q219577",  # holding company
    "Q2085381",  # publisher
    "Q22687",  # bank
)

_SELECT = """
SELECT ?item (SAMPLE(?label) AS ?name) (SAMPLE(?site) AS ?website)
       (MAX(?emp) AS ?employees) (SAMPLE(?countryLabel) AS ?country)
       (SAMPLE(?industryLabel) AS ?industry)
       (GROUP_CONCAT(DISTINCT ?exchangeLabel; separator="|") AS ?exchanges)
       (GROUP_CONCAT(DISTINCT ?alias; separator="|") AS ?aliases)
WHERE {{
  {where}
  ?item wdt:P856 ?site .
  ?item rdfs:label ?label . FILTER(LANG(?label) = "en")
  OPTIONAL {{ ?item wdt:P1128 ?emp . }}
  OPTIONAL {{ ?item wdt:P17 ?c . ?c rdfs:label ?countryLabel . FILTER(LANG(?countryLabel) = "en") }}
  OPTIONAL {{ ?item wdt:P452 ?i . ?i rdfs:label ?industryLabel .
             FILTER(LANG(?industryLabel) = "en") }}
  OPTIONAL {{ ?item wdt:P414 ?x . ?x rdfs:label ?exchangeLabel .
             FILTER(LANG(?exchangeLabel) = "en") }}
  OPTIONAL {{ ?item skos:altLabel ?alias . FILTER(LANG(?alias) = "en") }}
  FILTER NOT EXISTS {{ ?item wdt:P576 ?dissolved . }}
}}
GROUP BY ?item
"""


def _band(low: int, high: int | None) -> str:
    upper = f" && ?e < {high}" if high is not None else ""
    return f"?item wdt:P1128 ?e . FILTER(?e >= {low}{upper})"


def _types(types: tuple[str, ...] = COMPANY_TYPES) -> str:
    return " ".join(f"wd:{t}" for t in types)


INDIA_SPLIT = (COMPANY_TYPES[:2], COMPANY_TYPES[2:5], COMPANY_TYPES[5:])


# Each entry: (name, WHERE fragment). Bands by head count, then Indian companies of any
# size, then listed companies without a head count.
QUERIES: tuple[tuple[str, str], ...] = (
    ("employees_100k_plus", _band(100_000, None)),
    ("employees_20k_100k", _band(20_000, 100_000)),
    ("employees_10k_20k", _band(10_000, 20_000)),
    ("employees_5k_10k", _band(5_000, 10_000)),
    ("employees_2k_5k", _band(2_000, 5_000)),
    ("employees_1k_2k", _band(1_000, 2_000)),
    ("employees_500_1k", _band(500, 1_000)),
    # Indian companies of any size, split by kind so each query stays under the limit
    # (one query over all kinds timed out on the public service).
    *(
        (f"india_{i + 1}", f"VALUES ?t {{ {_types(part)} }} ?item wdt:P31 ?t ; wdt:P17 wd:Q668 .")
        for i, part in enumerate(INDIA_SPLIT)
    ),
    (
        "listed_no_headcount",
        "?item wdt:P414 ?anyx . FILTER NOT EXISTS { ?item wdt:P1128 ?none . }",
    ),
)


def query_text(where: str) -> str:
    return _SELECT.format(where=where)


@dataclass(frozen=True, slots=True)
class RegistryRow:
    """One organisation as the registry states it. Nothing here is inferred."""

    qid: str
    name: str
    website: str
    employees: int | None = None
    country: str | None = None
    industry: str | None = None
    exchanges: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()


def parse_results(data: Any) -> list[RegistryRow]:
    """Read SPARQL JSON results (``application/sparql-results+json``).

    Rows without a Q-id, an English name or an http(s) website are dropped. When the same
    Q-id appears twice (two bands, or a saved file holding several responses) the row with
    the larger head count wins.
    """
    bindings = (
        ((data or {}).get("results") or {}).get("bindings") if isinstance(data, dict) else None
    )
    rows: dict[str, RegistryRow] = {}
    for b in bindings if isinstance(bindings, list) else []:
        row = _row(b)
        if row is None:
            continue
        old = rows.get(row.qid)
        if old is None or (row.employees or 0) > (old.employees or 0):
            rows[row.qid] = row
    return list(rows.values())


def parse_file(text: str) -> list[RegistryRow]:
    """A saved response, or a JSON list of responses (one per query)."""
    data = json.loads(text)
    parts = data if isinstance(data, list) else [data]
    merged: dict[str, RegistryRow] = {}
    for part in parts:
        for row in parse_results(part):
            old = merged.get(row.qid)
            if old is None or (row.employees or 0) > (old.employees or 0):
                merged[row.qid] = row
    return list(merged.values())


def _value(binding: dict[str, Any], key: str) -> str | None:
    cell = binding.get(key)
    if not isinstance(cell, dict):
        return None
    value = cell.get("value")
    return value.strip() if isinstance(value, str) and value.strip() else None


def _split(value: str | None, limit: int) -> tuple[str, ...]:
    if not value:
        return ()
    seen: list[str] = []
    for raw in value.split("|"):
        part = " ".join(raw.split())[:200]
        if part and part not in seen:
            seen.append(part)
        if len(seen) >= limit:
            break
    return tuple(seen)


def _row(binding: Any) -> RegistryRow | None:
    if not isinstance(binding, dict):
        return None
    item = _value(binding, "item") or ""
    qid = item.rsplit("/", 1)[-1]
    if not (qid.startswith("Q") and qid[1:].isdigit() and len(qid) <= 20):
        return None
    name = " ".join((_value(binding, "name") or "").split())[:200]
    website = (_value(binding, "website") or "")[:2000]
    if not name or not website.lower().startswith(("http://", "https://")):
        return None
    employees = _int(_value(binding, "employees"))
    return RegistryRow(
        qid=qid,
        name=name,
        website=website,
        employees=employees,
        country=_short(_value(binding, "country"), 100),
        industry=_short(_value(binding, "industry"), 100),
        exchanges=_split(_value(binding, "exchanges"), 5),
        aliases=_split(_value(binding, "aliases"), 20),
    )


def _short(value: str | None, limit: int) -> str | None:
    return value[:limit] if value else None


def _int(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return None
    return number if 0 < number < 10_000_000 else None


class RegistryClient:
    """Runs the band queries one after another. ``progress`` is called per query."""

    def __init__(self, fetcher: SafeFetcher) -> None:
        self._fetcher = fetcher
        self.requests = 0

    async def fetch(
        self, names: Iterable[str] | None = None
    ) -> tuple[list[RegistryRow], dict[str, Any]]:
        wanted = set(names) if names is not None else None
        merged: dict[str, RegistryRow] = {}
        report: dict[str, Any] = {}
        for name, where in QUERIES:
            if wanted is not None and name not in wanted:
                continue
            self.requests += 1
            try:
                response = await self._fetcher.get(
                    ENDPOINT,
                    params={"query": query_text(where), "format": "json"},
                    headers={"Accept": "application/sparql-results+json"},
                    allowed_content_types=["application/sparql-results+json", "application/json"],
                )
                rows = parse_results(json.loads(response.body.decode("utf-8")))
            except Exception as exc:  # one failed band must not lose the others
                report[name] = {"error": type(exc).__name__}
                continue
            report[name] = {"rows": len(rows)}
            for row in rows:
                old = merged.get(row.qid)
                if old is None or (row.employees or 0) > (old.employees or 0):
                    merged[row.qid] = row
        return list(merged.values()), report
