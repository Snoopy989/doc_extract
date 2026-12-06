"""The device check. A GPU request is never quietly turned into a CPU run."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .models import DeviceError
from .settings import Device


@dataclass(frozen=True)
class GpuProbe:
    """What the machine has. Tests pass their own, so they need no GPU."""

    available: bool
    #: A short, readable note on what was found, for the error message.
    detail: str


def probe_cuda() -> GpuProbe:
    """Asks PyTorch whether an NVIDIA GPU is usable."""
    try:
        import torch
    except ImportError:  # pragma: no cover - torch comes with Docling
        return GpuProbe(False, "PyTorch is not installed")
    if torch.cuda.is_available():
        return GpuProbe(True, torch.cuda.get_device_name(0))
    if torch.version.cuda is None:
        return GpuProbe(
            False, "this PyTorch build has no CUDA support, so no NVIDIA GPU can be used"
        )
    return GpuProbe(False, "PyTorch found no NVIDIA GPU")


def check_device(requested: Device, probe: Callable[[], GpuProbe] = probe_cuda) -> str:
    """Returns what will be used: "cuda" for gpu, "cpu" for cpu. Raises DeviceError for no GPU."""
    if requested == "cpu":
        return "cpu"
    found = probe()
    if not found.available:
        raise DeviceError("gpu", found.detail)
    return "cuda"
