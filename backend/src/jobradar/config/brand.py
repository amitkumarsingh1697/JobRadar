"""The product brand: name, addresses, bot username and logo, all from `JR_BRAND_*`.

PRD-MODE-006 and DEC-05.1: a branding change is configuration, never code. Every place
that shows the product's name to a person (web app, bot replies, alerts, reports) reads
it from here. Internal identifiers (the package, the CLI command, database names, the
launchd label, log keys) are not branding and do not change.

A value that fails its check is not used: the default takes its place and
`jobradar config check` names the setting (a warning in self-hosted mode, an error in
SaaS mode), so a typo can never put markup or a broken link in front of users.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from jobradar.config.settings import Settings

DEFAULT_NAME = "JobRadar"
NAME_MAX = 40
LOGO_MAX_BYTES = 256 * 1024
LOGO_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}
# Magic numbers, so a renamed file of another type is refused.
_LOGO_MAGIC = {
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/webp": (b"RIFF",),
}
_NAME_RE = re.compile(r"[\w .&+'-]+")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
_BOT_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{3,30}[Bb][Oo][Tt]")  # Telegram's rule: ends in "bot"


@dataclass(frozen=True, slots=True)
class Brand:
    name: str = DEFAULT_NAME
    url: str = ""
    support_email: str = ""
    bot_username: str = ""
    logo_path: Path | None = None

    @property
    def logo_type(self) -> str | None:
        return LOGO_TYPES.get(self.logo_path.suffix.lower()) if self.logo_path else None

    def public(self) -> dict[str, str | bool]:
        """What the sign-in page and the app may show, before and after sign-in."""
        return {
            "name": self.name,
            "url": self.url,
            "support_email": self.support_email,
            "bot_username": self.bot_username,
            "has_logo": self.logo_path is not None,
        }


def brand_problems(settings: Settings) -> dict[str, str]:
    """Setting name -> why its value cannot be used. Empty when every value is fine."""
    out: dict[str, str] = {}
    name = settings.brand_name
    if not (0 < len(name.strip()) <= NAME_MAX and _NAME_RE.fullmatch(name.strip())):
        out["brand_name"] = f"must be 1-{NAME_MAX} letters, digits, spaces or . & + ' - (no markup)"
    if settings.brand_url:
        parts = urlsplit(settings.brand_url)
        if parts.scheme != "https" or not parts.hostname or parts.username is not None:
            out["brand_url"] = "must be an https:// URL"
    if settings.brand_support_email and not _EMAIL_RE.fullmatch(settings.brand_support_email):
        out["brand_support_email"] = "must be an email address"
    bot = settings.brand_bot_username.removeprefix("@")
    if bot and not _BOT_RE.fullmatch(bot):
        out["brand_bot_username"] = "must be a Telegram bot username (5-32 chars, ends in bot)"
    if settings.brand_logo_path is not None:
        problem = _logo_problem(settings.brand_logo_path)
        if problem:
            out["brand_logo_path"] = problem
    return out


def brand_from(settings: Settings) -> Brand:
    bad = brand_problems(settings)
    return Brand(
        name=DEFAULT_NAME if "brand_name" in bad else settings.brand_name.strip(),
        url="" if "brand_url" in bad else settings.brand_url.rstrip("/"),
        support_email="" if "brand_support_email" in bad else settings.brand_support_email,
        bot_username=""
        if "brand_bot_username" in bad
        else settings.brand_bot_username.removeprefix("@"),
        logo_path=None if "brand_logo_path" in bad else settings.brand_logo_path,
    )


def _logo_problem(path: Path) -> str | None:
    media = LOGO_TYPES.get(path.suffix.lower())
    if media is None:
        return "must be a .png, .jpg or .webp file (SVG is not accepted: it can carry script)"
    try:
        size = path.stat().st_size
        if not path.is_file():
            return "is not a file"
        if size > LOGO_MAX_BYTES:
            return f"is larger than {LOGO_MAX_BYTES // 1024} KB"
        with path.open("rb") as fh:
            head = fh.read(12)
    except OSError:
        return "cannot be read"
    if not head.startswith(_LOGO_MAGIC[media]) or (media == "image/webp" and head[8:12] != b"WEBP"):
        return "file content does not match its extension"
    return None
