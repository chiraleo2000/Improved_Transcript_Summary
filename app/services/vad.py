"""Silero VAD wrapper. Produces fixed-grid chunks shared by every ASR engine."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List

logger = logging.getLogger(__name__)

MIN_SPEECH_MS   = 500
MIN_SILENCE_MS  = 300
SPEECH_PAD_MS   = 100
VAD_THRESHOLD   = 0.5
MAX_CHUNK_MS    = 30_000


@dataclass
class VADChunk:
    start_ms: int
    end_ms:   int


def segment(wav_path: str) -> List[VADChunk]:
    """Run Silero VAD and split oversized chunks at the longest inner silence."""
    try:
        import torch
        import torchaudio
    except Exception as exc:  # pragma: no cover
        logger.warning("torch unavailable, falling back to single-chunk VAD: %s", exc)
        return [VADChunk(0, _duration_ms_ffprobe(wav_path))]

    model, utils = torch.hub.load(repo_or_dir="snakers4/silero-vad", model="silero_vad", trust_repo=True)
    get_speech_timestamps, *_ = utils
    wav, sr = torchaudio.load(wav_path)
    if sr != 16000:
        wav = torchaudio.functional.resample(wav, sr, 16000)
        sr = 16000
    ts = get_speech_timestamps(
        wav[0], model,
        threshold=VAD_THRESHOLD,
        min_speech_duration_ms=MIN_SPEECH_MS,
        min_silence_duration_ms=MIN_SILENCE_MS,
        speech_pad_ms=SPEECH_PAD_MS,
        sampling_rate=sr,
    )
    chunks: list[VADChunk] = []
    for t in ts:
        start = int(t["start"] * 1000 / sr)
        end   = int(t["end"]   * 1000 / sr)
        # Split oversized chunks linearly at MAX_CHUNK_MS boundaries.
        cur = start
        while end - cur > MAX_CHUNK_MS:
            chunks.append(VADChunk(cur, cur + MAX_CHUNK_MS))
            cur += MAX_CHUNK_MS
        chunks.append(VADChunk(cur, end))
    return chunks


def _duration_ms_ffprobe(path: str) -> int:
    from app.services.audio_enhance import probe_duration_seconds
    return int(probe_duration_seconds(path) * 1000)
