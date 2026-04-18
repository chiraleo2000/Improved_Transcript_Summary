"""Model registry: list, inspect, promote, archive."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.db.models import AuditLog, ModelStatus, ModelVersion, User
from app.db.session import get_session
from app.schemas.common import ModelOut

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AdminDep = Annotated[User, Depends(get_current_admin)]

router = APIRouter(dependencies=[Depends(get_current_admin)])

# Promotion guard-rails (from docs/BestPractices.md)
_PROMOTE_WER_PP = 0.005  # WER must drop by >= 0.5 pp
_PROMOTE_CER_PP = 0.003  # CER must drop by >= 0.3 pp


@router.get("", response_model=list[ModelOut])
async def list_models(session: SessionDep):
    rows = (await session.execute(select(ModelVersion).order_by(ModelVersion.created_at.desc()))).scalars().all()
    return [ModelOut.model_validate(r) for r in rows]


@router.get("/{model_id}", response_model=ModelOut)
async def get_model(model_id: uuid.UUID, session: SessionDep):
    row = await session.get(ModelVersion, model_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    return ModelOut.model_validate(row)


@router.post("/{model_id}/promote", response_model=ModelOut)
async def promote(
    model_id: uuid.UUID,
    admin: AdminDep,
    session: SessionDep,
):
    candidate = await session.get(ModelVersion, model_id)
    if candidate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if candidate.status != ModelStatus.candidate:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only candidate models may be promoted")

    current = (await session.execute(
        select(ModelVersion).where(
            ModelVersion.family == candidate.family,
            ModelVersion.status == ModelStatus.production,
        )
    )).scalar_one_or_none()

    if current and candidate.wer is not None and current.wer is not None:
        if (current.wer - candidate.wer) < _PROMOTE_WER_PP:
            raise HTTPException(status.HTTP_412_PRECONDITION_FAILED, "WER improvement below threshold")
        if candidate.cer is not None and current.cer is not None:
            if (current.cer - candidate.cer) < _PROMOTE_CER_PP:
                raise HTTPException(status.HTTP_412_PRECONDITION_FAILED, "CER improvement below threshold")

    if current:
        await session.execute(
            update(ModelVersion).where(ModelVersion.id == current.id).values(status=ModelStatus.archived)
        )
    candidate.status = ModelStatus.production
    session.add(AuditLog(
        user_id=admin.id, action="model.promote",
        target_type="model_version", target_id=str(candidate.id),
        payload={"family": candidate.family.value, "wer": candidate.wer, "cer": candidate.cer},
    ))
    await session.commit()
    await session.refresh(candidate)
    return ModelOut.model_validate(candidate)
