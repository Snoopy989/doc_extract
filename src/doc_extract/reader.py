"""Reads a file with Docling and returns its structured document with the page grades."""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .device import GpuProbe, check_device, probe_cuda
from .models import ExtractionError, ExtractionResult, PageGrades, UnsupportedFileType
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

#: Builds a Docling converter from the settings and the device that was checked.
ConverterFactory = Callable[[Settings, str], Any]
#: Downloads Docling's models into a folder.
ModelFetcher = Callable[[Path], None]

#: Written into the model cache folder when the models are complete, with the Docling version.
MODELS_MARKER = ".doc_extract_models"


def fetch_models(folder: Path) -> None:
    """Downloads the models Docling needs for PDF and image files into the folder."""
    from docling.utils.model_downloader import download_models

    download_models(output_dir=folder)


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
    version = _docling_version()
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() == version:
        return
    try:
        folder.mkdir(parents=True, exist_ok=True)
        fetcher(folder)
        marker.write_text(version + "\n", encoding="utf-8")
    except Exception as exc:
        raise ExtractionError(
            f"The models could not be downloaded into {folder} ({exc}). "
            "Check that this machine can reach Hugging Face, or fill the folder another way."
        ) from exc


def build_converter(settings: Settings, device: str) -> Any:
    """The real Docling converter. Imported here, so importing doc_extract stays fast."""
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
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
        converter = converter_factory(use, device)
        converted = converter.convert(p)
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"{p.name}: Docling could not read this file ({exc}).") from exc

    status = str(getattr(converted.status, "value", converted.status)).lower()
    if status not in ("success", "partial_success"):
        reasons = "; ".join(str(e) for e in converted.errors) or status
        raise ExtractionError(f"{p.name}: Docling could not read this file ({reasons}).")

    return ExtractionResult(
        path=str(p),
        file_type=file_type,
        document=converted.document,
        pages=_page_grades(getattr(converted, "confidence", None)),
        status=status,
        warnings=tuple(str(e) for e in converted.errors),
        record={
            "extractor": f"doc_extract {__version__}",
            "docling": _docling_version(),
            "device": device,
            "settings": use.to_record(),
        },
    )
