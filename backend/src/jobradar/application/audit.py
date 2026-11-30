from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from jobradar.application.actor import Actor
from jobradar.infrastructure.db.models import AuditEvent
from jobradar.observability.logging import redact


def record(
    session: Session,
    actor: Actor,
    action: str,
    target_type: str | None = None,
    target_id: str | None = None,
    **details: Any,
) -> None:
    safe = {k: redact(v) if isinstance(v, str) else v for k, v in details.items()}
    session.add(
        AuditEvent(
            actor_kind=actor.kind.value,
            actor_ref=actor.ref,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=safe,
        )
    )
