"""Who is acting. Every service call carries an Actor; the audit log records it."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ActorKind(StrEnum):
    WEB = "web"
    TELEGRAM = "telegram"
    CLI = "cli"
    SCHEDULER = "scheduler"
    SYSTEM = "system"


@dataclass(frozen=True, slots=True)
class Actor:
    kind: ActorKind
    ref: str | None = None

    @classmethod
    def cli(cls) -> Actor:
        return cls(ActorKind.CLI, "host-shell")
