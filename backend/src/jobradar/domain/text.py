"""Text helpers: safe HTML-to-text and name/title normalization. No I/O."""

from __future__ import annotations

import html
import re
import unicodedata

from selectolax.lexbor import LexborHTMLParser as HTMLParser

_WS = re.compile(r"[ \t\f\v]+")
_BLANKS = re.compile(r"\n{3,}")
_BLOCK_TAGS = ("p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "tr")

_COMPANY_SUFFIXES = re.compile(
    r"\b(inc|inc\.|llc|l\.l\.c\.|ltd|ltd\.|limited|gmbh|corp|corp\.|corporation|co|co\.|plc|"
    r"pvt|private|technologies|technology|labs|hq|s\.a\.|b\.v\.|ag|oy|ab)\b",
    re.IGNORECASE,
)
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def html_to_text(markup: str | None) -> str:
    """Extract readable text. Scripts, styles and iframes are dropped; nothing is executed.

    Some APIs (Greenhouse) return HTML that is itself HTML-escaped, so unescape first.
    """
    if not markup:
        return ""
    if "&lt;" in markup and "<" not in markup:
        markup = html.unescape(markup)
    tree = HTMLParser(markup)
    for node in tree.css("script, style, iframe, noscript, template, object, embed"):
        node.decompose()
    for tag in _BLOCK_TAGS:
        for node in tree.css(tag):
            node.insert_after("\n")
    body = tree.body or tree.root
    text = body.text(separator="", strip=False) if body is not None else ""
    text = html.unescape(text)
    lines = [_WS.sub(" ", line).strip() for line in text.splitlines()]
    return _BLANKS.sub("\n\n", "\n".join(lines)).strip()


def fold(text: str) -> str:
    """Lowercase, strip accents, collapse whitespace."""
    decomposed = unicodedata.normalize("NFKD", text)
    no_marks = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _WS.sub(" ", no_marks.lower()).strip()


def normalize_company_name(name: str) -> str:
    """Stable key for company matching: 'Stripe, Inc.' -> 'stripe'."""
    folded = fold(name).replace("&", " and ")
    without_suffix = _COMPANY_SUFFIXES.sub(" ", folded)
    key = _NON_ALNUM.sub(" ", without_suffix).strip()
    return key or _NON_ALNUM.sub(" ", folded).strip()


_TITLE_ABBREVIATIONS = {
    "sr": "senior",
    "snr": "senior",
    "jr": "junior",
    "mgr": "manager",
    "eng": "engineer",
    "engg": "engineering",
    "dev": "developer",
    "swe": "software engineer",
    "sde": "software development engineer",
}


def normalize_title(title: str) -> str:
    """'Sr. Backend Eng (Java) - Remote' -> 'senior backend engineer java remote'."""
    words = _NON_ALNUM.sub(" ", fold(title)).split()
    return " ".join(_TITLE_ABBREVIATIONS.get(w, w) for w in words)
