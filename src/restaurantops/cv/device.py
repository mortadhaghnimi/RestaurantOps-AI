"""Hardware detection and device selection (CPU fallback always available)."""

from __future__ import annotations

import logging
import platform
import subprocess
from typing import Any, Literal

logger = logging.getLogger(__name__)

DeviceName = Literal["cpu", "cuda"]


def probe_torch() -> dict[str, Any]:
    info: dict[str, Any] = {
        "torch_version": None,
        "cuda_available": False,
        "cuda_device_name": None,
        "cuda_capability": None,
        "vram_total_mb": None,
        "platform": platform.platform(),
    }
    try:
        import torch

        info["torch_version"] = torch.__version__
        info["cuda_available"] = bool(torch.cuda.is_available())
        if info["cuda_available"]:
            props = torch.cuda.get_device_properties(0)
            info["cuda_device_name"] = torch.cuda.get_device_name(0)
            info["cuda_capability"] = f"{props.major}.{props.minor}"
            info["vram_total_mb"] = round(props.total_memory / (1024**2), 1)
    except Exception as exc:  # noqa: BLE001
        info["torch_error"] = str(exc)
    return info


def probe_nvidia_smi() -> dict[str, Any] | None:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,utilization.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        name, driver, util, mem_used, mem_total = [x.strip() for x in out.split(",")]
        return {
            "name": name,
            "driver_version": driver,
            "gpu_util_pct": float(util),
            "vram_used_mb": float(mem_used),
            "vram_total_mb": float(mem_total),
        }
    except Exception:  # noqa: BLE001
        return None


def resolve_device(preference: str = "auto", max_vram_fraction: float = 0.7) -> DeviceName:
    """Select inference device. Falls back to CPU if CUDA is unavailable."""
    pref = (preference or "auto").lower()
    if pref == "cpu":
        return "cpu"
    if pref in {"auto", "cuda"}:
        try:
            import torch

            if torch.cuda.is_available():
                total = torch.cuda.get_device_properties(0).total_memory
                try:
                    torch.cuda.set_per_process_memory_fraction(max_vram_fraction, 0)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Could not set VRAM fraction: %s", exc)
                logger.info(
                    "CUDA available: %s (%.1f GB). Using fraction=%.2f",
                    torch.cuda.get_device_name(0),
                    total / (1024**3),
                    max_vram_fraction,
                )
                return "cuda"
        except Exception as exc:  # noqa: BLE001
            logger.warning("CUDA probe failed (%s); using CPU", exc)
        if pref == "cuda":
            logger.warning("cuda requested but unavailable; falling back to CPU")
    return "cpu"


def hardware_fingerprint() -> dict[str, Any]:
    return {
        "torch": probe_torch(),
        "nvidia_smi": probe_nvidia_smi(),
        "python": platform.python_version(),
        "machine": platform.machine(),
    }
