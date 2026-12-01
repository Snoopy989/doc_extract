"""PDF reading with pypdfium2 (Apache 2.0 or BSD). Headings come from the PDF's own outline."""

from __future__ import annotations

import re
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from . import quality
from .models import Block, ExtractedDocument, ExtractionError, Issue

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


def _page_issue_pages(raw: str, page_number: int, found: dict[str, list[int]]) -> None:
    if quality.is_garbled(raw):
        found.setdefault("garbled_text", []).append(page_number)
    if quality.has_equations(raw):
        found.setdefault("equations_suspected", []).append(page_number)
    if quality.has_table(raw):
        found.setdefault("table_suspected", []).append(page_number)


def _document_issues(
    found: dict[str, list[int]], page_count: int, headings: int, junk_title: str | None
) -> tuple[Issue, ...]:
    issues: list[Issue] = []
    empty = sorted(found.get("image_only_page", []) + found.get("no_text_page", []))
    empty_all = sorted(empty + found.get("blank_page", []))
    if page_count == 0 or len(empty_all) == page_count:
        issues.append(
            quality.issue("no_text_at_all", "error", "The file has no readable text on any page.")
        )
    elif len(empty_all) / page_count >= quality.MOSTLY_EMPTY_SHARE:
        issues.append(
            quality.issue(
                "mostly_empty",
                "warning",
                quality.pages_text("have no text", empty_all, page_count),
                empty_all,
            )
        )
    labels = {
        "image_only_page": ("warning", "are only a picture, so their words were not read"),
        "no_text_page": ("warning", "have drawings but no text"),
        "garbled_text": ("warning", "have unreadable characters"),
        "blank_page": ("info", "are blank"),
        "equations_suspected": ("info", "look like they hold equations"),
        "table_suspected": ("info", "look like they hold tables"),
    }
    for code, (severity, label) in labels.items():
        pages = found.get(code)
        if pages:
            issues.append(
                quality.issue(
                    code,
                    severity,  # type: ignore[arg-type]
                    quality.pages_text(label, pages, page_count),
                    pages,
                )
            )
    if page_count >= quality.OUTLINE_MIN_PAGES and headings == 0:
        issues.append(
            quality.issue(
                "no_outline", "info", "The file has no outline, so there are no headings."
            )
        )
    if junk_title:
        issues.append(
            quality.issue(
                "junk_title", "info", f"The title in the file looks like a name: {junk_title}"
            )
        )
    return quality.sort_issues(issues)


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
        found: dict[str, list[int]] = {}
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
                kinds = {obj.type for obj in page.get_objects()}
            finally:
                page.close()
            found_paragraphs = paragraphs(raw)
            if found_paragraphs:
                _page_issue_pages(raw, index + 1, found)
            elif pdfium_c.FPDF_PAGEOBJ_IMAGE in kinds:
                found.setdefault("image_only_page", []).append(index + 1)
            elif kinds:
                found.setdefault("no_text_page", []).append(index + 1)
            else:
                found.setdefault("blank_page", []).append(index + 1)
            blocks.extend(Block("paragraph", p, page=index + 1) for p in found_paragraphs)

        meta_title = (pdf.get_metadata_dict().get("Title") or "").strip()
        junk = meta_title if meta_title and quality.is_junk_title(meta_title) else None
        return ExtractedDocument(
            path=str(path),
            file_type="pdf",
            title=None if junk else (meta_title or None),
            page_count=page_count,
            blocks=tuple(blocks),
            issues=_document_issues(found, page_count, len(headings), junk),
        )
    except pdfium.PdfiumError as exc:
        raise ExtractionError(f"Could not read {path.name}: {exc}") from exc
    finally:
        pdf.close()
