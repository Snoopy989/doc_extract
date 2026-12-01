"""Command line use: doc_extract FILE prints the result as JSON."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__, extract
from .models import ExtractionError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="doc_extract", description="Extract a PDF or Word file.")
    parser.add_argument("file", help="A .pdf or .docx file")
    args = parser.parse_args(argv)
    try:
        doc = extract(args.file)
    except ExtractionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    json.dump(
        {**doc.to_dict(), "extractor": f"doc_extract {__version__}"},
        sys.stdout,
        indent=2,
        ensure_ascii=False,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
