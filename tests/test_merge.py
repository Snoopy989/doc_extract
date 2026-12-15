"""Putting pages that a retry read better back into one Docling document."""

from __future__ import annotations

import json
from typing import Any

from docling_core.types.doc.base import BoundingBox, Size
from docling_core.types.doc.common.reference import ProvenanceItem
from docling_core.types.doc.document import DoclingDocument
from docling_core.types.doc.labels import DocItemLabel

from doc_extract import ExtractionResult
from doc_extract.merge import merge_pages


def build(pages: list[int], tag: str) -> DoclingDocument:
    doc = DoclingDocument(name="book")
    for page in pages:
        doc.add_page(page_no=page, size=Size(width=100, height=100))
        prov = ProvenanceItem(page_no=page, bbox=BoundingBox(l=0, t=0, r=1, b=1), charspan=(0, 1))
        doc.add_heading(text=f"Section {page}", prov=prov)
        doc.add_text(label=DocItemLabel.TEXT, text=f"{tag} text of page {page}", prov=prov)
    return doc


def texts(doc: Any) -> list[tuple[int, str]]:
    return [(item.prov[0].page_no, item.text) for item, _ in doc.iterate_items()]


def result(document: Any, replacements: dict[int, Any]) -> ExtractionResult:
    return ExtractionResult(
        path="book.pdf",
        file_type="pdf",
        document=document,
        pages=(),
        status="success",
        warnings=(),
        record={},
        replacements=replacements,
    )


def test_replaced_pages_are_swapped_in_with_their_numbers() -> None:
    first = build([1, 2, 3, 4], "first")
    merged = merge_pages(first, {2: build([2], "retry"), 4: build([4], "retry")})
    assert sorted(merged.pages) == [1, 2, 3, 4]
    assert merged.name == "book"
    assert texts(merged) == [
        (1, "Section 1"),
        (1, "first text of page 1"),
        (2, "Section 2"),
        (2, "retry text of page 2"),
        (3, "Section 3"),
        (3, "first text of page 3"),
        (4, "Section 4"),
        (4, "retry text of page 4"),
    ]
    # The inputs are not changed.
    assert len(texts(first)) == 8
    assert ("first text of page 2") in [t for _, t in texts(first)]


def test_a_replaced_first_page_and_neighbouring_replacements() -> None:
    first = build([1, 2, 3], "first")
    merged = merge_pages(first, {1: build([1], "retry"), 2: build([2], "retry")})
    assert [t for _, t in texts(merged) if "text" in t] == [
        "retry text of page 1",
        "retry text of page 2",
        "first text of page 3",
    ]


def test_no_replacements_returns_the_document_itself() -> None:
    first = build([1], "first")
    assert merge_pages(first, {}) is first
    assert result(first, {}).merged_document() is first


def test_result_markdown_and_dict_can_use_the_merged_document() -> None:
    res = result(build([1, 2], "first"), {2: build([2], "retry")})
    assert "first text of page 2" in res.markdown()
    merged = res.markdown(merged=True)
    assert "retry text of page 2" in merged
    assert "first text of page 2" not in merged
    full = res.to_dict(include_document=True)
    assert "replacement_documents" in full
    data = res.to_dict(include_document=True, merged=True)
    assert "replacement_documents" not in data
    assert "retry text of page 2" in json.dumps(data["document"])
    assert data["replaced_pages"] == [2]
