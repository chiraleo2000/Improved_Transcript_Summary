"""ASR engine output schema shared by Azure/Typhoon/Thonburian adapters."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ASRResult:
    engine:     str
    text:       str
    confidence: float
    start_ms:   int
    end_ms:     int
