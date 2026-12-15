"""Reads PDF, Word, PowerPoint, image and HTML files with Docling, the only extractor."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("doc_extract")
except PackageNotFoundError:  # running from a source checkout that is not installed
    __version__ = "unknown"

from .models import (
    DeviceError,
    ExtractionError,
    ExtractionResult,
    PageGrades,
    PictureDescription,
    UnsupportedFileType,
)
from .reader import extract
from .settings import Settings
from .web import clean_html, extract_html

__all__ = [
    "DeviceError",
    "ExtractionError",
    "ExtractionResult",
    "PageGrades",
    "PictureDescription",
    "Settings",
    "UnsupportedFileType",
    "__version__",
    "clean_html",
    "extract",
    "extract_html",
]
