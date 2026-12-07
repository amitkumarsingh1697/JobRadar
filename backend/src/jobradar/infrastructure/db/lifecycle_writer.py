"""Mark a transaction as one that writes job lifecycle itself (migration 0016e).

Inside it the ``job_lifecycle_sync`` trigger no longer derives ``lifecycle_status``
from v1 ``verification_state``, and lifecycle events carry the source run that gave the
evidence. Both settings are transaction-local (``set_config(..., true)``).
"""

from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session


def code_writes_lifecycle(session: Session, source_run_id: uuid.UUID | None = None) -> None:
    session.execute(
        text(
            "SELECT set_config('jobradar.lifecycle_writer', 'code', true), "
            "set_config('jobradar.source_run_id', :run, true)"
        ),
        {"run": str(source_run_id) if source_run_id else ""},
    )
