"""Reads a file with Docling and returns its structured document with the page grades."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from .device import GpuProbe, check_device, probe_cuda
from .ladder import BASE, Grader, Rung, page_score, run_ladder
from .models import (
    ExtractionError,
    ExtractionResult,
    PageAttempt,
    PageGrades,
    UnsupportedFileType,
)
from .settings import Settings

#: Docling input format names by file extension. Excel and web pages are not read yet.
FILE_TYPES: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".pptx": "pptx",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".tif": "image",
    ".tiff": "image",
    ".bmp": "image",
    ".webp": "image",
}

OLD_FORMATS = {".doc": ".docx", ".ppt": ".pptx"}

#: Builds a Docling converter from the settings, the device that was checked and, for a retry,
#: the rung of the ladder to apply.
ConverterFactory = Callable[[Settings, str, Rung | None], Any]
#: Downloads Docling's models into a folder. The flag asks for the EasyOCR models too.
ModelFetcher = Callable[[Path, bool], None]

#: Written into the model cache folder when the models are complete, with the Docling version.
MODELS_MARKER = ".doc_extract_models"


def fetch_models(folder: Path, with_easyocr: bool = False) -> None:
    """Downloads the models Docling needs for PDF and image files into the folder."""
    from docling.utils.model_downloader import download_models

    download_models(output_dir=folder, with_easyocr=with_easyocr)


def ensure_models(settings: Settings, file_type: str, fetcher: ModelFetcher) -> None:
    """Fills the model cache folder once, so an empty folder works on the first run.

    Docling treats a folder it is given as models that already exist, and does not download into
    it. So the models are fetched here first. Only PDF and image files need models, and Word and
    PowerPoint files never trigger a download. A new Docling version fetches again.
    """
    folder = settings.model_cache
    if folder is None or file_type not in ("pdf", "image"):
        return
    marker = folder / MODELS_MARKER
    easyocr = settings.do_ocr and any(r.ocr_engine == "easyocr" for r in settings.ladder)
    version = _docling_version() + ("+easyocr" if easyocr else "")
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() == version:
        return
    try:
        folder.mkdir(parents=True, exist_ok=True)
        fetcher(folder, easyocr)
        marker.write_text(version + "\n", encoding="utf-8")
    except Exception as exc:
        raise ExtractionError(
            f"The models could not be downloaded into {folder} ({exc}). "
            "Check that this machine can reach Hugging Face, or fill the folder another way."
        ) from exc


def build_converter(settings: Settings, device: str, rung: Rung | None = None) -> Any:
    """The real Docling converter, with a rung of the ladder applied for a retry.

    Imported here, so importing doc_extract stays fast.
    """
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import (
        EasyOcrOptions,
        OcrAutoOptions,
        OcrMode,
        PdfPipelineOptions,
        RapidOcrOptions,
    )
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    options = PdfPipelineOptions(
        accelerator_options=AcceleratorOptions(
            device=AcceleratorDevice.CUDA if device == "cuda" else AcceleratorDevice.CPU,
            num_threads=settings.num_threads,
        ),
        do_ocr=settings.do_ocr,
        do_table_structure=settings.do_table_structure,
    )
    if settings.model_cache is not None:
        options.artifacts_path = settings.model_cache
    if rung is not None:
        engines = {"auto": OcrAutoOptions, "rapidocr": RapidOcrOptions, "easyocr": EasyOcrOptions}
        extra: dict[str, Any] = {}
        if rung.force_ocr:
            extra["mode"] = OcrMode.FULL_PAGE
        if rung.ocr_scale is not None:
            extra["scale"] = rung.ocr_scale
        options.do_ocr = True
        options.ocr_options = engines[rung.ocr_engine](**extra)
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX, InputFormat.PPTX, InputFormat.IMAGE],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=options),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=options),
        },
    )


def _number(value: object) -> float | None:
    """A score as a plain float, or None when Docling left it empty (NaN)."""
    if value is None:
        return None
    number = float(value)  # type: ignore[arg-type]
    return None if math.isnan(number) else round(number, 4)


def _grade(value: object) -> str:
    return str(getattr(value, "value", value))


def _page_grades(confidence: Any) -> tuple[PageGrades, ...]:
    pages = getattr(confidence, "pages", None) or {}
    return tuple(
        PageGrades(
            page=int(number),
            layout_score=_number(scores.layout_score),
            ocr_score=_number(scores.ocr_score),
            parse_score=_number(scores.parse_score),
            table_score=_number(scores.table_score),
            mean_grade=_grade(scores.mean_grade),
            low_grade=_grade(scores.low_grade),
        )
        for number, scores in sorted(pages.items())
    )


def _first_attempt(g: PageGrades) -> PageAttempt:
    """The single attempt of a page when the ladder is off, so every page has its record."""
    return PageAttempt(
        attempt=0,
        rung=BASE.name,
        settings=BASE.to_dict(),
        layout_score=g.layout_score,
        ocr_score=g.ocr_score,
        parse_score=g.parse_score,
        table_score=g.table_score,
        mean_grade=g.mean_grade,
        low_grade=g.low_grade,
        score=page_score(g),
        kept=True,
    )


def _rerunner(
    path: Path, settings: Settings, device: str, factory: ConverterFactory
) -> Callable[[Rung, int], tuple[PageGrades, Any]]:
    """Reads one page again with a rung. One converter is built per rung and reused."""
    converters: dict[str, Any] = {}

    def rerun(rung: Rung, page: int) -> tuple[PageGrades, Any]:
        if rung.name not in converters:
            converters[rung.name] = factory(settings, device, rung)
        converted = converters[rung.name].convert(path, page_range=(page, page))
        grades = _page_grades(getattr(converted, "confidence", None))
        match = [g for g in grades if g.page == page] or list(grades)
        if not match:
            raise ExtractionError(f"Docling gave no grades for page {page}.")
        return match[0], converted.document

    return rerun


def _docling_version() -> str:
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("docling")
    except PackageNotFoundError:  # pragma: no cover
        return "unknown"


def extract(
    path: str | Path,
    settings: Settings | None = None,
    *,
    gpu_probe: Callable[[], GpuProbe] | None = None,
    converter_factory: ConverterFactory = build_converter,
    model_fetcher: ModelFetcher = fetch_models,
    grader: Grader = page_score,
) -> ExtractionResult:
    """Reads a PDF, Word, PowerPoint or image file with Docling.

    The settings default to the environment (see Settings.from_env). With device "gpu" and no
    NVIDIA GPU, this raises DeviceError and does not read the file.
    """
    from . import __version__

    p = Path(path)
    if not p.is_file():
        raise ExtractionError(f"No such file: {p}")
    suffix = p.suffix.lower()
    if suffix in OLD_FORMATS:
        raise UnsupportedFileType(
            f"{p.name}: the old {suffix} format is not supported. Save it as {OLD_FORMATS[suffix]}."
        )
    file_type = FILE_TYPES.get(suffix)
    if file_type is None:
        raise UnsupportedFileType(
            f"{p.name}: only PDF, Word (.docx), PowerPoint (.pptx) and image files are supported."
        )

    use = settings or Settings.from_env()
    device = check_device(use.device, gpu_probe or probe_cuda)
    ensure_models(use, file_type, model_fetcher)
    try:
        converter = converter_factory(use, device, None)
        converted = converter.convert(p)
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"{p.name}: Docling could not read this file ({exc}).") from exc

    status = str(getattr(converted.status, "value", converted.status)).lower()
    if status not in ("success", "partial_success"):
        reasons = "; ".join(str(e) for e in converted.errors) or status
        raise ExtractionError(f"{p.name}: Docling could not read this file ({reasons}).")

    pages = _page_grades(getattr(converted, "confidence", None))
    replacements: dict[int, Any] = {}
    if pages and use.do_ocr and use.ladder:
        pages, replacements = run_ladder(
            pages,
            use.ladder,
            use.poor_threshold,
            _rerunner(p, use, device, converter_factory),
            grader,
        )
    elif pages:
        pages = tuple(replace(g, score=page_score(g), attempts=(_first_attempt(g),)) for g in pages)

    return ExtractionResult(
        path=str(p),
        file_type=file_type,
        document=converted.document,
        pages=pages,
        replacements=replacements,
        status=status,
        warnings=tuple(str(e) for e in converted.errors),
        record={
            "extractor": f"doc_extract {__version__}",
            "docling": _docling_version(),
            "device": device,
            "settings": use.to_record(),
        },
    )
