"""Builds small test files on the fly. Nothing real is committed, because this repo is public."""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document
from reportlab.pdfgen import canvas


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    path = tmp_path / "book_v2.pdf"
    c = canvas.Canvas(str(path))
    c.setTitle("A Test Book")
    c.bookmarkPage("p1")
    c.addOutlineEntry("Chapter One", "p1", level=0)
    c.drawString(72, 750, "The tides follow the moon.")
    c.drawString(72, 735, "They rise and fall twice a day.")
    c.showPage()
    c.bookmarkPage("p2")
    c.addOutlineEntry("A Section", "p2", level=1)
    c.bookmarkPage("p2b")
    c.addOutlineEntry(" ", "p2b", level=1)  # an outline entry with no title is ignored
    c.drawString(72, 750, "Second page text.")
    c.showPage()
    c.showPage()  # a blank third page
    c.save()
    return path


@pytest.fixture
def sample_docx(tmp_path: Path) -> Path:
    path = tmp_path / "report.docx"
    doc = Document()
    doc.core_properties.title = "A Test Report"
    doc.add_heading("A Title", level=0)
    doc.add_heading("Introduction", level=1)
    doc.add_paragraph("First paragraph.")
    doc.add_paragraph("")
    doc.add_heading("Details", level=2)
    doc.add_paragraph("Second paragraph.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Value"
    table.cell(1, 0).text = "alpha"
    table.cell(1, 1).text = "1"
    doc.save(str(path))
    return path
