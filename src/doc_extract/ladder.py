"""The retry ladder: a poor page is read again with stronger settings, and every try is recorded."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from .models import ExtractionError, PageAttempt, PageGrades

OCR_ENGINES = ("auto", "rapidocr", "easyocr")


@dataclass(frozen=True)
class Rung:
    """One set of settings to try on a page. A rung can be changed or added in the settings."""

    name: str
    #: Read the whole page as an image with OCR, even where the PDF has a text layer.
    force_ocr: bool = False
    #: OCR resolution. None keeps Docling's default.
    ocr_scale: float | None = None
    #: "auto" lets Docling choose, or name an engine.
    ocr_engine: str = "auto"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


#: The first try. Not part of the ladder list.
BASE = Rung("base")

#: Ordered from cheap to costly. These are starting points, not tuned values.
DEFAULT_LADDER: tuple[Rung, ...] = (
    Rung("forced_ocr", force_ocr=True),
    Rung("high_resolution", force_ocr=True, ocr_scale=4.0, ocr_engine="rapidocr"),
    Rung("easyocr", force_ocr=True, ocr_scale=3.0, ocr_engine="easyocr"),
)

#: A page whose score is below this is poor. 0.5 is where Docling itself starts to call a score
#: "poor". It is a placeholder. Docling does not document its cutoffs for this use, so the real
#: value will be set from our own test results.
DEFAULT_POOR_THRESHOLD = 0.5

Grader = Callable[[PageGrades], float | None]
#: Reads one page again with a rung. Returns its grades and its document, or raises.
Rerun = Callable[[Rung, int], tuple[PageGrades, Any]]


def parse_ladder(text: str) -> tuple[Rung, ...]:
    """Reads a ladder from JSON: a list of objects with name and the optional rung settings.

    An empty list turns the ladder off.
    """
    try:
        data = json.loads(text)
    except ValueError:
        raise ExtractionError("The ladder must be JSON, a list of rungs.") from None
    if not isinstance(data, list):
        raise ExtractionError("The ladder must be a list of rungs.")
    rungs: list[Rung] = []
    for item in data:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
            raise ExtractionError('Each rung needs a name, for example {"name": "forced_ocr"}.')
        unknown = set(item) - {"name", "force_ocr", "ocr_scale", "ocr_engine"}
        if unknown:
            raise ExtractionError(f"Rung {item['name']!r} has unknown settings: {sorted(unknown)}.")
        scale = item.get("ocr_scale")
        if scale is not None and (isinstance(scale, bool) or not isinstance(scale, int | float)):
            raise ExtractionError(f"Rung {item['name']!r}: ocr_scale must be a number.")
        if scale is not None and not 0.5 <= scale <= 8:
            raise ExtractionError(f"Rung {item['name']!r}: ocr_scale must be from 0.5 to 8.")
        engine = item.get("ocr_engine", "auto")
        if engine not in OCR_ENGINES:
            raise ExtractionError(
                f"Rung {item['name']!r}: ocr_engine must be one of {OCR_ENGINES}."
            )
        if scale is not None and engine == "auto":
            # Docling's automatic engine rebuilds its options and drops the scale.
            raise ExtractionError(
                f"Rung {item['name']!r}: ocr_scale needs ocr_engine rapidocr or easyocr, "
                "because the auto engine ignores it."
            )
        force = item.get("force_ocr", False)
        if not isinstance(force, bool):
            raise ExtractionError(f"Rung {item['name']!r}: force_ocr must be true or false.")
        rungs.append(Rung(item["name"], force, float(scale) if scale is not None else None, engine))
    if len({r.name for r in rungs}) != len(rungs):
        raise ExtractionError("Each rung needs its own name.")
    return tuple(rungs)


def page_score(grades: PageGrades) -> float | None:
    """One number for a page: the mean of the scores Docling gave. None when it gave none."""
    scores = [
        s
        for s in (grades.layout_score, grades.ocr_score, grades.parse_score, grades.table_score)
        if s is not None
    ]
    return round(sum(scores) / len(scores), 4) if scores else None


def is_poor(score: float | None, threshold: float) -> bool:
    """A page with no score cannot be judged, so it is not called poor."""
    return score is not None and score < threshold


def _attempt(n: int, rung: Rung, grades: PageGrades | None, score: float | None) -> PageAttempt:
    return PageAttempt(
        attempt=n,
        rung=rung.name,
        settings=rung.to_dict(),
        layout_score=grades.layout_score if grades else None,
        ocr_score=grades.ocr_score if grades else None,
        parse_score=grades.parse_score if grades else None,
        table_score=grades.table_score if grades else None,
        mean_grade=grades.mean_grade if grades else None,
        low_grade=grades.low_grade if grades else None,
        score=score,
    )


def run_ladder(
    first: Sequence[PageGrades],
    rungs: Sequence[Rung],
    threshold: float,
    rerun: Rerun,
    grader: Grader = page_score,
) -> tuple[tuple[PageGrades, ...], dict[int, Any]]:
    """Gives each poor page the next rung until it grades well or the rungs run out.

    Returns the kept grades for every page, and the document of each page whose kept result came
    from a later rung. A page that is still poor is flagged, never dropped. The best score is
    kept, and a tie keeps the earlier try. A rung that fails is recorded with its error and the
    next rung still runs.
    """
    kept_pages: list[PageGrades] = []
    replacements: dict[int, Any] = {}
    for base in first:
        best_score = grader(base)
        attempts = [_attempt(0, BASE, base, best_score)]
        best = (0, base, None)  # attempt number, grades, replacement document
        for number, rung in enumerate(rungs, start=1):
            if not is_poor(best_score, threshold):
                break
            try:
                grades, document = rerun(rung, base.page)
            except Exception as exc:
                failed = _attempt(number, rung, None, None)
                attempts.append(
                    PageAttempt(**{**asdict(failed), "error": str(exc) or type(exc).__name__})
                )
                continue
            score = grader(grades)
            attempts.append(_attempt(number, rung, grades, score))
            if score is not None and (best_score is None or score > best_score):
                best, best_score = (number, grades, document), score
        number, grades, document = best
        if document is not None:
            replacements[base.page] = document
        attempts = [PageAttempt(**{**asdict(a), "kept": a.attempt == number}) for a in attempts]
        kept_pages.append(
            PageGrades(
                page=base.page,
                layout_score=grades.layout_score,
                ocr_score=grades.ocr_score,
                parse_score=grades.parse_score,
                table_score=grades.table_score,
                mean_grade=grades.mean_grade,
                low_grade=grades.low_grade,
                score=best_score,
                flagged=is_poor(best_score, threshold),
                kept_attempt=number,
                kept_rung=attempts[number].rung,
                attempts=tuple(attempts),
            )
        )
    return tuple(kept_pages), replacements
