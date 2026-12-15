"""Tools for setting the poor page threshold from real documents.

Two steps, run by hand on a folder of sample documents:

1. ``score``: reads every PDF and image file in a folder with the retry ladder off, and prints one
   row per page with Docling's scores and the page score the ladder compares. ``--csv`` also
   writes the rows with an empty ``label`` column, to fill in by hand with ``good`` or ``bad``.
2. ``suggest``: reads that labeled CSV and suggests a threshold just above where the bad pages
   are, with how many good pages it would send up the ladder.

    python -m doc_extract.page_scores score samples/ --csv scores.csv
    python -m doc_extract.page_scores suggest scores.csv

A page is poor when its score is under the threshold, so a threshold catches a bad page only when
it is above that page's score.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import math
import os
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from .models import ExtractionError, ExtractionResult
from .reader import FILE_TYPES, extract
from .settings import ENV_DEVICE, ENV_MODEL_CACHE, Settings

#: Columns of the score table and the CSV. ``label`` is left empty for hand labeling.
COLUMNS = (
    "file",
    "page",
    "layout",
    "ocr",
    "parse",
    "table",
    "page_score",
    "mean_grade",
    "low_grade",
    "label",
)
GOOD = "good"
BAD = "bad"
#: Only these file types are graded by Docling. Word and PowerPoint files have no page scores.
GRADED_TYPES = ("pdf", "image")

Extractor = Callable[[Path, Settings], ExtractionResult]


@dataclass(frozen=True)
class PageRow:
    file: str
    page: int
    layout: float | None
    ocr: float | None
    parse: float | None
    table: float | None
    page_score: float | None
    mean_grade: str
    low_grade: str
    label: str = ""

    def cells(self) -> list[str]:
        return [_cell(getattr(self, name)) for name in COLUMNS]


def _cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def find_files(folder: Path) -> list[Path]:
    """Every PDF and image file under the folder, in a stable order."""
    graded = {ext for ext, kind in FILE_TYPES.items() if kind in GRADED_TYPES}
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in graded)


def score_settings(settings: Settings) -> Settings:
    """The same settings with the retry ladder off, so each page shows its first read.

    Picture descriptions are off too: they do not change the scores and would only add time.
    """
    return dataclasses.replace(settings, ladder=(), pictures="off")


def _default_extract(path: Path, settings: Settings) -> ExtractionResult:
    return extract(path, settings)


def score_files(
    files: Iterable[Path],
    folder: Path,
    settings: Settings,
    extractor: Extractor = _default_extract,
    errors: TextIO | None = None,
) -> list[PageRow]:
    """One row per page. A file that cannot be read is reported and skipped."""
    errors = errors or sys.stderr
    use = score_settings(settings)
    rows: list[PageRow] = []
    for path in files:
        name = path.relative_to(folder).as_posix() if path.is_relative_to(folder) else str(path)
        print(f"reading {name}", file=errors, flush=True)
        try:
            result = extractor(path, use)
        except ExtractionError as exc:
            print(f"  skipped: {exc}", file=errors, flush=True)
            continue
        if not result.pages:
            print("  skipped: Docling gave no page grades", file=errors, flush=True)
        rows.extend(
            PageRow(
                file=name,
                page=p.page,
                layout=p.layout_score,
                ocr=p.ocr_score,
                parse=p.parse_score,
                table=p.table_score,
                page_score=p.score,
                mean_grade=p.mean_grade,
                low_grade=p.low_grade,
            )
            for p in result.pages
        )
    return rows


def format_table(rows: Sequence[PageRow]) -> str:
    """A plain text table, columns padded to fit. The empty label column is left out."""
    columns = COLUMNS[:-1]
    body = [r.cells()[: len(columns)] for r in rows]
    widths = [max([len(c), *(len(line[i]) for line in body)]) for i, c in enumerate(columns)]
    lines = ["  ".join(c.ljust(w) for c, w in zip(columns, widths, strict=True)).rstrip()]
    lines.append("  ".join("-" * w for w in widths))
    lines.extend(
        "  ".join(v.ljust(w) for v, w in zip(line, widths, strict=True)).rstrip() for line in body
    )
    return "\n".join(lines)


def write_csv(rows: Sequence[PageRow], out: TextIO) -> None:
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    writer.writerows(r.cells() for r in rows)


@dataclass(frozen=True)
class Labeled:
    file: str
    page: str
    score: float
    bad: bool


def read_labels(source: TextIO, errors: TextIO | None = None) -> list[Labeled]:
    """The labeled rows with a score. Rows with no label or no score are counted and skipped."""
    errors = errors or sys.stderr
    reader = csv.DictReader(source)
    missing = {"file", "page", "page_score", "label"} - set(reader.fieldnames or ())
    if missing:
        raise ExtractionError(f"The CSV has no {', '.join(sorted(missing))} column.")
    rows: list[Labeled] = []
    unlabeled = unscored = 0
    for line, row in enumerate(reader, start=2):
        label = (row["label"] or "").strip().lower()
        if not label:
            unlabeled += 1
            continue
        if label not in (GOOD, BAD):
            raise ExtractionError(f"Line {line}: label must be good or bad, not {label!r}.")
        text = (row["page_score"] or "").strip()
        if not text:
            unscored += 1
            continue
        try:
            score = float(text)
        except ValueError:
            raise ExtractionError(f"Line {line}: page_score {text!r} is not a number.") from None
        rows.append(Labeled(row["file"], row["page"], score, label == BAD))
    if unlabeled:
        print(f"{unlabeled} row(s) have no label and were left out.", file=errors)
    if unscored:
        print(f"{unscored} labeled row(s) have no page score and were left out.", file=errors)
    return rows


@dataclass(frozen=True)
class Outcome:
    threshold: float
    bad_caught: int
    bad_missed: int
    good_flagged: int

    @property
    def mistakes(self) -> int:
        return self.bad_missed + self.good_flagged


def outcome(rows: Sequence[Labeled], threshold: float) -> Outcome:
    """What a threshold does: a page under it is poor and goes up the ladder."""
    bad = [r for r in rows if r.bad]
    caught = sum(r.score < threshold for r in bad)
    flagged = sum(r.score < threshold for r in rows if not r.bad)
    return Outcome(threshold, caught, len(bad) - caught, flagged)


def _just_above(score: float) -> float:
    """The smallest two place threshold that is above the score, so the page is caught."""
    return min(1.0, math.floor(score * 100 + 1e-9) / 100 + 0.01)


@dataclass(frozen=True)
class Suggestion:
    catch_all: Outcome
    fewest_mistakes: Outcome
    bad_scores: tuple[float, ...]
    good_scores: tuple[float, ...]


def suggest(rows: Sequence[Labeled]) -> Suggestion:
    """Two candidates, from thresholds 0.00 to 1.00 in steps of 0.01.

    catch_all is just above the highest scoring bad page, so every labeled bad page is caught.
    fewest_mistakes has the fewest bad pages missed plus good pages flagged. A tie goes to the
    threshold that misses fewer bad pages, then to the lower threshold.
    """
    bad = tuple(sorted(r.score for r in rows if r.bad))
    good = tuple(sorted(r.score for r in rows if not r.bad))
    if not bad:
        raise ExtractionError("No row is labeled bad, so there is nothing to set a threshold by.")
    candidates = [outcome(rows, n / 100) for n in range(101)]
    best = min(candidates, key=lambda o: (o.mistakes, o.bad_missed, o.threshold))
    return Suggestion(outcome(rows, _just_above(bad[-1])), best, bad, good)


def _spread(scores: Sequence[float]) -> str:
    if not scores:
        return "none"
    mid = scores[len(scores) // 2]
    return (
        f"{len(scores)} pages, lowest {scores[0]:.4f}, middle {mid:.4f}, highest {scores[-1]:.4f}"
    )


def format_suggestion(s: Suggestion, current: float) -> str:
    def line(name: str, o: Outcome) -> str:
        return (
            f"{name}: {o.threshold:.2f}  catches {o.bad_caught} of "
            f"{o.bad_caught + o.bad_missed} bad pages, sends {o.good_flagged} of "
            f"{len(s.good_scores)} good pages up the ladder"
        )

    now = outcome(
        [Labeled("", "", x, True) for x in s.bad_scores]
        + [Labeled("", "", x, False) for x in s.good_scores],
        current,
    )
    lines = [
        f"bad pages:  {_spread(s.bad_scores)}",
        f"good pages: {_spread(s.good_scores)}",
        "",
        line("current threshold", now),
        line("catches every bad page", s.catch_all),
        line("fewest mistakes", s.fewest_mistakes),
        "",
        "Suggested: "
        f"DOC_EXTRACT_POOR_THRESHOLD={s.catch_all.threshold:.2f}"
        + (
            ""
            if s.catch_all.threshold == s.fewest_mistakes.threshold
            else f" (or {s.fewest_mistakes.threshold:.2f} if one high scoring bad page is an "
            "outlier and the extra retries cost too much)"
        ),
    ]
    return "\n".join(lines)


def main(
    argv: list[str] | None = None,
    extractor: Extractor = _default_extract,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m doc_extract.page_scores",
        description="Score sample pages and suggest a poor page threshold.",
    )
    sub = parser.add_subparsers(dest="mode", required=True)
    score = sub.add_parser("score", help="Score every page of the PDF and image files in a folder.")
    score.add_argument("folder", type=Path)
    score.add_argument("--csv", type=Path, help="Also write the rows here, with a label column.")
    score.add_argument("--device", choices=["gpu", "cpu"], help="Overrides DOC_EXTRACT_DEVICE.")
    score.add_argument("--model-cache", type=Path, help="Overrides DOC_EXTRACT_MODEL_CACHE.")
    score.add_argument(
        "--sort", choices=["file", "score"], default="file", help="Row order (default file)."
    )
    pick = sub.add_parser("suggest", help="Suggest a threshold from a labeled CSV.")
    pick.add_argument("csv", type=Path)
    args = parser.parse_args(argv)

    try:
        if args.mode == "suggest":
            with args.csv.open(newline="", encoding="utf-8") as f:
                rows = read_labels(f)
            current = Settings.from_env().poor_threshold
            print(format_suggestion(suggest(rows), current))
            return 0

        folder: Path = args.folder
        if not folder.is_dir():
            raise ExtractionError(f"No such folder: {folder}")
        env = dict(os.environ)
        if args.device:
            env[ENV_DEVICE] = args.device
        if args.model_cache:
            env[ENV_MODEL_CACHE] = str(args.model_cache)
        settings = Settings.from_env(env)
        files = find_files(folder)
        if not files:
            raise ExtractionError(f"No PDF or image files in {folder}.")
        page_rows = score_files(files, folder, settings, extractor)
    except (ExtractionError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.sort == "score":
        page_rows.sort(key=lambda r: (r.page_score is None, r.page_score or 0.0, r.file, r.page))
    print(format_table(page_rows))
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8") as f:
            write_csv(page_rows, f)
        print(f"\nWrote {len(page_rows)} rows to {args.csv}.")
        print("Fill the label column with good or bad, then run suggest on it.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
