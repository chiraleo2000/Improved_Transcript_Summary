"""API-pool Celery tasks: Azure STT, Azure diarization, fusion call."""
from __future__ import annotations

from dataclasses import asdict

from app.services.asr import azure_stt
from app.services.diarization import azure_diar
from app.workers.celery_app import celery_app


@celery_app.task(name="azure_stt.run")
def azure_stt_run(wav_path: str, language: str, start_ms: int, end_ms: int) -> dict:
    r = azure_stt.transcribe(wav_path, language=language, start_ms=start_ms, end_ms=end_ms)
    return asdict(r)


@celery_app.task(name="azure_diar.run")
def azure_diar_run(wav_path: str, language: str) -> list[dict]:
    return [asdict(t) for t in azure_diar.diarize(wav_path, language=language)]
