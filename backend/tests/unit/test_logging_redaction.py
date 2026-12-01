import logging

import pytest

from jobradar.observability.logging import _RedactingFilter, redact, redaction_processor


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        (
            "GET https://api.telegram.org/bot123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsawQ/getMe",
            "AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsawQ",
        ),
        ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig", "eyJhbGciOiJIUzI1NiJ9"),
        ("https://api.adzuna.com/v1?app_key=abc123secret&what=java", "abc123secret"),
        ("postgresql://jobradar:hunter2@db/jobradar", "hunter2"),
        ("key sk-ant-REDACTME0123456789abcdef", "sk-ant-REDACTME0123456789abcdef"),
        ("contact owner@example.com", "owner@example.com"),
        ("call +91 98765 43210 now", "98765 43210"),
    ],
)
def test_redact_removes_secrets(text: str, secret: str) -> None:
    assert secret not in redact(text)


def test_redact_keeps_ordinary_text() -> None:
    assert redact("Fetched 42 jobs from greenhouse in 1200 ms") == (
        "Fetched 42 jobs from greenhouse in 1200 ms"
    )


def test_structlog_processor_masks_sensitive_keys_and_nested_values() -> None:
    event = {"event": "x", "password": "p", "nested": {"url": "https://a/?token=zzz"}, "n": 3}
    out = redaction_processor(None, "info", event)
    assert out["password"] == "[REDACTED]"
    assert "zzz" not in out["nested"]["url"]
    assert out["n"] == 3


def test_stdlib_filter_redacts_httpx_style_messages() -> None:
    record = logging.LogRecord(
        "httpx",
        logging.INFO,
        __file__,
        1,
        "HTTP Request: GET %s",
        ("https://api.telegram.org/bot1234567:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef123/x",),
        None,
    )
    _RedactingFilter().filter(record)
    assert "ABCDEFGHIJ" not in record.getMessage()


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("Authorization failed for ya29.a0AfB_byC-synthetic-access", "a0AfB_byC"),
        ("refresh 1//0gSynthetic-refresh_token-value", "0gSynthetic"),
        ("client GOCSPX-synthetic-secret-000 rejected", "synthetic-secret"),
        ("callback /?state=s&code=4/0AeanS-synthetic-code&scope=x", "AeanS"),
        ("POST body access_token=abc123def456&x=1", "abc123def456"),
        ("refresh_token=zzz-yyy-xxx", "zzz-yyy"),
        ("pg_restore: connection to postgresql://jr:hunter2@db/jobradar failed", "hunter2"),
    ],
)
def test_google_oauth_secrets_are_redacted(text: str, secret: str) -> None:
    assert secret not in redact(text)


def test_sensitive_oauth_keys_are_masked_whole() -> None:
    event = {"event": "x", "refresh_token": "anything", "client_secret": "s", "data_key": "k"}
    out = redaction_processor(None, "info", event)
    assert {out["refresh_token"], out["client_secret"], out["data_key"]} == {"[REDACTED]"}


def test_ordinary_text_is_left_alone() -> None:
    text = "Run 4/12 finished: 1//2 sources ok, error code 502"
    assert redact(text) == text
