"""ORM models mirroring docs/Schema.md."""
from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    ARRAY, BigInteger, Boolean, CheckConstraint, DateTime, Enum as SAEnum,
    ForeignKey, Index, Integer, LargeBinary, Numeric, SmallInteger, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

# Shared constants (avoid S1192 duplicate string literals across foreign keys).
_USERS_ID = "users.id"


class UserRole(str, enum.Enum):
    user = "user"
    reviewer = "reviewer"
    admin = "admin"


class AudioStatus(str, enum.Enum):
    queued = "queued"
    preprocessing = "preprocessing"
    diarizing = "diarizing"
    transcribing = "transcribing"
    fusing = "fusing"
    reviewing = "reviewing"
    exported = "exported"
    failed = "failed"


class SegmentTier(str, enum.Enum):
    pending = "pending"
    gold = "gold"
    silver = "silver"
    rejected = "rejected"


class ModelFamily(str, enum.Enum):
    typhoon = "typhoon"
    thonburian = "thonburian"


class ModelStatus(str, enum.Enum):
    candidate = "candidate"
    production = "production"
    archived = "archived"


class TrainingStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


def _pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class User(Base):
    __tablename__ = "users"
    id:            Mapped[uuid.UUID] = _pk()
    email:         Mapped[str]  = mapped_column(String(320), unique=True, nullable=False, index=True)
    password_hash: Mapped[str]  = mapped_column(Text, nullable=False)
    salt:          Mapped[str]  = mapped_column(Text, nullable=False, default="")
    role:          Mapped[UserRole] = mapped_column(SAEnum(UserRole, name="user_role"), default=UserRole.user, nullable=False)
    consent_pdpa:  Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_mkt:   Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at:    Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Hardening (migration 0003)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False, server_default="0")
    locked_until:          Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    email_verified:        Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="false")
    email_verified_at:     Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class APIKey(Base):
    __tablename__ = "api_keys"
    id:             Mapped[uuid.UUID] = _pk()
    provider:       Mapped[str]   = mapped_column(String(64), nullable=False, unique=True)
    key_ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_mask:       Mapped[str]   = mapped_column(String(32), nullable=False)
    created_by:     Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(_USERS_ID))
    updated_at:     Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Project(Base):
    __tablename__ = "projects"
    id:        Mapped[uuid.UUID] = _pk()
    owner_id:  Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(_USERS_ID, ondelete="CASCADE"), nullable=False)
    name:      Mapped[str] = mapped_column(String(255), nullable=False)
    language:  Mapped[str] = mapped_column(String(16), default="th-TH", nullable=False)
    created_at:Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AudioFile(Base):
    __tablename__ = "audio_files"
    __table_args__ = (
        CheckConstraint("progress_pct BETWEEN 0 AND 100", name="ck_audio_progress_range"),
    )

    id:           Mapped[uuid.UUID] = _pk()
    project_id:   Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    blob_url:     Mapped[str] = mapped_column(Text, nullable=False)
    enhanced_url: Mapped[str | None] = mapped_column(Text)
    duration_sec: Mapped[float | None] = mapped_column(Numeric(10, 3))
    sample_rate:  Mapped[int | None] = mapped_column(Integer)
    channels:     Mapped[int | None] = mapped_column(Integer)
    status:       Mapped[AudioStatus] = mapped_column(SAEnum(AudioStatus, name="audio_status"), default=AudioStatus.queued, nullable=False, index=True)
    error_code:   Mapped[str | None] = mapped_column(String(64))
    error_detail: Mapped[str | None] = mapped_column(Text)
    progress_pct: Mapped[int] = mapped_column(SmallInteger, default=0, nullable=False)
    created_at:   Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at:   Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    # Hardening (migration 0003)
    idempotency_key:   Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    deleted_at:        Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    original_filename: Mapped[str | None] = mapped_column(String(512))
    content_type:      Mapped[str | None] = mapped_column(String(128))
    size_bytes:        Mapped[int | None] = mapped_column(BigInteger)


class Segment(Base):
    __tablename__ = "segments"
    __table_args__ = (
        CheckConstraint("start_ms < end_ms", name="segments_time_order"),
        Index("segments_audio_time_idx", "audio_id", "start_ms"),
        Index("segments_tier_idx", "tier"),
    )

    id:        Mapped[uuid.UUID] = _pk()
    audio_id:  Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("audio_files.id", ondelete="CASCADE"), nullable=False)
    start_ms:  Mapped[int] = mapped_column(Integer, nullable=False)
    end_ms:    Mapped[int] = mapped_column(Integer, nullable=False)
    speaker:   Mapped[str | None] = mapped_column(String(64))
    azure_text:      Mapped[str | None] = mapped_column(Text)
    typhoon_text:    Mapped[str | None] = mapped_column(Text)
    thonburian_text: Mapped[str | None] = mapped_column(Text)
    azure_confidence:      Mapped[float | None] = mapped_column()
    typhoon_confidence:    Mapped[float | None] = mapped_column()
    thonburian_confidence: Mapped[float | None] = mapped_column()
    fused_text:  Mapped[str | None] = mapped_column(Text)
    confidence:  Mapped[float | None] = mapped_column()
    tier:        Mapped[SegmentTier] = mapped_column(SAEnum(SegmentTier, name="segment_tier"), default=SegmentTier.pending, nullable=False)
    provenance:  Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at:  Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Correction(Base):
    __tablename__ = "corrections"
    id:               Mapped[uuid.UUID] = _pk()
    segment_id:       Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("segments.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id:      Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(_USERS_ID), nullable=False)
    prev_text:        Mapped[str | None] = mapped_column(Text)
    corrected_text:   Mapped[str | None] = mapped_column(Text)
    prev_speaker:     Mapped[str | None] = mapped_column(String(64))
    corrected_speaker:Mapped[str | None] = mapped_column(String(64))
    note:             Mapped[str | None] = mapped_column(Text)
    created_at:       Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class VocabularyTerm(Base):
    __tablename__ = "vocabulary_terms"
    id:         Mapped[uuid.UUID] = _pk()
    canonical:  Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    aliases:    Mapped[list[str]] = mapped_column(ARRAY(String), default=list, nullable=False)
    category:   Mapped[str | None] = mapped_column(String(128))
    weight:     Mapped[float] = mapped_column(default=1.0, nullable=False)
    active:     Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (
        # Only one production row per family; handled via partial unique index created in migration.
        UniqueConstraint("family", "checkpoint_path", name="model_versions_family_checkpoint_uq"),
    )

    id:              Mapped[uuid.UUID] = _pk()
    family:          Mapped[ModelFamily] = mapped_column(SAEnum(ModelFamily, name="model_family"), nullable=False)
    checkpoint_path: Mapped[str] = mapped_column(Text, nullable=False)
    wer:             Mapped[float | None] = mapped_column()
    cer:             Mapped[float | None] = mapped_column()
    status:          Mapped[ModelStatus] = mapped_column(SAEnum(ModelStatus, name="model_status"), default=ModelStatus.candidate, nullable=False)
    notes:           Mapped[str | None] = mapped_column(Text)
    created_at:      Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TrainingJob(Base):
    __tablename__ = "training_jobs"
    id:              Mapped[uuid.UUID] = _pk()
    base_model_id:   Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("model_versions.id"))
    output_model_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("model_versions.id"))
    dataset_filter:  Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    manifest_url:    Mapped[str | None] = mapped_column(Text)
    manifest_sha256: Mapped[str | None] = mapped_column(String(64))
    row_count:       Mapped[int | None] = mapped_column(Integer)
    duration_sec:    Mapped[float | None] = mapped_column(Numeric(12, 3))
    status:          Mapped[TrainingStatus] = mapped_column(SAEnum(TrainingStatus, name="training_status"), default=TrainingStatus.queued, nullable=False, index=True)
    wer:             Mapped[float | None] = mapped_column()
    cer:             Mapped[float | None] = mapped_column()
    logs_url:        Mapped[str | None] = mapped_column(Text)
    started_at:      Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at:     Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by:      Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(_USERS_ID))
    created_at:      Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id:          Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id:     Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(_USERS_ID))
    action:      Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id:   Mapped[str | None] = mapped_column(String(128))
    payload:     Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    created_at:  Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


# ---- Hardening tables (migration 0003) -------------------------------------

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    __table_args__ = (
        Index("refresh_tokens_user_idx", "user_id"),
        Index("refresh_tokens_expires_idx", "expires_at"),
    )

    id:         Mapped[uuid.UUID] = _pk()
    user_id:    Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey(_USERS_ID, ondelete="CASCADE"), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    scope:      Mapped[str] = mapped_column(String(16), nullable=False, default="user")
    issued_at:  Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # For token-reuse detection: previous token in the rotation chain.
    replaced_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("refresh_tokens.id", ondelete="SET NULL"))
    user_agent: Mapped[str | None] = mapped_column(String(256))
    ip:         Mapped[str | None] = mapped_column(String(64))


class FeatureFlag(Base):
    __tablename__ = "feature_flags"
    key:        Mapped[str] = mapped_column(String(128), primary_key=True)
    value:      Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(_USERS_ID))


class Dataset(Base):
    __tablename__ = "datasets"
    id:               Mapped[uuid.UUID] = _pk()
    name:             Mapped[str] = mapped_column(String(255), nullable=False)
    filter:           Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    manifest_blob_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("blobs.id", ondelete="SET NULL"))
    row_count:        Mapped[int | None] = mapped_column(Integer)
    created_by:       Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey(_USERS_ID))
    created_at:       Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
