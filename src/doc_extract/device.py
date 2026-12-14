"""The device check. A GPU request is never quietly turned into a CPU run.

The GPU kind is chosen by the PyTorch build, not by a setting: a CUDA build uses an NVIDIA GPU
and a ROCm build uses an AMD GPU. Both are driven through ``torch.cuda`` and the device name
"cuda", so the rest of the reader does not change. When the build finds no GPU of its own kind
but the other kind is visible, the error says so, because that means the wrong image was used.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .models import DeviceError
from .settings import Device

#: The GPU kind a PyTorch build drives. None is a CPU only build.
GpuKind = Literal["nvidia", "amd"]

_NAMES: dict[GpuKind, str] = {"nvidia": "NVIDIA (CUDA)", "amd": "AMD (ROCm)"}

#: Device files that show a GPU of each kind was handed to this machine or container.
_MARKERS: dict[GpuKind, tuple[str, ...]] = {
    "nvidia": ("/dev/nvidiactl", "/dev/nvidia0", "/proc/driver/nvidia/version"),
    "amd": ("/dev/kfd",),
}


@dataclass(frozen=True)
class GpuProbe:
    """What the machine has. Tests pass their own, so they need no GPU."""

    available: bool
    #: A short, readable note on what was found, for the error message.
    detail: str
    #: The GPU kind the PyTorch build drives, or None for a CPU only build or when unknown.
    kind: GpuKind | None = None


def build_kind(cuda_version: str | None, hip_version: str | None) -> GpuKind | None:
    """The GPU kind of a PyTorch build, from torch.version.cuda and torch.version.hip."""
    if hip_version:
        return "amd"
    if cuda_version:
        return "nvidia"
    return None


def visible_kinds(exists: Callable[[str], bool] | None = None) -> list[GpuKind]:
    """The GPU kinds whose device files are present, in a fixed order."""
    check = exists or (lambda p: Path(p).exists())
    return [kind for kind, paths in _MARKERS.items() if any(check(p) for p in paths)]


def describe(kind: GpuKind | None, available: bool, name: str, seen: list[GpuKind]) -> GpuProbe:
    """Turns what PyTorch and the device files show into a probe with a readable note."""
    if available:
        return GpuProbe(True, name, kind)
    if kind is None:
        return GpuProbe(False, "this PyTorch build has no GPU support (it is the CPU build)")
    others = [k for k in seen if k != kind]
    if others:
        return GpuProbe(
            False,
            f"this is the {_NAMES[kind]} build of PyTorch and only an {_NAMES[others[0]]} GPU "
            f"is visible. Use the {_NAMES[others[0]]} image for this machine",
            kind,
        )
    return GpuProbe(False, f"PyTorch found no {_NAMES[kind].split()[0]} GPU", kind)


def probe_gpu() -> GpuProbe:
    """Asks PyTorch whether a GPU of the kind it was built for is usable."""
    try:
        import torch
    except ImportError:  # pragma: no cover - torch comes with Docling
        return GpuProbe(False, "PyTorch is not installed")
    kind = build_kind(torch.version.cuda, getattr(torch.version, "hip", None))
    available = kind is not None and torch.cuda.is_available()
    name = torch.cuda.get_device_name(0) if available else ""
    return describe(kind, available, name, visible_kinds())


#: The old name. It was NVIDIA only; it now covers AMD too.
probe_cuda = probe_gpu


def check_device(requested: Device, probe: Callable[[], GpuProbe] = probe_gpu) -> str:
    """Returns what will be used: "cuda" for gpu, "cpu" for cpu. Raises DeviceError for no GPU.

    "cuda" is PyTorch's device name for both kinds of GPU: a ROCm build maps it to the AMD GPU.
    """
    if requested == "cpu":
        return "cpu"
    found = probe()
    if not found.available:
        raise DeviceError("gpu", found.detail)
    return "cuda"
