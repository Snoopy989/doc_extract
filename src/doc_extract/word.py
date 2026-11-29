"""Word (.docx) reading with python-docx (MIT). Headings come from the Heading styles."""

from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

from .models import Block, ExtractedDocument, ExtractionError

_HEADING_STYLE = re.compile(r"^Heading (\d)$")


def _heading_level(style_name: str) -> int | None:
    if style_name == "Title":
        return 1
    match = _HEADING_STYLE.match(style_name)
    return int(match.group(1)) if match else None


def _table_text(table: Table) -> str:
    rows = []
    for row in table.rows:
        cells = [" ".join(c.text.split()) for c in row.cells]
        if any(cells):
            rows.append(" | ".join(cells))
    return "\n".join(rows)


def extract_docx(path: Path) -> ExtractedDocument:
    try:
        doc = Document(str(path))
    except Exception as exc:  # python-docx raises several unrelated types for bad files
        raise ExtractionError(f"Could not open {path.name}: {exc}") from exc

    blocks: list[Block] = []
    first_heading: str | None = None
    for child in doc.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(child, doc)
            text = " ".join(paragraph.text.split())
            if not text:
                continue
            style = paragraph.style.name if paragraph.style is not None else ""
            level = _heading_level(style or "")
            if level is not None:
                first_heading = first_heading or text
                blocks.append(Block("heading", text, level=level))
            else:
                blocks.append(Block("paragraph", text))
        elif tag == "tbl":
            text = _table_text(Table(child, doc))
            if text:
                blocks.append(Block("table", text))

    title = (doc.core_properties.title or "").strip() or first_heading
    return ExtractedDocument(
        path=str(path), file_type="docx", title=title, page_count=None, blocks=tuple(blocks)
    )
