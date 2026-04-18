"""Azure Speaker Diarization adapter (stub — plumb the real SDK here).

Returns a list of ``Turn`` objects over the full audio. The API worker calls
this; the CPU worker reconciles against Pyannote output.
"""
from __future__ import annotations

import logging
from typing import List

from app.services.diarization.reconcile import Turn

logger = logging.getLogger(__name__)


def diarize(wav_path: str, language: str = "th-TH") -> List[Turn]:
    """Placeholder. Replace with azure-cognitiveservices-speech diarization call."""
    logger.info("azure_diar.diarize: stub for %s (%s)", wav_path, language)
    return []
