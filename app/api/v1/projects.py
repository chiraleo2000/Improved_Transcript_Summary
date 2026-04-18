"""Project CRUD endpoints (list / create / rename / delete)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import AudioFile, Project, User
from app.db.session import get_session

SessionDep = Annotated[AsyncSession, Depends(get_session)]
UserDep = Annotated[User, Depends(get_current_user)]

router = APIRouter()


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:         uuid.UUID
    name:       str
    created_at: datetime
    audio_count: int = 0


@router.get("", response_model=list[ProjectOut])
async def list_projects(user: UserDep, session: SessionDep):
    rows = (await session.execute(
        select(
            Project,
            func.count(AudioFile.id).label("audio_count"),
        )
        .outerjoin(
            AudioFile,
            (AudioFile.project_id == Project.id) & (AudioFile.deleted_at.is_(None)),
        )
        .where(Project.owner_id == user.id)
        .group_by(Project.id)
        .order_by(desc(Project.created_at))
    )).all()
    out: list[ProjectOut] = []
    for proj, count in rows:
        out.append(ProjectOut(
            id=proj.id, name=proj.name, created_at=proj.created_at,
            audio_count=int(count or 0),
        ))
    return out


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
async def create_project(
    request: Request,
    user:    UserDep,
    session: SessionDep,
    body:    ProjectIn,
):
    _ = request
    proj = Project(owner_id=user.id, name=body.name.strip())
    session.add(proj)
    await session.commit()
    await session.refresh(proj)
    return ProjectOut(
        id=proj.id, name=proj.name, created_at=proj.created_at, audio_count=0,
    )


@router.patch("/{project_id}", response_model=ProjectOut)
async def rename_project(
    project_id: uuid.UUID,
    body:       ProjectIn,
    user:       UserDep,
    session:    SessionDep,
):
    proj = (await session.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == user.id)
    )).scalar_one_or_none()
    if proj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    proj.name = body.name.strip()
    await session.commit()
    await session.refresh(proj)
    return ProjectOut(
        id=proj.id, name=proj.name, created_at=proj.created_at, audio_count=0,
    )


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: uuid.UUID,
    user:       UserDep,
    session:    SessionDep,
):
    proj = (await session.execute(
        select(Project).where(Project.id == project_id, Project.owner_id == user.id)
    )).scalar_one_or_none()
    if proj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    await session.delete(proj)
    await session.commit()
    return None
