"""OpenVINO-based Whisper adapter (Intel Arc / iGPU / NPU / CPU).

Uses `openvino-genai` WhisperPipeline which accepts devices `GPU`, `NPU`, `CPU`.
Falls back gracefully if the runtime or model artifacts are missing.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict

from app.core.config import settings
from app.services.asr.types import ASRResult

logger = logging.getLogger(__name__)

_pipelines: Dict[str, object] = {}


def _ov_device(target: str) -> str:
    t = (target or "").lower()
    if t in ("xpu", "gpu", "arc"):
        return "GPU"
    if t == "npu":
        return "NPU"
    return "CPU"


def _get_pipeline(model_path: str, device: str):
    key = f"{device}:{model_path}"
    pipe = _pipelines.get(key)
    if pipe is not None:
        return pipe
    # Lazy import so CPU-only workers don't pay the cost.
    try:
        import openvino_genai as ov_genai  # type: ignore
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError(
            "openvino-genai not installed; build the worker-openvino image "
            "or add it to requirements to use Intel XPU/NPU inference."
        ) from exc

    if not Path(model_path).exists():
        raise RuntimeError(
            f"OpenVINO Whisper IR not found at '{model_path}'. "
            "Convert the HF model first with optimum-cli, e.g.:\n"
            "  optimum-cli export openvino --model scb10x/typhoon-asr-realtime \\\n"
            f"      --task automatic-speech-recognition {model_path}"
        )
    pipe = ov_genai.WhisperPipeline(model_path, device=device)
    _pipelines[key] = pipe
    return pipe


def transcribe(
    wav_path: str,
    *,
    engine: str,
    model_path: str,
    target: str,
    language: str = "th",
    start_ms: int = 0,
    end_ms: int = 0,
) -> ASRResult:
    """Transcribe a single WAV via OpenVINO on the requested target device."""
    import numpy as np
    import soundfile as sf

    device = _ov_device(target)
    pipe = _get_pipeline(model_path, device)

    audio, sr = sf.read(wav_path, dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != 16000:
        # OpenVINO Whisper requires 16kHz. Use polyphase resample if available.
        try:
            from scipy.signal import resample_poly
            audio = resample_poly(audio, 16000, sr).astype(np.float32)
        except ImportError:
            logger.warning("scipy not available; feeding %dHz audio as-is", sr)

    result = pipe.generate(audio, language=f"<|{language}|>")
    text = str(result).strip()
    logger.info("openvino[%s] %s -> %d chars", device, engine, len(text))
    return ASRResult(engine, text, 0.85, start_ms, end_ms)
