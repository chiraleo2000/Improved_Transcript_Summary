"""Hardware guard. Imported at GPU worker boot and exposed via /admin/health/gpu."""
from __future__ import annotations

import logging
import shutil
import subprocess
from dataclasses import dataclass
from typing import List

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class GPUInfo:
    name: str
    driver: str
    memory_total: str


def query_nvidia_smi() -> List[GPUInfo]:
    if shutil.which("nvidia-smi") is None:
        return []
    try:
        out = subprocess.check_output(
            ["nvidia-smi",
             "--query-gpu=name,driver_version,memory.total",
             "--format=csv,noheader"],
            text=True, timeout=5,
        )
    except subprocess.SubprocessError as exc:
        logger.warning("nvidia-smi failed: %s", exc)
        return []
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 3:
            gpus.append(GPUInfo(*parts))
    return gpus


def torch_cuda_ok() -> bool:
    try:
        import torch  # noqa: WPS433 (optional dep)
        return bool(torch.cuda.is_available())
    except Exception:
        return False


def ensure_cuda() -> None:
    """Raise if GPU is required but unavailable. Called at GPU worker boot."""
    if not settings.require_gpu:
        return
    gpus = query_nvidia_smi()
    if not gpus:
        raise RuntimeError("REQUIRE_GPU=true but nvidia-smi reported no devices")
    if not torch_cuda_ok():
        raise RuntimeError("REQUIRE_GPU=true but torch.cuda.is_available() is False")
    logger.info("GPU guard passed: %s", [g.name for g in gpus])
