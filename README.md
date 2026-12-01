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

From a shell: `doc_extract file.pdf` prints the same result as JSON, with the quality rating and the extractor version added.

## Quality flags

Every result has a list of issues and a rating, so a person can review only the exceptions across thousands of files.

```python
doc.quality  # "ok", "warnings" or "needs_review"
for issue in doc.issues:  # worst first
    issue.code, issue.severity, issue.detail, issue.pages
```

The rating is `needs_review` if any issue is an error, `warnings` if any is a warning, otherwise `ok`. There is one issue per code per document, with the page numbers it affects.

| Code | Severity | Meaning |
| --- | --- | --- |
| `no_text_at_all` | error | Nothing readable in the whole file (a scan, or an empty file) |
| `image_only_page` | warning (error for a Word file with no text) | Page is only a picture, so its words were not read |
| `no_text_page` | warning | Page has drawings but no text |
| `mostly_empty` | warning | At least half the pages have no text |
| `garbled_text` | warning | At least 5 percent of the page's characters are unreadable |
| `blank_page` | info | Page is empty |
| `has_pictures` | info | Word file has pictures that were not read |
| `equations_suspected` | info | Page has many maths symbols, equations may be mangled |
| `table_suspected` | info | Page has rows of numbers, a table may be flattened |
| `no_outline` | info | Long file with no outline or headings |
| `junk_title` | info | The title was a file name or program default, so it is not used |

Information issues do not change the rating. They are for counting and for choosing files to re-read later with a better reader. The checks are simple counts, so results are the same every run, and the thresholds are named constants in `quality.py`. The worker should store `f"doc_extract {doc_extract.__version__}"` with each result so old extractions can be found and redone.

Install a release in another project:

```
pip install "doc_extract @ git+https://github.com/Snoopy989/doc_extract@v0.1.0"
```

## What it reads

| Type | Headings from | Pages |
| --- | --- | --- |
| `.pdf` | the PDF's own outline (bookmarks), when it has one | yes |
| `.docx` | the Title and Heading styles | no, Word has no fixed pages |

Not supported: scanned PDFs (no OCR, they are flagged instead), the old `.doc` format (save it as `.docx`), other file types. A file that cannot be read raises `ExtractionError`. See `ENHANCEMENTS.md` for what may come later.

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
