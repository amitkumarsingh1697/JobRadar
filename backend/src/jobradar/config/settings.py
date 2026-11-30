"""Typed configuration. Values come from environment variables (JR_*) or secret files.

Secrets are never given defaults and never logged. Phase 1 needs only the database URL.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="JR_",
        env_file=".env",
        secrets_dir=None,
        extra="ignore",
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
    log_level: str = "INFO"
    log_json: bool = False


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
