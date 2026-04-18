"""hardening: lockout, email-verify, idempotency, soft-delete, refresh tokens,
feature flags, datasets, progress-pct check, partial index for active audio.

Revision ID: 0003_hardening
Revises: 0002_blobs
Create Date: 2026-04-18
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_hardening"
down_revision = "0002_blobs"
branch_labels = None
depends_on = None

_USERS_ID = "users.id"


def upgrade() -> None:
    # ---- users: lockout + email verification ------------------------------
    op.add_column("users", sa.Column(
        "failed_login_attempts", sa.Integer,
        nullable=False, server_default="0",
    ))
    op.add_column("users", sa.Column(
        "locked_until", sa.DateTime(timezone=True), nullable=True,
    ))
    op.add_column("users", sa.Column(
        "email_verified", sa.Boolean,
        nullable=False, server_default=sa.text("false"),
    ))
    op.add_column("users", sa.Column(
        "email_verified_at", sa.DateTime(timezone=True), nullable=True,
    ))

    # ---- audio_files: idempotency + soft-delete + upload metadata ---------
    op.add_column("audio_files", sa.Column("idempotency_key", sa.String(64), nullable=True))
    op.add_column("audio_files", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("audio_files", sa.Column("original_filename", sa.String(512), nullable=True))
    op.add_column("audio_files", sa.Column("content_type", sa.String(128), nullable=True))
    op.add_column("audio_files", sa.Column("size_bytes", sa.BigInteger, nullable=True))
    op.create_unique_constraint(
        "uq_audio_idempotency_key", "audio_files", ["idempotency_key"],
    )
    op.create_index(
        "ix_audio_idempotency_key", "audio_files", ["idempotency_key"],
    )
    op.create_index(
        "ix_audio_deleted_at", "audio_files", ["deleted_at"],
    )
    op.create_check_constraint(
        "ck_audio_progress_range", "audio_files",
        "progress_pct BETWEEN 0 AND 100",
    )
    # Partial index for active-row dashboards (skips soft-deleted).
    op.execute(
        "CREATE INDEX ix_audio_active "
        "ON audio_files (project_id, created_at DESC) "
        "WHERE deleted_at IS NULL"
    )

    # ---- refresh_tokens ---------------------------------------------------
    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True),
                  primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("user_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey(_USERS_ID, ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.String(128), nullable=False, unique=True),
        sa.Column("scope", sa.String(16), nullable=False, server_default="user"),
        sa.Column("issued_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("refresh_tokens.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_agent", sa.String(256), nullable=True),
        sa.Column("ip", sa.String(64), nullable=True),
    )
    op.create_index("refresh_tokens_user_idx", "refresh_tokens", ["user_id"])
    op.create_index("refresh_tokens_expires_idx", "refresh_tokens", ["expires_at"])
    op.create_index("refresh_tokens_token_hash_idx", "refresh_tokens", ["token_hash"])

    # ---- feature_flags ----------------------------------------------------
    op.create_table(
        "feature_flags",
        sa.Column("key", sa.String(128), primary_key=True),
        sa.Column("value", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey(_USERS_ID), nullable=True),
    )

    # ---- datasets ---------------------------------------------------------
    op.create_table(
        "datasets",
        sa.Column("id", postgresql.UUID(as_uuid=True),
                  primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("filter", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("manifest_blob_id", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey("blobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("row_count", sa.Integer, nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True),
                  sa.ForeignKey(_USERS_ID), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("datasets")
    op.drop_table("feature_flags")
    op.drop_index("refresh_tokens_token_hash_idx", table_name="refresh_tokens")
    op.drop_index("refresh_tokens_expires_idx", table_name="refresh_tokens")
    op.drop_index("refresh_tokens_user_idx", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")

    op.execute("DROP INDEX IF EXISTS ix_audio_active")
    op.drop_constraint("ck_audio_progress_range", "audio_files", type_="check")
    op.drop_index("ix_audio_deleted_at", table_name="audio_files")
    op.drop_index("ix_audio_idempotency_key", table_name="audio_files")
    op.drop_constraint("uq_audio_idempotency_key", "audio_files", type_="unique")
    op.drop_column("audio_files", "size_bytes")
    op.drop_column("audio_files", "content_type")
    op.drop_column("audio_files", "original_filename")
    op.drop_column("audio_files", "deleted_at")
    op.drop_column("audio_files", "idempotency_key")

    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "email_verified")
    op.drop_column("users", "locked_until")
    op.drop_column("users", "failed_login_attempts")
