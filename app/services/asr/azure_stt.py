"""Azure Speech-to-Text adapter (API worker)."""
from __future__ import annotations

import logging

from app.services.asr.types import ASRResult

logger = logging.getLogger(__name__)


def transcribe(wav_path: str, language: str = "th-TH", start_ms: int = 0, end_ms: int = 0) -> ASRResult:
    """Stub. Implement with azure-cognitiveservices-speech batch API."""
    logger.info("azure_stt.transcribe stub: %s %s", wav_path, language)
    return ASRResult("azure", "", 0.0, start_ms, end_ms)
