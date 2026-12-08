"""Child process: read PDF bytes from stdin, print {"text", "pages"} or {"error"} as JSON.

Run by ``reader._pdf`` with CPU, memory and time limits. pypdf never runs scripts or
opens attachments; it only reads text.
"""

from __future__ import annotations

import io
import json
import sys

from pypdf import PdfReader
from pypdf.errors import PdfReadError

MAX_PAGES = 10


def main() -> int:
    data = sys.stdin.buffer.read()
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            print(json.dumps({"error": "encrypted"}))
            return 0
        pages = len(reader.pages)
        if pages > MAX_PAGES:
            print(json.dumps({"error": "too_many_pages"}))
            return 0
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
    except (PdfReadError, ValueError, KeyError, TypeError, OSError):
        print(json.dumps({"error": "unreadable"}))
        return 0
    print(json.dumps({"text": text, "pages": pages}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
