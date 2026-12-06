"""What extraction returns, and the errors it can raise."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ExtractionError(Exception):
    """The file could not be read: corrupt, encrypted, or not readable by Docling."""


class UnsupportedFileType(ExtractionError):
    """The file extension is not one this package reads."""


class DeviceError(ExtractionError):
    """The device setting cannot be met. The message says what was asked for and what was found."""

    def __init__(self, asked: str, found: str) -> None:
        self.asked = asked
        self.found = found
        super().__init__(
            f"The device setting asks for {asked}, but {found}. "
            "Fix the GPU, or set the device to cpu on purpose. "
            "Extraction does not fall back to CPU by itself."
        )


@dataclass(frozen=True)
class PageGrades:
    """Docling's confidence scores for one page. A score is None when Docling did not give one."""

    page: int
    layout_score: float | None
    ocr_score: float | None
    parse_score: float | None
    table_score: float | None
    #: Docling's own grade names: poor, fair, good, excellent (or unspecified).
    mean_grade: str
    low_grade: str


@dataclass(frozen=True)
class ExtractionResult:
    """One extracted file: Docling's structured document and the record of how it was made."""

    path: str
    file_type: str
    #: The DoclingDocument. Tables, headings, reading order and page numbers are all in it.
    document: Any = field(repr=False)
    #: One entry per page. Empty for file types that Docling does not grade (Word, PowerPoint).
    pages: tuple[PageGrades, ...]
    #: "success" or "partial_success". A file that fails outright raises ExtractionError.
    status: str
    #: Messages Docling gave for a partial result. Empty when the status is success.
    warnings: tuple[str, ...]
    #: The extractor name and version, the Docling version, the device and the settings used.
    record: dict[str, Any]

    @property
    def graded(self) -> bool:
        """True when Docling gave page grades for this file."""
        return bool(self.pages)

    def markdown(self) -> str:
        """The document as Markdown. Useful for a quick look, not for chunking."""
        return str(self.document.export_to_markdown())

    def to_dict(self, *, include_document: bool = False) -> dict[str, Any]:
        """Plain data for JSON. The full Docling document is included only when asked for."""
        data: dict[str, Any] = {
            "path": self.path,
            "file_type": self.file_type,
            "status": self.status,
            "warnings": list(self.warnings),
            "pages": [
                {
                    "page": p.page,
                    "layout_score": p.layout_score,
                    "ocr_score": p.ocr_score,
                    "parse_score": p.parse_score,
                    "table_score": p.table_score,
                    "mean_grade": p.mean_grade,
                    "low_grade": p.low_grade,
                }
                for p in self.pages
            ],
            "record": self.record,
        }
        if include_document:
            data["document"] = self.document.export_to_dict()
        return data
