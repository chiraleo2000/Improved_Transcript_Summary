"""Audio enhancement tiers ported from ``Azure_AI_Transcript_Summary/audio_enhancer.py``.

Three levels:
- ``minimal``   \u2014 pass-through (transcode to 16 kHz mono WAV).
- ``standard``  \u2014 FFmpeg DSP (highpass, loudnorm, dynaudnorm).
- ``advanced``  \u2014 FFmpeg + ``noisereduce`` spectral gating.

Kept dependency-light so it also runs in the CPU worker container.
"""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Literal

from app.core.config import settings

logger = logging.getLogger(__name__)

Tier = Literal["minimal", "standard", "advanced"]


def _ffmpeg_base(in_path: str, out_path: str, filters: str) -> None:
    cmd = [
        "ffmpeg", "-y", "-i", in_path,
        "-ac", "1", "-ar", "16000",
        "-af", filters, "-f", "wav", out_path,
    ]
    subprocess.run(cmd, check=True, capture_output=True)


def enhance(in_path: str, out_path: str, tier: Tier | None = None) -> str:
    """Return the enhanced output path."""
    tier = tier or settings.default_audio_processing  # type: ignore[assignment]
    tier = tier if tier in ("minimal", "standard", "advanced") else "advanced"

    target = settings.target_loudness_dbfs
    if tier == "minimal":
        _ffmpeg_base(in_path, out_path, filters="aresample=16000")
        return out_path

    # standard + advanced share the FFmpeg stage
    filters = (
        f"highpass=f=80,"
        f"lowpass=f=7500,"
        f"loudnorm=I={target}:TP=-2:LRA=11,"
        f"dynaudnorm=f=150:g=15"
    )
    _ffmpeg_base(in_path, out_path, filters)

    if tier == "standard":
        return out_path

    # advanced: spectral noise reduction
    try:
        import numpy as np
        import soundfile as sf
        import noisereduce as nr

        data, sr = sf.read(out_path)
        reduced = nr.reduce_noise(
            y=data, sr=sr,
            prop_decrease=float(settings.noise_reduction_strength),
            stationary=False,
        )
        sf.write(out_path, reduced.astype(np.float32), sr, subtype="PCM_16")
    except Exception as exc:
        logger.warning("Spectral noise reduction skipped: %s", exc)

    return out_path


def probe_duration_seconds(path: str) -> float:
    """Fast ffprobe duration read."""
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True,
    )
    return float(out.strip())


def ensure_parent(path: str) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
