# Enhancements

Ideas to come back to. Nothing here is built yet, except where it says done.

## 1. PDF extractor choice (done)

Docling is now the only extractor, so the earlier comparison of PDF libraries is closed. PyMuPDF stays dropped because of its AGPL licence, and pypdfium2, pdfminer, pdfplumber and pypdf are no longer used. Docling itself is MIT licensed. Check the licence of each model it downloads before using it in a product.

## 2. Embedded content, to recheck with Docling

The earlier list of skipped content (pictures, charts, equations, footnotes, headers and footers, hyperlinks, form fields) was written for the old extractor. Docling handles layout, tables and OCR, and has options for equations, code and picture descriptions that are off by default here. Recheck each item on real pages, and turn on only what the tests show to be worth the time.

## 3. Vision models for pages Docling still handles badly

Idea: keep the normal Docling pipeline for most pages. Draw only the flagged pages (the retry ladder will flag them) (image only, tables, equations, garbled text, scans) as images and send them to an open vision model that returns markdown. The model runs on the vLLM server through its OpenAI style API, so it plugs in as an optional "page reader" and needs no new infrastructure. It depends on the issue flags and logs described in the worker notes, which tell us which pages to send.

Candidates to try (verify each licence on its Hugging Face page, including the weights, before use):

| Model | Size | Notes |
| --- | --- | --- |
| DeepSeek OCR | 3B | Page image to markdown, tables as HTML. Code is MIT. Docs target Nvidia GPUs. |
| Granite Docling | 258M | IBM. Tiny. Tables and formulas as LaTeX. |
| olmOCR 2 | 8B | Allen AI. English only. Equations as LaTeX. Built for large batches. |
| PaddleOCR VL | 0.9B | Tables, charts, old documents. |
| dots.ocr, Qwen3 VL | 3B and up | General vision models that read documents. |

Avoid or check carefully: Chandra (OpenRAIL), Nanonets OCR (licence unclear), and, as far as I know, Marker, Surya, MinerU and Nougat (restrictive licences).

Where to look: Hugging Face, models page, filter Tasks to Image Text to Text, search "OCR", filter Licenses to mit or apache 2.0. Rankings: OmniDocBench (github.com/opendatalab/OmniDocBench), olmOCR Bench, OCRBench. Most scores are reported by the authors, so test on our own pages.

Pilot plan: pick about 20 hard pages from the real books (tables, equations, a scan, two columns), run each candidate, and score tables, equations and reading order by eye. Watch for invented text, speed per page and GPU memory. Decide after that.

Risks: vision models are slower than text extraction, they can invent text that is not on the page, and they need a GPU. Use them only on flagged pages, and record in the logs which pages were read by a model.

## 4. Seen on two real books with the old extractor (recheck with Docling)

- Running page headers and page numbers end up in the text, for example "42 CHAPTER 2. PROBABILISTIC MODELS FOR OUTLIER DETECTION" at the start of a page. A fix is to drop short first or last lines that repeat across pages once digits are ignored. It needs a safe threshold so real headings are not removed.
- Equations come out garbled: subscripts flatten (`Xi`), summation signs and fractions lose their structure, and an equation can split a paragraph in two.
- Tables flatten into a run of words, with columns mixed together.
- Axis labels and tick numbers from charts leak into the text (`-3 -2 -1 0 1 2 3 0 0.05 0.1`).
- Each PDF page is one block of about 3000 characters. The worker's chunking has to split it, and the page number must follow each chunk.
- Pages that are only a picture return no text (4 of 65 pages in one book, such as the cover).
- Some PDFs have a junk metadata title (reportlab writes "untitled"). The worker should fall back to the file name when the title looks useless.

## 5. Other ideas

- Web pages (a separate issue).
- Tune the retry ladder: the 0.5 threshold is a placeholder, so pick it from real pages with `python -m doc_extract.page_scores`. (Merging replaced pages back into one document is done: `result.merged_document()`.)
- Picture descriptions (done, off by default, `DOC_EXTRACT_PICTURES=describe`). Still to try: skip logos with Docling's picture classifier (a local model), and pick the vision model for the vLLM server.
- Legacy Word `.doc` and PowerPoint `.ppt` files, which need a conversion step.
- Excel and plain text.
