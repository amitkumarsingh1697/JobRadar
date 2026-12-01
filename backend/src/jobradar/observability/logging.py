"""structlog setup with a redaction processor.

Anything that looks like a secret is masked before it reaches any log sink:
Telegram bot tokens (also inside URLs, which httpx logs), bearer tokens, API keys,
passwords in URLs, email addresses and phone numbers.
"""

from __future__ import annotations

import logging
import re
from collections.abc import MutableMapping
from typing import Any

import structlog

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # Telegram bot token, bare or inside https://api.telegram.org/bot<token>/...
    (re.compile(r"(?<!\d)\d{6,12}:[A-Za-z0-9_-]{30,}"), "[REDACTED_BOT_TOKEN]"),
    # Google OAuth: access tokens, refresh tokens, client secrets, authorization codes
    (re.compile(r"\bya29\.[A-Za-z0-9._-]{10,}"), "[REDACTED_GOOGLE_TOKEN]"),
    (re.compile(r"(?<![\w/])1//[A-Za-z0-9._-]{10,}"), "[REDACTED_GOOGLE_TOKEN]"),
    (re.compile(r"\bGOCSPX-[A-Za-z0-9_-]{10,}"), "[REDACTED_CLIENT_SECRET]"),
    (re.compile(r"\b4/0[A-Za-z0-9._-]{10,}"), "[REDACTED_AUTH_CODE]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), r"\1[REDACTED]"),
    (
        re.compile(
            r"(?i)\b([a-z_]*(?:api[_-]?key|app[_-]?key|token|secret|password|passwd)|code)=([^&\s]+)"
        ),
        r"\1=[REDACTED]",
    ),
    (re.compile(r"(?i)(://[^:/@\s]+:)[^@/\s]+@"), r"\1[REDACTED]@"),
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
    (re.compile(r"(?<!\d)\+?\d[\d\s-]{9,14}\d(?!\d)"), "[REDACTED_PHONE]"),
]

_SENSITIVE_KEYS = {
    "password", "token", "secret", "api_key", "authorization", "cookie", "access_token",
    "refresh_token", "client_secret", "data_key", "bot_token", "code_verifier",
}  # fmt: skip


def redact(text: str) -> str:
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


def _redact_value(key: str, value: Any) -> Any:
    if key.lower() in _SENSITIVE_KEYS:
        return "[REDACTED]"
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redact_value(str(k), v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_redact_value(key, v) for v in value]
    return value


def redaction_processor(
    _logger: Any, _method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    for key in list(event_dict.keys()):
        event_dict[key] = _redact_value(key, event_dict[key])
    return event_dict


class _RedactingFilter(logging.Filter):
    """Applies the same redaction to stdlib loggers (httpx, httpcore, alembic)."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        return True


def configure_logging(level: str = "INFO", json: bool = False) -> None:
    logging.basicConfig(level=level, format="%(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    for handler in root.handlers:
        handler.addFilter(_RedactingFilter())
    # httpx logs full request URLs at INFO; keep it at WARNING (SECURITY.md, R-10).
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    renderer: Any = (
        structlog.processors.JSONRenderer() if json else structlog.dev.ConsoleRenderer(colors=False)
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            redaction_processor,
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
    )
