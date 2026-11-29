# doc_extract

Reads PDF and Word (.docx) files and returns their text in reading order, with headings and page numbers. It is the extraction step for the RAG worker, and it has no database, embeddings or chunking.

## Use

```python
from doc_extract import extract

doc = extract("books/Title_v2.pdf")
doc.title, doc.page_count
for block in doc.blocks:
    block.kind  # "heading", "paragraph" or "table"
    block.text
    block.page  # starts at 1 for PDFs, None for Word files
    block.level  # heading level, for headings only
```

From a shell: `doc_extract file.pdf` prints the same result as JSON.

Install a release in another project:

```
pip install "doc_extract @ git+https://github.com/Snoopy989/doc_extract@v0.1.0"
```

## What it reads

| Type | Headings from | Pages |
| --- | --- | --- |
| `.pdf` | the PDF's own outline (bookmarks), when it has one | yes |
| `.docx` | the Title and Heading styles | no, Word has no fixed pages |

Not supported: scanned PDFs (no OCR), the old `.doc` format (save it as `.docx`), other file types. A file that cannot be read raises `ExtractionError`. See `ENHANCEMENTS.md` for what may come later.

## Libraries and licence

The code is MIT licensed (see `LICENSE`). It uses pypdfium2 (Apache 2.0 or BSD) and python-docx (MIT). PyMuPDF was dropped on purpose because of its AGPL licence. See `ENHANCEMENTS.md`.

## Develop

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

Tests build their own PDF and Word files. This repo is public, so never commit real documents.

Commits follow the conventional commit style (`feat:`, `fix:`, `docs:`, `chore:`). A `feat:` raises the minor version, a `fix:` the patch. Releases and version numbers are automatic, see `SETUP.md`.
