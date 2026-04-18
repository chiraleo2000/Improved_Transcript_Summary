"""Pure-function tests that do not require Postgres, Redis, or a GPU."""
from math import isclose

from app.services.diarization.reconcile import Turn, overlap_ratio, reconcile
from app.services.fusion.prompts import RESPONSE_JSON_SCHEMA, build_user_payload


def test_overlap_ratio_basic():
    assert isclose(overlap_ratio(0, 1000, 500, 1500), 0.5)
    assert isclose(overlap_ratio(0, 1000, 1000, 2000), 0.0)
    assert isclose(overlap_ratio(0, 1000, 0, 1000), 1.0)


def test_reconcile_prefers_strong_overlap():
    azure   = [Turn(0, 5000, "S1")]
    pyannote = [Turn(0, 5000, "A")]
    out = reconcile(0, 5000, azure, pyannote)
    assert out["speaker"] == "S1"
    assert out["speaker_source"].startswith("azure")


def test_reconcile_unknown_when_low_overlap():
    out = reconcile(0, 5000, [Turn(10000, 15000, "S1")], [Turn(10000, 15000, "A")])
    assert out["speaker"] is None
    assert out["speaker_source"] == "unknown"


def test_build_user_payload_shape():
    payload = build_user_payload(
        segment_id="seg-1", language="th-TH", start_ms=0, end_ms=5200,
        azure=("a", 0.8), typhoon=("b", 0.9), thonburian=("c", 0.85),
        azure_speaker="S1", azure_overlap=0.9,
        pyannote_speaker="A", pyannote_overlap=0.8,
        vocabulary=[],
    )
    assert set(payload.keys()) == {"segment_id", "language", "start_ms", "end_ms",
                                   "candidates", "diarization", "vocabulary"}
    assert set(payload["candidates"].keys()) == {"azure", "typhoon", "thonburian"}


def test_response_schema_is_strict():
    assert RESPONSE_JSON_SCHEMA["strict"] is True
    props = RESPONSE_JSON_SCHEMA["schema"]["properties"]
    assert "fused_text" in props and "supporting_engines" in props
