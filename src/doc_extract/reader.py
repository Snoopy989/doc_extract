"""Reads a file with Docling and returns its structured document with the page grades."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .device import GpuProbe, check_device, probe_gpu
from .ladder import Grader, Rung, page_score, run_ladder
from .models import (
    ExtractionError,
    ExtractionResult,
    PageGrades,
    UnsupportedFileType,
)
from .settings import Settings

#: Docling input format names by file extension. Excel is not read yet.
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
    ".html": "html",
    ".htm": "html",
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
        ConvertPipelineOptions,
        EasyOcrOptions,
        OcrAutoOptions,
        OcrMode,
        PdfPipelineOptions,
        RapidOcrOptions,
    )
    from docling.document_converter import (
        DocumentConverter,
        ImageFormatOption,
        PdfFormatOption,
        PowerpointFormatOption,
        WordFormatOption,
    )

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
    _picture_options(options, settings)
    if rung is not None:
        engines = {"auto": OcrAutoOptions, "rapidocr": RapidOcrOptions, "easyocr": EasyOcrOptions}
        extra: dict[str, Any] = {}
        if rung.force_ocr:
            extra["mode"] = OcrMode.FULL_PAGE
        if rung.ocr_scale is not None:
            extra["scale"] = rung.ocr_scale
        options.do_ocr = True
        options.ocr_options = engines[rung.ocr_engine](**extra)
    # Word and PowerPoint use Docling's simple pipeline, which takes only the picture settings.
    office = ConvertPipelineOptions(accelerator_options=options.accelerator_options)
    _picture_options(office, settings)
    return DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX, InputFormat.PPTX, InputFormat.IMAGE],
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=options),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=options),
            InputFormat.DOCX: WordFormatOption(pipeline_options=office),
            InputFormat.PPTX: PowerpointFormatOption(pipeline_options=office),
        },
    )


def _picture_options(options: Any, settings: Settings) -> None:
    """Turns on picture descriptions through the vision model server, when the settings ask."""
    if settings.pictures != "describe":
        return
    from docling.datamodel.pipeline_options import PictureDescriptionApiOptions

    headers = {"Authorization": f"Bearer {settings.picture_key}"} if settings.picture_key else {}
    options.enable_remote_services = True
    options.do_picture_description = True
    options.picture_description_options = PictureDescriptionApiOptions(
        url=settings.picture_url,  # type: ignore[arg-type]  # pydantic turns it into a URL
        params={"model": settings.picture_model},
        headers=headers,
        prompt=settings.picture_prompt,
        timeout=settings.picture_timeout,
        picture_area_threshold=settings.picture_min_area,
    )


def _check_pictures(document: Any, settings: Settings) -> list[str]:
    """Marks each description with the model that wrote it, and lists the pictures that got none.

    Docling does not fail a file when the server cannot describe a picture: it logs the error and
    leaves the description empty. Those pictures are reported as warnings and keep no description.
    Pictures skipped as too small have no description at all and are not reported.
    """
    if settings.pictures != "describe":
        return []
    missing: list[str] = []
    for picture in getattr(document, "pictures", None) or ():
        meta = getattr(picture, "meta", None)
        description = getattr(meta, "description", None)
        if description is None:
            continue
        if not str(description.text or "").strip():
            picture.meta.description = None
            missing.append(picture.self_ref)
            continue
        description.created_by = settings.picture_model
    if not missing:
        return []
    return [
        f"{len(missing)} picture(s) could not be described by {settings.picture_model} "
        f"({', '.join(missing[:5])}{', ...' if len(missing) > 5 else ''}). The text is kept."
    ]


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


def _rerunner(
    path: Path,
    settings: Settings,
    device: str,
    factory: ConverterFactory,
    problems: dict[tuple[str, int], tuple[str, ...]],
) -> Callable[[Rung, int], tuple[PageGrades, Any]]:
    """Reads one page again with a rung. One converter is built per rung and reused.

    A retry that Docling reports as failed raises, so it is recorded as a failed attempt. The
    problems of a partial success are kept in `problems`, keyed by rung and page.
    """
    converters: dict[str, Any] = {}

    def rerun(rung: Rung, page: int) -> tuple[PageGrades, Any]:
        if rung.name not in converters:
            converters[rung.name] = factory(settings, device, rung)
        converted = converters[rung.name].convert(path, page_range=(page, page))
        status = str(getattr(converted.status, "value", converted.status)).lower()
        found = tuple(str(e) for e in converted.errors)
        if status not in ("success", "partial_success"):
            raise ExtractionError(
                f"Docling could not read page {page} ({'; '.join(found) or status})."
            )
        found += tuple(_check_pictures(converted.document, settings))
        if found:
            problems[(rung.name, page)] = found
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
    """Reads a PDF, Word, PowerPoint, image or saved HTML file with Docling.

    The settings default to the environment (see Settings.from_env). With device "gpu" and no
    GPU of the kind PyTorch was built for, this raises DeviceError and does not read the file.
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
            f"{p.name}: only PDF, Word (.docx), PowerPoint (.pptx), image and HTML files are "
            "supported."
        )
    if file_type == "html":
        # A saved web page. It needs no GPU and no models, so the device is not checked.
        from .web import extract_html

        result = extract_html(p.read_bytes(), None, settings)
        return dataclasses.replace(result, path=str(p))

    use = settings or Settings.from_env()
    device = check_device(use.device, gpu_probe or probe_gpu)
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
    warnings = [str(e) for e in converted.errors]
    warnings.extend(_check_pictures(converted.document, use))
    replacements: dict[int, Any] = {}
    if pages:
        problems: dict[tuple[str, int], tuple[str, ...]] = {}
        # With OCR off or an empty ladder no retry happens, but poor pages are still flagged.
        rungs = use.ladder if use.do_ocr else ()
        pages, replacements = run_ladder(
            pages,
            rungs,
            use.poor_threshold,
            _rerunner(p, use, device, converter_factory, problems),
            grader,
        )
        for g in pages:
            if g.kept_rung and (g.kept_rung, g.page) in problems:
                warnings.extend(
                    f"page {g.page} ({g.kept_rung}): {m}" for m in problems[(g.kept_rung, g.page)]
                )

    return ExtractionResult(
        path=str(p),
        file_type=file_type,
        document=converted.document,
        pages=pages,
        replacements=replacements,
        status=status,
        warnings=tuple(warnings),
        record={
            "extractor": f"doc_extract {__version__}",
            "docling": _docling_version(),
            "device": device,
            "settings": use.to_record(),
        },
    )
