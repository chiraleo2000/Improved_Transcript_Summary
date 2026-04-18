"""Dataset build + training job trigger."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.db.models import AuditLog, ModelVersion, TrainingJob, TrainingStatus, User
from app.db.session import get_session
from app.schemas.common import TrainRequest

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AdminDep = Annotated[User, Depends(get_current_admin)]

router = APIRouter(dependencies=[Depends(get_current_admin)])


@router.post("/train", status_code=status.HTTP_202_ACCEPTED)
async def trigger_train(
    body: TrainRequest,
    admin: AdminDep,
    session: SessionDep,
):
    base = await session.get(ModelVersion, body.base_model_id)
    if base is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Base model not found")

    job = TrainingJob(
        base_model_id=base.id,
        dataset_filter=body.dataset_filter.model_dump(mode="json"),
        status=TrainingStatus.queued,
        created_by=admin.id,
    )
    session.add(job)
    session.add(AuditLog(
        user_id=admin.id, action="training.enqueue",
        target_type="training_job", target_id=str(job.id),
        payload=body.model_dump(mode="json"),
    ))
    await session.commit()
    await session.refresh(job)

    from app.workers.celery_app import celery_app
    celery_app.send_task("training.run", kwargs={"job_id": str(job.id)}, queue="gpu")

    return {"job_id": str(job.id)}


@router.get("/jobs")
async def list_jobs(session: SessionDep):
    rows = (await session.execute(
        select(TrainingJob).order_by(TrainingJob.created_at.desc()).limit(100)
    )).scalars().all()
    return [
        {"id": str(r.id), "status": r.status.value,
         "wer": r.wer, "cer": r.cer, "created_at": r.created_at.isoformat()}
        for r in rows
    ]
