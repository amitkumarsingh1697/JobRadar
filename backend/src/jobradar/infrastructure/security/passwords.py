"""Breached-password check against a bundled list (SECURITY_ARCHITECTURE §3.1, F-6).

No network call and no password stored: the bundled file holds sorted 64-bit SHA-1
prefixes of common leaked passwords of 12+ characters (``tools/build_breached_list.py``).
"""

from __future__ import annotations

import bisect
import gzip
import hashlib
from functools import lru_cache
from pathlib import Path

_FILE = Path(__file__).with_name("breached_sha1.txt.gz")
_PREFIX = 16


@lru_cache(maxsize=1)
def _digests() -> list[str]:
    with gzip.open(_FILE, "rt", encoding="ascii") as fh:
        return fh.read().split()


def is_breached(password: str) -> bool:
    """True when the password (or its lower-case form) is on the bundled list."""
    table = _digests()
    for candidate in {password, password.lower()}:
        digest = hashlib.sha1(candidate.encode()).hexdigest()[:_PREFIX]  # noqa: S324 (lookup key, not a hash of record)
        i = bisect.bisect_left(table, digest)
        if i < len(table) and table[i] == digest:
            return True
    return False
