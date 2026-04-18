"""Pyannote diarization adapter (GPU worker)."""
from __future__ import annotations

import logging
from typing import List

from app.core.config import settings
from app.services.diarization.reconcile import Turn

logger = logging.getLogger(__name__)

_pipeline = None


def _get_pipeline():
    global _pipeline
    if _pipeline is not None:
        return _pipeline
    from pyannote.audio import Pipeline
    _pipeline = Pipeline.from_pretrained(
        "pyannote/speaker-diarization-3.1",
        use_auth_token=settings.pyannote_hf_token,
    )
    return _pipeline


def diarize(wav_path: str) -> List[Turn]:
    try:
        pipeline = _get_pipeline()
    except Exception as exc:
        logger.warning("Pyannote unavailable: %s", exc)
        return []
    turns: list[Turn] = []
    diarization = pipeline(wav_path)
    for segment, _, speaker in diarization.itertracks(yield_label=True):
        turns.append(Turn(
            start_ms=int(segment.start * 1000),
            end_ms=int(segment.end * 1000),
            speaker=str(speaker),
        ))
    return turns
