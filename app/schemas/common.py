"""Pydantic v2 request/response schemas shared across the API."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# --- Auth ------------------------------------------------------------------

class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class RegisterRequest(LoginRequest):
    consent_pdpa: bool = False
    consent_mkt:  bool = False


class TokenResponse(BaseModel):
    access_token: str
    token_type:   Literal["bearer"] = "bearer"
    expires_in:   int
    scope:        Literal["user", "admin"]
    refresh_token: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str | None = None


class PasswordResetRequestIn(BaseModel):
    email: EmailStr


class PasswordResetConfirmIn(BaseModel):
    token: str
    new_password: str


# --- Audio / segments ------------------------------------------------------

class AudioUploadResponse(BaseModel):
    audio_id: uuid.UUID


class AudioStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:           uuid.UUID
    status:       str
    progress_pct: int
    error_code:   str | None = None
    error_detail: str | None = None


class EngineCandidate(BaseModel):
    text: str | None = None
    confidence: float | None = None


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:         uuid.UUID
    start_ms:   int
    end_ms:     int
    speaker:    str | None = None
    fused_text: str | None = None
    candidates: dict[str, EngineCandidate] = Field(default_factory=dict)
    confidence: float | None = None
    tier:       str
    provenance: dict = Field(default_factory=dict)


class SegmentPatch(BaseModel):
    corrected_text:    str | None = None
    corrected_speaker: str | None = None
    note:              str | None = None


# --- Admin -----------------------------------------------------------------

class APIKeyIn(BaseModel):
    provider: str
    key:      str


class APIKeyOut(BaseModel):
    provider:  str
    key_mask:  str
    updated_at: datetime


class VocabularyIn(BaseModel):
    canonical: str
    aliases:   list[str] = []
    category:  str | None = None
    weight:    float = 1.0
    active:    bool = True


class DatasetFilter(BaseModel):
    since:      datetime | None = None
    until:      datetime | None = None
    languages:  list[str] = []
    tiers:      list[Literal["gold", "silver"]] = Field(default_factory=lambda: ["gold"])
    min_confidence: float = 0.0
    categories: list[str] = []


class TrainRequest(BaseModel):
    base_model_id: uuid.UUID
    dataset_filter: DatasetFilter


class ModelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id:     uuid.UUID
    family: str
    checkpoint_path: str
    wer:    float | None = None
    cer:    float | None = None
    status: str
