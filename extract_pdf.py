"""
extract_pdf.py

Extracts text from PDF files and writes each as a .txt file,
ready for GraphRAG ingestion.

Usage:
    python extract_pdf.py                          # process ./input/ -> ./output/
    python extract_pdf.py --input ./pdfs           # custom input dir
    python extract_pdf.py --input a.pdf b.pdf      # specific files
    python extract_pdf.py --input ./pdfs --output ./rag_input
"""

import argparse
import sys
from pathlib import Path

import pymupdf  # PyMuPDF


def extract_text(pdf_path: Path) -> str:
    """Extract and return all text from a PDF file."""
    doc = pymupdf.open(pdf_path)
    pages = []
    for page in doc:
        text = page.get_text("text")
        if text.strip():
            pages.append(text)
    doc.close()
    return "\n\n".join(pages)


def process(input_paths: list[Path], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)

    pdfs = []
    for p in input_paths:
        if p.is_dir():
            pdfs.extend(sorted(p.rglob("*.pdf")))
        elif p.suffix.lower() == ".pdf":
            pdfs.append(p)
        else:
            print(f"Skipping (not a PDF or directory): {p}")

    if not pdfs:
        print("No PDF files found.")
        sys.exit(1)

    print(f"Found {len(pdfs)} PDF(s). Writing to: {output_dir}\n")

    for pdf in pdfs:
        out_file = output_dir / (pdf.stem + ".txt")
        try:
            text = extract_text(pdf)
            out_file.write_text(text, encoding="utf-8")
            print(f"  [OK]  {pdf.name}  ->  {out_file.name}  ({len(text):,} chars)")
        except Exception as exc:
            print(f"  [ERR] {pdf.name}: {exc}")

    print("\nDone.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract PDF text for GraphRAG.")
    parser.add_argument(
        "--input", "-i",
        nargs="+",
        default=["input"],
        metavar="PATH",
        help="PDF file(s) or directory to process (default: ./input/)",
    )
    parser.add_argument(
        "--output", "-o",
        default="output",
        metavar="DIR",
        help="Directory for .txt output files (default: ./output/)",
    )
    args = parser.parse_args()

    input_paths = [Path(p) for p in args.input]
    output_dir = Path(args.output)

    process(input_paths, output_dir)


if __name__ == "__main__":
    main()
