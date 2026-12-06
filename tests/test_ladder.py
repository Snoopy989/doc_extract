from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from doc_extract import ExtractionError, Settings, extract
from doc_extract.ladder import (
    BASE,
    DEFAULT_LADDER,
    Rung,
    is_poor,
    page_score,
    parse_ladder,
    run_ladder,
)
from doc_extract.models import PageGrades
from doc_extract.reader import build_converter

Key = tuple[str, int]


def grades(page: int, layout: float | None = 0.9, ocr: float | None = None) -> PageGrades:
    return PageGrades(page, layout, ocr, None, None, "good", "good")


def stub_rerun(table: dict[Key, float | None], log: list[Key] | None = None) -> Any:
    """Gives each (rung, page) the score in the table, and raises for a score of -1."""

    def rerun(rung: Rung, page: int) -> tuple[PageGrades, Any]:
        if log is not None:
            log.append((rung.name, page))
        score = table[(rung.name, page)]
        if score == -1:
            raise RuntimeError("out of memory")
        return grades(page, score), f"doc:{rung.name}:{page}"

    return rerun


# ---- Scores ----


def test_a_page_score_is_the_mean_of_the_scores_that_exist() -> None:
    assert page_score(PageGrades(1, 0.8, 0.6, None, None, "fair", "fair")) == 0.7
    assert page_score(PageGrades(1, None, None, None, None, "unspecified", "unspecified")) is None
    assert page_score(PageGrades(1, 0.5, None, 0.9, 0.7, "fair", "fair")) == 0.7


def test_a_page_with_no_score_is_not_called_poor() -> None:
    assert is_poor(0.49, 0.5)
    assert not is_poor(0.5, 0.5)
    assert not is_poor(None, 0.5)


# ---- The ladder ----


def test_a_good_page_is_read_once() -> None:
    log: list[Key] = []
    pages, replaced = run_ladder([grades(1, 0.9)], DEFAULT_LADDER, 0.5, stub_rerun({}, log))
    assert log == []
    assert replaced == {}
    page = pages[0]
    assert (page.kept_attempt, page.kept_rung, page.flagged) == (0, "base", False)
    assert [a.rung for a in page.attempts] == ["base"]
    assert page.attempts[0].kept


def test_a_poor_page_climbs_until_it_grades_well() -> None:
    table: dict[Key, float | None] = {("forced_ocr", 2): 0.3, ("high_resolution", 2): 0.8}
    log: list[Key] = []
    pages, replaced = run_ladder(
        [grades(1, 0.9), grades(2, 0.2)], DEFAULT_LADDER, 0.5, stub_rerun(table, log)
    )
    assert log == [("forced_ocr", 2), ("high_resolution", 2)]  # stops before the third rung
    bad = pages[1]
    assert (bad.kept_attempt, bad.kept_rung, bad.flagged) == (2, "high_resolution", False)
    assert bad.score == 0.8
    assert [(a.attempt, a.rung, a.kept) for a in bad.attempts] == [
        (0, "base", False),
        (1, "forced_ocr", False),
        (2, "high_resolution", True),
    ]
    assert bad.attempts[2].settings["ocr_scale"] == 4.0
    assert replaced == {2: "doc:high_resolution:2"}
    assert pages[0].kept_rung == "base"


def test_a_page_that_never_grades_well_is_flagged_and_keeps_its_best_try() -> None:
    table: dict[Key, float | None] = {
        ("forced_ocr", 1): 0.3,
        ("high_resolution", 1): 0.45,
        ("easyocr", 1): 0.4,
    }
    pages, replaced = run_ladder([grades(1, 0.2)], DEFAULT_LADDER, 0.5, stub_rerun(table))
    page = pages[0]
    assert page.flagged
    assert (page.kept_rung, page.score) == ("high_resolution", 0.45)  # the best, not the last
    assert len(page.attempts) == 4
    assert [a.kept for a in page.attempts] == [False, False, True, False]
    assert replaced == {1: "doc:high_resolution:1"}


def test_a_tie_keeps_the_earlier_try() -> None:
    table: dict[Key, float | None] = {
        ("forced_ocr", 1): 0.2,
        ("high_resolution", 1): 0.2,
        ("easyocr", 1): 0.2,
    }
    pages, replaced = run_ladder([grades(1, 0.2)], DEFAULT_LADDER, 0.5, stub_rerun(table))
    assert pages[0].kept_rung == "base"
    assert pages[0].flagged
    assert replaced == {}


def test_an_empty_ladder_flags_a_poor_page_without_retrying() -> None:
    pages, replaced = run_ladder([grades(1, 0.1)], (), 0.5, stub_rerun({}))
    assert pages[0].flagged
    assert len(pages[0].attempts) == 1
    assert replaced == {}


def test_a_ladder_with_one_rung() -> None:
    one = (Rung("forced_ocr", force_ocr=True),)
    pages, _ = run_ladder([grades(1, 0.1)], one, 0.5, stub_rerun({("forced_ocr", 1): 0.9}))
    assert (pages[0].kept_rung, pages[0].flagged) == ("forced_ocr", False)


def test_a_rung_that_fails_is_recorded_and_the_next_still_runs() -> None:
    table: dict[Key, float | None] = {
        ("forced_ocr", 1): -1,
        ("high_resolution", 1): 0.8,
        ("easyocr", 1): 0.9,
    }
    pages, _ = run_ladder([grades(1, 0.1)], DEFAULT_LADDER, 0.5, stub_rerun(table))
    page = pages[0]
    assert page.kept_rung == "high_resolution"
    failed = page.attempts[1]
    assert failed.error == "out of memory"
    assert failed.score is None
    assert not failed.kept


def test_a_page_with_no_grades_cannot_be_judged() -> None:
    pages, _ = run_ladder([grades(1, None, None)], DEFAULT_LADDER, 0.5, stub_rerun({}))
    assert not pages[0].flagged
    assert pages[0].score is None


def test_a_rung_with_no_score_never_beats_a_scored_try() -> None:
    table: dict[Key, float | None] = {
        ("forced_ocr", 1): None,
        ("high_resolution", 1): None,
        ("easyocr", 1): None,
    }
    pages, replaced = run_ladder([grades(1, 0.2)], DEFAULT_LADDER, 0.5, stub_rerun(table))
    assert (pages[0].kept_rung, pages[0].flagged, replaced) == ("base", True, {})


def test_a_stub_grader_decides_the_score() -> None:
    log: list[Key] = []
    pages, _ = run_ladder(
        [grades(1, 0.9)],
        DEFAULT_LADDER,
        0.5,
        stub_rerun({("forced_ocr", 1): 0.9, ("high_resolution", 1): 0.9, ("easyocr", 1): 0.9}, log),
        grader=lambda g: 0.1,
    )
    assert pages[0].flagged  # the stub says every try is poor
    assert len(log) == 3


# ---- Reading the ladder from settings ----


def test_the_default_ladder_goes_from_cheap_to_costly() -> None:
    assert [r.name for r in DEFAULT_LADDER] == ["forced_ocr", "high_resolution", "easyocr"]
    assert BASE.name == "base"


def test_a_ladder_from_json() -> None:
    rungs = parse_ladder(
        '[{"name": "a", "force_ocr": true},'
        ' {"name": "b", "ocr_scale": 2, "ocr_engine": "rapidocr"}]'
    )
    assert rungs == (Rung("a", True), Rung("b", False, 2.0, "rapidocr"))
    assert parse_ladder("[]") == ()


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "{}",
        "[1]",
        '[{"name": ""}]',
        '[{"name": "a", "color": "red"}]',
        '[{"name": "a", "ocr_scale": "big"}]',
        '[{"name": "a", "ocr_scale": 99}]',
        '[{"name": "a", "ocr_scale": 2}]',
        '[{"name": "a", "ocr_engine": "magic"}]',
        '[{"name": "a", "force_ocr": "yes"}]',
        '[{"name": "a"}, {"name": "a"}]',
    ],
)
def test_a_bad_ladder_is_refused(text: str) -> None:
    with pytest.raises(ExtractionError):
        parse_ladder(text)


def test_threshold_and_ladder_from_the_environment() -> None:
    s = Settings.from_env(
        {"DOC_EXTRACT_POOR_THRESHOLD": "0.7", "DOC_EXTRACT_LADDER": '[{"name": "only"}]'}
    )
    assert s.poor_threshold == 0.7
    assert s.ladder == (Rung("only"),)
    assert Settings.from_env({}).ladder == DEFAULT_LADDER
    record = Settings().to_record()
    assert record["ladder"][0]["name"] == "forced_ocr"  # type: ignore[index]
    assert json.dumps(record)  # plain values only


@pytest.mark.parametrize("value", ["high", "1.5", "-0.1"])
def test_a_bad_threshold_is_refused(value: str) -> None:
    with pytest.raises(ExtractionError, match="POOR_THRESHOLD"):
        Settings.from_env({"DOC_EXTRACT_POOR_THRESHOLD": value})


# ---- Through extract ----


def page_scores(layout: float) -> Any:
    return SimpleNamespace(
        layout_score=layout,
        ocr_score=math.nan,
        parse_score=math.nan,
        table_score=math.nan,
        mean_grade=SimpleNamespace(value="poor"),
        low_grade=SimpleNamespace(value="poor"),
    )


def ladder_factory(
    table: dict[Key, float],
    seen: list[Any] | None = None,
    retry_status: str = "success",
    retry_errors: tuple[str, ...] = (),
) -> Any:
    """A fake Docling. The first read gives every page its base score, a retry gives one page."""
    base_pages = sorted(p for (rung, p) in table if rung == "base")

    def factory(settings: Settings, device: str, rung: Rung | None = None) -> Any:
        name = rung.name if rung else "base"
        if seen is not None:
            seen.append(name)

        def convert(path: Path, page_range: tuple[int, int] | None = None) -> Any:
            wanted = [page_range[0]] if page_range else base_pages
            return SimpleNamespace(
                status=SimpleNamespace(value=retry_status if page_range else "success"),
                errors=list(retry_errors) if page_range else [],
                document=f"doc:{name}",
                confidence=SimpleNamespace(
                    pages={p: page_scores(table[(name, p)]) for p in wanted}
                ),
            )

        return SimpleNamespace(convert=convert)

    return factory


def test_extract_runs_the_ladder_on_poor_pages_only(sample_pdf: Path) -> None:
    table = {("base", 1): 0.9, ("base", 2): 0.1, ("forced_ocr", 2): 0.7}
    built: list[Any] = []
    result = extract(
        sample_pdf,
        Settings(device="cpu"),
        converter_factory=ladder_factory(table, built),
        model_fetcher=lambda folder, easy: None,
    )
    assert built == ["base", "forced_ocr"]  # one converter per rung, built when needed
    assert result.document == "doc:base"
    assert result.replacements == {2: "doc:forced_ocr"}
    assert result.flagged_pages == ()
    page2 = result.pages[1]
    assert (page2.kept_rung, page2.kept_attempt) == ("forced_ocr", 1)
    out = result.to_dict()
    assert out["replaced_pages"] == [2]
    assert out["pages"][1]["attempts"][1]["rung"] == "forced_ocr"
    assert out["flagged_pages"] == []


def test_a_partial_retry_keeps_its_problems_in_the_warnings(sample_pdf: Path) -> None:
    table = {("base", 1): 0.1, ("forced_ocr", 1): 0.8}
    result = extract(
        sample_pdf,
        Settings(device="cpu"),
        converter_factory=ladder_factory(
            table, retry_status="partial_success", retry_errors=("font missing",)
        ),
        model_fetcher=lambda folder, easy: None,
    )
    assert result.pages[0].kept_rung == "forced_ocr"
    assert result.warnings == ("page 1 (forced_ocr): font missing",)


def test_a_retry_that_fails_is_a_failed_attempt(sample_pdf: Path) -> None:
    table = {
        ("base", 1): 0.1,
        ("forced_ocr", 1): 0.9,
        ("high_resolution", 1): 0.9,
        ("easyocr", 1): 0.9,
    }
    result = extract(
        sample_pdf,
        Settings(device="cpu"),
        converter_factory=ladder_factory(table, retry_status="failure", retry_errors=("boom",)),
    )
    page = result.pages[0]
    assert page.flagged
    assert all("boom" in (a.error or "") for a in page.attempts[1:])
    assert result.replacements == {}


def test_full_output_includes_the_winning_retry_documents(sample_pdf: Path) -> None:
    class Doc:
        def __init__(self, name: str) -> None:
            self.name = name

        def export_to_dict(self) -> dict[str, str]:
            return {"doc": self.name}

    table = {("base", 1): 0.1, ("forced_ocr", 1): 0.8}
    factory = ladder_factory(table)

    def wrapped(settings: Settings, device: str, rung: Rung | None = None) -> Any:
        inner = factory(settings, device, rung)

        def convert(path: Path, page_range: tuple[int, int] | None = None) -> Any:
            out = inner.convert(path, page_range)
            out.document = Doc(rung.name if rung else "base")
            return out

        return SimpleNamespace(convert=convert)

    result = extract(sample_pdf, Settings(device="cpu"), converter_factory=wrapped)
    full = result.to_dict(include_document=True)
    assert full["document"] == {"doc": "base"}
    assert full["replacement_documents"] == {"1": {"doc": "forced_ocr"}}
    assert "replacement_documents" not in result.to_dict()


def test_extract_flags_a_page_that_stays_poor(sample_pdf: Path) -> None:
    table = {
        ("base", 1): 0.1,
        ("forced_ocr", 1): 0.2,
        ("high_resolution", 1): 0.2,
        ("easyocr", 1): 0.3,
    }
    result = extract(sample_pdf, Settings(device="cpu"), converter_factory=ladder_factory(table))
    assert result.flagged_pages == (1,)
    assert result.pages[0].kept_rung == "easyocr"
    assert result.to_dict()["flagged_pages"] == [1]


def test_ocr_off_or_an_empty_ladder_retries_nothing_but_still_flags(sample_pdf: Path) -> None:
    table = {("base", 1): 0.1}
    built: list[Any] = []
    for settings in (Settings(device="cpu", do_ocr=False), Settings(device="cpu", ladder=())):
        result = extract(sample_pdf, settings, converter_factory=ladder_factory(table, built))
        page = result.pages[0]
        assert [a.rung for a in page.attempts] == ["base"]
        assert page.attempts[0].kept
        assert page.score == 0.1
        assert page.flagged  # no retry ran, but a poor page is still flagged
    assert set(built) == {"base"}


def test_a_retry_that_gives_no_grades_is_recorded_as_a_failed_try(sample_pdf: Path) -> None:
    def factory(settings: Settings, device: str, rung: Rung | None = None) -> Any:
        def convert(path: Path, page_range: tuple[int, int] | None = None) -> Any:
            pages = {} if rung else {1: page_scores(0.1)}
            return SimpleNamespace(
                status=SimpleNamespace(value="success"),
                errors=[],
                document="d",
                confidence=SimpleNamespace(pages=pages),
            )

        return SimpleNamespace(convert=convert)

    result = extract(sample_pdf, Settings(device="cpu"), converter_factory=factory)
    page = result.pages[0]
    assert page.flagged
    assert all(a.error for a in page.attempts[1:])
    assert "no grades" in (page.attempts[1].error or "")


def test_the_grader_can_be_replaced(sample_pdf: Path) -> None:
    table = {
        ("base", 1): 0.9,
        ("forced_ocr", 1): 0.9,
        ("high_resolution", 1): 0.9,
        ("easyocr", 1): 0.9,
    }
    result = extract(
        sample_pdf,
        Settings(device="cpu"),
        converter_factory=ladder_factory(table),
        grader=lambda g: 0.0,
    )
    assert result.flagged_pages == (1,)


# ---- The real converter takes each rung ----


@pytest.mark.parametrize("engine", ["auto", "rapidocr", "easyocr"])
def test_the_real_converter_builds_for_every_engine(engine: str) -> None:
    rung = Rung("x", force_ocr=True, ocr_scale=2.0, ocr_engine=engine)
    assert build_converter(Settings(device="cpu"), "cpu", rung) is not None
    assert build_converter(Settings(device="cpu"), "cpu", Rung("plain")) is not None
