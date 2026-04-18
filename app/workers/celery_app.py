"""Celery application. Three queues: ``cpu``, ``gpu``, ``api``.

Each worker container specifies its queue with ``-Q`` in docker-compose.yml.
Task modules are imported lazily via ``include=`` so the API container can
``send_task`` without pulling heavy ML deps.
"""
from __future__ import annotations

import logging
import os

from celery import Celery
from celery.signals import worker_process_init

from app.core.config import settings

logger = logging.getLogger(__name__)

celery_app = Celery(
    "its",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=[
        "app.workers.tasks_cpu",
        "app.workers.tasks_api",
        "app.workers.tasks_gpu",
        "app.workers.tasks_intel",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_routes={
        "pipeline.run":          {"queue": "cpu"},
        "preprocess.*":          {"queue": "cpu"},
        "vad.*":                 {"queue": "cpu"},
        "persist.*":             {"queue": "cpu"},
        "azure_stt.*":           {"queue": "api"},
        "azure_diar.*":          {"queue": "api"},
        "fusion.*":              {"queue": "api"},
        "whisper_typhoon.*":     {"queue": "gpu"},
        "whisper_thonburian.*":  {"queue": "gpu"},
        "pyannote.*":            {"queue": "gpu"},
        "training.*":            {"queue": "gpu"},
        # Intel backends (Arc GPU / iGPU / NPU via OpenVINO)
        "asr_xpu.*":             {"queue": "xpu"},
        "asr_npu.*":             {"queue": "npu"},
    },
)


@worker_process_init.connect
def _gpu_guard_on_boot(**_) -> None:
    """On CUDA GPU worker start, abort the worker if CUDA is unavailable.

    Intel (xpu / npu) workers skip this check and validate their own runtime
    via OpenVINO at first task dispatch.
    """
    if _is_cuda_gpu_worker():
        from app.core.gpu_check import ensure_cuda
        ensure_cuda()


def _is_cuda_gpu_worker() -> bool:
    # Heuristic: queue is passed via argv in docker-compose.
    import sys
    args = " ".join(sys.argv)
    return "-Q gpu" in args or "-Qgpu" in args
