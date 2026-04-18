"""Custom vocabulary CRUD."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_admin
from app.db.models import VocabularyTerm
from app.db.session import get_session
from app.schemas.common import VocabularyIn

SessionDep = Annotated[AsyncSession, Depends(get_session)]

router = APIRouter(dependencies=[Depends(get_current_admin)])


@router.get("")
async def list_terms(session: SessionDep):
    rows = (await session.execute(select(VocabularyTerm))).scalars().all()
    return [
        {"id": str(r.id), "canonical": r.canonical, "aliases": r.aliases,
         "category": r.category, "weight": r.weight, "active": r.active}
        for r in rows
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_term(body: VocabularyIn, session: SessionDep):
    term = VocabularyTerm(**body.model_dump())
    session.add(term)
    await session.commit()
    await session.refresh(term)
    return {"id": str(term.id)}


@router.delete("/{term_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_term(term_id: uuid.UUID, session: SessionDep):
    row = await session.get(VocabularyTerm, term_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    await session.delete(row)
    await session.commit()
