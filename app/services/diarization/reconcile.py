"""Overlap-ratio reconciliation between Azure and Pyannote diarization.

Produces a single speaker label per VAD segment, plus a ``speaker_source``
string recording which engine(s) agreed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

OVERLAP_THRESHOLD = 0.5


@dataclass(frozen=True)
class Turn:
    start_ms: int
    end_ms:   int
    speaker:  str


def _overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> int:
    return max(0, min(a_end, b_end) - max(a_start, b_start))


def _best_label(turns: Sequence[Turn], seg_start: int, seg_end: int) -> tuple[str | None, float]:
    best_label: str | None = None
    best_overlap = 0
    total = seg_end - seg_start
    for t in turns:
        ov = _overlap(seg_start, seg_end, t.start_ms, t.end_ms)
        if ov > best_overlap:
            best_overlap = ov
            best_label = t.speaker
    ratio = (best_overlap / total) if total > 0 else 0.0
    return best_label, ratio


def reconcile(
    seg_start_ms: int,
    seg_end_ms: int,
    azure_turns: Iterable[Turn],
    pyannote_turns: Iterable[Turn],
) -> dict:
    az_label,  az_ratio  = _best_label(list(azure_turns),    seg_start_ms, seg_end_ms)
    py_label,  py_ratio  = _best_label(list(pyannote_turns), seg_start_ms, seg_end_ms)

    source = "unknown"
    speaker: str | None = None
    if az_ratio >= OVERLAP_THRESHOLD and py_ratio >= OVERLAP_THRESHOLD:
        # Both strong \u2014 prefer azure label but record agreement.
        speaker = az_label
        source = "azure\u2229pyannote" if az_label == py_label else "azure"
    elif az_ratio >= OVERLAP_THRESHOLD:
        speaker, source = az_label, "azure"
    elif py_ratio >= OVERLAP_THRESHOLD:
        speaker, source = py_label, "pyannote"

    return {
        "speaker": speaker,
        "speaker_source": source,
        "azure":    {"speaker": az_label, "overlap_ratio": round(az_ratio, 3)},
        "pyannote": {"speaker": py_label, "overlap_ratio": round(py_ratio, 3)},
    }


def overlap_ratio(a_start: int, a_end: int, b_start: int, b_end: int) -> float:
    ov = _overlap(a_start, a_end, b_start, b_end)
    total = max(1, a_end - a_start)
    return ov / total
