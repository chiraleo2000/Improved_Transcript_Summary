"""The exact GPT-5-nano fusion prompt. This is the single source of truth.

The copy here MUST match docs/Models.md; the docstring references the doc so
reviewers can spot drift in PRs.
"""
from __future__ import annotations

SYSTEM_PROMPT = (
    "You are a strict Thai/English ASR fusion arbiter. You will receive one audio segment "
    "with candidate transcripts from three engines (Azure STT, Typhoon Whisper v3, "
    "Thonburian Whisper) and two diarization sources (Azure, Pyannote). Output ONLY valid "
    "JSON matching the provided schema. You MUST NOT invent content that is not supported "
    "by at least one engine. Prefer wording supported by >= 2 engines. If a custom-vocabulary "
    "term matches phonetically, use the canonical form. Keep punctuation minimal and natural. "
    "Temperature is 0; be deterministic."
)

RESPONSE_JSON_SCHEMA: dict = {
    "name": "fused_segment",
    "strict": True,
    "schema": {
        "type": "object",
        "required": ["fused_text", "speaker", "confidence", "supporting_engines", "reasoning"],
        "additionalProperties": False,
        "properties": {
            "fused_text":  {"type": "string"},
            "speaker":     {"type": "string"},
            "confidence":  {"type": "number", "minimum": 0, "maximum": 1},
            "supporting_engines": {
                "type": "array",
                "items": {"type": "string", "enum": ["azure", "typhoon", "thonburian"]},
                "minItems": 1,
            },
            "vocab_hits": {"type": "array", "items": {"type": "string"}},
            "reasoning":  {"type": "string", "maxLength": 280},
        },
    },
}


def build_user_payload(
    *,
    segment_id: str,
    language: str,
    start_ms: int,
    end_ms: int,
    azure:      tuple[str, float],
    typhoon:    tuple[str, float],
    thonburian: tuple[str, float],
    azure_speaker: str | None,
    azure_overlap: float,
    pyannote_speaker: str | None,
    pyannote_overlap: float,
    vocabulary: list[dict],
) -> dict:
    """Build the user-message JSON object exactly as specified in docs/Models.md."""
    return {
        "segment_id": segment_id,
        "language":   language,
        "start_ms":   int(start_ms),
        "end_ms":     int(end_ms),
        "candidates": {
            "azure":      {"text": azure[0],      "confidence": float(azure[1])},
            "typhoon":    {"text": typhoon[0],    "confidence": float(typhoon[1])},
            "thonburian": {"text": thonburian[0], "confidence": float(thonburian[1])},
        },
        "diarization": {
            "azure":    {"speaker": azure_speaker    or "unknown", "overlap_ratio": float(azure_overlap)},
            "pyannote": {"speaker": pyannote_speaker or "unknown", "overlap_ratio": float(pyannote_overlap)},
        },
        "vocabulary": vocabulary,
    }
