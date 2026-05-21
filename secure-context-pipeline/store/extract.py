"""Text extraction from uploaded documents (P3-T1).

Supports TXT, PDF, and DOCX (challenge R1). PDF/DOCX parsers are imported lazily
so the module (and TXT path) work even if those libraries aren't installed.
"""
from __future__ import annotations

import io
from pathlib import Path


class UnsupportedDocumentError(ValueError):
    """Raised for a file type the store cannot extract text from."""


def extract_text(filename: str, data: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix in ("", ".txt", ".text"):
        return data.decode("utf-8", errors="replace")
    if suffix == ".pdf":
        return _extract_pdf(data)
    if suffix == ".docx":
        return _extract_docx(data)
    raise UnsupportedDocumentError(f"unsupported document type: {suffix or '(none)'}")


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def _extract_docx(data: bytes) -> str:
    from docx import Document

    document = Document(io.BytesIO(data))
    return "\n".join(paragraph.text for paragraph in document.paragraphs)
