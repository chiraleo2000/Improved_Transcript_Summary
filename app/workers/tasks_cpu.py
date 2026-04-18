"""CPU-side Celery tasks: orchestration, preprocess, VAD, persistence.

The orchestration task `pipeline.run` walks the full state machine using
synchronous DB access (SQLAlchemy sync engine) for simplicity inside workers.
"""
from __future__ import annotations

import logging
import os
import tempfile
import uuid
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import AudioFile, AudioStatus, Segment, SegmentTier
from app.services.audio_enhance import enhance, probe_duration_seconds, ensure_parent
from app.services.diarization.reconcile import Turn, reconcile
from app.services.fusion.gpt5_nano import fuse_segment
from app.services.vad import segment as vad_segment
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


def _sync_engine():
    # asyncpg URL \u2192 sync psycopg URL for worker use.
    url = settings.postgres_url.replace("+asyncpg", "")
    return create_engine(url, pool_pre_ping=True, future=True)


def _set_status(s: Session, audio_id: uuid.UUID, status: AudioStatus, progress: int) -> None:
    row = s.get(AudioFile, audio_id)
    if row is not None:
        row.status = status
        row.progress_pct = progress
        s.commit()


@celery_app.task(
    name="pipeline.run",
    bind=True,
    max_retries=3,
    acks_late=True,
    autoretry_for=(OSError, TimeoutError, ConnectionError),
    retry_backoff=True,
    retry_backoff_max=120,
    retry_jitter=True,
)
def pipeline_run(_self, audio_id: str, language: str = "th-TH") -> dict[str, Any]:  # noqa: ARG001
    audio_uuid = uuid.UUID(audio_id)
    engine = _sync_engine()
    with Session(engine) as s:
        row = s.get(AudioFile, audio_uuid)
        if row is None:
            return {"ok": False, "error": "audio not found"}

        # ---- Stage 1: preprocess ---------------------------------------
        _set_status(s, audio_uuid, AudioStatus.preprocessing, 10)
        src = _materialize_blob(row.blob_url)
        enh_path = src + ".enh.wav"
        ensure_parent(enh_path)
        enhance(src, enh_path, tier=settings.default_audio_processing)  # type: ignore[arg-type]
        row = s.get(AudioFile, audio_uuid)
        row.enhanced_url = f"file://{enh_path}"
        row.duration_sec = probe_duration_seconds(enh_path)
        s.commit()

        # ---- Stage 2: VAD ---------------------------------------------
        _set_status(s, audio_uuid, AudioStatus.preprocessing, 25)
        chunks = vad_segment(enh_path)
        if not chunks:
            _set_status(s, audio_uuid, AudioStatus.failed, 25)
            return {"ok": False, "error": "vad returned no chunks"}

        # ---- Stage 3: diarization (fan-out to API + GPU) --------------
        _set_status(s, audio_uuid, AudioStatus.diarizing, 40)
        azure_turns    = _call_task("azure_diar.run",  enh_path, language)
        pyannote_turns = _call_task("pyannote.run",    enh_path)

        # ---- Stage 4: per-chunk ASR (3 engines) + fusion -------------
        _set_status(s, audio_uuid, AudioStatus.transcribing, 55)
        for i, chunk in enumerate(chunks):
            azure       = _call_task("azure_stt.run",          enh_path, language, chunk.start_ms, chunk.end_ms)
            typhoon     = _call_task("whisper_typhoon.run",    enh_path, language, chunk.start_ms, chunk.end_ms)
            thonburian  = _call_task("whisper_thonburian.run", enh_path, language, chunk.start_ms, chunk.end_ms)

            recon = reconcile(
                chunk.start_ms, chunk.end_ms,
                [Turn(**t) for t in azure_turns],
                [Turn(**t) for t in pyannote_turns],
            )

            fused = fuse_segment(
                segment_id=str(uuid.uuid4()),
                language=language,
                start_ms=chunk.start_ms,
                end_ms=chunk.end_ms,
                azure=(azure.get("text", ""),      azure.get("confidence", 0.0)),
                typhoon=(typhoon.get("text", ""),  typhoon.get("confidence", 0.0)),
                thonburian=(thonburian.get("text", ""), thonburian.get("confidence", 0.0)),
                azure_speaker=recon["azure"]["speaker"],
                azure_overlap=recon["azure"]["overlap_ratio"],
                pyannote_speaker=recon["pyannote"]["speaker"],
                pyannote_overlap=recon["pyannote"]["overlap_ratio"],
                vocabulary=[],
            )

            seg = Segment(
                audio_id=audio_uuid,
                start_ms=chunk.start_ms, end_ms=chunk.end_ms,
                speaker=fused.get("speaker") or recon.get("speaker"),
                azure_text=azure.get("text"),       azure_confidence=azure.get("confidence"),
                typhoon_text=typhoon.get("text"),   typhoon_confidence=typhoon.get("confidence"),
                thonburian_text=thonburian.get("text"), thonburian_confidence=thonburian.get("confidence"),
                fused_text=fused.get("fused_text"),
                confidence=fused.get("confidence"),
                tier=SegmentTier.pending,
                provenance={
                    "supporting_engines": fused.get("supporting_engines", []),
                    "speaker_source":     recon.get("speaker_source"),
                    "vocab_hits":         fused.get("vocab_hits", []),
                    "reasoning":          fused.get("reasoning", ""),
                },
            )
            s.add(seg)
            if i % 10 == 0:
                s.commit()
                pct = 55 + int(35 * (i + 1) / len(chunks))
                _set_status(s, audio_uuid, AudioStatus.fusing, min(pct, 90))

        s.commit()
        _set_status(s, audio_uuid, AudioStatus.exported, 100)
        return {"ok": True, "chunks": len(chunks)}


def _materialize_blob(blob_url: str) -> str:
    """Download blob to a temp file and return local path."""
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".wav")
    tmp.close()
    if blob_url.startswith("pg://"):
        from app.services.storage import download_audio_sync
        download_audio_sync(blob_url, tmp.name)
    elif blob_url.startswith("file://"):
        return blob_url[len("file://"):]
    elif os.path.exists(blob_url):
        return blob_url
    else:
        raise RuntimeError(f"Cannot materialize blob: {blob_url}")
    return tmp.name


def _call_task(name: str, *args) -> Any:
    """Dispatch to another queue and block for the result.

    Using Celery's synchronous ``.get()`` keeps the orchestration logic simple
    at the cost of holding a CPU worker slot. This is fine because the CPU
    pool is sized larger than GPU + API combined in docker-compose.
    """
    async_result = celery_app.send_task(name, args=list(args))
    return async_result.get(timeout=600, disable_sync_subtasks=False)
