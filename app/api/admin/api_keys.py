"""Encrypted API-key CRUD (Azure Speech / OpenAI / Pyannote / Computer Vision)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.security import encrypt_secret, mask_key
from app.db.models import APIKey, AuditLog, User
from app.db.session import get_session
from app.schemas.common import APIKeyIn, APIKeyOut

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AdminDep = Annotated[User, Depends(get_current_admin)]

router = APIRouter(dependencies=[Depends(get_current_admin)])

ALLOWED_PROVIDERS = {"azure_speech", "azure_openai", "pyannote_hf", "azure_cv"}


@router.get("/api-keys", response_model=list[APIKeyOut])
async def list_keys(session: SessionDep):
    rows = (await session.execute(select(APIKey))).scalars().all()
    return [APIKeyOut(provider=r.provider, key_mask=r.key_mask, updated_at=r.updated_at) for r in rows]


@router.put("/api-keys/{provider}", response_model=APIKeyOut)
async def rotate_key(
    provider: str,
    body: APIKeyIn,
    admin: AdminDep,
    session: SessionDep,
):
    if provider not in ALLOWED_PROVIDERS or body.provider != provider:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown provider: {provider}")

    row = (await session.execute(select(APIKey).where(APIKey.provider == provider))).scalar_one_or_none()
    if row is None:
        row = APIKey(
            provider=provider,
            key_ciphertext=encrypt_secret(body.key),
            key_mask=mask_key(body.key),
            created_by=admin.id,
        )
        session.add(row)
    else:
        row.key_ciphertext = encrypt_secret(body.key)
        row.key_mask = mask_key(body.key)

    session.add(AuditLog(
        user_id=admin.id, action="api_key.rotate",
        target_type="api_key", target_id=provider, payload={"mask": row.key_mask},
    ))
    await session.commit()
    await session.refresh(row)
    return APIKeyOut(provider=row.provider, key_mask=row.key_mask, updated_at=row.updated_at)
