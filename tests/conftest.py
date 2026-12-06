"""Builds small test files on the fly. Nothing real is committed, because this repo is public."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest
from docx import Document
from pptx import Presentation


@pytest.fixture
def sample_docx(tmp_path: Path) -> Path:
    path = tmp_path / "report.docx"
    doc = Document()
    doc.add_heading("A Title", level=1)
    doc.add_paragraph("The tides follow the moon.")
    table = doc.add_table(rows=2, cols=2)
    for (r, c), text in {(0, 0): "Name", (0, 1): "Value", (1, 0): "alpha", (1, 1): "1"}.items():
        table.cell(r, c).text = text
    doc.save(str(path))
    return path


@pytest.fixture
def sample_pptx(tmp_path: Path) -> Path:
    path = tmp_path / "slides.pptx"
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Slide title"
    slide.placeholders[1].text = "Body text on the slide"
    deck.save(str(path))
    return path


def _png() -> bytes:
    """A 2 by 2 white picture, built by hand so no image library is needed."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    rows = b"".join(b"\x00" + b"\xff\xff\xff" * 2 for _ in range(2))
    header = struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def sample_png(tmp_path: Path) -> Path:
    path = tmp_path / "scan.png"
    path.write_bytes(_png())
    return path


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    """Not a readable PDF. Tests that use it replace Docling, since a real read needs the models."""
    path = tmp_path / "book_v2.pdf"
    path.write_bytes(b"%PDF-1.4\n%%EOF\n")
    return path
