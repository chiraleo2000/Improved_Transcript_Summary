"""Admin audit-log browser."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.db.models import AuditLog, User
from app.db.session import get_session

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AdminDep = Annotated[User, Depends(get_current_admin)]

router = APIRouter()


class AuditRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:          uuid.UUID
    user_id:     uuid.UUID | None = None
    action:      str
    target_type: str | None = None
    target_id:   str | None = None
    payload:     dict[str, Any] | None = None
    created_at:  datetime


class AuditListOut(BaseModel):
    total: int
    rows:  list[AuditRow]


@router.get("", response_model=AuditListOut)
async def list_audit(
    admin:   AdminDep,
    session: SessionDep,
    action:  str | None = None,
    limit:   int = 100,
    offset:  int = 0,
):
    _ = admin
    q = select(AuditLog)
    if action:
        q = q.where(AuditLog.action == action)
    total = (await session.execute(
        select(func.count()).select_from(q.subquery())
    )).scalar_one()
    rows = (await session.execute(
        q.order_by(desc(AuditLog.created_at)).limit(limit).offset(offset)
    )).scalars().all()
    return AuditListOut(
        total=int(total or 0),
        rows=[AuditRow.model_validate(r) for r in rows],
    )
