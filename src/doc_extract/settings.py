"""Settings for extraction. They come from arguments or from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from .ladder import DEFAULT_LADDER, DEFAULT_POOR_THRESHOLD, Rung, parse_ladder
from .models import ExtractionError

Device = Literal["gpu", "cpu"]

ENV_DEVICE = "DOC_EXTRACT_DEVICE"
ENV_MODEL_CACHE = "DOC_EXTRACT_MODEL_CACHE"
ENV_THREADS = "DOC_EXTRACT_THREADS"
ENV_OCR = "DOC_EXTRACT_OCR"
ENV_TABLES = "DOC_EXTRACT_TABLES"
ENV_THRESHOLD = "DOC_EXTRACT_POOR_THRESHOLD"
ENV_LADDER = "DOC_EXTRACT_LADDER"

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


def _threshold(source: Mapping[str, str], default: float) -> float:
    text = source.get(ENV_THRESHOLD, "").strip()
    if not text:
        return default
    try:
        value = float(text)
    except ValueError:
        raise ExtractionError(f"{ENV_THRESHOLD} must be a number from 0 to 1.") from None
    if not 0 <= value <= 1:
        raise ExtractionError(f"{ENV_THRESHOLD} must be a number from 0 to 1.")
    return value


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

    def to_record(self) -> dict[str, object]:
        """Plain values for the result record. The cache path is a string."""
        data = asdict(self)
        data["model_cache"] = str(self.model_cache) if self.model_cache else None
        data["ladder"] = [r.to_dict() for r in self.ladder]
        return data

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Reads the DOC_EXTRACT_ variables: DEVICE, MODEL_CACHE, THREADS, OCR and TABLES."""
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
            poor_threshold=_threshold(source, defaults.poor_threshold),
            ladder=parse_ladder(source[ENV_LADDER])
            if source.get(ENV_LADDER, "").strip()
            else defaults.ladder,
        )
