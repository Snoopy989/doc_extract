"""The result of extracting a file. The same shape for every file type."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

BlockKind = Literal["heading", "paragraph", "table"]
Severity = Literal["info", "warning", "error"]
Quality = Literal["ok", "warnings", "needs_review"]


class ExtractionError(Exception):
    """The file could not be read: corrupt, encrypted, or empty of readable content."""


class UnsupportedFileType(ExtractionError):
    """The file extension is not one this package reads."""


@dataclass(frozen=True)
class Block:
    """One piece of the document, in reading order."""

    kind: BlockKind
    text: str
    #: Page number starting at 1. Set for PDFs, None for Word files (they have no fixed pages).
    page: int | None = None
    #: Heading level starting at 1. Set only for headings.
    level: int | None = None


@dataclass(frozen=True)
class Issue:
    """One thing worth a human look. One issue per code per document, with the pages it affects."""

    #: Short stable name, for example "image_only_page". The full list is in the README.
    code: str
    severity: Severity
    #: A readable summary such as "412 of 481 pages have no text".
    detail: str
    #: Page numbers starting at 1. Empty when the issue is about the whole document.
    pages: tuple[int, ...] = ()


@dataclass(frozen=True)
class ExtractedDocument:
    path: str
    file_type: str
    title: str | None
    #: Number of pages for a PDF, None for a Word file.
    page_count: int | None
    blocks: tuple[Block, ...]
    #: Problems found while reading, worst first. Empty means nothing looked wrong.
    issues: tuple[Issue, ...] = ()

    @property
    def quality(self) -> Quality:
        """ "needs_review" if any error, "warnings" if any warning, otherwise "ok"."""
        severities = {i.severity for i in self.issues}
        if "error" in severities:
            return "needs_review"
        return "warnings" if "warning" in severities else "ok"

    def to_dict(self) -> dict[str, Any]:
        """Plain data for JSON, including the quality rating."""
        data = asdict(self)
        data["quality"] = self.quality
        return data

    def text(self) -> str:
        """All the text joined with blank lines. Useful for quick checks, not for chunking."""
        return "\n\n".join(b.text for b in self.blocks)
