"""Build the bundled breached-password list (SECURITY_ARCHITECTURE §3.1, AUTH review F-6).

Input: plain-text password lists, one per line (we use SecLists, MIT licence:
Passwords/Common-Credentials/100k-most-used-passwords-NCSC.txt and
xato-net-10-million-passwords-1000000.txt). Only passwords the policy would otherwise
accept (12+ characters) are kept. The output stores no password: each line is the first
16 hex digits (64 bits) of a SHA-1, sorted, gzip-compressed.

    python3 tools/build_breached_list.py OUT.gz LIST [LIST ...]
"""

from __future__ import annotations

import gzip
import hashlib
import sys
from pathlib import Path

MIN_LENGTH = 12
PREFIX = 16


def main(out: str, *sources: str) -> None:
    digests: set[str] = set()
    for source in sources:
        for line in Path(source).read_text(encoding="utf-8", errors="ignore").splitlines():
            password = line.rstrip("\r")
            if len(password) >= MIN_LENGTH:
                digests.add(hashlib.sha1(password.encode()).hexdigest()[:PREFIX])  # noqa: S324
    body = "\n".join(sorted(digests)) + "\n"
    with gzip.GzipFile(out, "wb", mtime=0) as fh:  # reproducible bytes
        fh.write(body.encode("ascii"))
    print(f"{len(digests)} entries -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
