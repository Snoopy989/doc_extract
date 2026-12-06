"""Reads PDF, Word, PowerPoint and image files with Docling, the only extractor."""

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
    UnsupportedFileType,
)
from .reader import extract
from .settings import Settings

__all__ = [
    "DeviceError",
    "ExtractionError",
    "ExtractionResult",
    "PageGrades",
    "Settings",
    "UnsupportedFileType",
    "__version__",
    "extract",
]
