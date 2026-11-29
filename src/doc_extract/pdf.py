"""PDF reading with pypdfium2 (Apache 2.0 or BSD). Headings come from the PDF's own outline."""

from __future__ import annotations

import re
from pathlib import Path

import pypdfium2 as pdfium

from .models import Block, ExtractedDocument, ExtractionError

# A hyphen at the end of a line: a plain hyphen, the typographic hyphen (U+2010) or a soft hyphen.
_HYPHEN_BREAK = re.compile("(\\w)[-\u2010\u00ad]\\n(\\w)")
_PARAGRAPH_BREAK = re.compile(r"\n\s*\n")


def paragraphs(page_text: str) -> list[str]:
    """Turns the raw text of one page into paragraphs.

    The PDF library returns one line per row of the page. Lines inside a paragraph are
    joined with spaces, a word split across lines by a hyphen is put back together, and
    blank lines start a new paragraph.
    """
    text = (
        page_text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").replace("\xa0", " ")
    )
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    out: list[str] = []
    for chunk in _PARAGRAPH_BREAK.split(text):
        joined = " ".join(line.strip() for line in chunk.split("\n") if line.strip())
        if joined:
            out.append(joined)
    return out


def extract_pdf(path: Path) -> ExtractedDocument:
    try:
        pdf = pdfium.PdfDocument(str(path))
    except pdfium.PdfiumError as exc:
        raise ExtractionError(f"Could not open {path.name}: {exc}") from exc

    try:
        headings: dict[int, list[Block]] = {}
        for item in pdf.get_toc():
            title = " ".join((item.get_title() or "").split())
            dest = item.get_dest()
            page_index = dest.get_index() if dest is not None else None
            if not title or page_index is None:
                continue
            level = item.level + 1
            headings.setdefault(page_index, []).append(
                Block("heading", title, page=page_index + 1, level=level)
            )

        blocks: list[Block] = []
        page_count = len(pdf)
        for index in range(page_count):
            blocks.extend(headings.get(index, []))
            page = pdf[index]
            try:
                textpage = page.get_textpage()
                try:
                    raw = textpage.get_text_range()
                finally:
                    textpage.close()
            finally:
                page.close()
            blocks.extend(Block("paragraph", p, page=index + 1) for p in paragraphs(raw))

        meta_title = (pdf.get_metadata_dict().get("Title") or "").strip()
        return ExtractedDocument(
            path=str(path),
            file_type="pdf",
            title=meta_title or None,
            page_count=page_count,
            blocks=tuple(blocks),
        )
    except pdfium.PdfiumError as exc:
        raise ExtractionError(f"Could not read {path.name}: {exc}") from exc
    finally:
        pdf.close()
