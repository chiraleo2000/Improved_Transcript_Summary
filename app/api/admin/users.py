"""Admin user management: list / disable / force password reset."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, EmailStr
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.security import (
    hash_password,
    revoke_all_user_refresh_tokens,
    validate_password_policy,
    PasswordPolicyError,
)
from app.db.models import User, UserRole
from app.db.session import get_session
from app.services.audit import record_event

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AdminDep = Annotated[User, Depends(get_current_admin)]

_USER_NOT_FOUND = "User not found"

router = APIRouter()


class UserRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:            uuid.UUID
    email:         EmailStr
    role:          str
    is_active:     bool = True
    created_at:    datetime
    locked_until:  datetime | None = None
    email_verified: bool = False


class UserListOut(BaseModel):
    total: int
    rows:  list[UserRow]


class PasswordResetIn(BaseModel):
    new_password: str


@router.get("", response_model=UserListOut)
async def list_users(
    admin:   AdminDep,
    session: SessionDep,
    limit:   int = 50,
    offset:  int = 0,
):
    _ = admin
    total = (await session.execute(select(func.count(User.id)))).scalar_one()
    rows = (await session.execute(
        select(User).order_by(desc(User.created_at)).limit(limit).offset(offset)
    )).scalars().all()
    return UserListOut(
        total=int(total or 0),
        rows=[
            UserRow(
                id=u.id, email=u.email, role=u.role.value,
                is_active=getattr(u, "is_active", True),
                created_at=u.created_at,
                locked_until=getattr(u, "locked_until", None),
                email_verified=getattr(u, "email_verified", False),
            )
            for u in rows
        ],
    )


@router.post("/{user_id}/disable", status_code=status.HTTP_204_NO_CONTENT)
async def disable_user(user_id: uuid.UUID, admin: AdminDep, session: SessionDep):
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _USER_NOT_FOUND)
    if hasattr(user, "is_active"):
        user.is_active = False
    await revoke_all_user_refresh_tokens(session, user.id)
    await record_event(session, admin.id, "admin.user.disable", "user", str(user.id))
    await session.commit()
    return None


@router.post("/{user_id}/enable", status_code=status.HTTP_204_NO_CONTENT)
async def enable_user(user_id: uuid.UUID, admin: AdminDep, session: SessionDep):
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _USER_NOT_FOUND)
    if hasattr(user, "is_active"):
        user.is_active = True
    user.locked_until = None
    user.failed_login_attempts = 0
    await record_event(session, admin.id, "admin.user.enable", "user", str(user.id))
    await session.commit()
    return None


@router.post("/{user_id}/reset-password", status_code=status.HTTP_204_NO_CONTENT)
async def reset_password(
    user_id: uuid.UUID,
    body:    PasswordResetIn,
    admin:   AdminDep,
    session: SessionDep,
):
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _USER_NOT_FOUND)
    try:
        validate_password_policy(body.new_password)
    except PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    user.password_hash = hash_password(body.new_password)
    await revoke_all_user_refresh_tokens(session, user.id)
    await record_event(session, admin.id, "admin.user.password_reset", "user", str(user.id))
    await session.commit()
    return None
