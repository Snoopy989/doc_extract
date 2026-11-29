from __future__ import annotations

import importlib
import json
import runpy
import sys
from importlib.metadata import PackageNotFoundError
from pathlib import Path

import pypdfium2 as pdfium
import pytest

import doc_extract
from doc_extract import ExtractionError, UnsupportedFileType, extract
from doc_extract.cli import main
from doc_extract.pdf import paragraphs


def test_pdf_returns_pages_headings_and_title(sample_pdf: Path) -> None:
    doc = extract(sample_pdf)
    assert doc.file_type == "pdf"
    assert doc.page_count == 3
    assert doc.title == "A Test Book"
    headings = [(b.text, b.level, b.page) for b in doc.blocks if b.kind == "heading"]
    assert headings == [("Chapter One", 1, 1), ("A Section", 2, 2)]
    paras = [(b.text, b.page) for b in doc.blocks if b.kind == "paragraph"]
    assert paras[0] == ("The tides follow the moon. They rise and fall twice a day.", 1)
    assert paras[1] == ("Second page text.", 2)
    assert len(paras) == 2  # the blank page adds nothing


def test_pdf_blocks_are_in_reading_order(sample_pdf: Path) -> None:
    kinds = [(b.kind, b.page) for b in extract(sample_pdf).blocks]
    assert kinds == [("heading", 1), ("paragraph", 1), ("heading", 2), ("paragraph", 2)]


def test_docx_returns_headings_paragraphs_and_tables(sample_docx: Path) -> None:
    doc = extract(sample_docx)
    assert doc.file_type == "docx"
    assert doc.page_count is None
    assert doc.title == "A Test Report"
    assert [(b.kind, b.text, b.level) for b in doc.blocks] == [
        ("heading", "A Title", 1),
        ("heading", "Introduction", 1),
        ("paragraph", "First paragraph.", None),
        ("heading", "Details", 2),
        ("paragraph", "Second paragraph.", None),
        ("table", "Name | Value\nalpha | 1", None),
    ]
    assert all(b.page is None for b in doc.blocks)


def test_file_type_is_decided_by_extension_ignoring_case(sample_pdf: Path, tmp_path: Path) -> None:
    upper = tmp_path / "SHOUT.PDF"
    upper.write_bytes(sample_pdf.read_bytes())
    assert extract(upper).file_type == "pdf"


def test_unreadable_and_unsupported_files(tmp_path: Path) -> None:
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"this is not a pdf")
    with pytest.raises(ExtractionError):
        extract(broken)
    bad_docx = tmp_path / "bad.docx"
    bad_docx.write_bytes(b"nor is this")
    with pytest.raises(ExtractionError):
        extract(bad_docx)
    with pytest.raises(ExtractionError):
        extract(tmp_path / "missing.pdf")
    old = tmp_path / "old.doc"
    old.write_bytes(b"x")
    with pytest.raises(UnsupportedFileType, match=r"Save it as \.docx"):
        extract(old)
    txt = tmp_path / "notes.txt"
    txt.write_text("hello")
    with pytest.raises(UnsupportedFileType):
        extract(txt)


def test_paragraph_cleanup() -> None:
    raw = "A para-\r\ngraph split over\r\nlines.\r\n\r\nSecond one.\r\n   \r\n\r\n"
    assert paragraphs(raw) == ["A paragraph split over lines.", "Second one."]
    assert paragraphs("") == []
    assert paragraphs("with\x00nulls") == ["withnulls"]
    assert paragraphs("high\u2010\nlighting and soft\u00ad\nhyphen") == [
        "highlighting and softhyphen"
    ]
    assert paragraphs("Chapter\xa01.\xa0Intro") == ["Chapter 1. Intro"]


def test_pdf_without_a_title_in_its_metadata_has_none(tmp_path: Path) -> None:
    from reportlab.pdfgen import canvas

    path = tmp_path / "untitled.pdf"
    c = canvas.Canvas(str(path))
    c.setTitle("")
    c.bookmarkPage("a")
    c.addOutlineEntry("Contents", "a", level=0)
    c.drawString(72, 750, "Some text.")
    c.save()
    assert extract(path).title is None


def test_text_joins_blocks(sample_docx: Path) -> None:
    assert extract(sample_docx).text().startswith("A Title\n\nIntroduction\n\nFirst paragraph.")


def test_cli_prints_json_and_reports_errors(
    sample_docx: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(sample_docx)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["title"] == "A Test Report"
    assert data["blocks"][0]["kind"] == "heading"
    assert main([str(tmp_path / "nope.pdf")]) == 1
    assert "error:" in capsys.readouterr().err


def test_version_is_set() -> None:
    assert doc_extract.__version__


def test_module_entry_point_runs_the_cli(
    sample_docx: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["doc_extract", str(sample_docx)])
    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("doc_extract", run_name="__main__")
    assert exit_info.value.code == 0
    assert "A Test Report" in capsys.readouterr().out


def test_version_falls_back_when_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(_name: str) -> str:
        raise PackageNotFoundError

    monkeypatch.setattr("importlib.metadata.version", missing)
    try:
        assert importlib.reload(doc_extract).__version__ == "unknown"
    finally:
        monkeypatch.undo()
        importlib.reload(doc_extract)


def test_pdf_read_failure_becomes_extraction_error(
    sample_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise pdfium.PdfiumError("damaged outline")

    monkeypatch.setattr(pdfium.PdfDocument, "get_toc", broken)
    with pytest.raises(ExtractionError, match="Could not read"):
        extract(sample_pdf)
