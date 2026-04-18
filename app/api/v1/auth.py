"""User-scope auth endpoints: register, login, refresh, logout, password reset."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    PasswordPolicyError,
    clear_failed_login,
    create_access_token,
    create_refresh_token,
    hash_password,
    is_locked,
    register_failed_login,
    revoke_all_user_refresh_tokens,
    revoke_refresh_token,
    rotate_refresh_token,
    validate_password_policy,
    verify_password,
)
from app.db.models import AuditLog, User, UserRole
from app.db.session import get_session
from app.schemas.common import (
    LoginRequest,
    LogoutRequest,
    PasswordResetConfirmIn,
    PasswordResetRequestIn,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
)
from app.services.audit import record_event
from app.services.mailer import send_password_reset

SessionDep = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter()

_PASSWORD_RESET_TTL_MIN = 30
_ERR_INVALID_TOKEN = "Invalid or expired token"


def _client_ip(request: Request) -> str | None:
    if request.client is None:
        return None
    return request.client.host


def _hash_reset(plain: str) -> str:
    return hashlib.sha256(plain.encode()).hexdigest()


@router.post("/register", response_model=TokenResponse)
async def register(request: Request, body: RegisterRequest, session: SessionDep):
    try:
        validate_password_policy(body.password)
    except PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    existing = (
        await session.execute(select(User).where(User.email == body.email))
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")

    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        salt="",
        role=UserRole.user,
        consent_pdpa=body.consent_pdpa,
        consent_mkt=body.consent_mkt,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)

    access = create_access_token(str(user.id), "user")
    refresh_plain, _ = await create_refresh_token(
        session, user, scope="user",
        user_agent=request.headers.get("user-agent"),
        ip=_client_ip(request),
    )
    await record_event(session, user.id, "user.register", "user", str(user.id), request=request)
    await session.commit()

    return TokenResponse(
        access_token=access,
        expires_in=settings.access_ttl_min * 60,
        scope="user",
        refresh_token=refresh_plain,
    )


@router.post("/login", response_model=TokenResponse)
async def login(request: Request, body: LoginRequest, session: SessionDep):
    user = (
        await session.execute(select(User).where(User.email == body.email))
    ).scalar_one_or_none()

    if user is not None and is_locked(user):
        raise HTTPException(
            status.HTTP_423_LOCKED,
            "Account temporarily locked. Try again later.",
        )

    if not user or not verify_password(body.password, user.password_hash):
        if user is not None:
            await register_failed_login(session, user)
        await record_event(
            session, user.id if user else None, "user.login.failed",
            "user", target_id=body.email, request=request,
        )
        await session.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")

    await clear_failed_login(session, user)

    access = create_access_token(str(user.id), "user")
    refresh_plain, _ = await create_refresh_token(
        session, user, scope="user",
        user_agent=request.headers.get("user-agent"),
        ip=_client_ip(request),
    )
    await record_event(session, user.id, "user.login", "user", str(user.id), request=request)
    await session.commit()

    return TokenResponse(
        access_token=access,
        expires_in=settings.access_ttl_min * 60,
        scope="user",
        refresh_token=refresh_plain,
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh(request: Request, body: RefreshRequest, session: SessionDep):
    try:
        new_plain, _, user = await rotate_refresh_token(
            session, body.refresh_token,
            user_agent=request.headers.get("user-agent"),
            ip=_client_ip(request),
        )
    except ValueError as exc:
        await session.commit()  # persist any family-revocation from reuse detection
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc

    access = create_access_token(str(user.id), "user")
    await record_event(session, user.id, "user.token.refresh", "user", str(user.id), request=request)
    await session.commit()

    return TokenResponse(
        access_token=access,
        expires_in=settings.access_ttl_min * 60,
        scope="user",
        refresh_token=new_plain,
    )


@router.post("/logout")
async def logout(request: Request, body: LogoutRequest, session: SessionDep):
    _ = request  # slowapi requires the request arg; unused here otherwise
    if body.refresh_token:
        await revoke_refresh_token(session, body.refresh_token)
    await session.commit()
    return {"status": "ok"}


@router.post("/password-reset/request")
async def password_reset_request(
    request: Request,
    body: PasswordResetRequestIn,
    session: SessionDep,
):
    """Generate a one-time reset token. Always returns 200 to prevent user
    enumeration. The plaintext token hash is persisted in ``audit_log``;
    the stub mailer logs the token to stdout.
    """
    user = (
        await session.execute(select(User).where(User.email == body.email))
    ).scalar_one_or_none()
    if user is not None:
        token_plain = secrets.token_urlsafe(32)
        expires_at = datetime.now(timezone.utc) + timedelta(minutes=_PASSWORD_RESET_TTL_MIN)
        await record_event(
            session, user.id, "user.password_reset.requested", "user", str(user.id),
            payload={
                "token_hash": _hash_reset(token_plain),
                "expires_at": expires_at.isoformat(),
                "stub_token": token_plain,  # NOTE: stub only; remove when real mailer lands.
            },
            request=request,
        )
        await session.commit()
        send_password_reset(user.email, token_plain)
    return {"status": "ok"}


@router.post("/password-reset/confirm", response_model=TokenResponse)
async def password_reset_confirm(
    request: Request,
    body: PasswordResetConfirmIn,
    session: SessionDep,
):
    try:
        validate_password_policy(body.new_password)
    except PasswordPolicyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    digest = _hash_reset(body.token)
    q = (
        select(AuditLog)
        .where(
            AuditLog.action == "user.password_reset.requested",
            AuditLog.payload["token_hash"].astext == digest,
        )
        .order_by(AuditLog.created_at.desc())
        .limit(1)
    )
    event = (await session.execute(q)).scalar_one_or_none()
    if event is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _ERR_INVALID_TOKEN)

    try:
        exp = datetime.fromisoformat(str(event.payload.get("expires_at")))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Malformed token") from exc
    if exp <= datetime.now(timezone.utc):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _ERR_INVALID_TOKEN)

    # Guard against reuse by rejecting if a consumption record already exists.
    consumed_q = (
        select(AuditLog)
        .where(
            AuditLog.action == "user.password_reset.consumed",
            AuditLog.payload["source_event_id"].astext == str(event.id),
        )
        .limit(1)
    )
    already = (await session.execute(consumed_q)).scalar_one_or_none()
    if already is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _ERR_INVALID_TOKEN)

    user = (
        await session.execute(select(User).where(User.id == event.user_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, _ERR_INVALID_TOKEN)

    user.password_hash = hash_password(body.new_password)
    user.failed_login_attempts = 0
    user.locked_until = None
    session.add(user)

    await record_event(
        session, user.id, "user.password_reset.consumed", "user", str(user.id),
        payload={"source_event_id": event.id}, request=request,
    )
    await revoke_all_user_refresh_tokens(session, user.id)
    await session.commit()

    access = create_access_token(str(user.id), "user")
    refresh_plain, _ = await create_refresh_token(
        session, user, scope="user",
        user_agent=request.headers.get("user-agent"),
        ip=_client_ip(request),
    )
    await session.commit()
    return TokenResponse(
        access_token=access,
        expires_in=settings.access_ttl_min * 60,
        scope="user",
        refresh_token=refresh_plain,
    )
