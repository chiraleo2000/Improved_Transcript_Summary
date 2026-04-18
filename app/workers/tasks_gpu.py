"""GPU-pool Celery tasks: Typhoon, Thonburian, Pyannote, and training."""
from __future__ import annotations

import logging
import uuid
from dataclasses import asdict
from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models import TrainingJob, TrainingStatus
from app.services.asr import whisper_thonburian, whisper_typhoon
from app.services.diarization import pyannote_diar
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="whisper_typhoon.run")
def typhoon_run(wav_path: str, language: str, start_ms: int, end_ms: int) -> dict:
    return asdict(whisper_typhoon.transcribe(wav_path, language=language, start_ms=start_ms, end_ms=end_ms))


@celery_app.task(name="whisper_thonburian.run")
def thonburian_run(wav_path: str, language: str, start_ms: int, end_ms: int) -> dict:
    return asdict(whisper_thonburian.transcribe(wav_path, language=language, start_ms=start_ms, end_ms=end_ms))


@celery_app.task(name="pyannote.run")
def pyannote_run(wav_path: str) -> list[dict]:
    return [asdict(t) for t in pyannote_diar.diarize(wav_path)]


@celery_app.task(name="training.run", bind=True, max_retries=0)
def training_run(_self, job_id: str) -> dict:  # noqa: ARG001
    """Skeleton training task. Real HF Trainer integration goes here."""
    url = settings.postgres_url.replace("+asyncpg", "")
    engine = create_engine(url, pool_pre_ping=True, future=True)
    with Session(engine) as s:
        job = s.get(TrainingJob, uuid.UUID(job_id))
        if job is None:
            return {"ok": False, "error": "job not found"}
        job.status = TrainingStatus.running
        job.started_at = datetime.now(timezone.utc)
        s.commit()

        # FUTURE: export JSONL from gold/silver segments + corrections, run HF Seq2SeqTrainer,
        # write WER/CER back to job.wer, job.cer, and create a `model_versions` row with
        # status=candidate pointing at the checkpoint directory under /models/.
        # Tracked in BestPractices.md "Fine-tuning rollout" section.
        logger.info("training.run stub for job %s", job_id)

        job.status = TrainingStatus.succeeded
        job.finished_at = datetime.now(timezone.utc)
        s.commit()
        return {"ok": True, "job_id": job_id}
