"""Configuration checks: self-hosted only warns, SaaS is strict (EDITIONS.md, PRD-MODE-001/002)."""

from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from jobradar.config.settings import Environment, Mode, Settings
from jobradar.config.validation import check_settings, errors

DEPLOYED_SAAS = {
    "mode": Mode.SAAS,
    "env": Environment.PRODUCTION,
    "database_url": SecretStr(
        "postgresql+psycopg://app:pw@db.internal:5432/jobradar?sslmode=require"
    ),
    "api_public_origin": "https://app.example.com",
    "data_key": SecretStr("a" * 44),
    "llm_enabled": False,
    "log_json": True,
}


def _settings(monkeypatch: pytest.MonkeyPatch, **kwargs: object) -> Settings:
    for name in ("JR_MODE", "JR_ENV", "JR_LLM_ENABLED", "JR_LOG_JSON", "JR_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    return Settings(_env_file=None, **kwargs)  # type: ignore[call-arg]


def _settings_names(issues: list) -> set[str]:  # type: ignore[type-arg]
    return {i.setting for i in issues}


# ------------------------------------------------------------------------ defaults


def test_defaults_are_self_hosted_production(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch)
    assert s.mode is Mode.SELF_HOSTED and s.env is Environment.PRODUCTION


def test_default_self_hosted_config_has_no_issues(monkeypatch: pytest.MonkeyPatch) -> None:
    """The owner's Mac runs on defaults: it must stay clean (PRD-MODE-001)."""
    assert check_settings(_settings(monkeypatch)) == []


def test_mode_and_env_come_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JR_MODE", "saas")
    monkeypatch.setenv("JR_ENV", "staging")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.mode is Mode.SAAS and s.env is Environment.STAGING


@pytest.mark.parametrize(("name", "value"), [("JR_MODE", "cloud"), ("JR_ENV", "prod")])
def test_unknown_mode_or_env_is_rejected(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # type: ignore[call-arg]


# --------------------------------------------------------------------- self-hosted


def test_self_hosted_problems_are_only_warnings(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(
        monkeypatch,
        log_level="verbose",
        api_public_origin="https://x.example/path",
        api_host="0.0.0.0",  # noqa: S104
        cookie_secure=False,
    )
    issues = check_settings(s)
    assert _settings_names(issues) == {"log_level", "api_public_origin", "cookie_secure"}
    assert errors(issues) == []


@pytest.mark.parametrize(
    "origin",
    ["https://jobradar.tail1234.ts.net", "https://jobradar.example.com/", "http://10.0.0.5:8765"],
)
def test_valid_public_origins(monkeypatch: pytest.MonkeyPatch, origin: str) -> None:
    assert check_settings(_settings(monkeypatch, api_public_origin=origin)) == []


@pytest.mark.parametrize(
    "origin", ["ftp://x.example", "x.example", "https://u:p@x.example", "https://x.example/?a=1"]
)
def test_invalid_public_origins_warn(monkeypatch: pytest.MonkeyPatch, origin: str) -> None:
    assert _settings_names(check_settings(_settings(monkeypatch, api_public_origin=origin))) == {
        "api_public_origin"
    }


# ----------------------------------------------------------------------------- SaaS


def test_saas_is_refused_until_it_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    issues = check_settings(_settings(monkeypatch, **DEPLOYED_SAAS))
    assert [(i.level, i.setting) for i in issues] == [("error", "mail"), ("error", "mode")]
    assert "V2-2" in issues[1].message and issues[1].env_var == "JR_MODE"
    assert "DEC-06" in issues[0].message  # no email provider approved yet


def test_saas_rejects_personal_edition_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(
        monkeypatch,
        **DEPLOYED_SAAS,
        apply_browser_channel="chrome",
        gmail_api_base="https://gmail.googleapis.com/gmail/v1/users/me",
        llm_base_url="http://localhost:11434",
    )
    names = _settings_names(errors(check_settings(s)))
    assert {"apply_browser_channel", "gmail_api_base", "llm_base_url"} <= names


def test_saas_refuses_llm_without_an_approved_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, **(DEPLOYED_SAAS | {"llm_enabled": True}))
    assert "llm_enabled" in _settings_names(errors(check_settings(s)))


def test_deployed_saas_needs_production_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, mode=Mode.SAAS, env=Environment.PRODUCTION, llm_enabled=False)
    names = _settings_names(errors(check_settings(s)))
    assert {"mode", "database_url", "api_public_origin", "data_key", "mail"} <= names
    assert "log_json" in _settings_names(check_settings(s))


def test_deployed_saas_rejects_loopback_database_and_insecure_cookies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = _settings(
        monkeypatch,
        **(
            DEPLOYED_SAAS
            | {
                "database_url": SecretStr("postgresql+psycopg://app:pw@127.0.0.1:5432/x"),
                "cookie_secure": False,
                "api_public_origin": "http://app.example.com",
            }
        ),
    )
    names = _settings_names(errors(check_settings(s)))
    assert {"database_url", "cookie_secure", "api_public_origin"} <= names


def test_development_saas_skips_deployment_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    s = _settings(monkeypatch, mode=Mode.SAAS, env=Environment.DEVELOPMENT, llm_enabled=False)
    assert _settings_names(check_settings(s)) == {"mode"}


def test_messages_never_contain_secret_values(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "s3cr3t-db-password"
    s = _settings(
        monkeypatch,
        mode=Mode.SAAS,
        database_url=SecretStr(f"postgresql+psycopg://app:{secret}@localhost/x"),
    )
    assert all(secret not in i.message for i in check_settings(s))


def test_env_example_parses_and_is_valid(monkeypatch: pytest.MonkeyPatch) -> None:
    """backend/.env.example is what new developers copy: it must stay correct."""
    from pathlib import Path

    for name in ("JR_MODE", "JR_ENV", "JR_LLM_ENABLED", "JR_LOG_JSON", "JR_DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    example = Path(__file__).resolve().parents[2] / ".env.example"
    s = Settings(_env_file=example)  # type: ignore[call-arg]
    assert s.mode is Mode.SELF_HOSTED and s.env is Environment.DEVELOPMENT
    assert s.api_host == "127.0.0.1" and s.cookie_secure is None
    assert check_settings(s) == []
