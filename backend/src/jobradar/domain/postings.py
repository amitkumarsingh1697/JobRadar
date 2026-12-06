"""Labels for other postings shown next to a grouped job.

Interim (DEC-10.10). The v1 list groups jobs by company and title only, so the
postings folded together may be separate openings in different places. These
helpers only describe where each posting is listed; they never decide that two
postings are the same opening. The final duplicate detection is EB-074 (V2-4).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

PLACE_MAX = 80
REMOTE = "Remote"
NOT_STATED = "Location not stated"


def posting_place(locations: Sequence[str], remote_type: str) -> str:
    """One short label for where a posting is listed. Remote and unknown are explicit."""
    locs = [loc.strip() for loc in locations if loc and loc.strip()]
    if locs:
        text = " / ".join(locs[:2]) + (f" +{len(locs) - 2}" if len(locs) > 2 else "")
        if remote_type == "remote":
            text = f"{REMOTE} ({text})"
    elif remote_type == "remote":
        text = REMOTE
    else:
        text = NOT_STATED
    return text if len(text) <= PLACE_MAX else text[: PLACE_MAX - 1].rstrip() + "…"


def places_summary(
    places: Iterable[str],
    total: int | None = None,
    max_places: int = 3,
    max_len: int | None = None,
) -> str:
    """Compact "Berlin, London ×2, Remote, +1 more" summary, in first-seen order.

    Postings in the same place are counted (×2), never dropped. ``total`` is the full
    number of postings when ``places`` was capped, so the remainder is still counted.
    With ``max_len``, places move into the "+N more" count instead of being cut off.
    The summary never replaces the per-posting list.
    """
    counts: dict[str, int] = {}
    seen = 0
    for place in places:
        counts[place] = counts.get(place, 0) + 1
        seen += 1
    if not counts:
        return ""
    everything = max(total or 0, seen)
    shown = list(counts.items())[:max_places]
    while True:
        parts = [p if n == 1 else f"{p} ×{n}" for p, n in shown]
        rest = everything - sum(n for _, n in shown)
        if rest > 0:
            parts.append(f"+{rest} more")
        text = ", ".join(parts)
        if max_len is None or len(text) <= max_len or len(shown) == 1:
            break
        shown = shown[:-1]
    if max_len is not None and len(text) > max_len:
        tail = f", +{rest} more" if rest > 0 else ""
        head = text[: len(text) - len(tail)]
        keep = max(1, max_len - len(tail) - 1)
        text = head[:keep].rstrip() + "…" + tail
    return text
