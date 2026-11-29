# Enhancements

Ideas to come back to. Nothing here is built yet.

## 1. Explore PDF extractors (decision: PyMuPDF is dropped for now)

The first script used PyMuPDF. It is released under the AGPL version 3, and the worker built from this package is delivered to consulting customers. Delivering a combined work triggers the AGPL, which can require licensing and sharing the whole worker under the same terms. To avoid that, the package will use a permissive extractor instead. Not legal advice, so check before relying on any of this.

Candidates to compare:

| Library | Licence | What to check |
| --- | --- | --- |
| pypdfium2 | Apache 2.0 or BSD | Text quality, page numbers, font sizes for heading detection. First choice. |
| pdfminer.six | MIT | Layout analysis, speed |
| pdfplumber | MIT | Tables |
| pypdf | BSD | Text quality on harder files |
| docling | check before use | Layout and tables, heavy because it uses models |

How to compare: run each on a sample of the real books and score them on text order, missing or garbled text, page numbers, heading detection, tables, speed and memory. Verify each library's licence when choosing.

Revisit PyMuPDF only if every permissive option is clearly worse. Then the choices are a commercial licence from Artifex, or running PyMuPDF as a separate program that this package calls over the command line, with a lawyer's review first.

## 2. Embedded content that is not extracted today

The package returns text, headings and Word tables only. Everything below is skipped or comes out badly.

| Content | PDF | Word |
| --- | --- | --- |
| Pictures, photos, diagrams | skipped | skipped |
| Text inside images (scans, screenshots) | skipped, needs OCR | skipped, needs OCR |
| Captions and alt text for figures | not tied to the figure | skipped |
| Tables | come out as plain lines, order may be wrong | work, but merged cells are not handled |
| Charts and graphs | skipped | skipped |
| Equations and formulas | come out as odd characters or are lost | skipped |
| Text boxes and sidebars | order may be wrong | skipped |
| Footnotes and endnotes | mixed into the page text | skipped |
| Headers and footers | repeat on every page | skipped |
| Comments and tracked changes | not applicable | skipped |
| Hyperlinks (the link target) | skipped | skipped |
| Embedded files and objects (a spreadsheet inside a document) | skipped | skipped |
| Form fields and annotations | skipped | not applicable |

Possible approaches: OCR for images and scans, a table detector for PDFs, describing figures with a vision model and storing the description as text, converting equations to text, and returning images and charts as separate items with their page number so the app can show them.

## 3. Vision models for pages the normal extractor handles badly

Idea: keep the cheap extractor for normal text pages. Draw only the flagged pages (image only, tables, equations, garbled text, scans) as images and send them to an open vision model that returns markdown. The model runs on the vLLM server through its OpenAI style API, so it plugs in as an optional "page reader" and needs no new infrastructure. It depends on the issue flags and logs described in the worker notes, which tell us which pages to send.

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

## 4. Seen on two real books (an outlier analysis textbook and an anomaly detection book)

- Running page headers and page numbers end up in the text, for example "42 CHAPTER 2. PROBABILISTIC MODELS FOR OUTLIER DETECTION" at the start of a page. A fix is to drop short first or last lines that repeat across pages once digits are ignored. It needs a safe threshold so real headings are not removed.
- Equations come out garbled: subscripts flatten (`Xi`), summation signs and fractions lose their structure, and an equation can split a paragraph in two.
- Tables flatten into a run of words, with columns mixed together.
- Axis labels and tick numbers from charts leak into the text (`-3 -2 -1 0 1 2 3 0 0.05 0.1`).
- Each PDF page is one block of about 3000 characters. The worker's chunking has to split it, and the page number must follow each chunk.
- Pages that are only a picture return no text (4 of 65 pages in one book, such as the cover).
- Some PDFs have a junk metadata title (reportlab writes "untitled"). The worker should fall back to the file name when the title looks useless.

## 5. Other ideas

- PDFs with no outline: detect headings from font size, since today they come only from the PDF's own bookmarks.
- Paragraph breaks in PDFs from the vertical gap between lines. Today each page is one block unless the text has blank lines.
- Remove repeated page headers, footers and page numbers from PDFs, so they do not end up inside chunks.
- Multi column pages in PDFs, where reading order can be wrong.
- Legacy Word `.doc` files, which need a conversion step.
- More file types (PowerPoint, HTML, plain text, Excel).
