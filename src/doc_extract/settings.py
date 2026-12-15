"""Settings for extraction. They come from arguments or from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from .ladder import DEFAULT_LADDER, DEFAULT_POOR_THRESHOLD, Rung, parse_ladder
from .models import ExtractionError

Device = Literal["gpu", "cpu"]
Pictures = Literal["off", "describe"]

ENV_DEVICE = "DOC_EXTRACT_DEVICE"
ENV_MODEL_CACHE = "DOC_EXTRACT_MODEL_CACHE"
ENV_THREADS = "DOC_EXTRACT_THREADS"
ENV_OCR = "DOC_EXTRACT_OCR"
ENV_TABLES = "DOC_EXTRACT_TABLES"
ENV_THRESHOLD = "DOC_EXTRACT_POOR_THRESHOLD"
ENV_LADDER = "DOC_EXTRACT_LADDER"
ENV_PICTURES = "DOC_EXTRACT_PICTURES"
ENV_PICTURE_URL = "DOC_EXTRACT_PICTURE_URL"
ENV_PICTURE_MODEL = "DOC_EXTRACT_PICTURE_MODEL"
ENV_PICTURE_KEY = "DOC_EXTRACT_PICTURE_KEY"
ENV_PICTURE_PROMPT = "DOC_EXTRACT_PICTURE_PROMPT"
ENV_PICTURE_TIMEOUT = "DOC_EXTRACT_PICTURE_TIMEOUT"
ENV_PICTURE_MIN_AREA = "DOC_EXTRACT_PICTURE_MIN_AREA"

DEFAULT_PICTURE_PROMPT = (
    "Describe this picture from a document in a few sentences. For a chart or diagram, say what "
    "it shows and give the main numbers, labels and trends. Do not guess at text you cannot read."
)

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


def _flag(source: Mapping[str, str], name: str, default: bool) -> bool:
    text = source.get(name, "").strip().lower()
    if not text:
        return default
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise ExtractionError(f"{name} must be true or false, not {text!r}.")


def _fraction(source: Mapping[str, str], name: str, default: float) -> float:
    text = source.get(name, "").strip()
    if not text:
        return default
    try:
        value = float(text)
    except ValueError:
        raise ExtractionError(f"{name} must be a number from 0 to 1.") from None
    if not 0 <= value <= 1:
        raise ExtractionError(f"{name} must be a number from 0 to 1.")
    return value


def _seconds(source: Mapping[str, str], name: str, default: float) -> float:
    text = source.get(name, "").strip()
    if not text:
        return default
    try:
        value = float(text)
    except ValueError:
        raise ExtractionError(f"{name} must be a number of seconds.") from None
    if not value > 0:
        raise ExtractionError(f"{name} must be more than 0 seconds.")
    return value


def chat_url(url: str) -> str:
    """The chat completions address of an OpenAI style server.

    A base address such as ``http://vllm:8000/v1`` gets ``/chat/completions`` added.
    """
    clean = url.strip().rstrip("/")
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ExtractionError(
            f"{ENV_PICTURE_URL} must be an http or https address, such as http://vllm:8000/v1."
        )
    return clean if clean.endswith("/chat/completions") else clean + "/chat/completions"


@dataclass(frozen=True)
class Settings:
    """How a file is read. The retry ladder (a later change) will vary these per page."""

    #: "gpu" needs a GPU of the kind PyTorch was built for (NVIDIA for CUDA, AMD for ROCm) and stops
    #: with an error if there is none. "cpu" runs on the CPU.
    device: Device = "gpu"
    #: Where Docling's models are kept. Models download here on first use and are never in the repo.
    #: None leaves Docling's own default folder.
    model_cache: Path | None = None
    #: CPU threads Docling may use.
    num_threads: int = 4
    #: Read text from page images. Left on, since scanned pages are a main reason for Docling.
    do_ocr: bool = True
    #: Rebuild table structure.
    do_table_structure: bool = True
    #: A page scoring below this is poor and goes up the ladder. A placeholder until tests set it.
    poor_threshold: float = DEFAULT_POOR_THRESHOLD
    #: Settings to try, in order, on a poor page. An empty tuple turns the ladder off.
    ladder: tuple[Rung, ...] = DEFAULT_LADDER
    #: "describe" asks a vision model for a description of each picture in PDF, image, Word and
    #: PowerPoint files. Off by default. The model runs on an OpenAI style server (such as vLLM),
    #: not in this process, so it adds no local GPU or CPU load.
    pictures: Pictures = "off"
    #: The server's address, for example http://vllm:8000/v1. Needed for "describe".
    picture_url: str | None = None
    #: The model name the server knows. Needed for "describe".
    picture_model: str | None = None
    #: Sent as a bearer token when set. Never written to the result record.
    picture_key: str | None = field(default=None, repr=False)
    picture_prompt: str = DEFAULT_PICTURE_PROMPT
    #: Seconds to wait for one description.
    picture_timeout: float = 60.0
    #: Pictures smaller than this share of the page are skipped (logos, icons, bullets). Word and
    #: PowerPoint pictures have no page size in Docling, so every picture there is described.
    picture_min_area: float = 0.05

    def __post_init__(self) -> None:
        if self.pictures not in ("off", "describe"):
            raise ExtractionError(f"{ENV_PICTURES} must be off or describe, not {self.pictures!r}.")
        if self.pictures == "describe":
            if not self.picture_url or not self.picture_model:
                raise ExtractionError(
                    f"Describing pictures needs {ENV_PICTURE_URL} and {ENV_PICTURE_MODEL}."
                )
            object.__setattr__(self, "picture_url", chat_url(self.picture_url))

    def to_record(self) -> dict[str, object]:
        """Plain values for the result record. The cache path is a string, the key is hidden."""
        data = asdict(self)
        data["model_cache"] = str(self.model_cache) if self.model_cache else None
        data["ladder"] = [r.to_dict() for r in self.ladder]
        data["picture_key"] = "set" if self.picture_key else None
        return data

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Reads the DOC_EXTRACT_ variables. Unset ones keep their defaults."""
        source = os.environ if env is None else env
        defaults = cls()
        device = source.get(ENV_DEVICE, defaults.device).strip().lower()
        if device not in ("gpu", "cpu"):
            raise ExtractionError(f"{ENV_DEVICE} must be gpu or cpu, not {device!r}.")
        cache = source.get(ENV_MODEL_CACHE, "").strip()
        threads_text = source.get(ENV_THREADS, "").strip()
        try:
            threads = int(threads_text) if threads_text else defaults.num_threads
        except ValueError:
            raise ExtractionError(f"{ENV_THREADS} must be a whole number.") from None
        if threads < 1:
            raise ExtractionError(f"{ENV_THREADS} must be at least 1.")
        return cls(
            device=device,  # type: ignore[arg-type]
            model_cache=Path(cache) if cache else None,
            num_threads=threads,
            do_ocr=_flag(source, ENV_OCR, defaults.do_ocr),
            do_table_structure=_flag(source, ENV_TABLES, defaults.do_table_structure),
            poor_threshold=_fraction(source, ENV_THRESHOLD, defaults.poor_threshold),
            ladder=parse_ladder(source[ENV_LADDER])
            if source.get(ENV_LADDER, "").strip()
            else defaults.ladder,
            pictures=source.get(ENV_PICTURES, "").strip().lower() or defaults.pictures,  # type: ignore[arg-type]
            picture_url=source.get(ENV_PICTURE_URL, "").strip() or None,
            picture_model=source.get(ENV_PICTURE_MODEL, "").strip() or None,
            picture_key=source.get(ENV_PICTURE_KEY, "").strip() or None,
            picture_prompt=source.get(ENV_PICTURE_PROMPT, "").strip() or defaults.picture_prompt,
            picture_timeout=_seconds(source, ENV_PICTURE_TIMEOUT, defaults.picture_timeout),
            picture_min_area=_fraction(source, ENV_PICTURE_MIN_AREA, defaults.picture_min_area),
        )
