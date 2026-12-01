"""Short ids for chat interfaces: `#a1b2c3d4` instead of a full UUID.

A reference is a full UUID or a unique prefix of at least 6 hex characters.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import String, cast, select
from sqlalchemy.orm import Session, sessionmaker

from jobradar.application.errors import NotFoundError, ValidationFailedError

_PREFIX = re.compile(r"^[0-9a-f]{6,32}$")


def short(value: str | uuid.UUID) -> str:
    return str(value).replace("-", "")[:8]


def resolve(sessions: sessionmaker[Session], model: Any, ref: str, what: str) -> str:
    ref = (ref or "").strip().lstrip("#").lower()
    try:
        return str(uuid.UUID(ref))
    except ValueError:
        pass
    plain = ref.replace("-", "")
    if not _PREFIX.match(plain):
        raise ValidationFailedError(f"{what} id must be at least 6 hex characters")
    with sessions() as session:
        ids = list(
            session.scalars(
                select(model.id)
                .where(cast(model.id, String).like(_dashed_prefix(plain) + "%"))
                .limit(2)
            )
        )
    if not ids:
        raise NotFoundError(f"{what} not found")
    if len(ids) > 1:
        raise ValidationFailedError(f"more than one {what} starts with {plain}; use more of it")
    return str(ids[0])


def _dashed_prefix(plain: str) -> str:
    """Re-insert the dashes of the canonical UUID text form (8-4-4-4-12)."""
    out, pos = [], 0
    for size in (8, 4, 4, 4, 12):
        part = plain[pos : pos + size]
        if not part:
            break
        out.append(part)
        pos += size
    return "-".join(out)
