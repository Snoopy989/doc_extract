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

## 2. Other ideas

- PDFs with no outline: detect headings from font size, since today they come only from the PDF's own bookmarks.
- Paragraph breaks in PDFs from the vertical gap between lines. Today each page is one block unless the text has blank lines.
- Remove repeated page headers, footers and page numbers from PDFs, so they do not end up inside chunks.
- Multi column pages, footnotes and sidebars in PDFs, where reading order can be wrong.
- Table detection in PDFs. Today a table in a PDF comes out as plain text lines. Word tables already work.
- Pictures: captions and text inside images (needs OCR). Today images are ignored.
- Word: text boxes, footnotes, headers and footers, and merged table cells.
- OCR for scanned PDFs.
- Legacy Word `.doc` files, which need a conversion step.
- Table extraction as structured data.
- More file types (PowerPoint, HTML, plain text).
