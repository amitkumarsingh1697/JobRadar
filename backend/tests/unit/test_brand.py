"""Brand configuration (PRD-MODE-006, TC-MODE-07): values, checks and safe fallbacks."""

from __future__ import annotations

from pathlib import Path

import pytest

from jobradar.config.brand import DEFAULT_NAME, LOGO_MAX_BYTES, brand_from, brand_problems
from jobradar.config.settings import Mode, Settings
from jobradar.config.validation import check_settings

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def _s(**kw: object) -> Settings:
    return Settings(**kw)  # type: ignore[arg-type]


def test_defaults_are_jobradar_with_nothing_else() -> None:
    b = brand_from(_s())
    assert (b.name, b.url, b.support_email, b.bot_username, b.logo_path) == (
        DEFAULT_NAME,
        "",
        "",
        "",
        None,
    )
    assert brand_problems(_s()) == {}


def test_every_brand_value_comes_from_settings(tmp_path: Path) -> None:
    logo = tmp_path / "logo.png"
    logo.write_bytes(PNG)
    b = brand_from(
        _s(
            brand_name="Hire Lens",
            brand_url="https://hirelens.example/",
            brand_support_email="help@hirelens.example",
            brand_bot_username="@HireLensBot",
            brand_logo_path=logo,
        )
    )
    assert b.name == "Hire Lens"
    assert b.url == "https://hirelens.example"
    assert b.support_email == "help@hirelens.example"
    assert b.bot_username == "HireLensBot"
    assert b.logo_type == "image/png"
    assert b.public() == {
        "name": "Hire Lens",
        "url": "https://hirelens.example",
        "support_email": "help@hirelens.example",
        "bot_username": "HireLensBot",
        "has_logo": True,
    }


def test_brand_reads_jr_brand_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JR_BRAND_NAME", "Hire Lens")
    monkeypatch.setenv("JR_BRAND_SUPPORT_EMAIL", "help@hirelens.example")
    b = brand_from(Settings(_env_file=None))  # type: ignore[call-arg]
    assert (b.name, b.support_email) == ("Hire Lens", "help@hirelens.example")


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("brand_name", "<script>x</script>"),
        ("brand_name", ""),
        ("brand_name", "   "),
        ("brand_name", "x" * 41),
        ("brand_url", "http://plain.example"),
        ("brand_url", "javascript:alert(1)"),
        ("brand_url", "https://user@host.example"),
        ("brand_support_email", "not-an-email"),
        ("brand_bot_username", "NoSuffix"),
        ("brand_bot_username", "a_bot"),
        ("brand_bot_username", "bad name bot"),
    ],
)
def test_invalid_values_fall_back_and_are_reported(setting: str, value: str) -> None:
    s = _s(**{setting: value})
    assert setting in brand_problems(s)
    default = brand_from(_s())
    assert getattr(brand_from(s), setting.removeprefix("brand_")) == getattr(
        default, setting.removeprefix("brand_")
    )


def test_bad_brand_is_a_warning_when_self_hosted_and_an_error_in_saas() -> None:
    hosted = [
        i
        for i in check_settings(_s(mode=Mode.SELF_HOSTED, brand_name="<b>"))
        if i.setting == "brand_name"
    ]
    assert [i.level for i in hosted] == ["warning"]
    assert hosted[0].env_var == "JR_BRAND_NAME"
    saas = [
        i
        for i in check_settings(_s(mode=Mode.SAAS, brand_name="<b>", llm_enabled=False))
        if i.setting == "brand_name"
    ]
    assert [i.level for i in saas] == ["error"]


@pytest.mark.parametrize(
    ("name", "content", "problem"),
    [
        ("logo.svg", b"<svg/>", "SVG is not accepted"),
        ("logo.png", b"GIF89a", "does not match"),
        ("logo.webp", b"RIFF\0\0\0\0WAVE", "does not match"),
        ("logo.png", b"\x89PNG\r\n\x1a\n" + b"\0" * LOGO_MAX_BYTES, "larger than"),
    ],
)
def test_logo_must_be_a_small_raster_image(
    tmp_path: Path, name: str, content: bytes, problem: str
) -> None:
    path = tmp_path / name
    path.write_bytes(content)
    s = _s(brand_logo_path=path)
    assert problem in brand_problems(s)["brand_logo_path"]
    assert brand_from(s).logo_path is None


def test_missing_logo_file_is_reported(tmp_path: Path) -> None:
    s = _s(brand_logo_path=tmp_path / "absent.png")
    assert brand_problems(s)["brand_logo_path"] == "cannot be read"


def test_webp_and_jpeg_logos_are_accepted(tmp_path: Path) -> None:
    webp = tmp_path / "l.webp"
    webp.write_bytes(b"RIFF\0\0\0\0WEBPVP8 ")
    jpg = tmp_path / "l.jpg"
    jpg.write_bytes(b"\xff\xd8\xff\xe0" + b"\0" * 8)
    assert brand_from(_s(brand_logo_path=webp)).logo_type == "image/webp"
    assert brand_from(_s(brand_logo_path=jpg)).logo_type == "image/jpeg"
