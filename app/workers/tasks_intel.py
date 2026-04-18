"""Intel accelerator Celery tasks: OpenVINO-based Whisper on XPU (Arc / iGPU) + NPU."""
from __future__ import annotations

import logging
from dataclasses import asdict

from app.services.asr import whisper_thonburian, whisper_typhoon
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


# ---- Intel Arc / iGPU (XPU via OpenVINO) ----------------------------------

@celery_app.task(name="asr_xpu.typhoon.run")
def typhoon_xpu_run(wav_path: str, language: str, start_ms: int, end_ms: int) -> dict:
    return asdict(
        whisper_typhoon.transcribe(
            wav_path, language=language, start_ms=start_ms, end_ms=end_ms, target="xpu",
        )
    )


@celery_app.task(name="asr_xpu.thonburian.run")
def thonburian_xpu_run(wav_path: str, language: str, start_ms: int, end_ms: int) -> dict:
    return asdict(
        whisper_thonburian.transcribe(
            wav_path, language=language, start_ms=start_ms, end_ms=end_ms, target="xpu",
        )
    )


# ---- Intel NPU ------------------------------------------------------------

@celery_app.task(name="asr_npu.typhoon.run")
def typhoon_npu_run(wav_path: str, language: str, start_ms: int, end_ms: int) -> dict:
    return asdict(
        whisper_typhoon.transcribe(
            wav_path, language=language, start_ms=start_ms, end_ms=end_ms, target="npu",
        )
    )


@celery_app.task(name="asr_npu.thonburian.run")
def thonburian_npu_run(wav_path: str, language: str, start_ms: int, end_ms: int) -> dict:
    return asdict(
        whisper_thonburian.transcribe(
            wav_path, language=language, start_ms=start_ms, end_ms=end_ms, target="npu",
        )
    )
