"""Segment browsing + reviewer actions (accept / override / reject)."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.models import AudioFile, Correction, Project, Segment, SegmentTier, User
from app.db.session import get_session
from app.schemas.common import EngineCandidate, SegmentOut, SegmentPatch

SessionDep = Annotated[AsyncSession, Depends(get_session)]
UserDep = Annotated[User, Depends(get_current_user)]

_SEG_NOT_FOUND = "Segment not found"

router = APIRouter()


async def _owned_audio(session: AsyncSession, user: User, audio_id: uuid.UUID) -> AudioFile:
    q = (
        select(AudioFile)
        .join(Project, Project.id == AudioFile.project_id)
        .where(AudioFile.id == audio_id, Project.owner_id == user.id)
    )
    audio = (await session.execute(q)).scalar_one_or_none()
    if audio is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audio not found")
    return audio


def _to_out(s: Segment) -> SegmentOut:
    return SegmentOut(
        id=s.id, start_ms=s.start_ms, end_ms=s.end_ms, speaker=s.speaker,
        fused_text=s.fused_text, confidence=s.confidence, tier=s.tier.value,
        provenance=s.provenance or {},
        candidates={
            "azure":      EngineCandidate(text=s.azure_text,      confidence=s.azure_confidence),
            "typhoon":    EngineCandidate(text=s.typhoon_text,    confidence=s.typhoon_confidence),
            "thonburian": EngineCandidate(text=s.thonburian_text, confidence=s.thonburian_confidence),
        },
    )


@router.get("/{audio_id}/segments", response_model=list[SegmentOut])
async def list_segments(
    audio_id: uuid.UUID,
    user:     UserDep,
    session:  SessionDep,
):
    await _owned_audio(session, user, audio_id)
    rows = (await session.execute(
        select(Segment).where(Segment.audio_id == audio_id).order_by(Segment.start_ms)
    )).scalars().all()
    return [_to_out(s) for s in rows]


@router.patch("/{audio_id}/segments/{seg_id}", response_model=SegmentOut)
async def patch_segment(
    audio_id: uuid.UUID,
    seg_id:   uuid.UUID,
    body:     SegmentPatch,
    user:     UserDep,
    session:  SessionDep,
):
    await _owned_audio(session, user, audio_id)
    seg = (await session.execute(
        select(Segment).where(Segment.id == seg_id, Segment.audio_id == audio_id)
    )).scalar_one_or_none()
    if seg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _SEG_NOT_FOUND)

    correction = Correction(
        segment_id=seg.id, reviewer_id=user.id,
        prev_text=seg.fused_text, corrected_text=body.corrected_text,
        prev_speaker=seg.speaker, corrected_speaker=body.corrected_speaker,
        note=body.note,
    )
    session.add(correction)

    if body.corrected_text is not None:
        seg.fused_text = body.corrected_text
    if body.corrected_speaker is not None:
        seg.speaker = body.corrected_speaker
    seg.tier = SegmentTier.gold

    await session.commit()
    await session.refresh(seg)
    return _to_out(seg)


@router.post("/{audio_id}/segments/{seg_id}/accept", response_model=SegmentOut)
async def accept_segment(
    audio_id: uuid.UUID,
    seg_id:   uuid.UUID,
    user:     UserDep,
    session:  SessionDep,
):
    await _owned_audio(session, user, audio_id)
    seg = (await session.execute(
        select(Segment).where(Segment.id == seg_id, Segment.audio_id == audio_id)
    )).scalar_one_or_none()
    if seg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _SEG_NOT_FOUND)
    session.add(Correction(
        segment_id=seg.id, reviewer_id=user.id,
        prev_text=seg.fused_text, corrected_text=seg.fused_text,
        prev_speaker=seg.speaker, corrected_speaker=seg.speaker,
        note="accept",
    ))
    seg.tier = SegmentTier.gold
    await session.commit()
    await session.refresh(seg)
    return _to_out(seg)


@router.post("/{audio_id}/segments/{seg_id}/reject", response_model=SegmentOut)
async def reject_segment(
    audio_id: uuid.UUID,
    seg_id:   uuid.UUID,
    user:     UserDep,
    session:  SessionDep,
):
    await _owned_audio(session, user, audio_id)
    seg = (await session.execute(
        select(Segment).where(Segment.id == seg_id, Segment.audio_id == audio_id)
    )).scalar_one_or_none()
    if seg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _SEG_NOT_FOUND)
    session.add(Correction(
        segment_id=seg.id, reviewer_id=user.id,
        prev_text=seg.fused_text, corrected_text=None,
        prev_speaker=seg.speaker, corrected_speaker=None,
        note="reject",
    ))
    seg.tier = SegmentTier.rejected
    await session.commit()
    await session.refresh(seg)
    return _to_out(seg)
