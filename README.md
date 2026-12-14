# doc_extract

Reads PDF, Word, PowerPoint, image and HTML files with [Docling](https://github.com/docling-project/docling) and returns Docling's own structured document, with Docling's confidence grades for each page. Docling is the only extractor, so every file is read the same way and a bad result has one behavior to trace. It is the extraction step for the RAG worker. It has no database, embeddings or chunking.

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

The device is a setting. The default is `gpu`. Which kind of GPU that means is chosen by the PyTorch build that is installed, not by a setting: the default PyTorch wheel on Linux is the CUDA build, for NVIDIA, and a ROCm build of PyTorch drives an AMD GPU. NVIDIA is the main target.

| Setting | Meaning |
| --- | --- |
| `device="gpu"` or `DOC_EXTRACT_DEVICE=gpu` | Use the GPU that the PyTorch build supports. This is the default. |
| `device="cpu"` or `DOC_EXTRACT_DEVICE=cpu` | Use the CPU. It runs only when set on purpose. |

If the setting is `gpu` and no GPU of that kind is found, `extract` raises `DeviceError` and does not read the file. The error says what was asked for and what was found (`error.asked`, `error.found`). It never falls back to the CPU by itself, so a broken GPU setup shows up at once and not as slow, unexplained runs. When only the other kind of GPU is visible (an AMD card handed to the CUDA build, or an NVIDIA card handed to the ROCm build), `error.found` says so and names the build to use instead. A ROCm build uses PyTorch's `cuda` device name, so `result.record["device"]` is `cuda` for both kinds.

## Settings

| Environment variable | Setting | Default |
| --- | --- | --- |
| `DOC_EXTRACT_DEVICE` | `device` | `gpu` |
| `DOC_EXTRACT_MODEL_CACHE` | `model_cache` | Docling's own folder |
| `DOC_EXTRACT_THREADS` | `num_threads` | 4 |
| `DOC_EXTRACT_OCR` | `do_ocr` | true |
| `DOC_EXTRACT_TABLES` | `do_table_structure` | true |
| `DOC_EXTRACT_POOR_THRESHOLD` | `poor_threshold` | 0.5 (a placeholder, not tuned yet) |
| `DOC_EXTRACT_LADDER` | `ladder` | forced OCR, high resolution OCR, EasyOCR |

On the command line, `--device` and `--model-cache` replace the environment values.

Models are never stored in this repository. With a model cache folder set, `extract` downloads the models into it the first time a PDF or image is read (Docling does not download into a folder it is given, so doc_extract does it first), and reuses them after. A marker file in the folder records the Docling version, and a new version downloads again. Word and PowerPoint files never trigger a download. In a container, mount that folder as a volume so the models survive restarts and image updates. Changing a model is a settings change.

## The retry ladder

Docling grades every PDF and image page. A page whose score (the mean of its layout, OCR, parse and table scores that exist) is under the threshold is read again with stronger OCR settings, one rung at a time, and the climb stops at the first rung that gets the page over the threshold. The default rungs are `forced_ocr` (OCR the whole page), `high_resolution` (RapidOCR at scale 4.0) and `easyocr` (the EasyOCR engine). Only the poor page is read again, with Docling's page range.

- Every try is recorded on the page in `attempts`: the rung, its settings, the scores, whether it was kept, and the error if the rung failed. A failing rung does not stop the next one.
- The best scoring try is kept. A tie keeps the earlier try. `kept_attempt` and `kept_rung` say which one won.
- A page still under the threshold after the last rung is `flagged`, and `result.flagged_pages` lists them. The page stays in the result.
- `result.document` holds the first read of every page. When a later rung won, that page's single page Docling document is in `result.replacements[page]`. The pieces are not merged into one document, so the worker takes each replaced page from there. `to_dict(include_document=True)` and `--full` add them as `replacement_documents`, keyed by page. The problems of a partial success on a kept retry are added to `result.warnings` with the page and rung, and a retry Docling reports as failed is recorded as a failed attempt.
- Set `DOC_EXTRACT_LADDER` to a JSON list such as `[{"name": "forced_ocr", "force_ocr": true}, {"name": "big", "ocr_scale": 4.0, "ocr_engine": "rapidocr"}]`. Engines are `auto`, `rapidocr` and `easyocr`. A rung with `ocr_scale` must name `rapidocr` or `easyocr`, because Docling's auto engine ignores the scale. An empty list `[]` turns retrying off, but poor pages are still flagged. With `DOC_EXTRACT_OCR` false nothing is retried either, and Word and PowerPoint files have no grades to retry on.
- The EasyOCR models are fetched into the model cache only when the ladder uses them.

## Setting the poor page threshold

The threshold of 0.5 is a placeholder. `python -m doc_extract.page_scores` sets it from your own documents in two steps. The documents stay on your machine; never commit them.

1. **Score.** Put sample PDF and image files in a folder (subfolders are read too; Word and PowerPoint files are skipped, since Docling does not grade them). The ladder is turned off for this run, whatever `DOC_EXTRACT_LADDER` says, so each page shows its first read.

   ```
   # GPU (the default device)
   python -m doc_extract.page_scores score samples/ --csv scores.csv --model-cache ~/doc_extract_models

   # CPU, on purpose
   python -m doc_extract.page_scores score samples/ --csv scores.csv --device cpu --model-cache ~/doc_extract_models
   ```

   It prints one row per page: file, page, the layout, OCR, parse and table scores, the page score the ladder compares, and Docling's mean and low grades. `--sort score` lists the lowest pages first. A file that cannot be read is reported and skipped. The first run downloads the models into the cache folder, so it needs access to Hugging Face. For CPU only, install a CPU build of PyTorch first: `pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu`. CPU is much slower, so start with a few files.

2. **Label.** Open `scores.csv` and look at each page's extraction (for example `doc_extract file.pdf --markdown`). Write `good` or `bad` in the `label` column. Rows left empty are ignored, so label as many as you like.

3. **Suggest.**

   ```
   python -m doc_extract.page_scores suggest scores.csv
   ```

   It prints the score spread of the bad and good pages, what the current threshold does, and two candidates: just above the highest scoring bad page (every labeled bad page is caught), and the threshold with the fewest mistakes (bad pages missed plus good pages sent up the ladder). When they differ, a bad page is scoring high, so look at it before choosing. Set the result as `DOC_EXTRACT_POOR_THRESHOLD`.

## What a result holds

1. **The document.** Docling's structured document, with tables, headings, reading order and page numbers. Use `result.to_dict(include_document=True)` for plain data.
2. **Page grades.** For each PDF and image page: the layout, OCR, parse and table scores (None when Docling gave none), and Docling's mean and low grades (poor, fair, good, excellent), plus the page score, the flag and the attempts from the retry ladder below. Word and PowerPoint files are not graded by Docling, so `result.pages` is empty and `result.graded` is False.
3. **Status and warnings.** `partial_success` means Docling read the file but reported problems, which are in `result.warnings`. A file Docling cannot read at all raises `ExtractionError`.
4. **The record.** `result.record` names the extractor (`doc_extract` and its version), the Docling version, the device and every setting used. The worker should store it with each result, so old extractions can be found and redone.

## What it reads

| Type | Extensions |
| --- | --- |
| PDF | `.pdf` |
| Word | `.docx` |
| PowerPoint | `.pptx` |
| Images | `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.bmp`, `.webp` |

| Web pages | `.html`, `.htm`, or HTML passed in with `extract_html` |

Not supported: the old `.doc` and `.ppt` formats (save them as `.docx` and `.pptx`), and Excel.

## Web pages

```python
from doc_extract import extract_html

result = extract_html(page_bytes, "https://example.com/guide", fetched_at=when)
result.record["web"]  # url, fetched_at, title, canonical address, language, what was removed
```

`extract_html` reads a web page that the caller has already fetched. Fetching (robots rules, delays, following links) is the worker's job, so this package makes no network calls. A saved `.html` file goes through `extract` the same way, with no address.

- **Cleaning.** Docling keeps every bit of text on a page, menus and footers included, so the page is cleaned first. When it has a `<main>` element, or exactly one `<article>`, only that part is read. Scripts, styles, menus (`<nav>`), page headers and footers, side bars, forms, frames, hidden elements, and elements whose role, class or id names a menu, footer, side bar, cookie notice, advert, share bar or pop up are removed. A header or footer inside an article stays.
- **The result** is the same as for any file: a Docling document with headings, lists and tables. The page title (`<title>`, else `og:title`) becomes the document's title. `pages` is empty, because Docling does not grade HTML, and `file_type` is `html`.
- **No GPU.** Docling reads HTML without a model, so the device setting is not checked and the record's `device` is `none`.
- **Pages built by scripts** are read as they arrive, without running the scripts. When such a page shows almost no text, `result.warnings` says so.
- **Revisions.** The address and the fetch time go into `result.record["web"]`, so the caller can store a changed page as a new version.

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

Branching, build triggers, Actions minutes and the rule that pull requests are held and merged in batches: see `docs/BRANCHING_AND_BUILDS.md`.
