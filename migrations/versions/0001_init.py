"""initial schema

Revision ID: 0001_init
Revises:
Create Date: 2026-04-17
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_init"
down_revision = None
branch_labels = None
depends_on = None

# Shared literals used across many create_table() calls (avoid S1192 duplicate strings).
_GEN_UUID = "gen_random_uuid()"
_USERS_ID = "users.id"
_EMPTY_JSONB = "'{}'::jsonb"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")

    user_role        = sa.Enum("user", "reviewer", "admin", name="user_role")
    audio_status     = sa.Enum("queued", "preprocessing", "diarizing", "transcribing", "fusing",
                               "reviewing", "exported", "failed", name="audio_status")
    segment_tier     = sa.Enum("pending", "gold", "silver", "rejected", name="segment_tier")
    model_family     = sa.Enum("typhoon", "thonburian", name="model_family")
    model_status     = sa.Enum("candidate", "production", "archived", name="model_status")
    training_status  = sa.Enum("queued", "running", "succeeded", "failed", "cancelled", name="training_status")

    for e in (user_role, audio_status, segment_tier, model_family, model_status, training_status):
        e.create(op.get_bind(), checkfirst=True)

    # Re-bind as `create_type=False` so subsequent create_table() calls do not attempt CREATE TYPE again.
    user_role       = postgresql.ENUM("user", "reviewer", "admin", name="user_role", create_type=False)
    audio_status    = postgresql.ENUM("queued", "preprocessing", "diarizing", "transcribing", "fusing",
                                      "reviewing", "exported", "failed", name="audio_status", create_type=False)
    segment_tier    = postgresql.ENUM("pending", "gold", "silver", "rejected", name="segment_tier", create_type=False)
    model_family    = postgresql.ENUM("typhoon", "thonburian", name="model_family", create_type=False)
    model_status    = postgresql.ENUM("candidate", "production", "archived", name="model_status", create_type=False)
    training_status = postgresql.ENUM("queued", "running", "succeeded", "failed", "cancelled",
                                      name="training_status", create_type=False)

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("salt", sa.Text, nullable=False, server_default=""),
        sa.Column("role", user_role, nullable=False, server_default="user"),
        sa.Column("consent_pdpa", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("consent_mkt",  sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
    )
    op.create_index("users_email_idx", "users", ["email"])

    op.create_table(
        "api_keys",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("provider", sa.String(64), nullable=False, unique=True),
        sa.Column("key_ciphertext", sa.LargeBinary, nullable=False),
        sa.Column("key_mask", sa.String(32), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey(_USERS_ID)),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )

    op.create_table(
        "projects",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey(_USERS_ID, ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("language", sa.String(16), nullable=False, server_default="th-TH"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "audio_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("project_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("blob_url", sa.Text, nullable=False),
        sa.Column("enhanced_url", sa.Text),
        sa.Column("duration_sec", sa.Numeric(10, 3)),
        sa.Column("sample_rate", sa.Integer),
        sa.Column("channels", sa.Integer),
        sa.Column("status", audio_status, nullable=False, server_default="queued"),
        sa.Column("error_code", sa.String(64)),
        sa.Column("error_detail", sa.Text),
        sa.Column("progress_pct", sa.SmallInteger, nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
    )
    op.create_index("audio_files_status_idx",  "audio_files", ["status"])
    op.create_index("audio_files_project_idx", "audio_files", ["project_id"])

    op.create_table(
        "segments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("audio_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("audio_files.id", ondelete="CASCADE"), nullable=False),
        sa.Column("start_ms", sa.Integer, nullable=False),
        sa.Column("end_ms",   sa.Integer, nullable=False),
        sa.Column("speaker", sa.String(64)),
        sa.Column("azure_text", sa.Text),
        sa.Column("typhoon_text", sa.Text),
        sa.Column("thonburian_text", sa.Text),
        sa.Column("azure_confidence", sa.Float),
        sa.Column("typhoon_confidence", sa.Float),
        sa.Column("thonburian_confidence", sa.Float),
        sa.Column("fused_text", sa.Text),
        sa.Column("confidence", sa.Float),
        sa.Column("tier", segment_tier, nullable=False, server_default="pending"),
        sa.Column("provenance", postgresql.JSONB, nullable=False, server_default=sa.text(_EMPTY_JSONB)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("start_ms < end_ms", name="segments_time_order"),
    )
    op.create_index("segments_audio_time_idx", "segments", ["audio_id", "start_ms"])
    op.create_index("segments_tier_idx",       "segments", ["tier"])

    op.create_table(
        "corrections",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("segment_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("segments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reviewer_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey(_USERS_ID), nullable=False),
        sa.Column("prev_text", sa.Text),
        sa.Column("corrected_text", sa.Text),
        sa.Column("prev_speaker", sa.String(64)),
        sa.Column("corrected_speaker", sa.String(64)),
        sa.Column("note", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("corrections_segment_idx", "corrections", ["segment_id"])

    op.create_table(
        "vocabulary_terms",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("canonical", sa.String(255), nullable=False),
        sa.Column("aliases", postgresql.ARRAY(sa.String), nullable=False,
                  server_default=sa.text("ARRAY[]::varchar[]")),
        sa.Column("category", sa.String(128)),
        sa.Column("weight", sa.Float, nullable=False, server_default="1.0"),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("vocab_canonical_idx", "vocabulary_terms", ["canonical"])

    op.create_table(
        "model_versions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("family", model_family, nullable=False),
        sa.Column("checkpoint_path", sa.Text, nullable=False),
        sa.Column("wer", sa.Float),
        sa.Column("cer", sa.Float),
        sa.Column("status", model_status, nullable=False, server_default="candidate"),
        sa.Column("notes", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("family", "checkpoint_path", name="model_versions_family_checkpoint_uq"),
    )
    # Exactly one production row per family:
    op.execute(
        "CREATE UNIQUE INDEX model_versions_one_production "
        "ON model_versions(family) WHERE status = 'production'"
    )

    op.create_table(
        "training_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text(_GEN_UUID)),
        sa.Column("base_model_id",   postgresql.UUID(as_uuid=True), sa.ForeignKey("model_versions.id")),
        sa.Column("output_model_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("model_versions.id")),
        sa.Column("dataset_filter", postgresql.JSONB, nullable=False, server_default=sa.text(_EMPTY_JSONB)),
        sa.Column("manifest_url", sa.Text),
        sa.Column("manifest_sha256", sa.String(64)),
        sa.Column("row_count", sa.Integer),
        sa.Column("duration_sec", sa.Numeric(12, 3)),
        sa.Column("status", training_status, nullable=False, server_default="queued"),
        sa.Column("wer", sa.Float),
        sa.Column("cer", sa.Float),
        sa.Column("logs_url", sa.Text),
        sa.Column("started_at",  sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), sa.ForeignKey(_USERS_ID)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("training_jobs_status_idx", "training_jobs", ["status"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey(_USERS_ID)),
        sa.Column("action",      sa.String(128), nullable=False),
        sa.Column("target_type", sa.String(64),  nullable=False),
        sa.Column("target_id",   sa.String(128)),
        sa.Column("payload", postgresql.JSONB, nullable=False, server_default=sa.text(_EMPTY_JSONB)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("audit_log_user_time_idx", "audit_log", ["user_id", "created_at"])
    op.create_index("audit_log_action_idx",    "audit_log", ["action"])


def downgrade() -> None:
    for t in [
        "audit_log", "training_jobs", "model_versions", "vocabulary_terms",
        "corrections", "segments", "audio_files", "projects", "api_keys", "users",
    ]:
        op.drop_table(t)
    for e in ["training_status", "model_status", "model_family",
              "segment_tier", "audio_status", "user_role"]:
        op.execute(f"DROP TYPE IF EXISTS {e}")
