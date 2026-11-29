"""The result of extracting a file. The same shape for every file type."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

BlockKind = Literal["heading", "paragraph", "table"]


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
class ExtractedDocument:
    path: str
    file_type: str
    title: str | None
    #: Number of pages for a PDF, None for a Word file.
    page_count: int | None
    blocks: tuple[Block, ...]

    def text(self) -> str:
        """All the text joined with blank lines. Useful for quick checks, not for chunking."""
        return "\n\n".join(b.text for b in self.blocks)
