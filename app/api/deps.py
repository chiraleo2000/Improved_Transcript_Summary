"""Dependency callables for FastAPI routes (current user + admin guards)."""
from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token
from app.db.models import User, UserRole
from app.db.session import get_session

_user_scheme  = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login",       auto_error=False)
_admin_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/admin/auth/login", auto_error=False)


def _extract_token(request: Request, header_token: str | None, cookie_name: str) -> str:
    if header_token:
        return header_token
    tok = request.cookies.get(cookie_name)
    if tok:
        return tok
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing credentials")


async def _load_user(session: AsyncSession, sub: str, required_role: Literal["user", "admin"] | None = None) -> User:
    try:
        user_id = uuid.UUID(sub)
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token subject") from exc
    user = (await session.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    if required_role == "admin" and user.role != UserRole.admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin role required")
    return user


async def get_current_user(
    request: Request,
    token: Annotated[str | None, Depends(_user_scheme)] = None,
    session: AsyncSession = Depends(get_session),
) -> User:
    raw = _extract_token(request, token, cookie_name="its_user")
    try:
        payload = decode_token(raw, "user")
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return await _load_user(session, payload.sub)


async def get_current_admin(
    request: Request,
    token: Annotated[str | None, Depends(_admin_scheme)] = None,
    session: AsyncSession = Depends(get_session),
) -> User:
    raw = _extract_token(request, token, cookie_name="its_admin")
    try:
        payload = decode_token(raw, "admin")
    except ValueError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    return await _load_user(session, payload.sub, required_role="admin")
