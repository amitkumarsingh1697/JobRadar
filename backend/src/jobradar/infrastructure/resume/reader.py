"""Validate an uploaded resume and read its text (RESUME_INTELLIGENCE §2, TC-RES-*).

* The type comes from the bytes (PDF, DOCX or UTF-8 text); the declared name and MIME
  type are ignored.
* DOCX: zip bombs, macros and external relationships are refused before python-docx
  opens it; nothing referenced by the document is ever fetched.
* PDF: read with pypdf in a separate process with CPU, memory and time limits, so a
  hostile file can only fail its own read. Encrypted PDFs and PDFs over 10 pages are
  refused; scripts and attachments are never run.
* A file that yields under 300 characters is ``no_text`` (scanned images; OCR later).
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import zipfile
from dataclasses import dataclass

import docx  # python-docx

MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 10
MAX_ZIP_ENTRIES = 1000
MAX_UNCOMPRESSED = 50 * 1024 * 1024
MAX_RATIO = 100
MIN_TEXT_CHARS = 300
PDF_TIMEOUT_S = 30
PDF_CPU_S = 30
PDF_MEMORY = 512 * 1024 * 1024

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT = "text/plain"


class ResumeRejected(Exception):
    """The file cannot be used. ``reason`` is a stable code (DATA_MODEL `resume`)."""

    def __init__(self, reason: str, message: str) -> None:
        super().__init__(message)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class ResumeText:
    mime_type: str
    text: str
    page_count: int | None


def sniff(data: bytes) -> str:
    """The real type of the bytes, or raise ``bad_type``."""
    if data.startswith(b"%PDF-"):
        return PDF
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" in z.namelist():
                    return DOCX
        except zipfile.BadZipFile:
            pass
        raise ResumeRejected("bad_type", "Only PDF, Word (.docx) and plain text files work.")
    if b"\x00" not in data[:4096]:
        try:
            data.decode("utf-8")
            return TEXT
        except UnicodeDecodeError:
            pass
    raise ResumeRejected("bad_type", "Only PDF, Word (.docx) and plain text files work.")


def read(data: bytes) -> ResumeText:
    """Validate and read a resume. Raises :class:`ResumeRejected`."""
    if len(data) > MAX_BYTES:
        raise ResumeRejected("too_large", "The file is larger than 5 MB.")
    if not data:
        raise ResumeRejected("no_text", "The file is empty.")
    kind = sniff(data)
    if kind == PDF:
        text, pages = _pdf(data)
    elif kind == DOCX:
        text, pages = _docx(data), None
    else:
        text, pages = data.decode("utf-8").lstrip("﻿"), None
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    if len(text.strip()) < MIN_TEXT_CHARS:
        raise ResumeRejected(
            "no_text",
            "Too little text could be read. A scanned PDF is an image: upload the Word "
            "file or a PDF saved from it instead.",
        )
    return ResumeText(kind, text, pages)


# --------------------------------------------------------------------------- DOCX


def _docx(data: bytes) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ResumeRejected("bad_type", "The Word file is damaged.") from exc
    with z:
        infos = z.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ResumeRejected("unsafe_document", "The Word file has too many parts.")
        total = sum(i.file_size for i in infos)
        packed = sum(i.compress_size for i in infos) or 1
        if total > MAX_UNCOMPRESSED or total / packed > MAX_RATIO:
            raise ResumeRejected("unsafe_document", "The Word file expands too much.")
        names = {i.filename.lower() for i in infos}
        if any(n.endswith("vbaproject.bin") for n in names):
            raise ResumeRejected("unsafe_document", "Word files with macros are not accepted.")
        for info in infos:
            if info.filename.lower().endswith(".rels"):
                rels = z.read(info)
                if b'TargetMode="External"' in rels and (
                    b"attachedTemplate" in rels or b"/oleObject" in rels or b"/frame" in rels
                ):
                    raise ResumeRejected(
                        "unsafe_document", "The Word file links to outside content."
                    )
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise ResumeRejected("bad_type", "The Word file could not be read.") from exc
    lines: list[str] = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            cells: list[str] = []
            for cell in row.cells:
                if cell.text not in cells:
                    cells.append(cell.text)
            lines.extend(cells)
    return "\n".join(lines)


# --------------------------------------------------------------------------- PDF


def _limits() -> None:  # pragma: no cover - runs in the child process
    import resource  # noqa: PLC0415 - POSIX only, and only in the child

    resource.setrlimit(resource.RLIMIT_CPU, (PDF_CPU_S, PDF_CPU_S))
    # macOS does not enforce RLIMIT_AS; the CPU limit and the timeout still apply.
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_AS, (PDF_MEMORY, PDF_MEMORY))


def _pdf(data: bytes) -> tuple[str, int]:
    try:
        done = subprocess.run(
            [sys.executable, "-I", "-m", "jobradar.infrastructure.resume.pdf_worker"],
            input=data,
            capture_output=True,
            timeout=PDF_TIMEOUT_S,
            preexec_fn=_limits if os.name == "posix" else None,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ResumeRejected("parse_timeout", "The PDF took too long to read.") from exc
    try:
        result = json.loads(done.stdout.decode("utf-8") or "{}")
    except ValueError:
        result = {}
    error = result.get("error")
    if done.returncode != 0 or error or "text" not in result:
        if error == "encrypted":
            raise ResumeRejected("encrypted_pdf", "Password-protected PDFs can't be read.")
        if error == "too_many_pages":
            raise ResumeRejected("too_many_pages", "The PDF has more than 10 pages.")
        raise ResumeRejected("bad_type", "The PDF could not be read.")
    return str(result["text"]), int(result["pages"])
