"""Reads web pages (HTML) with Docling, after taking out menus, footers, ads and scripts.

Docling reads HTML without any model, so a web page needs no GPU and no model download. Docling
keeps every piece of text it finds, including menus and footers, so the page is cleaned first:

1. When the page has a ``<main>`` element, or exactly one ``<article>``, only that part is read.
2. Scripts, styles, menus (``<nav>``), page headers and footers, side bars (``<aside>``), forms,
   frames, and elements whose role, class or id names a menu, footer, side bar, cookie notice,
   advert, share bar or pop up are removed. A header or footer inside an article stays, because
   it usually holds the article's own title or notes.
3. The page title (``<title>``, else ``og:title``) is kept, so Docling records it as the title.

Pages that build their content with scripts are read as they arrive, without running the
scripts. When such a page shows almost no text, the result says so in its warnings.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

from .models import ExtractionError, ExtractionResult
from .settings import Settings

#: Elements that never hold the page's own content.
DROP_TAGS = (
    "script",
    "style",
    "noscript",
    "template",
    "nav",
    "aside",
    "form",
    "iframe",
    "svg",
    "canvas",
    "button",
    "dialog",
    "select",
)
#: Page level headers and footers. Kept when inside an article or a section's own content.
EDGE_TAGS = ("header", "footer")
DROP_ROLES = frozenset(
    {"navigation", "banner", "contentinfo", "complementary", "search", "dialog", "alertdialog"}
)
#: A word in a class or id that marks repeated page parts or adverts.
DROP_NAMES = re.compile(
    r"(?:^|[-_\s])(?:nav|navbar|navigation|menu|footer|sidebar|side-bar|breadcrumbs?|cookies?|"
    r"consent|gdpr|advert|adverts|advertisement|ads?|adslot|ad-slot|sponsored|promo|share|"
    r"sharing|social|newsletter|subscribe|popup|modal|related|skip-link)(?:$|[-_\s])",
    re.IGNORECASE,
)
#: A page with less visible text than this after cleaning probably needs scripts to show it.
LITTLE_TEXT = 50

#: Builds the Docling converter for HTML.
HtmlConverterFactory = Callable[[], Any]


@dataclass(frozen=True)
class CleanPage:
    """The cleaned page, ready for Docling, and what was learned from the original."""

    html: bytes
    title: str | None
    #: The address the page names as its own (``<link rel="canonical">``), if any.
    canonical: str | None
    #: The language the page declares (``<html lang>``), if any.
    language: str | None
    #: Elements taken out as menus, footers, adverts and scripts.
    removed: int
    #: Length of the visible text left after cleaning.
    text_length: int
    #: True when the original page has scripts. With little text, it likely needs them.
    has_scripts: bool


def _soup(html: bytes | str) -> Any:
    from bs4 import BeautifulSoup

    return BeautifulSoup(html, "html.parser")


def _names(element: Any) -> str:
    classes = element.get("class") or []
    if isinstance(classes, str):
        classes = [classes]
    return " ".join([*classes, element.get("id") or ""])


def _is_boilerplate(element: Any) -> bool:
    if element.name in DROP_TAGS:
        return True
    role = (element.get("role") or "").strip().lower()
    if role in DROP_ROLES:
        return True
    if element.get("aria-hidden") == "true" or element.has_attr("hidden"):
        return True
    if element.name in EDGE_TAGS and not element.find_parent(["article", "section"]):
        return True
    names = _names(element)
    # A wrapper that holds the main content is never dropped for its name.
    return bool(names and DROP_NAMES.search(names)) and not element.find(["main", "article"])


def clean_html(html: bytes | str) -> CleanPage:
    """Takes menus, footers, adverts and scripts out of a page and keeps its main content."""
    soup = _soup(html)
    has_scripts = soup.find("script") is not None
    title = None
    if soup.title and soup.title.get_text(strip=True):
        title = soup.title.get_text(" ", strip=True)
    else:
        og = soup.find("meta", attrs={"property": "og:title"})
        if og and str(og.get("content") or "").strip():
            title = str(og["content"]).strip()
    canonical_tag = soup.find("link", rel="canonical")
    canonical = str(canonical_tag.get("href") or "").strip() or None if canonical_tag else None
    html_tag = soup.find("html")
    language = str(html_tag.get("lang") or "").strip() or None if html_tag else None

    articles = soup.find_all("article")
    root = soup.find("main") or (articles[0] if len(articles) == 1 else None)
    root = root or soup.body or soup

    removed = 0
    for element in list(root.find_all(True)):
        if element.decomposed or element.parent is None:
            continue  # already removed with an element around it
        if _is_boilerplate(element):
            element.decompose()
            removed += 1

    body = root.decode_contents()
    text_length = len(_soup(body).get_text(" ", strip=True))
    head = f"<title>{_escape(title)}</title>" if title else ""
    page = (
        f'<!DOCTYPE html><html><head><meta charset="utf-8">{head}</head><body>{body}</body></html>'
    )
    return CleanPage(
        html=page.encode("utf-8"),
        title=title,
        canonical=canonical,
        language=language,
        removed=removed,
        text_length=text_length,
        has_scripts=has_scripts,
    )


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_html_converter() -> Any:
    """The real Docling converter for HTML. Imported here, so importing doc_extract stays fast."""
    from docling.datamodel.base_models import InputFormat
    from docling.document_converter import DocumentConverter

    return DocumentConverter(allowed_formats=[InputFormat.HTML])


def extract_html(
    html: bytes | str,
    url: str | None = None,
    settings: Settings | None = None,
    *,
    fetched_at: datetime | None = None,
    converter_factory: HtmlConverterFactory = build_html_converter,
) -> ExtractionResult:
    """Reads a web page with Docling and returns the same result as for any other file.

    ``html`` is the page as fetched (or read from a saved ``.html`` file). ``url`` is where it
    came from and ``fetched_at`` when, and both go into ``result.record["web"]``, so a changed
    page can be stored as a new version of the same page. Fetching is left to the caller, which
    decides how politely to do it. No GPU is used, whatever the device setting says.
    """
    from . import __version__
    from .reader import _docling_version

    use = settings or Settings.from_env()
    name = url or "page.html"
    if not html.strip():
        raise ExtractionError(f"{name}: the page is empty.")
    try:
        page = clean_html(html)
    except Exception as exc:
        raise ExtractionError(f"{name}: the page could not be parsed ({exc}).") from exc
    try:
        from docling.datamodel.base_models import DocumentStream

        converted = converter_factory().convert(
            DocumentStream(name="page.html", stream=BytesIO(page.html))
        )
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"{name}: Docling could not read this page ({exc}).") from exc

    status = str(getattr(converted.status, "value", converted.status)).lower()
    if status not in ("success", "partial_success"):
        reasons = "; ".join(str(e) for e in converted.errors) or status
        raise ExtractionError(f"{name}: Docling could not read this page ({reasons}).")
    warnings = [str(e) for e in converted.errors]
    if page.text_length < LITTLE_TEXT and page.has_scripts:
        warnings.append(
            "The page shows very little text without running its scripts. It may build its "
            "content in the browser, which is not supported."
        )
    when = fetched_at or datetime.now(UTC)
    return ExtractionResult(
        path=name,
        file_type="html",
        document=converted.document,
        pages=(),
        status=status,
        warnings=tuple(warnings),
        record={
            "extractor": f"doc_extract {__version__}",
            "docling": _docling_version(),
            # Docling reads HTML without a model, so no GPU is involved.
            "device": "none",
            "settings": use.to_record(),
            "web": {
                "url": url,
                "fetched_at": when.isoformat(timespec="seconds"),
                "title": page.title,
                "canonical": page.canonical,
                "language": page.language,
                "removed_elements": page.removed,
                "text_length": page.text_length,
            },
        },
    )
