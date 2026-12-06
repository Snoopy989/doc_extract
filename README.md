# doc_extract

Reads PDF, Word, PowerPoint and image files with [Docling](https://github.com/docling-project/docling) and returns Docling's own structured document, with Docling's confidence grades for each page. Docling is the only extractor, so every file is read the same way and a bad result has one behavior to trace. It is the extraction step for the RAG worker. It has no database, embeddings or chunking.

## Use

```python
from doc_extract import Settings, extract

result = extract("books/Title_v2.pdf")  # settings come from the environment
result.document  # the Docling document: headings, tables, reading order, page numbers
result.markdown()  # the same, as Markdown, for a quick look
result.pages  # one PageGrades per page (PDF and image files only)
result.status  # "success" or "partial_success"
result.record  # extractor and Docling versions, device and settings used
```

Pass settings directly when you want to override the environment:

```python
result = extract("scan.pdf", Settings(device="cpu", model_cache="/models"))
```

From a shell: `doc_extract file.pdf` prints a short summary as JSON. Add `--full` for the whole Docling document, or `--markdown` for Markdown.

## Device: GPU or CPU

The device is a setting. The default is `gpu`, and the target is NVIDIA on every platform.

| Setting | Meaning |
| --- | --- |
| `device="gpu"` or `DOC_EXTRACT_DEVICE=gpu` | Use the NVIDIA GPU. This is the default. |
| `device="cpu"` or `DOC_EXTRACT_DEVICE=cpu` | Use the CPU. It runs only when set on purpose. |

If the setting is `gpu` and no NVIDIA GPU is found, `extract` raises `DeviceError` and does not read the file. The error says what was asked for and what was found (`error.asked`, `error.found`). It never falls back to the CPU by itself, so a broken GPU setup shows up at once and not as slow, unexplained runs.

## Settings

| Environment variable | Setting | Default |
| --- | --- | --- |
| `DOC_EXTRACT_DEVICE` | `device` | `gpu` |
| `DOC_EXTRACT_MODEL_CACHE` | `model_cache` | Docling's own folder |
| `DOC_EXTRACT_THREADS` | `num_threads` | 4 |
| `DOC_EXTRACT_OCR` | `do_ocr` | true |
| `DOC_EXTRACT_TABLES` | `do_table_structure` | true |

On the command line, `--device` and `--model-cache` replace the environment values.

Models are never stored in this repository. With a model cache folder set, `extract` downloads the models into it the first time a PDF or image is read (Docling does not download into a folder it is given, so doc_extract does it first), and reuses them after. A marker file in the folder records the Docling version, and a new version downloads again. Word and PowerPoint files never trigger a download. In a container, mount that folder as a volume so the models survive restarts and image updates. Changing a model is a settings change.

## What a result holds

1. **The document.** Docling's structured document, with tables, headings, reading order and page numbers. Use `result.to_dict(include_document=True)` for plain data.
2. **Page grades.** For each PDF and image page: the layout, OCR, parse and table scores (None when Docling gave none), and Docling's mean and low grades (poor, fair, good, excellent). Word and PowerPoint files are not graded by Docling, so `result.pages` is empty and `result.graded` is False.
3. **Status and warnings.** `partial_success` means Docling read the file but reported problems, which are in `result.warnings`. A file Docling cannot read at all raises `ExtractionError`.
4. **The record.** `result.record` names the extractor (`doc_extract` and its version), the Docling version, the device and every setting used. The worker should store it with each result, so old extractions can be found and redone.

## What it reads

| Type | Extensions |
| --- | --- |
| PDF | `.pdf` |
| Word | `.docx` |
| PowerPoint | `.pptx` |
| Images | `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.bmp`, `.webp` |

Not supported: the old `.doc` and `.ppt` formats (save them as `.docx` and `.pptx`), Excel, and web pages. A web page reader is planned in a separate issue.

## Breaking change

This version replaces the earlier extractor completely. The old `Block`, `Issue` and quality rating are gone, and `extract` now returns an `ExtractionResult`. Anything that read `doc.blocks` or `doc.quality` has to move to the Docling document and the page grades.

## Install

```
pip install "doc_extract @ git+https://github.com/Snoopy989/doc_extract@<release tag>"
```

Docling pulls in PyTorch, so the install is large. The versions of Docling (2.156.0) and PyTorch (2.15.0) are pinned, and Dependabot proposes each bump. On Linux the PyPI PyTorch wheel is the CUDA build. For a CPU only image, install a CPU build of the same version first.

## Libraries and licence

The code is MIT licensed (see `LICENSE`). It uses Docling (MIT). Check the licence of each model before using it in a product, since models can have their own terms. See `ENHANCEMENTS.md`.

## Develop

```
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
ruff check . && ruff format --check . && mypy && pytest
```

Tests build their own Word, PowerPoint and image files, and they run on a plain CPU machine with no network. Word and PowerPoint files are read by the real Docling, since that needs no models. PDF and image reading is replaced by a stand in, because a real read downloads models. Check those two by hand on a machine with the models (see the pull request that added them). This repo is public, so never commit real documents.

Commits follow the conventional commit style (`feat:`, `fix:`, `docs:`, `chore:`). A `feat:` raises the minor version, a `fix:` the patch, and a breaking change uses `feat!:`. Releases and version numbers are automatic, see `SETUP.md`.
