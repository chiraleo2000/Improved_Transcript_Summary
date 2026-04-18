"""Admin feature flags."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.db.models import FeatureFlag, User
from app.db.session import get_session

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AdminDep = Annotated[User, Depends(get_current_admin)]

router = APIRouter()


class FeatureFlagOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    key:        str
    value:      Any
    updated_at: datetime | None = None


class FeatureFlagIn(BaseModel):
    value: Any


@router.get("", response_model=list[FeatureFlagOut])
async def list_flags(admin: AdminDep, session: SessionDep):
    _ = admin
    rows = (await session.execute(select(FeatureFlag).order_by(FeatureFlag.key))).scalars().all()
    return [FeatureFlagOut.model_validate(r) for r in rows]


@router.put("/{key}", response_model=FeatureFlagOut)
async def upsert_flag(key: str, body: FeatureFlagIn, admin: AdminDep, session: SessionDep):
    existing = (await session.execute(
        select(FeatureFlag).where(FeatureFlag.key == key)
    )).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if existing is None:
        existing = FeatureFlag(
            key=key, value=body.value, updated_at=now, updated_by=admin.id,
        )
        session.add(existing)
    else:
        existing.value = body.value
        existing.updated_at = now
        existing.updated_by = admin.id
    await session.commit()
    await session.refresh(existing)
    return FeatureFlagOut.model_validate(existing)
