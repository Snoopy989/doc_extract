from __future__ import annotations

import math
from enum import Enum
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from doc_extract import (
    DeviceError,
    ExtractionError,
    Settings,
    UnsupportedFileType,
    extract,
)
from doc_extract.device import (
    GpuProbe,
    build_kind,
    check_device,
    describe,
    probe_cuda,
    probe_gpu,
    visible_kinds,
)
from doc_extract.ladder import Rung
from doc_extract.reader import MODELS_MARKER, build_converter, ensure_models

CPU = Settings(device="cpu")
NO_GPU = GpuProbe(False, "PyTorch found no NVIDIA GPU")
HAS_GPU = GpuProbe(True, "Test GPU")


class Grade(Enum):
    GOOD = "good"
    POOR = "poor"


class FakeDocument:
    def export_to_markdown(self) -> str:
        return "# Title\n\nText"

    def export_to_dict(self) -> dict[str, Any]:
        return {"schema_name": "DoclingDocument", "texts": []}


def fake_converter(
    status: str = "success",
    errors: tuple[str, ...] = (),
    pages: dict[int, Any] | None = None,
    seen: list[tuple[Settings, str]] | None = None,
) -> Any:
    """A stand in for Docling's converter. It returns what the real one would."""

    def factory(settings: Settings, device: str, rung: Rung | None = None) -> Any:
        if seen is not None:
            seen.append((settings, device))

        def convert(path: Path, page_range: tuple[int, int] | None = None) -> Any:
            return SimpleNamespace(
                status=SimpleNamespace(value=status),
                errors=list(errors),
                document=FakeDocument(),
                confidence=SimpleNamespace(pages=pages or {}),
            )

        return SimpleNamespace(convert=convert)

    return factory


def scores(layout: float, ocr: float = math.nan, grade: Grade = Grade.GOOD) -> Any:
    return SimpleNamespace(
        layout_score=layout,
        ocr_score=ocr,
        parse_score=0.9,
        table_score=math.nan,
        mean_grade=grade,
        low_grade=Grade.POOR,
    )


# ---- The device check ----


def test_gpu_with_no_gpu_gives_a_structured_error(sample_pdf: Path) -> None:
    seen: list[tuple[Settings, str]] = []
    with pytest.raises(DeviceError) as caught:
        extract(
            sample_pdf,
            Settings(device="gpu"),
            gpu_probe=lambda: NO_GPU,
            converter_factory=fake_converter(seen=seen),
        )
    assert caught.value.asked == "gpu"
    assert caught.value.found == "PyTorch found no NVIDIA GPU"
    assert "does not fall back to CPU" in str(caught.value)
    assert seen == []  # the file was never read


def test_gpu_with_a_gpu_uses_cuda(sample_pdf: Path) -> None:
    seen: list[tuple[Settings, str]] = []
    result = extract(
        sample_pdf,
        Settings(device="gpu"),
        gpu_probe=lambda: HAS_GPU,
        converter_factory=fake_converter(seen=seen),
    )
    assert seen[0][1] == "cuda"
    assert result.record["device"] == "cuda"


def test_cpu_is_used_only_when_set_and_never_probes(sample_pdf: Path) -> None:
    def boom() -> GpuProbe:
        raise AssertionError("cpu must not look for a GPU")

    result = extract(sample_pdf, CPU, gpu_probe=boom, converter_factory=fake_converter())
    assert result.record["device"] == "cpu"


def test_check_device_returns_names() -> None:
    assert check_device("cpu") == "cpu"
    assert check_device("gpu", lambda: HAS_GPU) == "cuda"


def test_real_probe_reports_without_crashing() -> None:
    found = probe_gpu()
    assert isinstance(found.available, bool)
    assert found.detail
    assert probe_cuda is probe_gpu  # the old name still works


def test_build_kind_follows_the_pytorch_build() -> None:
    assert build_kind("13.2", None) == "nvidia"
    assert build_kind(None, "7.14.0") == "amd"
    assert build_kind(None, None) is None


def test_visible_kinds_reads_the_device_files() -> None:
    assert visible_kinds(lambda p: p == "/dev/kfd") == ["amd"]
    assert visible_kinds(lambda p: p == "/dev/nvidiactl") == ["nvidia"]
    assert visible_kinds(lambda p: False) == []
    assert isinstance(visible_kinds(), list)


def test_describe_a_working_gpu() -> None:
    assert describe("amd", True, "Radeon", []) == GpuProbe(True, "Radeon", "amd")


def test_describe_a_cpu_build() -> None:
    found = describe(None, False, "", ["nvidia"])
    assert not found.available
    assert "CPU build" in found.detail


def test_describe_no_gpu_of_either_kind() -> None:
    assert describe("nvidia", False, "", []).detail == "PyTorch found no NVIDIA GPU"
    assert describe("amd", False, "", []).detail == "PyTorch found no AMD GPU"


@pytest.mark.parametrize(
    ("kind", "seen", "build", "use"),
    [
        ("nvidia", "amd", "NVIDIA (CUDA)", "AMD (ROCm)"),
        ("amd", "nvidia", "AMD (ROCm)", "NVIDIA (CUDA)"),
    ],
)
def test_the_wrong_kind_of_gpu_gives_a_structured_error(
    sample_pdf: Path, kind: Any, seen: Any, build: str, use: str
) -> None:
    probe = describe(kind, False, "", [seen])
    with pytest.raises(DeviceError) as caught:
        extract(sample_pdf, Settings(device="gpu"), gpu_probe=lambda: probe)
    assert caught.value.asked == "gpu"
    assert f"the {build} build of PyTorch" in caught.value.found
    assert f"Use the {use} image" in caught.value.found


# ---- Settings ----


def test_default_device_is_gpu() -> None:
    assert Settings().device == "gpu"
    assert Settings.from_env({}).device == "gpu"


def test_settings_from_the_environment(tmp_path: Path) -> None:
    s = Settings.from_env(
        {
            "DOC_EXTRACT_DEVICE": " CPU ",
            "DOC_EXTRACT_MODEL_CACHE": str(tmp_path),
            "DOC_EXTRACT_THREADS": "8",
        }
    )
    assert (s.device, s.model_cache, s.num_threads) == ("cpu", tmp_path, 8)
    assert s.to_record()["model_cache"] == str(tmp_path)
    assert Settings().to_record()["model_cache"] is None


@pytest.mark.parametrize(
    "env",
    [
        {"DOC_EXTRACT_DEVICE": "tpu"},
        {"DOC_EXTRACT_THREADS": "many"},
        {"DOC_EXTRACT_THREADS": "0"},
    ],
)
def test_bad_settings_are_refused(env: dict[str, str]) -> None:
    with pytest.raises(ExtractionError):
        Settings.from_env(env)


def test_settings_read_the_real_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DOC_EXTRACT_DEVICE", "cpu")
    assert Settings.from_env().device == "cpu"


# ---- File types and errors ----


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ExtractionError, match="No such file"):
        extract(tmp_path / "nope.pdf", CPU)


@pytest.mark.parametrize(("name", "hint"), [("old.doc", ".docx"), ("old.ppt", ".pptx")])
def test_old_formats_say_what_to_do(tmp_path: Path, name: str, hint: str) -> None:
    path = tmp_path / name
    path.write_bytes(b"x")
    with pytest.raises(UnsupportedFileType, match=hint):
        extract(path, CPU)


def test_other_types_are_refused(tmp_path: Path) -> None:
    path = tmp_path / "sheet.xlsx"
    path.write_bytes(b"x")
    with pytest.raises(UnsupportedFileType, match="PDF, Word"):
        extract(path, CPU)


def test_a_failed_read_becomes_extraction_error(sample_pdf: Path) -> None:
    with pytest.raises(ExtractionError, match="could not read"):
        extract(
            sample_pdf,
            CPU,
            converter_factory=fake_converter(status="failure", errors=("bad xref",)),
        )


def test_a_crash_inside_docling_becomes_extraction_error(sample_pdf: Path) -> None:
    def factory(settings: Settings, device: str, rung: Rung | None = None) -> Any:
        def convert(path: Path, page_range: tuple[int, int] | None = None) -> Any:
            raise RuntimeError("model missing")

        return SimpleNamespace(convert=convert)

    with pytest.raises(ExtractionError, match="model missing"):
        extract(sample_pdf, CPU, converter_factory=factory)


def test_our_own_errors_pass_through(sample_pdf: Path) -> None:
    def factory(settings: Settings, device: str, rung: Rung | None = None) -> Any:
        def convert(path: Path, page_range: tuple[int, int] | None = None) -> Any:
            raise ExtractionError("already worded")

        return SimpleNamespace(convert=convert)

    with pytest.raises(ExtractionError, match=r"^already worded$"):
        extract(sample_pdf, CPU, converter_factory=factory)


# ---- Results ----


def test_pdf_and_image_results_carry_page_grades(sample_pdf: Path, sample_png: Path) -> None:
    pages = {2: scores(0.8, 0.7, Grade.POOR), 1: scores(0.95)}
    for path, kind in [(sample_pdf, "pdf"), (sample_png, "image")]:
        result = extract(path, CPU, converter_factory=fake_converter(pages=pages))
        assert result.file_type == kind
        assert [p.page for p in result.pages] == [1, 2]  # sorted
        assert result.graded
        assert result.pages[0].ocr_score is None  # NaN becomes None
        assert result.pages[0].layout_score == 0.95
        assert result.pages[1].mean_grade == "poor"
        assert result.pages[1].low_grade == "poor"


def test_partial_success_keeps_the_warnings(sample_pdf: Path) -> None:
    result = extract(
        sample_pdf,
        CPU,
        converter_factory=fake_converter(status="partial_success", errors=("page 3 failed",)),
    )
    assert result.status == "partial_success"
    assert result.warnings == ("page 3 failed",)


def test_the_record_names_the_extractor_and_settings(sample_pdf: Path) -> None:
    result = extract(
        sample_pdf, Settings(device="cpu", num_threads=2), converter_factory=fake_converter()
    )
    assert result.record["extractor"].startswith("doc_extract ")
    assert result.record["docling"] != ""
    assert result.record["settings"]["num_threads"] == 2
    assert result.record["settings"]["device"] == "cpu"


def test_json_and_markdown(sample_pdf: Path) -> None:
    result = extract(sample_pdf, CPU, converter_factory=fake_converter(pages={1: scores(0.9)}))
    brief = result.to_dict()
    assert "document" not in brief
    assert brief["pages"][0]["page"] == 1
    full = result.to_dict(include_document=True)
    assert full["document"]["schema_name"] == "DoclingDocument"
    assert result.markdown().startswith("# Title")
    assert not extract(sample_pdf, CPU, converter_factory=fake_converter()).graded


def test_settings_default_to_the_environment(
    sample_pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DOC_EXTRACT_DEVICE", "cpu")
    result = extract(sample_pdf, converter_factory=fake_converter())
    assert result.record["device"] == "cpu"


# ---- Real Docling. Word and PowerPoint need no downloaded models, so they run for real. ----


def test_word_is_read_for_real(sample_docx: Path) -> None:
    result = extract(sample_docx, CPU)
    assert result.file_type == "docx"
    assert result.status == "success"
    assert not result.graded  # Docling does not grade Word files
    text = result.markdown()
    assert "A Title" in text
    assert "The tides follow the moon." in text
    assert "alpha" in text  # the table cell
    assert result.to_dict(include_document=True)["document"]["tables"]


def test_powerpoint_is_read_for_real(sample_pptx: Path) -> None:
    result = extract(sample_pptx, CPU)
    assert result.file_type == "pptx"
    assert "Slide title" in result.markdown()
    assert "Body text on the slide" in result.markdown()


def test_the_real_converter_builds_for_cpu_and_gpu_settings(tmp_path: Path) -> None:
    for device in ("cpu", "cuda"):
        converter = build_converter(Settings(device="cpu", model_cache=tmp_path), device)
        assert converter is not None
    assert build_converter(CPU, "cpu") is not None


# ---- Switches from the environment ----


def test_ocr_and_table_switches_from_the_environment() -> None:
    s = Settings.from_env({"DOC_EXTRACT_OCR": "off", "DOC_EXTRACT_TABLES": "No"})
    assert (s.do_ocr, s.do_table_structure) == (False, False)
    s = Settings.from_env({"DOC_EXTRACT_OCR": "1", "DOC_EXTRACT_TABLES": " TRUE "})
    assert (s.do_ocr, s.do_table_structure) == (True, True)
    assert Settings.from_env({}).do_ocr is True


def test_a_bad_switch_is_refused() -> None:
    with pytest.raises(ExtractionError, match="DOC_EXTRACT_OCR"):
        Settings.from_env({"DOC_EXTRACT_OCR": "maybe"})


# ---- The model cache ----


def test_an_empty_cache_is_filled_once_for_a_pdf(sample_pdf: Path, tmp_path: Path) -> None:
    cache = tmp_path / "models"
    fetched: list[Path] = []
    settings = Settings(device="cpu", model_cache=cache)
    for _ in range(2):
        extract(
            sample_pdf,
            settings,
            converter_factory=fake_converter(),
            model_fetcher=lambda folder, easy: fetched.append(folder),
        )
    assert fetched == [cache]  # the second run reuses it
    assert (cache / MODELS_MARKER).is_file()


def test_easyocr_models_are_fetched_only_when_the_ladder_needs_them(
    sample_pdf: Path, tmp_path: Path
) -> None:
    asked: list[bool] = []

    def fetch(folder: Path, easy: bool) -> None:
        asked.append(easy)

    cases = [
        (Settings(device="cpu", model_cache=tmp_path / "a"), True),
        (Settings(device="cpu", model_cache=tmp_path / "b", ladder=()), False),
        (Settings(device="cpu", model_cache=tmp_path / "c", do_ocr=False), False),
    ]
    for settings, _ in cases:
        extract(sample_pdf, settings, converter_factory=fake_converter(), model_fetcher=fetch)
    assert asked == [want for _, want in cases]


def test_a_new_docling_version_fetches_again(tmp_path: Path) -> None:
    (tmp_path / MODELS_MARKER).write_text("0.0.1\n")
    fetched: list[Path] = []
    ensure_models(
        Settings(device="cpu", model_cache=tmp_path),
        "pdf",
        lambda folder, easy: fetched.append(folder),
    )
    assert fetched == [tmp_path]


@pytest.mark.parametrize("file_type", ["docx", "pptx"])
def test_word_and_powerpoint_never_download_models(file_type: str, tmp_path: Path) -> None:
    def boom(folder: Path, easyocr: bool) -> None:
        raise AssertionError("no download for this type")

    ensure_models(Settings(device="cpu", model_cache=tmp_path), file_type, boom)
    assert not (tmp_path / MODELS_MARKER).exists()


def test_no_cache_setting_means_no_fetch() -> None:
    def boom(folder: Path, easyocr: bool) -> None:
        raise AssertionError("no cache folder was set")

    ensure_models(Settings(device="cpu"), "pdf", boom)


def test_a_failed_download_says_where_and_why(sample_pdf: Path, tmp_path: Path) -> None:
    def fail(folder: Path, easyocr: bool) -> None:
        raise OSError("no route to host")

    with pytest.raises(ExtractionError, match="no route to host"):
        extract(
            sample_pdf,
            Settings(device="cpu", model_cache=tmp_path),
            converter_factory=fake_converter(),
            model_fetcher=fail,
        )
    assert not (tmp_path / MODELS_MARKER).exists()


def test_a_converter_that_cannot_be_built_is_an_extraction_error(sample_pdf: Path) -> None:
    def factory(settings: Settings, device: str, rung: Rung | None = None) -> Any:
        raise ImportError("a part is missing")

    with pytest.raises(ExtractionError, match="a part is missing"):
        extract(sample_pdf, CPU, converter_factory=factory)
