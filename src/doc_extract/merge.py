"""Puts pages that a later rung of the retry ladder read better back into one document."""

from __future__ import annotations

import warnings
from collections.abc import Mapping
from typing import Any


def merge_pages(document: Any, replacements: Mapping[int, Any]) -> Any:
    """A new Docling document: the first read of every page, with each replaced page swapped in.

    Pages keep their numbers and their order. Neither input is changed. Headings are kept, but a
    section that runs across a replaced page is split there, because Docling rebuilds the document
    tree from separate pieces. With no replacements the original document is returned as it is.
    """
    if not replacements:
        return document
    from docling_core.types.doc.document import DoclingDocument

    pieces: list[Any] = []
    run: set[int] = set()
    with warnings.catch_warnings():
        # Docling warns when a piece's parent is outside the piece and the body is used instead.
        warnings.simplefilter("ignore")
        for page in sorted(set(document.pages) | set(replacements)):
            if page in replacements:
                if run:
                    pieces.append(document.filter(page_nrs=run))
                    run = set()
                pieces.append(replacements[page])
            else:
                run.add(page)
        if run:
            pieces.append(document.filter(page_nrs=run))
        merged = DoclingDocument.concatenate(pieces)
    merged.name = document.name
    if getattr(document, "origin", None) is not None:
        merged.origin = document.origin
    return merged
