"""Configuration checks that run before start-up (`jobradar config check`, `jobradar api`).

Two severities:

* ``error``: the process must not start with this configuration.
* ``warning``: it may start, but someone should look (shown by `jobradar doctor`).

Self-hosted mode only ever gets warnings here, so a personal install that works today
keeps starting exactly as before (PRD-MODE-001). The one exception is an unknown
``JR_TAXONOMY_PACKS`` name, a setting no existing install has: nothing could be classified.
SaaS mode is strict: it does not exist yet for real users, so it always has an error
until per-user background work (V2-2) lands, and its production rules are checked now so
they are ready when it does (EDITIONS.md, DEC-09.1: environment separation regardless of
repository visibility).

No check ever includes a secret value in its message, only the setting's name.
"""

from __future__ import annotations

import ipaddress
import logging
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from jobradar.config.brand import brand_problems
from jobradar.config.settings import Environment, Mode, Settings
from jobradar.domain.taxonomy import parse_packs
from jobradar.infrastructure.security.client import parse_networks

Level = Literal["error", "warning"]

DEFAULT_DATABASE_URL = "postgresql+psycopg://jobradar@localhost:5432/jobradar"
WEBHOOK_SECRET_RE = re.compile(r"[A-Za-z0-9_-]{32,128}")
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

# Settings that belong to the personal edition only (EDITIONS.md): setting one of them
# explicitly in a SaaS deployment is a configuration mistake.
PERSONAL_ONLY = (
    "apply_browser_channel",
    "gmail_api_base",
    "db_container",
    "llm_base_url",
    "llm_model",
    "llm_allowed_hosts",
    "llm_cover_letters",
)


@dataclass(frozen=True, slots=True)
class ConfigIssue:
    level: Level
    setting: str
    message: str

    @property
    def env_var(self) -> str:
        return f"JR_{self.setting.upper()}"


def check_settings(settings: Settings) -> list[ConfigIssue]:
    """Every problem found, errors first. An empty list means the configuration is fine."""
    issues = _common(settings)
    if settings.mode is Mode.SAAS:
        issues += _saas(settings)
    else:
        issues += _self_hosted(settings)
    return sorted(issues, key=lambda i: (i.level != "error", i.setting))


def errors(issues: list[ConfigIssue]) -> list[ConfigIssue]:
    return [i for i in issues if i.level == "error"]


# --------------------------------------------------------------------------- rules


def _common(s: Settings) -> list[ConfigIssue]:
    out: list[ConfigIssue] = []
    try:
        parse_packs(s.taxonomy_packs)
    except ValueError as exc:
        out.append(ConfigIssue("error", "taxonomy_packs", str(exc)))
    if not isinstance(logging.getLevelName(s.log_level.upper()), int):
        out.append(ConfigIssue("warning", "log_level", f"unknown log level {s.log_level!r}"))
    if s.api_public_origin and not _is_origin(s.api_public_origin):
        out.append(
            ConfigIssue(
                "warning",
                "api_public_origin",
                "must be a bare origin such as https://jobradar.example.ts.net (no path)",
            )
        )
    try:
        parse_networks(s.trusted_proxies)
    except ValueError:
        out.append(
            ConfigIssue(
                "error", "trusted_proxies", "must be IP addresses or CIDR ranges, comma-separated"
            )
        )
    # A bad brand value falls back to the default, so it only blocks start-up in SaaS mode.
    level: Level = "error" if s.mode is Mode.SAAS else "warning"
    out += [ConfigIssue(level, k, m) for k, m in brand_problems(s).items()]
    return out


def _self_hosted(s: Settings) -> list[ConfigIssue]:
    out: list[ConfigIssue] = []
    if s.api_host not in LOOPBACK_HOSTS and s.cookie_secure is False:
        out.append(
            ConfigIssue(
                "warning",
                "cookie_secure",
                "cookies are sent without Secure while listening beyond this computer",
            )
        )
    return out


def _saas(s: Settings) -> list[ConfigIssue]:
    out = [
        ConfigIssue(
            "error",
            "mode",
            "SaaS mode is not available yet: accounts and data isolation exist, but "
            "background work is not per-user until roadmap V2-2. Use JR_MODE=self_hosted.",
        )
    ]
    explicit = s.model_fields_set
    out += [
        ConfigIssue("error", name, "personal-edition setting must not be set in SaaS mode")
        for name in PERSONAL_ONLY
        if name in explicit
    ]
    if s.llm_enabled:
        out.append(
            ConfigIssue(
                "error",
                "llm_enabled",
                "no AI provider is approved for SaaS (DEC-01); set JR_LLM_ENABLED=false",
            )
        )
    out += _official_bot(s)
    if s.env in (Environment.STAGING, Environment.PRODUCTION):
        out += _saas_deployed(s)
    return out


def _official_bot(s: Settings) -> list[ConfigIssue]:
    """The official bot is optional, but its four settings come together."""
    values = {
        "official_bot_token": s.official_bot_token,
        "telegram_webhook_path": s.telegram_webhook_path,
        "telegram_webhook_secret": s.telegram_webhook_secret,
    }
    given = {k for k, v in values.items() if v is not None and v.get_secret_value()}
    if not given:
        return []
    if s.brand_bot_username:
        given.add("brand_bot_username")
    out = [
        ConfigIssue("error", name, "the official bot needs this setting too")
        for name in (*values, "brand_bot_username")
        if name not in given
    ]
    path, secret = s.telegram_webhook_path, s.telegram_webhook_secret
    if path is not None and not WEBHOOK_SECRET_RE.fullmatch(path.get_secret_value()):
        out.append(
            ConfigIssue("error", "telegram_webhook_path", "must be 32-128 of A-Z a-z 0-9 _ -")
        )
    if secret is not None and not WEBHOOK_SECRET_RE.fullmatch(secret.get_secret_value()):
        out.append(
            ConfigIssue("error", "telegram_webhook_secret", "must be 32-128 of A-Z a-z 0-9 _ -")
        )
    return out


def _saas_deployed(s: Settings) -> list[ConfigIssue]:
    out: list[ConfigIssue] = []
    url = s.database_url.get_secret_value()
    if url == DEFAULT_DATABASE_URL or _db_host_is_loopback(url):
        out.append(
            ConfigIssue("error", "database_url", "must point at the environment's own database")
        )
    if urlsplit(url).password is None and "sslmode=require" not in url:
        out.append(
            ConfigIssue("warning", "database_url", "no password and no sslmode=require in the URL")
        )
    if s.cookie_secure is False:
        out.append(ConfigIssue("error", "cookie_secure", "must not be false outside development"))
    if not s.api_public_origin.startswith("https://"):
        out.append(ConfigIssue("error", "api_public_origin", "must be an https:// origin"))
    if s.data_key is None:
        out.append(
            ConfigIssue("error", "data_key", "must come from the secret manager, not a file")
        )
    out.append(
        ConfigIssue(
            "error",
            "mail",
            "no email provider is approved (DEC-06); verification and reset emails would "
            "only reach the local outbox",
        )
    )
    if not s.log_json:
        out.append(ConfigIssue("warning", "log_json", "structured JSON logs are expected"))
    return out


# -------------------------------------------------------------------------- helpers


def _is_origin(value: str) -> bool:
    parts = urlsplit(value.rstrip("/"))
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and parts.path == ""
        and not parts.query
        and not parts.fragment
        and parts.username is None
    )


def _db_host_is_loopback(url: str) -> bool:
    host = urlsplit(url).hostname or ""
    if host in LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False
