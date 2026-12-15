from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from doc_extract import page_scores as ps
from doc_extract.models import ExtractionError, ExtractionResult, PageGrades
from doc_extract.settings import Settings


def _grades(page: int, score: float | None) -> PageGrades:
    return PageGrades(
        page=page,
        layout_score=score,
        ocr_score=None,
        parse_score=score,
        table_score=None,
        mean_grade="fair",
        low_grade="poor",
        score=score,
    )


def _result(path: Path, pages: tuple[PageGrades, ...]) -> ExtractionResult:
    return ExtractionResult(
        path=str(path),
        file_type="pdf",
        document=None,
        pages=pages,
        status="success",
        warnings=(),
        record={},
    )


def _fake(seen: list[Settings]) -> ps.Extractor:
    def run(path: Path, settings: Settings) -> ExtractionResult:
        seen.append(settings)
        if path.name == "broken.pdf":
            raise ExtractionError("cannot read")
        if path.name == "blank.png":
            return _result(path, ())
        return _result(path, (_grades(1, 0.9), _grades(2, 0.31), _grades(3, None)))

    return run


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    root = tmp_path / "samples"
    (root / "sub").mkdir(parents=True)
    for name in ("a.pdf", "sub/b.PDF", "broken.pdf", "blank.png", "notes.docx", "readme.txt"):
        (root / name).write_bytes(b"x")
    return root


def test_find_files_keeps_only_graded_types(folder: Path) -> None:
    names = [p.relative_to(folder).as_posix() for p in ps.find_files(folder)]
    assert names == ["a.pdf", "blank.png", "broken.pdf", "sub/b.PDF"]


def test_score_turns_the_ladder_off_and_writes_a_labeling_csv(
    folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[Settings] = []
    out = tmp_path / "scores.csv"
    args = ["score", str(folder), "--device", "cpu", "--model-cache", str(tmp_path)]
    args += ["--csv", str(out)]
    code = ps.main(
        args,
        extractor=_fake(seen),
    )
    assert code == 0
    assert seen and all(s.ladder == () and s.device == "cpu" for s in seen)
    captured = capsys.readouterr()
    assert "skipped: cannot read" in captured.err
    assert "no page grades" in captured.err
    assert "page_score" in captured.out and "sub/b.PDF" in captured.out
    with out.open(newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 6
    assert list(rows[0]) == list(ps.COLUMNS)
    assert rows[1]["page_score"] == "0.3100" and rows[1]["label"] == ""
    assert rows[2]["page_score"] == "" and rows[2]["ocr"] == ""


def test_score_can_sort_by_score(folder: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ps.main(["score", str(folder), "--sort", "score"], extractor=_fake([])) == 0
    body = capsys.readouterr().out.splitlines()[2:]
    assert "0.3100" in body[0] and body[-1].split()[-3:] == ["3", "fair", "poor"]


def test_score_reports_a_missing_or_empty_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert ps.main(["score", str(tmp_path / "nope")], extractor=_fake([])) == 1
    assert "No such folder" in capsys.readouterr().err
    assert ps.main(["score", str(tmp_path)], extractor=_fake([])) == 1
    assert "No PDF or image files" in capsys.readouterr().err


def test_files_outside_the_folder_keep_their_full_path(tmp_path: Path) -> None:
    other = tmp_path / "x.pdf"
    rows = ps.score_files([other], tmp_path / "elsewhere", Settings(), _fake([]), io.StringIO())
    assert rows[0].file == str(other)


def test_default_extractor_calls_extract(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls: list[tuple[Path, Settings]] = []
    done = _result(tmp_path, ())

    def fake(path: Path, settings: Settings) -> ExtractionResult:
        calls.append((path, settings))
        return done

    monkeypatch.setattr(ps, "extract", fake)
    assert ps._default_extract(tmp_path, Settings()) is done
    assert calls == [(tmp_path, Settings())]


def _labeled(tmp_path: Path, rows: list[tuple[str, str]]) -> Path:
    path = tmp_path / "labeled.csv"
    with path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(ps.COLUMNS)
        for n, (score, label) in enumerate(rows, start=1):
            writer.writerow(["a.pdf", n, "", "", "", "", score, "fair", "poor", label])
    return path


def test_suggest_is_just_above_the_bad_pages(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _labeled(
        tmp_path,
        [
            ("0.2000", "bad"),
            ("0.3500", "BAD"),
            ("0.4210", "bad"),
            ("0.6000", "good"),
            ("0.8000", "good"),
            ("0.9000", ""),
            ("", "good"),
        ],
    )
    assert ps.main(["suggest", str(path)]) == 0
    captured = capsys.readouterr()
    assert "DOC_EXTRACT_POOR_THRESHOLD=0.43" in captured.out
    assert "catches every bad page: 0.43  catches 3 of 3 bad pages, sends 0 of 2" in captured.out
    assert "1 row(s) have no label" in captured.err
    assert "1 labeled row(s) have no page score" in captured.err


def test_suggest_offers_a_lower_threshold_when_a_bad_page_is_an_outlier() -> None:
    rows = [
        ps.Labeled("f", str(i), s, bad)
        for i, (s, bad) in enumerate(
            [(0.2, True), (0.25, True), (0.85, True), (0.5, False), (0.6, False), (0.7, False)]
        )
    ]
    s = ps.suggest(rows)
    assert s.catch_all.threshold == 0.86 and s.catch_all.good_flagged == 3
    assert s.fewest_mistakes.threshold == 0.26 and s.fewest_mistakes.mistakes == 1
    text = ps.format_suggestion(s, 0.5)
    assert "(or 0.26 if one high scoring bad page is an outlier" in text
    assert "current threshold: 0.50  catches 2 of 3" in text


def test_suggest_needs_a_bad_page_and_valid_rows(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert ps.main(["suggest", str(_labeled(tmp_path, [("0.9", "good")]))]) == 1
    assert "No row is labeled bad" in capsys.readouterr().err
    assert ps.main(["suggest", str(_labeled(tmp_path, [("0.9", "meh")]))]) == 1
    assert "label must be good or bad" in capsys.readouterr().err
    assert ps.main(["suggest", str(_labeled(tmp_path, [("high", "bad")]))]) == 1
    assert "is not a number" in capsys.readouterr().err
    other = tmp_path / "other.csv"
    other.write_text("file,page\n")
    assert ps.main(["suggest", str(other)]) == 1
    assert "no label, page_score column" in capsys.readouterr().err
    assert ps.main(["suggest", str(tmp_path / "missing.csv")]) == 1


def test_spread_of_nothing() -> None:
    assert ps._spread(()) == "none"
