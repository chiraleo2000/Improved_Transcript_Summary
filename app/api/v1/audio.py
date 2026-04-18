"""Audio upload + status endpoints. Pipeline is kicked off via Celery."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Header, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.models import AudioFile, AudioStatus, Project, Segment, User
from app.db.session import get_session
from app.schemas.common import AudioStatusResponse, AudioUploadResponse
from app.services.exports import render
from app.services.storage import fetch_blob_async, upload_audio_blob
from app.services.upload_validation import UploadValidationError, validate_audio_upload

SessionDep = Annotated[AsyncSession, Depends(get_session)]
UserDep = Annotated[User, Depends(get_current_user)]

_AUDIO_NOT_FOUND = "Audio not found"

router = APIRouter()


@router.post("/upload", response_model=AudioUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload(
    request:    Request,
    user:       UserDep,
    session:    SessionDep,
    project_id: Annotated[uuid.UUID, Form(...)],
    file:       Annotated[UploadFile, File(...)],
    language:   Annotated[str, Form()] = "th-TH",
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    _ = request  # required by slowapi
    project = (await session.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == user.id)
    )).scalar_one_or_none()
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")

    # If an Idempotency-Key was provided and we already stored an audio row
    # for it, return the original audio_id instead of re-ingesting.
    if idempotency_key:
        existing = (await session.execute(
            select(AudioFile).where(AudioFile.idempotency_key == idempotency_key)
        )).scalar_one_or_none()
        if existing is not None:
            return AudioUploadResponse(audio_id=existing.id)

    try:
        validated = await validate_audio_upload(
            file, max_bytes=settings.upload_max_size_mb * 1024 * 1024,
        )
    except UploadValidationError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    blob_url = await upload_audio_blob(file)
    audio = AudioFile(
        project_id=project.id,
        blob_url=blob_url,
        status=AudioStatus.queued,
        idempotency_key=idempotency_key,
        original_filename=(file.filename or "")[:512] or None,
        content_type=validated.content_type,
        size_bytes=getattr(file, "size", None),
    )
    session.add(audio)
    await session.commit()
    await session.refresh(audio)

    from app.workers.celery_app import celery_app  # noqa: PLC0415
    celery_app.send_task(
        "pipeline.run",
        kwargs={"audio_id": str(audio.id), "language": language},
        queue="cpu",
    )

    return AudioUploadResponse(audio_id=audio.id)


@router.get("/{audio_id}", response_model=AudioStatusResponse)
async def get_status(
    audio_id: uuid.UUID,
    user:     UserDep,
    session:  SessionDep,
):
    q = (
        select(AudioFile)
        .join(Project, Project.id == AudioFile.project_id)
        .where(
            AudioFile.id == audio_id,
            Project.owner_id == user.id,
            AudioFile.deleted_at.is_(None),
        )
    )
    audio = (await session.execute(q)).scalar_one_or_none()
    if audio is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _AUDIO_NOT_FOUND)
    return AudioStatusResponse.model_validate(audio)


@router.delete("/{audio_id}", status_code=status.HTTP_204_NO_CONTENT)
async def soft_delete(
    audio_id: uuid.UUID,
    user:     UserDep,
    session:  SessionDep,
):
    from datetime import datetime, timezone  # noqa: PLC0415
    q = (
        select(AudioFile)
        .join(Project, Project.id == AudioFile.project_id)
        .where(AudioFile.id == audio_id, Project.owner_id == user.id)
    )
    audio = (await session.execute(q)).scalar_one_or_none()
    if audio is None or audio.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _AUDIO_NOT_FOUND)
    audio.deleted_at = datetime.now(timezone.utc)
    session.add(audio)
    await session.commit()
    return None


async def _load_user_audio(session: AsyncSession, user: User, audio_id: uuid.UUID) -> AudioFile:
    q = (
        select(AudioFile)
        .join(Project, Project.id == AudioFile.project_id)
        .where(
            AudioFile.id == audio_id,
            Project.owner_id == user.id,
            AudioFile.deleted_at.is_(None),
        )
    )
    audio = (await session.execute(q)).scalar_one_or_none()
    if audio is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _AUDIO_NOT_FOUND)
    return audio


@router.get("/{audio_id}/download")
async def download_original(
    audio_id: uuid.UUID,
    user:     UserDep,
    session:  SessionDep,
):
    audio = await _load_user_audio(session, user, audio_id)
    data, name, ctype = await fetch_blob_async(audio.blob_url)
    headers = {
        "Content-Disposition": f'attachment; filename="{audio.original_filename or name}"',
    }
    return Response(content=data, media_type=audio.content_type or ctype, headers=headers)


@router.get("/{audio_id}/export")
async def export_transcript(
    audio_id: uuid.UUID,
    user:     UserDep,
    session:  SessionDep,
    fmt:      Annotated[str, Query(alias="format", pattern="^(txt|vtt|srt|json|docx)$")] = "txt",
):
    audio = await _load_user_audio(session, user, audio_id)
    rows = (await session.execute(
        select(Segment)
        .where(Segment.audio_id == audio.id)
        .order_by(Segment.start_ms)
    )).scalars().all()
    body, media_type = render(fmt, rows)
    filename = f"{audio.id}.{fmt}"
    return Response(
        content=body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


