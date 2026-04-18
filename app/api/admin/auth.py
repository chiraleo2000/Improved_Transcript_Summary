"""Admin-scope login. Only users with role=admin may obtain an admin token."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import create_access_token, verify_password
from app.db.models import User, UserRole
from app.db.session import get_session
from app.schemas.common import LoginRequest, TokenResponse

SessionDep = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter()


@router.post("/login", response_model=TokenResponse)
async def admin_login(body: LoginRequest, session: SessionDep):
    user = (await session.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    if user.role != UserRole.admin:
        # Same 401 as above so attackers cannot enumerate admins.
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    token = create_access_token(str(user.id), "admin")
    return TokenResponse(access_token=token, expires_in=settings.access_ttl_min * 60, scope="admin")
