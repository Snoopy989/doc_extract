from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from doc_extract import ExtractionError, Settings, clean_html, extract, extract_html

CPU = Settings(device="cpu")
GPU = Settings(device="gpu")

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <title>Tide Tables</title>
  <link rel="canonical" href="https://example.com/tides">
  <script>var tracker = 1;</script>
  <style>body { color: red }</style>
</head>
<body>
  <header><a href="/">Example Site</a> Site header</header>
  <nav><a href="/a">Home</a> <a href="/b">Menu item</a></nav>
  <div class="cookie-banner">We use cookies</div>
  <main>
    <article>
      <header><h1>How tides work</h1></header>
      <p>The tides follow the moon.</p>
      <div class="ad-slot">Buy now</div>
      <table><tr><th>Port</th><th>High</th></tr><tr><td>Dover</td><td>06:10</td></tr></table>
      <div class="share-bar">Share this</div>
      <footer>Written by the harbour office.</footer>
    </article>
  </main>
  <aside>Related links</aside>
  <footer>Copyright Example</footer>
</body>
</html>"""


def test_cleaning_keeps_the_content_and_drops_the_repeated_parts() -> None:
    page = clean_html(PAGE)
    html = page.html.decode()
    for kept in ("How tides work", "The tides follow the moon.", "Dover", "harbour office"):
        assert kept in html
    for dropped in ("Menu item", "cookies", "Buy now", "Share this", "Copyright", "Related"):
        assert dropped not in html
    assert "tracker" not in html
    assert page.title == "Tide Tables"
    assert page.canonical == "https://example.com/tides"
    assert page.language == "en"
    assert page.removed == 2  # the advert and the share bar, inside <main>
    assert "<title>Tide Tables</title>" in html


def test_without_main_the_body_is_cleaned() -> None:
    page = clean_html(
        '<html><body><nav>Menu</nav><div id="sidebar">Side</div>'
        '<div role="banner">Top</div><p hidden>Secret</p><p>Body text</p>'
        "<footer>Foot</footer></body></html>"
    )
    html = page.html.decode()
    assert "Body text" in html
    for dropped in ("Menu", "Side", "Top", "Secret", "Foot"):
        assert dropped not in html
    assert page.title is None
    assert page.canonical is None


def test_one_article_is_used_as_the_content_and_og_title_is_a_fallback() -> None:
    page = clean_html(
        '<html><head><meta property="og:title" content="From OG"></head><body>'
        "<div>Outside</div><article><p>Inside</p></article></body></html>"
    )
    html = page.html.decode()
    assert "Inside" in html and "Outside" not in html
    assert page.title == "From OG"


def test_a_wrapper_named_like_a_menu_that_holds_the_content_is_kept() -> None:
    page = clean_html('<body><div class="nav-wrapper"><main><p>Real text</p></main></div></body>')
    assert "Real text" in page.html.decode()


def test_a_page_is_read_for_real_with_its_address_and_date() -> None:
    when = datetime(2026, 12, 12, 15, 30, tzinfo=UTC)
    result = extract_html(PAGE, "https://example.com/tides", GPU, fetched_at=when)
    markdown = result.markdown()
    assert "How tides work" in markdown
    assert "Dover" in markdown
    assert "Menu item" not in markdown
    assert result.file_type == "html"
    assert result.path == "https://example.com/tides"
    assert result.pages == ()
    assert result.status == "success"
    web = result.record["web"]
    assert web["url"] == "https://example.com/tides"
    assert web["fetched_at"] == "2026-12-12T15:30:00+00:00"
    assert web["title"] == "Tide Tables"
    # A web page uses no GPU, even when the setting asks for one.
    assert result.record["device"] == "none"
    titles = [t.text for t in result.document.texts if t.label.value == "title"]
    assert titles[0] == "Tide Tables"


def test_a_page_built_by_scripts_says_so() -> None:
    result = extract_html(
        b'<html><head><script src="app.js"></script></head><body><div id="root"></div>'
        b"<p>Loading</p></body></html>",
        "https://example.com/app",
        CPU,
    )
    assert any("scripts" in w for w in result.warnings)


def test_empty_page_is_an_error() -> None:
    with pytest.raises(ExtractionError, match="empty"):
        extract_html(b"   ", "https://example.com/", CPU)


def test_saved_html_file_is_read_without_a_device_check(tmp_path: Path) -> None:
    path = tmp_path / "saved.htm"
    path.write_text(PAGE, encoding="utf-8")
    result = extract(path, GPU, gpu_probe=lambda: pytest.fail("no GPU check for HTML"))
    assert result.path == str(path)
    assert result.record["web"]["url"] is None
    assert "The tides follow the moon." in result.markdown()


def _converter(status: str = "success", errors: tuple[str, ...] = ()) -> Any:
    def factory() -> Any:
        def convert(source: Any) -> Any:
            return SimpleNamespace(
                status=SimpleNamespace(value=status), errors=list(errors), document=None
            )

        return SimpleNamespace(convert=convert)

    return factory


def test_a_failed_read_becomes_extraction_error() -> None:
    with pytest.raises(ExtractionError, match="broken"):
        extract_html(PAGE, "https://x/", CPU, converter_factory=_converter("failure", ("broken",)))


def test_partial_success_keeps_the_warnings() -> None:
    result = extract_html(
        PAGE, "https://x/", CPU, converter_factory=_converter("partial_success", ("odd",))
    )
    assert result.warnings == ("odd",)


def test_a_crash_inside_docling_becomes_extraction_error() -> None:
    def boom() -> Any:
        raise RuntimeError("bad")

    with pytest.raises(ExtractionError, match="bad"):
        extract_html(PAGE, "https://x/", CPU, converter_factory=boom)


def test_our_own_errors_pass_through() -> None:
    def refuse() -> Any:
        raise ExtractionError("ours")

    with pytest.raises(ExtractionError, match=r"^ours$"):
        extract_html(PAGE, "https://x/", CPU, converter_factory=refuse)


def test_a_page_that_cannot_be_parsed_is_an_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import doc_extract.web as web

    def bad(html: Any) -> Any:
        raise ValueError("unparseable")

    monkeypatch.setattr(web, "clean_html", bad)
    with pytest.raises(ExtractionError, match="could not be parsed"):
        extract_html(PAGE, "https://x/", CPU)
