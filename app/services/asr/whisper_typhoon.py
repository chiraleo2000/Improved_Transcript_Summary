"""Typhoon Whisper v3 adapter with multi-backend dispatch.

Target device is chosen at call time via `target` (cuda | xpu | npu | cpu)
so each Celery worker image can hit the accelerator it owns without having
to load CUDA/IPEX/OpenVINO in siblings that don't need them.
"""
from __future__ import annotations

import logging

from app.core.config import settings
from app.services.asr.types import ASRResult

logger = logging.getLogger(__name__)

_fw_model = None  # faster-whisper cache (cuda / cpu)


def _get_fw_model(device: str):
    global _fw_model
    if _fw_model is None:
        from faster_whisper import WhisperModel
        compute_type = "float16" if device == "cuda" else "int8"
        _fw_model = WhisperModel(
            settings.whisper_typhoon_path,
            device=device,
            compute_type=compute_type,
        )
    return _fw_model


def transcribe(
    wav_path: str,
    language: str = "th",
    start_ms: int = 0,
    end_ms: int = 0,
    target: str | None = None,
) -> ASRResult:
    target = (target or settings.asr_typhoon_device or "cuda").lower()

    if target in ("xpu", "npu"):
        from app.services.asr import openvino_asr
        return openvino_asr.transcribe(
            wav_path,
            engine="typhoon",
            model_path=settings.whisper_typhoon_ov_path or settings.whisper_typhoon_path,
            target=target,
            language=language,
            start_ms=start_ms,
            end_ms=end_ms,
        )

    device = "cuda" if target == "cuda" else "cpu"
    model = _get_fw_model(device)
    segments, info = model.transcribe(wav_path, language=language, vad_filter=False)
    text = " ".join(s.text.strip() for s in segments)
    conf = float(getattr(info, "language_probability", 0.9) or 0.9)
    return ASRResult("typhoon", text, conf, start_ms, end_ms)
