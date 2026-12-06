"""Command line use: doc_extract FILE prints a short summary as JSON."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import extract
from .models import ExtractionError
from .settings import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="doc_extract",
        description="Extract a PDF, Word, PowerPoint or image file with Docling.",
    )
    parser.add_argument("file", help="A .pdf, .docx, .pptx or image file")
    parser.add_argument("--device", choices=["gpu", "cpu"], help="Overrides DOC_EXTRACT_DEVICE.")
    parser.add_argument("--model-cache", type=Path, help="Overrides DOC_EXTRACT_MODEL_CACHE.")
    parser.add_argument("--full", action="store_true", help="Include the whole Docling document.")
    parser.add_argument("--markdown", action="store_true", help="Print Markdown, not JSON.")
    args = parser.parse_args(argv)
    try:
        base = Settings.from_env()
        settings = Settings(
            device=args.device or base.device,
            model_cache=args.model_cache or base.model_cache,
            num_threads=base.num_threads,
            do_ocr=base.do_ocr,
            do_table_structure=base.do_table_structure,
        )
        result = extract(args.file, settings)
    except ExtractionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.markdown:
        sys.stdout.write(result.markdown() + "\n")
        return 0
    json.dump(result.to_dict(include_document=args.full), sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
