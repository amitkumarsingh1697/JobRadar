"""Transactional email port (verification, reset, security notices).

No email provider is approved yet (sending costs money and shares addresses with a third
party: DEC-06, ADR-V2-022), so the only adapter writes each message to a private local
outbox folder. A provider adapter plugs in here once Amit approves one; until then SaaS
staging and production refuse to start (``config check``).
"""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Mail:
    to: str
    subject: str
    text: str
    kind: str  # verify_email, register_existing, reset_password, password_changed …


class Mailer(Protocol):
    def send(self, mail: Mail) -> None: ...


class OutboxMailer:
    """Writes messages as JSON files (0600) under ``<data>/mail_outbox`` for development."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def send(self, mail: Mail) -> None:
        self._folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        path = self._folder / f"{stamp}-{mail.kind}-{secrets.token_hex(3)}.json"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(asdict(mail), fh)

    def messages(self) -> list[Mail]:
        """Everything written so far, oldest first (tests and local development)."""
        if not self._folder.exists():
            return []
        return [
            Mail(**json.loads(p.read_text(encoding="utf-8")))
            for p in sorted(self._folder.glob("*.json"))
        ]
