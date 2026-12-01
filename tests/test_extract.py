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


# ---- quality flags -------------------------------------------------------------------------


def _codes(doc: doc_extract.ExtractedDocument) -> dict[str, tuple[int, ...]]:
    return {i.code: i.pages for i in doc.issues}


def _make_pdf(path: Path, pages: list[str], title: str = "T") -> Path:
    """pages items: 'text:...', 'image', 'drawing' or 'blank'."""
    from PIL import Image
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path))
    c.setTitle(title)
    for spec in pages:
        if spec.startswith("text:"):
            y = 750
            for line in spec[5:].split("\n"):
                c.drawString(72, y, line)
                y -= 14
        elif spec == "image":
            c.drawInlineImage(Image.new("RGB", (20, 20), "white"), 72, 600, 100, 100)
        elif spec == "drawing":
            c.rect(72, 600, 100, 100, fill=1)
        c.showPage()
    c.save()
    return path


def test_clean_pdf_has_no_issues(tmp_path: Path) -> None:
    doc = extract(_make_pdf(tmp_path / "ok.pdf", ["text:Hello world, this is fine."]))
    assert doc.issues == ()
    assert doc.quality == "ok"


def test_blank_and_image_only_pages_are_told_apart(sample_pdf: Path, tmp_path: Path) -> None:
    doc = extract(sample_pdf)  # page 3 is blank
    assert _codes(doc)["blank_page"] == (3,)
    assert doc.quality == "ok"

    pages = ["text:Real words here.", "image", "drawing", "blank", "image"]
    doc = extract(_make_pdf(tmp_path / "mixed.pdf", pages))
    codes = _codes(doc)
    assert codes["image_only_page"] == (2, 5)
    assert codes["no_text_page"] == (3,)
    assert codes["blank_page"] == (4,)
    assert codes["mostly_empty"] == (2, 3, 4, 5)
    assert doc.quality == "warnings"
    assert [i.severity for i in doc.issues] == sorted(
        (i.severity for i in doc.issues),
        key={"error": 0, "warning": 1, "info": 2}.get,  # type: ignore[arg-type]
    )


def test_pdf_with_no_text_needs_review(tmp_path: Path) -> None:
    doc = extract(_make_pdf(tmp_path / "scan.pdf", ["image", "image"]))
    assert doc.issues[0].code == "no_text_at_all"
    assert doc.quality == "needs_review"


def test_garbled_equation_and_table_pages(tmp_path: Path) -> None:
    maths = "text:" + " ".join("∑∈≤" for _ in range(8)) + " the sum"
    table = "text:" + "\n".join(f"Row {n}  10  20  30" for n in range(6))
    doc = extract(_make_pdf(tmp_path / "hard.pdf", [maths, table, "text:Plain words."]))
    codes = _codes(doc)
    assert codes["equations_suspected"] == (1,)
    assert codes["table_suspected"] == (2,)


def test_long_pdf_without_outline_and_junk_title(tmp_path: Path) -> None:
    path = _make_pdf(
        tmp_path / "long.pdf",
        [f"text:Page {n} has words." for n in range(12)],
        "Microsoft Word - x.docx",
    )
    doc = extract(path)
    assert "no_outline" in _codes(doc)
    assert "junk_title" in _codes(doc)
    assert doc.title is None


def test_docx_issues(tmp_path: Path) -> None:
    from docx import Document

    empty = tmp_path / "empty.docx"
    Document().save(str(empty))
    assert extract(empty).issues[0].code == "no_text_at_all"

    from PIL import Image

    pic = tmp_path / "pic.docx"
    Image.new("RGB", (10, 10), "white").save(tmp_path / "p.png")
    d = Document()
    d.add_picture(str(tmp_path / "p.png"))
    d.save(str(pic))
    assert extract(pic).issues[0].code == "image_only_page"
    assert extract(pic).quality == "needs_review"

    mixed = tmp_path / "mixed.docx"
    d = Document()
    d.core_properties.title = "report.docx"
    for n in range(55):
        d.add_paragraph(f"Paragraph {n}.")
    d.add_picture(str(tmp_path / "p.png"))
    d.save(str(mixed))
    doc = extract(mixed)
    assert {"has_pictures", "no_outline", "junk_title"} <= set(_codes(doc))
    assert doc.quality == "ok"


def test_to_dict_includes_quality_and_issues(tmp_path: Path) -> None:
    data = extract(_make_pdf(tmp_path / "s.pdf", ["image"])).to_dict()
    assert data["quality"] == "needs_review"
    assert data["issues"][0]["code"] == "no_text_at_all"
    assert data["issues"][0]["pages"] == ()


def test_cli_reports_the_extractor_version(
    sample_docx: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(sample_docx)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["extractor"].startswith("doc_extract ")
    assert data["quality"] == "ok"


def test_garbled_text_detection(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from doc_extract import quality

    assert quality.is_garbled("\ufffd" * 10 + " some readable words after")
    assert quality.is_garbled("(cid:12)(cid:40)(cid:7) " * 3)
    assert not quality.is_garbled("A normal sentence with plenty of readable words in it.")
    assert not quality.is_garbled("\ufffd\ufffd")  # too short to judge
    # The reader records the page when the check fires.
    monkeypatch.setattr(quality, "is_garbled", lambda _text: True)
    doc = extract(_make_pdf(tmp_path / "g.pdf", ["text:Some text.", "text:More text."]))
    assert _codes(doc)["garbled_text"] == (1, 2)
