"""Load recorded or synthetic payloads from disk for fixture runs and tests.

Layout: ``<dir>/<source_key>/<name>.<json|xml>``. For ATS sources the file name is the
board token (``stripe.json`` → board ``stripe``). Every fixture run is labelled
``is_fixture`` in the database and in all output; fixture data is never shown as live.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from jobradar.infrastructure.sources.base import BoardRef, RawPayload, SourceAdapter, SourceKind

_TYPES = {".json": "application/json", ".xml": "application/rss+xml"}


def load_fixture_payloads(directory: Path, adapter: SourceAdapter) -> list[RawPayload]:
    folder = directory / adapter.key
    if not folder.is_dir():
        return []
    payloads = []
    for page, path in enumerate(sorted(p for p in folder.iterdir() if p.suffix in _TYPES)):
        board = (
            BoardRef("fixture", path.stem.replace("-", " ").title(), path.stem)
            if adapter.kind == SourceKind.ATS
            else None
        )
        payloads.append(
            RawPayload(
                source_key=adapter.key,
                url=f"fixture://{adapter.key}/{path.name}",
                content_type=_TYPES[path.suffix],
                body=path.read_bytes(),
                fetched_at=datetime.now(UTC),
                board=board,
                page=page,
            )
        )
    return payloads
