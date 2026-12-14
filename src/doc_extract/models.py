"""What extraction returns, and the errors it can raise."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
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
class PageAttempt:
    """One try at reading a page: which rung of the retry ladder, and what it scored."""

    #: 0 is the first try with the base settings, 1 is the first rung of the ladder, and so on.
    attempt: int
    rung: str
    #: The settings of the rung, as plain values.
    settings: dict[str, Any]
    layout_score: float | None = None
    ocr_score: float | None = None
    parse_score: float | None = None
    table_score: float | None = None
    mean_grade: str | None = None
    low_grade: str | None = None
    #: The one number the ladder compared. None when Docling gave no scores.
    score: float | None = None
    #: True for the try whose result was kept.
    kept: bool = False
    #: Set when the try failed, for example "out of memory". It has no scores then.
    error: str | None = None


@dataclass(frozen=True)
class PageGrades:
    """Docling's confidence scores for one page. A score is None when Docling did not give one.

    The scores and grades are those of the kept try.
    """

    page: int
    layout_score: float | None
    ocr_score: float | None
    parse_score: float | None
    table_score: float | None
    #: Docling's own grade names: poor, fair, good, excellent (or unspecified).
    mean_grade: str
    low_grade: str
    #: The number the ladder compared: the mean of the scores above that exist.
    score: float | None = None
    #: Still poor after the whole ladder. The page is kept and returned, never dropped.
    flagged: bool = False
    kept_attempt: int = 0
    kept_rung: str = "base"
    #: Every try on this page, in order. Starts with attempt 0.
    attempts: tuple[PageAttempt, ...] = ()


@dataclass(frozen=True)
class PictureDescription:
    """A description of a picture, written by a vision model. It is not text from the page."""

    #: Docling's reference to the picture in the document, such as "#/pictures/0".
    ref: str
    #: The page the picture is on. None for Word files, which Docling does not split into pages.
    page: int | None
    text: str
    #: The model that wrote it.
    model: str | None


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
    #: For a page whose kept result came from a later rung, that rung's Docling document for the
    #: page alone. The main document still holds the first try for every page. Empty when no
    #: rung beat the first try.
    replacements: dict[int, Any] = field(default_factory=dict, repr=False)

    @property
    def graded(self) -> bool:
        """True when Docling gave page grades for this file."""
        return bool(self.pages)

    @property
    def flagged_pages(self) -> tuple[int, ...]:
        """Pages that are still poor after the whole ladder, for review by exception."""
        return tuple(p.page for p in self.pages if p.flagged)

    @property
    def pictures(self) -> tuple[PictureDescription, ...]:
        """The picture descriptions in the main document. Empty unless pictures are described.

        Docling also keeps each description on its picture (``picture.meta.description``), and
        the Markdown export and chunkers include it after the picture.
        """
        found: list[PictureDescription] = []
        for picture in getattr(self.document, "pictures", None) or ():
            description = getattr(getattr(picture, "meta", None), "description", None)
            if description is None or not description.text:
                continue
            prov = getattr(picture, "prov", None) or ()
            found.append(
                PictureDescription(
                    ref=picture.self_ref,
                    page=prov[0].page_no if prov else None,
                    text=description.text,
                    model=description.created_by,
                )
            )
        return tuple(found)

    def merged_document(self) -> Any:
        """One Docling document with each replaced page swapped in for its first read.

        A new document is built each time; ``document`` and ``replacements`` are not changed.
        When no page was replaced this is ``document`` itself.
        """
        from .merge import merge_pages

        return merge_pages(self.document, self.replacements)

    def markdown(self, *, merged: bool = False) -> str:
        """The document as Markdown. Useful for a quick look, not for chunking.

        With ``merged`` the replaced pages are swapped in first (see ``merged_document``).
        """
        document = self.merged_document() if merged else self.document
        return str(document.export_to_markdown())

    def to_dict(self, *, include_document: bool = False, merged: bool = False) -> dict[str, Any]:
        """Plain data for JSON. The full Docling document is included only when asked for.

        With ``merged`` the included document is ``merged_document()``, and the replacement
        documents are left out, since they are already in it.
        """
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
                    "score": p.score,
                    "flagged": p.flagged,
                    "kept_attempt": p.kept_attempt,
                    "kept_rung": p.kept_rung,
                    "attempts": [asdict(a) for a in p.attempts],
                }
                for p in self.pages
            ],
            "flagged_pages": list(self.flagged_pages),
            "replaced_pages": sorted(self.replacements),
            "pictures": [asdict(p) for p in self.pictures],
            "record": self.record,
        }
        if include_document and merged:
            data["document"] = self.merged_document().export_to_dict()
        elif include_document:
            data["document"] = self.document.export_to_dict()
            data["replacement_documents"] = {
                str(page): doc.export_to_dict() for page, doc in sorted(self.replacements.items())
            }
        return data
