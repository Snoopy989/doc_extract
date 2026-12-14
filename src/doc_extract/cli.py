"""Command line use: doc_extract FILE prints a short summary as JSON."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import extract
from .models import ExtractionError
from .settings import ENV_DEVICE, ENV_MODEL_CACHE, ENV_PICTURES, Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="doc_extract",
        description="Extract a PDF, Word, PowerPoint, image or saved HTML file with Docling.",
    )
    parser.add_argument("file", help="A .pdf, .docx, .pptx, image or .html file")
    parser.add_argument("--device", choices=["gpu", "cpu"], help="Overrides DOC_EXTRACT_DEVICE.")
    parser.add_argument("--model-cache", type=Path, help="Overrides DOC_EXTRACT_MODEL_CACHE.")
    parser.add_argument("--full", action="store_true", help="Include the whole Docling document.")
    parser.add_argument("--markdown", action="store_true", help="Print Markdown, not JSON.")
    parser.add_argument(
        "--merged",
        action="store_true",
        help="Swap pages a retry read better into the document for --markdown and --full.",
    )
    parser.add_argument(
        "--pictures",
        choices=["off", "describe"],
        help="Overrides DOC_EXTRACT_PICTURES. describe needs the DOC_EXTRACT_PICTURE_ settings.",
    )
    args = parser.parse_args(argv)
    try:
        # Arguments replace the environment before anything is validated, so a bad value in an
        # environment variable that an argument overrides is not an error.
        env = dict(os.environ)
        if args.device:
            env[ENV_DEVICE] = args.device
        if args.model_cache:
            env[ENV_MODEL_CACHE] = str(args.model_cache)
        if args.pictures:
            env[ENV_PICTURES] = args.pictures
        result = extract(args.file, Settings.from_env(env))
    except ExtractionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    if args.markdown:
        sys.stdout.write(result.markdown(merged=args.merged) + "\n")
        return 0
    json.dump(
        result.to_dict(include_document=args.full, merged=args.merged),
        sys.stdout,
        indent=2,
        ensure_ascii=False,
    )
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
