"""Typed configuration. Values come from environment variables (JR_*) or secret files.

Secrets are never given defaults and never logged. `JR_MODE` selects the edition
(`self_hosted`, the default and the only one available today, or `saas`), and `JR_ENV`
labels the environment. Rules that check a configuration before start-up live in
`jobradar.config.validation`.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from jobradar.domain import taxonomy


class Mode(StrEnum):
    """The edition (EDITIONS.md, ADR-V2-002). Self-hosted is the owner's personal install."""

    SELF_HOSTED = "self_hosted"
    SAAS = "saas"


class Environment(StrEnum):
    """Where this process runs. Unset means production, the strictest choice."""

    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="JR_",
        env_file=".env",
        secrets_dir=None,
        extra="ignore",
    )

    mode: Mode = Field(
        default=Mode.SELF_HOSTED,
        description="Edition: self_hosted (personal install) or saas (not available yet).",
    )
    instance_id: str = Field(
        default="",
        pattern=r"^([a-z0-9][a-z0-9-]{0,39})?$",
        description="Names a second install on the same machine (e.g. a candidate campaign). "
        "Empty: the owner's install. Used for the auto-start agent's label.",
    )
    taxonomy_packs: str = Field(
        default="",
        description="Extra role taxonomy packs, comma-separated (e.g. hr). Empty: the "
        "released engineering taxonomy only.",
    )
    role_priority_step: float = Field(
        default=0.0,
        ge=0.0,
        le=0.3,
        description="Rank approved role families by their priority: each step down counts "
        "this much less for role alignment (e.g. 0.1). 0: priorities do not affect ranking.",
    )
    require_role_family: bool = Field(
        default=False,
        description="A job whose title maps to none of the taxonomy's role families counts "
        "as an unrelated role (role alignment 0) rather than unknown. For an install whose "
        "targets the taxonomy covers well (e.g. the HR pack). Off: unknown, as before.",
    )
    role_family_gate: bool = Field(
        default=False,
        description="Once role families are approved, a job whose title maps to none of them "
        "is ineligible (hidden from the default lists), and a job search does not store new "
        "postings with such titles. Off: every title is kept and ranked.",
    )
<<<<<<< HEAD
    careers_search_terms: str = Field(
        default="",
        max_length=500,
        description="Comma-separated search terms for careers-site sources that search "
        "rather than list everything (Amazon careers), e.g. 'HR,Recruiter'. Empty: one "
        "unfiltered search, capped.",
    )
    careers_country_codes: str = Field(
        default="",
        max_length=100,
        description="Comma-separated ISO-3 country codes for those searches, e.g. 'IND'. "
        "Empty: any country.",
    )
=======
>>>>>>> 5e2bede51546ab4345697a84a7e60ffed571e60d
    experience_max_years: float | None = Field(
        default=None,
        ge=0,
        le=50,
        description="A job asking for more years of experience than this is ineligible. "
        "Unset: no limit.",
    )
    env: Environment = Field(
        default=Environment.PRODUCTION,
        description="development, test, staging or production. Shown in logs and readiness.",
    )
    database_url: SecretStr = Field(
        default=SecretStr("postgresql+psycopg://jobradar@localhost:5432/jobradar"),
        description="SQLAlchemy URL. Put the password in a secret file in production.",
    )
    user_agent: str = Field(
        default="JobRadar/0.1 (self-hosted personal job search)",
        description="Sent to sources. Generic on purpose: no personal contact details.",
    )
    fetch_timeout_s: float = 60.0
    fetch_max_bytes: int = 20 * 1024 * 1024
    source_concurrency: int = 4
    raw_payload_ttl_days: int = 30
    data_dir: Path = Field(
        default=Path("data"),
        description="Exports and reports are written here (git-ignored, owner-only files).",
    )
    auto_export: bool = True
    fx_daily: bool | None = Field(
        default=None,
        description="Fetch ECB reference rates every working day (free, public). "
        "Unset: on in SaaS, off in the personal edition (`jobradar fx refresh` on demand).",
    )
    match_source: Literal["new", "v1"] = Field(
        default="new",
        description="What job lists rank by: the per-user matching (new, since M3.4d) or the "
        "v1 scores (v1, the way back; then run `jobradar jobs reevaluate`).",
    )
    llm_base_url: str = Field(
        default="http://localhost:11434",
        description="Local Ollama server. From Docker use http://host.docker.internal:11434.",
    )
    llm_model: str = "llama3.1:8b"
    llm_timeout_s: float = 300.0
    llm_enabled: bool = True
    llm_cover_letters: bool = False  # cover letters use the owner's own paragraphs
    llm_allowed_hosts: str = Field(
        default="",
        description="Extra local hostnames for the model server, comma-separated.",
    )
    api_host: str = Field(
        default="127.0.0.1",
        description="The web server listens here. Loopback only unless --allow-remote.",
    )
    api_port: int = Field(default=8765, ge=1, le=65535)
    api_public_origin: str = Field(
        default="",
        description="Extra browser origin allowed for writes (e.g. a Tailscale https URL).",
    )
    trusted_proxies: str = Field(
        default="",
        description="Reverse proxies (IPs or CIDRs, comma-separated) whose X-Forwarded-For "
        "is trusted for the client address. Empty: trust none.",
    )
    cookie_secure: bool | None = Field(
        default=None,
        description="Secure cookies. Default: on, except plain http on this machine.",
    )
    data_key: SecretStr | None = Field(
        default=None,
        description="Base64 32-byte key for secrets at rest. Default: data/secrets/data_key.",
    )
    telegram_api_base: str = Field(
        default="https://api.telegram.org",
        description="Bot API base URL (tests point this at a local stub).",
    )
    telegram_enabled: bool = True
    official_bot_token: SecretStr | None = Field(
        default=None,
        description="SaaS: the official bot's token, from the secret manager (DEC-05.2).",
    )
    telegram_webhook_path: SecretStr | None = Field(
        default=None,
        description="SaaS: secret path part of the bot webhook URL (32+ random characters).",
    )
    telegram_webhook_secret: SecretStr | None = Field(
        default=None,
        description="SaaS: secret_token Telegram sends in X-Telegram-Bot-Api-Secret-Token.",
    )
    apply_browser_channel: str = Field(
        default="chrome",
        description="Browser for apply assist: an installed channel (chrome, msedge), or "
        "empty for Playwright's own Chromium.",
    )
    gmail_api_base: str = Field(
        default="https://gmail.googleapis.com/gmail/v1/users/me",
        description="Gmail REST base URL (tests point this at a local stub).",
    )
    db_container: str = Field(
        default="jobradar-postgres",
        description="Docker container of the database, used for backups when the host "
        "has no PostgreSQL client tools.",
    )
    log_level: str = "INFO"
    log_json: bool = False
    # Brand (PRD-MODE-006, DEC-05.1): names and addresses shown to people, never code.
    brand_name: str = Field(
        default="JobRadar",
        description="Product name in the web app, bot replies, alerts and reports.",
    )
    brand_url: str = Field(default="", description="Public https URL of the product, if any.")
    brand_support_email: str = Field(default="", description="Support address shown to users.")
    brand_bot_username: str = Field(
        default="",
        description="Official Telegram bot username (SaaS). Self-hosted uses the owner's bot.",
    )
    brand_logo_path: Path | None = Field(
        default=None,
        description="PNG, JPEG or WebP logo (max 256 KB). Default: the built-in mark.",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    # The role taxonomy of this install follows its settings (JR_TAXONOMY_PACKS). An
    # unknown pack leaves the released taxonomy in use; `config check` reports it as an
    # error and the server refuses to start.
    try:
        taxonomy.configure(settings.taxonomy_packs)
    except ValueError:
        taxonomy.configure("")
    return settings
