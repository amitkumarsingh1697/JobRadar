"""URL canonicalization and ATS board detection. No I/O."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Query parameters that never identify a job (tracking/referral noise).
_TRACKING_PARAMS = re.compile(
    r"^(utm_.*|ref|referrer|source|src|gh_src|lever-source|lever-origin|"
    r"fbclid|gclid|mc_cid|mc_eid|trk|trackingid|_hsenc|_hsmi|ashby_jid_src)$",
    re.IGNORECASE,
)


def canonical_url(url: str) -> str:
    """Canonical form used for cross-source dedupe.

    Lowercases scheme and host, removes the fragment, default ports, tracking parameters
    and a trailing slash, and sorts the remaining query parameters. Job-identifying
    parameters such as ``gh_jid`` are kept.
    """
    parts = urlsplit(url.strip())
    scheme = (parts.scheme or "https").lower()
    if scheme == "http":
        scheme = "https"  # the same posting is often linked both ways
    host = (parts.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    port = parts.port
    netloc = host if port in (None, 80, 443) else f"{host}:{port}"
    path = re.sub(r"/{2,}", "/", parts.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")
    query = sorted(
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=False)
        if not _TRACKING_PARAMS.match(k)
    )
    return urlunsplit((scheme, netloc, path, urlencode(query), ""))


def url_hash(url: str) -> str:
    return hashlib.sha256(canonical_url(url).encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class AtsBoard:
    ats: str
    board_token: str
    fetchable: bool  # False for ATSs JobRadar may not fetch (SOURCE_FEASIBILITY.md)


_ATS_PATTERNS: list[tuple[str, re.Pattern[str], bool]] = [
    ("greenhouse", re.compile(r"^(?:job-)?boards(?:-api)?\.greenhouse\.io$"), True),
    ("lever", re.compile(r"^jobs\.(?:eu\.)?lever\.co$"), True),
    ("ashby", re.compile(r"^jobs\.ashbyhq\.com$"), True),
    ("workable", re.compile(r"^apply\.workable\.com$"), True),
    ("smartrecruiters", re.compile(r"^(?:jobs|careers)\.smartrecruiters\.com$"), False),
]
_WORKDAY = re.compile(r"^(?P<tenant>[a-z0-9-]+)\.wd\d+\.myworkdayjobs\.com$")
_GH_API_PATH = re.compile(r"^/v1/boards/(?P<token>[^/]+)")


def detect_ats(url: str) -> AtsBoard | None:
    """Recognize a public ATS board from a job or careers URL.

    Returns the ATS and board token so company discovery can propose the board.
    Workday and SmartRecruiters are recognized but marked not fetchable.
    """
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    segments = [s for s in parts.path.split("/") if s]
    query = dict(parse_qsl(parts.query))

    if host == "boards-api.greenhouse.io":
        match = _GH_API_PATH.match(parts.path)
        return AtsBoard("greenhouse", match.group("token").lower(), True) if match else None
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io"} and query.get("for"):
        return AtsBoard("greenhouse", query["for"].lower(), True)
    for ats, pattern, fetchable in _ATS_PATTERNS:
        if pattern.match(host) and segments:
            token = segments[0]
            if ats == "greenhouse" and token == "embed":  # noqa: S105 - URL segment, not a secret
                return None
            return AtsBoard(ats, token.lower(), fetchable)
    workday = _WORKDAY.match(host)
    if workday:
        return AtsBoard("workday", workday.group("tenant"), False)
    return None
