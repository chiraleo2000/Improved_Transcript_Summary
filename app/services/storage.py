"""Postgres-backed blob storage.

Binary uploads (audio, images, etc.) are persisted as rows in the `blobs`
table (bytea). This replaces the former Azure Blob Storage adapter and keeps
all application data — structured rows and large blobs — inside a single
PostgreSQL database.

Blob URLs use the scheme ``pg://<uuid>``.
"""
from __future__ import annotations

import logging
import uuid
from typing import Optional

from fastapi import UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings

logger = logging.getLogger(__name__)

_PG_SCHEME = "pg://"


# ---------------------------------------------------------------------------
# Async engine (reused by the API).
# ---------------------------------------------------------------------------
_async_engine = None

def _async() -> "object":  # pragma: no cover - thin accessor
    global _async_engine
    if _async_engine is None:
        _async_engine = create_async_engine(settings.postgres_url, pool_pre_ping=True)
    return _async_engine


# ---------------------------------------------------------------------------
# Sync engine (used from Celery workers where async is undesirable).
# ---------------------------------------------------------------------------
_sync_engine = None

def _sync_url() -> str:
    """Translate the async URL (asyncpg) to a sync psycopg URL."""
    url = settings.postgres_url
    return (
        url.replace("+asyncpg", "+psycopg")
           .replace("postgresql://", "postgresql+psycopg://", 1)
        if "+psycopg" not in url else url
    )

def _sync():  # pragma: no cover - thin accessor
    global _sync_engine
    if _sync_engine is None:
        from sqlalchemy import create_engine
        _sync_engine = create_engine(_sync_url(), pool_pre_ping=True)
    return _sync_engine


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
async def upload_audio_blob(file: UploadFile) -> str:
    """Persist ``file`` as a blob row and return ``pg://<uuid>``."""
    data = await file.read()
    blob_id = uuid.uuid4()
    name = file.filename or "audio"
    ctype = file.content_type or "application/octet-stream"

    engine = _async()
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO blobs (id, name, content_type, size_bytes, data) "
                "VALUES (:id, :name, :ctype, :size, :data)"
            ),
            {"id": blob_id, "name": name, "ctype": ctype,
             "size": len(data), "data": data},
        )
    logger.info("stored blob %s (%d bytes)", blob_id, len(data))
    return f"{_PG_SCHEME}{blob_id}"


def download_audio_sync(blob_url: str, dest_path: str) -> None:
    """Synchronous read for Celery workers."""
    blob_id = _parse_pg_url(blob_url)
    engine = _sync()
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT data FROM blobs WHERE id = :id"),
            {"id": blob_id},
        ).first()
    if row is None:
        raise FileNotFoundError(f"blob not found: {blob_url}")
    with open(dest_path, "wb") as fh:
        fh.write(row[0])


async def fetch_blob_async(blob_url: str) -> tuple[bytes, str, str]:
    """Async read of blob data. Returns ``(data, name, content_type)``."""
    blob_id = _parse_pg_url(blob_url)
    engine = _async()
    async with engine.connect() as conn:
        row = (await conn.execute(
            text("SELECT data, name, content_type FROM blobs WHERE id = :id"),
            {"id": blob_id},
        )).first()
    if row is None:
        raise FileNotFoundError(f"blob not found: {blob_url}")
    return row[0], row[1] or "audio", row[2] or "application/octet-stream"


def _parse_pg_url(blob_url: str) -> uuid.UUID:
    if not blob_url.startswith(_PG_SCHEME):
        raise ValueError(f"Unsupported blob url: {blob_url}")
    raw = blob_url[len(_PG_SCHEME):].strip("/")
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid blob id in {blob_url!r}") from exc


# ---------------------------------------------------------------------------
# Optional helper (used by admin tooling / retention jobs).
# ---------------------------------------------------------------------------
def delete_blob_sync(blob_url: str) -> bool:
    blob_id = _parse_pg_url(blob_url)
    engine = _sync()
    with engine.begin() as conn:
        result = conn.execute(
            text("DELETE FROM blobs WHERE id = :id"),
            {"id": blob_id},
        )
    return bool(result.rowcount)
