"""Tiny audit-log helper — write access/action events to `audit_log`.

Usage:
    from app.services.audit import record_event
    await record_event(session, user_id, "user.login", "user", str(user.id),
                       request=request)
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog


async def record_event(
    session: AsyncSession,
    user_id: Optional[uuid.UUID],
    action: str,
    target_type: str,
    target_id: Optional[str] = None,
    payload: Optional[dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> None:
    """Insert a row into `audit_log`. Never raises on failure (best-effort)."""
    data: dict[str, Any] = dict(payload or {})
    if request is not None:
        client = request.client
        data.setdefault("ip", client.host if client else None)
        ua = request.headers.get("user-agent")
        if ua:
            data.setdefault("user_agent", ua[:256])
        data.setdefault("path", request.url.path)

    entry = AuditLog(
        user_id=user_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        payload=data,
    )
    session.add(entry)
    try:
        await session.flush()
    except Exception:  # pragma: no cover - audit must never break requests
        await session.rollback()
