"""Extracts text, headings and page numbers from PDF and Word files."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .models import Block, ExtractedDocument, ExtractionError, Issue, UnsupportedFileType
from .pdf import extract_pdf
from .word import extract_docx

try:
    __version__ = version("doc_extract")
except PackageNotFoundError:  # running from a source checkout that is not installed
    __version__ = "unknown"

__all__ = [
    "Block",
    "ExtractedDocument",
    "ExtractionError",
    "Issue",
    "UnsupportedFileType",
    "__version__",
    "extract",
]


def extract(path: str | Path) -> ExtractedDocument:
    """Reads a .pdf or .docx file and returns its blocks in reading order."""
    p = Path(path)
    if not p.is_file():
        raise ExtractionError(f"No such file: {p}")
    suffix = p.suffix.lower()
    if suffix == ".pdf":
        return extract_pdf(p)
    if suffix == ".docx":
        return extract_docx(p)
    if suffix == ".doc":
        raise UnsupportedFileType(
            f"{p.name}: the old .doc format is not supported. Save it as .docx first."
        )
    raise UnsupportedFileType(f"{p.name}: only .pdf and .docx files are supported.")
