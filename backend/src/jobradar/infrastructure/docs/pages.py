"""Optional page-count check with LibreOffice (headless, no network, our own DOCX only).

If LibreOffice is not installed the result is "not checked", never "passed".
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

_PAGE = re.compile(rb"/Type\s*/Page(?!s)")


def page_count(docx: Path, timeout_s: float = 90.0) -> int | None:
    binary = shutil.which("soffice") or shutil.which("libreoffice")
    if binary is None:
        return None
    with tempfile.TemporaryDirectory(prefix="jr-pages-") as tmp:
        profile = Path(tmp) / "profile"
        argv = [
            binary,
            f"-env:UserInstallation=file://{profile}",
            "--headless",
            "--norestore",
            "--convert-to",
            "pdf",
            "--outdir",
            tmp,
            str(docx),
        ]
        try:
            subprocess.run(  # noqa: S603
                argv, check=True, capture_output=True, timeout=timeout_s
            )
        except (subprocess.SubprocessError, OSError):
            return None
        pdf = Path(tmp) / (docx.stem + ".pdf")
        if not pdf.exists():
            return None
        return len(_PAGE.findall(pdf.read_bytes())) or None
