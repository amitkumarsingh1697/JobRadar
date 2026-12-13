"""Evidence about who may take a remote job whose posting names no country or region.

JR-P1-01: most "Needs review" jobs were remote roles that never say where the person
must live. The geo parser (``geo.remote_scope``) only reads explicit statements such
as "remote, US only". This module reads the softer signals around them:

* region lock (negative): US-only benefits and paperwork (401(k), W-2, US work
  authorisation, US citizenship or clearance, US state pay-transparency notices),
  and the same for a few other countries;
* open to India (positive): India, IST, INR or rupee pay, APAC hiring, "remote from
  anywhere in India".

One negative category alone is not proof (a global company can mention its US 401(k)),
so it only adds a note; two or more independent categories with no positive signal
make the job a region-locked one. Any positive signal wins over the negatives.

Pure: text in, signals out. No I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Each negative category is independent evidence the job is for one country's residents.
_NEGATIVE: dict[str, re.Pattern[str]] = {
    "us_benefits": re.compile(
        r"\b401\s?\(?k\)?|\bW-?2\b(?!\s*\d)|\bHSA\b|\bFSA\b|\bmedical,?\s+dental,?\s+(?:and\s+)?vision\b"
        r"|\bPTO\b[^.\n]{0,60}\b(?:federal|US)\s+holidays\b",
        re.I,
    ),
    "us_authorization": re.compile(
        r"\b(?:authori[sz]ed|eligible|legally\s+able)\s+to\s+work\s+in\s+the\s+(?:US|U\.S\.|United\s+States)"
        r"|\bUS\s+work\s+authori[sz]ation\b|\bE-?Verify\b|\bUS\s+(?:citizen(?:ship)?|person)\b"
        r"|\bsecurity\s+clearance\b|\bITAR\b|\bgreen\s+card\b",
        re.I,
    ),
    "us_pay_law": re.compile(
        r"\b(?:Colorado|California|New\s+York(?:\s+City)?|NYC|Washington(?:\s+State)?|Illinois)\b"
        r"[^.\n]{0,80}\b(?:pay|salary|compensation)\s+(?:range|transparency|disclosure)"
        r"|\bpay\s+transparency\s+(?:law|act)\b|\bEqual\s+Pay\s+for\s+Equal\s+Work\s+Act\b",
        re.I,
    ),
    "us_timezone_only": re.compile(
        r"\b(?:must|required\s+to|need\s+to)\s+(?:work|be\s+available|overlap)[^.\n]{0,40}"
        r"\b(?:EST|PST|CST|ET|PT|CT|Eastern|Pacific|Central)\b",
        re.I,
    ),
    "uk_eu_paperwork": re.compile(
        r"\bright\s+to\s+work\s+in\s+the\s+(?:UK|EU|European\s+Union)\b"
        r"|\b(?:UK|EU)\s+work\s+permit\b|\bnational\s+insurance\b|\bpension\s+auto-?enrol",
        re.I,
    ),
    "canada_paperwork": re.compile(
        r"\b(?:authori[sz]ed|eligible|legally\s+entitled)\s+to\s+work\s+in\s+Canada\b", re.I
    ),
}

_POSITIVE: dict[str, re.Pattern[str]] = {
    "india": re.compile(
        r"\bremote[^.\n]{0,40}\bindia\b|\bindia\b[^.\n]{0,40}\bremote\b"
        r"|\b(?:based|located|living|residing)\s+in\s+india\b|\banywhere\s+in\s+india\b"
        r"|\b(?:hire|hiring)\s+(?:in|from|across)\s+india\b",
        re.I,
    ),
    "ist": re.compile(r"\bIST\b|\bIndia(?:n)?\s+Standard\s+Time\b|\bUTC\s?\+\s?5:?30\b", re.I),
    "inr": re.compile(r"₹|\bINR\b|\b(?:lakhs?|LPA|crores?)\b", re.I),
    "apac": re.compile(
        r"\b(?:remote|hiring|based)[^.\n]{0,30}\b(?:APAC|Asia[- ]Pacific|Asia)\b"
        r"|\b(?:APAC|Asia[- ]Pacific)\b[^.\n]{0,30}\bremote\b",
        re.I,
    ),
}

# Which country (or group) each negative category locks the job to.
LOCKS_TO: dict[str, frozenset[str]] = {
    "us_benefits": frozenset({"US"}),
    "us_authorization": frozenset({"US"}),
    "us_pay_law": frozenset({"US"}),
    "us_timezone_only": frozenset({"US", "CA"}),
    "uk_eu_paperwork": frozenset({"GB", "EU"}),
    "canada_paperwork": frozenset({"CA"}),
}
LABEL: dict[str, str] = {
    "us_benefits": "US benefits such as 401(k) or W-2",
    "us_authorization": "US work authorisation or clearance",
    "us_pay_law": "a US state pay-range notice",
    "us_timezone_only": "US working hours required",
    "uk_eu_paperwork": "UK or EU right to work",
    "canada_paperwork": "Canadian work authorisation",
    "india": "mentions India",
    "ist": "Indian time zone",
    "inr": "pay in rupees",
    "apac": "hires in Asia-Pacific",
}

# Positive signals are about India only.
OPEN_TO = "IN"

# A negative signal inside an equal-opportunity or legal boilerplate paragraph about the
# company's US entity is still a signal; the threshold of two categories absorbs that.
LOCK_THRESHOLD = 2


@dataclass(frozen=True, slots=True)
class RemoteEvidence:
    negative: tuple[str, ...]  # categories found, sorted
    positive: tuple[str, ...]

    @property
    def verdict(self) -> str:
        """``open`` (India signal), ``locked`` (two or more region-lock categories and no
        India signal), ``hint`` (one region-lock category), or ``none``."""
        if self.positive:
            return "open"
        if len(self.negative) >= LOCK_THRESHOLD:
            return "locked"
        return "hint" if self.negative else "none"

    def for_home(self, country: str, eu_member: bool = False) -> str:
        """The verdict for someone living in ``country``: signals that lock the job to
        that same country (a US resident reading "401(k)") do not count against it."""
        home = {country} | ({"EU"} if eu_member else set())
        if country == OPEN_TO and self.positive:
            return "open"
        against = [k for k in self.negative if not (LOCKS_TO.get(k, frozenset()) & home)]
        if len(against) >= LOCK_THRESHOLD:
            return "locked"
        return "hint" if against else "none"

    def to_json(self) -> dict[str, list[str]]:
        return {"negative": list(self.negative), "positive": list(self.positive)}


def remote_evidence(*texts: str | None) -> RemoteEvidence:
    """Signals found in the title, location line and description of one posting."""
    body = "\n".join(t for t in texts if t)
    negative = tuple(sorted(k for k, rx in _NEGATIVE.items() if rx.search(body)))
    positive = tuple(sorted(k for k, rx in _POSITIVE.items() if rx.search(body)))
    return RemoteEvidence(negative, positive)
