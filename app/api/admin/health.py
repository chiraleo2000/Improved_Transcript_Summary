"""Operational health endpoints (admin only)."""
from __future__ import annotations

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.core.gpu_check import query_nvidia_smi, torch_cuda_ok
from app.db.session import get_session

SessionDep = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter(dependencies=[Depends(get_current_admin)])


@router.get("/db")
async def db_health(session: SessionDep):
    one = (await session.execute(text("SELECT 1"))).scalar_one()
    return {"ok": one == 1}


@router.get("/gpu")
async def gpu_health():
    gpus = [asdict(g) for g in query_nvidia_smi()]
    return {"torch_cuda": torch_cuda_ok(), "gpus": gpus}


@router.get("/queues")
async def queue_health():
    # Live Celery inspect call (imports must be lazy to avoid import-time Redis I/O).
    from app.workers.celery_app import celery_app
    inspect = celery_app.control.inspect(timeout=2)
    return {
        "active":    inspect.active()    or {},
        "reserved":  inspect.reserved()  or {},
        "scheduled": inspect.scheduled() or {},
    }
