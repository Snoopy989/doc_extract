"""Settings for extraction. They come from arguments or from environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from .models import ExtractionError

Device = Literal["gpu", "cpu"]

ENV_DEVICE = "DOC_EXTRACT_DEVICE"
ENV_MODEL_CACHE = "DOC_EXTRACT_MODEL_CACHE"
ENV_THREADS = "DOC_EXTRACT_THREADS"


@dataclass(frozen=True)
class Settings:
    """How a file is read. The retry ladder (a later change) will vary these per page."""

    #: "gpu" needs an NVIDIA GPU and stops with an error if there is none. "cpu" runs on the CPU.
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

    def to_record(self) -> dict[str, object]:
        """Plain values for the result record. The cache path is a string."""
        data = asdict(self)
        data["model_cache"] = str(self.model_cache) if self.model_cache else None
        return data

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """Reads DOC_EXTRACT_DEVICE, DOC_EXTRACT_MODEL_CACHE and DOC_EXTRACT_THREADS."""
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
        )
